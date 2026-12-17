import errno
import io
import json
import socket
import tempfile
import threading
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import MagicMock, patch

import teamctl
from atlas_cluster import bridge
from atlas_cluster.bridge import Bridge, Handler, Server


class SocketTransportTests(unittest.TestCase):
    def test_status_response_size_warning_threshold(self):
        threshold = 48 * 1024 * 1024
        overhead = len((json.dumps({'result':{'payload':''}})+'\n').encode())
        for args, message in (
            ({}, 'pass run_id'),
            ({'run_id':'current'}, 'single run can exceed'),
        ):
            for size in (threshold-1, threshold):
                with self.subTest(args=args,size=size):
                    request = {'action':'team_status','args':args}
                    reply = {'result':{'payload':'x'*(size-overhead)}}
                    result = json.loads(bridge.encode_reply(request,reply))['result']
                    self.assertEqual(result['payload'],reply['result']['payload'])
                    if size < threshold:
                        self.assertNotIn('response_warning',result)
                    else:
                        self.assertIn(message,result['response_warning'])

    def test_status_warning_preserves_responses_near_limit(self):
        limit = 64 * 1024 * 1024
        overhead = len((json.dumps({'result':{'payload':''}})+'\n').encode())
        for args in ({}, {'run_id':'current'}):
            for size in (limit-1, limit, limit+1):
                with self.subTest(args=args,size=size):
                    reply = {'result':{'payload':'x'*(size-overhead)}}
                    encoded = bridge.encode_reply({'action':'team_status','args':args},reply)
                    self.assertEqual(len(encoded),size)
                    with io.BytesIO(encoded) as stream,\
                            patch.object(teamctl,'connect_socket') as connect:
                        sock = connect.return_value.__enter__.return_value
                        sock.makefile.return_value = stream
                        if size > limit:
                            with self.assertRaisesRegex(RuntimeError,'exceeds 64 MiB'):
                                teamctl.call('/test','team_status',args)
                        else:
                            result = teamctl.call('/test','team_status',args)
                            self.assertNotIn('response_warning',result)
                            self.assertEqual(result['payload'],reply['result']['payload'])

    def test_malformed_requests_receive_error_reply(self):
        for raw in (b'[1]\n', b'"invalid"\n', b'1\n', b'true\n', b'null\n', b'{\n'):
            with self.subTest(raw=raw):
                client, connection = socket.socketpair()
                with client, connection:
                    client.settimeout(1)
                    server = MagicMock()
                    client.sendall(raw)
                    Handler(connection,None,server)
                    with client.makefile('rb') as stream:
                        reply = json.loads(stream.readline(4096))
                    self.assertEqual(set(reply),{'error'})
                    self.assertRegex(reply['error'],r'^(TypeError|JSONDecodeError): ')
                    server.bridge.call.assert_not_called()

    def test_response_size_boundaries(self):
        limit = 64 * 1024 * 1024
        prefix, suffix = b'{"result":"', b'"}\n'
        for size in (8 * 1024 * 1024 + 1, limit, limit + 1):
            with self.subTest(size=size):
                body_length = size - len(prefix) - len(suffix)
                with io.BytesIO(prefix + b'x' * body_length + suffix) as stream,\
                        patch.object(teamctl,'connect_socket') as connect:
                    sock = connect.return_value.__enter__.return_value
                    sock.makefile.return_value = stream
                    if size > limit:
                        with self.assertRaisesRegex(RuntimeError,'exceeds 64 MiB.*run_id'):
                            teamctl.call('/test','team_status',{})
                    else:
                        self.assertEqual(len(teamctl.call('/test','team_status',{})),body_length)
                    sock.sendall.assert_called_once()

    def test_health_and_run_scoped_status_over_socket(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            root = Path(tmp)
            (root/'.state').mkdir()
            (root/'settings.json').write_text('{"host":"test"}')
            path = str(root/'bridge.sock')
            with Server(path,Handler) as server:
                server.bridge = Bridge(root)
                for run in ('current','other'):
                    server.bridge.store.save_run(run,'atlas','thread',None,'completed')
                    server.bridge.store.task_claim(run,'task','worker')
                    server.bridge.store.artifact_put(run,'proof','worker','evidence')
                thread = threading.Thread(target=server.serve_forever,
                                          kwargs={'poll_interval':0.01},daemon=True)
                thread.start()
                try:
                    with patch.object(server.bridge.store,'db',side_effect=AssertionError('History accessed')),\
                            patch.object(server.bridge.remote,'connect',side_effect=AssertionError('SSH accessed')),\
                            patch('sys.argv',['teamctl.py','--socket',path,'health']),\
                            patch('sys.stdout',new_callable=io.StringIO) as output:
                        teamctl.main()
                        self.assertEqual(json.loads(output.getvalue()),{'status':'ok','pid':teamctl.os.getpid()})
                    with patch('sys.argv',['teamctl.py','--socket',path,'status','--run-id','current','--host','test']),\
                            patch('sys.stdout',new_callable=io.StringIO) as output:
                        teamctl.main()
                        status = json.loads(output.getvalue())
                    for key in ('runs','tasks','artifacts'):
                        self.assertEqual([r['run'] for r in status[key]],['current'])
                    self.assertEqual(status['runs'][0]['host'],'test')
                    self.assertNotIn('token',status['tasks'][0])
                    self.assertEqual(len(teamctl.call(path,'team_status',{})['runs']),2)
                finally:
                    server.shutdown()
                    thread.join()

    def test_worker_burst_before_first_accept(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp, ExitStack() as stack:
            path = tmp + '/bridge.sock'
            stack.enter_context(Server(path, Handler))
            for _ in range(64):
                client = stack.enter_context(socket.socket(socket.AF_UNIX, socket.SOCK_STREAM))
                client.settimeout(1)
                client.connect(path)

    def test_transient_connect_then_uncertain_send(self):
        refused, connected = MagicMock(), MagicMock()
        refused.__enter__.return_value = refused
        refused.connect.side_effect = ConnectionRefusedError(errno.ECONNREFUSED, 'busy')
        connected.__enter__.return_value = connected
        connected.sendall.side_effect = BrokenPipeError('lost connection')
        with patch.object(socket, 'socket', side_effect=[refused, connected]), \
             patch.object(teamctl.time, 'sleep') as sleep:
            with self.assertRaises(BrokenPipeError):
                teamctl.call('/test', 'team_task_claim', {})
            sleep.assert_called_once()
            refused.close.assert_called_once()
            refused.sendall.assert_not_called()
            connected.sendall.assert_called_once()

    def test_connect_retry_limit_and_permanent_failure(self):
        for error, attempts in [(errno.EAGAIN, 5), (errno.EACCES, 1)]:
            with self.subTest(error=error), patch.object(socket, 'socket') as create, \
                 patch.object(teamctl.time, 'sleep') as sleep:
                create.return_value.__enter__.return_value = create.return_value
                create.return_value.connect.side_effect = OSError(error, 'connect failed')
                with self.assertRaisesRegex(RuntimeError, 'connect failed'):
                    teamctl.call('/test', 'team_task_claim', {})
                self.assertEqual(create.call_count, attempts)
                self.assertEqual(sleep.call_count, attempts - 1)
                create.return_value.sendall.assert_not_called()

    def test_committed_claim_is_not_replayed_when_reply_is_lost(self):
        class DropReply(Handler):
            def handle(self):
                with patch.object(self.wfile, 'write', side_effect=BrokenPipeError):
                    super().handle()

        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            root = Path(tmp)
            (root/'.state').mkdir()
            (root/'settings.json').write_text('{"host":"test"}')
            path = str(root/'bridge.sock')
            with Server(path, DropReply) as server:
                server.bridge = Bridge(root)
                with patch.object(server, 'get_request', wraps=server.get_request) as accept:
                    thread = threading.Thread(target=server.serve_forever,
                                              kwargs={'poll_interval':0.01}, daemon=True)
                    thread.start()
                    try:
                        with self.assertRaisesRegex(RuntimeError, 'Invalid bridge response'):
                            teamctl.call(path, 'team_task_claim',
                                         {'run_id':'r', 'task_id':'t', 'owner':'worker'})
                    finally:
                        server.shutdown()
                        thread.join()
                    accept.assert_called_once()
                tasks = server.bridge.store.status(run_id='r')['tasks']
                self.assertEqual([(t['task'], t['owner'], t['state'], t['revision']) for t in tasks],
                                 [('t', 'worker', 'claimed', 1)])
