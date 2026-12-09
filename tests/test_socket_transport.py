import errno
import socket
import tempfile
import threading
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import MagicMock, patch

import teamctl
from atlas_cluster.bridge import Bridge, Handler, Server


class SocketTransportTests(unittest.TestCase):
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
