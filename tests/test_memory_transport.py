"""Exercise the actual stdio MCP -> Unix socket -> SQLite path without model calls."""
import io
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from atlas_cluster.bridge import Bridge, Handler, Server
from teamctl import call
import memory_smoke


ROOT = Path(__file__).resolve().parents[1]


class MemoryTransportTests(unittest.TestCase):
    def test_remote_adapter_write_laptop_review_restart_and_worker_recall(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'.state').mkdir()
            (root/'settings.json').write_text(json.dumps({'default_host':'dell1','model':'m','provider':'p',
                'hosts':{h:{'projects':{'atlas':{'remote_cwd':'/tmp/project'}}}
                         for h in ('dell1','dell2','spark1')}}))
            socket = root/'bridge.sock'

            def start():
                server = Server(str(socket),Handler)
                server.bridge = Bridge(root)
                thread = threading.Thread(target=server.serve_forever,kwargs={'poll_interval':0.01},daemon=True)
                thread.start()
                return server, thread

            def stop(server, thread):
                server.shutdown(); server.server_close(); thread.join(timeout=2)
                socket.unlink()

            def worker(action, args):
                request = {'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':action,'arguments':args}}
                result = subprocess.run([sys.executable,str(ROOT/'teamctl.py'),'--socket',str(socket),'mcp','--worker'],
                    input=json.dumps(request)+'\n',capture_output=True,text=True,timeout=10,check=True)
                reply = json.loads(result.stdout)['result']
                self.assertNotIn('isError',reply)
                return json.loads(reply['content'][0]['text'])

            server, thread = start()
            try:
                worker('team_checkpoint_put',dict(project='atlas',run_id='r1',owner='dell2:worker',
                    summary='Computed stable integration step',next_steps=['Review'],notify=['laptop']))
                worker('team_artifact_put',dict(run_id='r1',artifact_id='e',author='dell2:worker',content='measurement'))
                worker('team_memory_put',dict(project='atlas',run_id='r1',memory_id='step',author='dell2:worker',
                    kind='procedure',title='Stable integration step',content='Use the verified step size.',
                    sources=[{'run_id':'r1','artifact_id':'e','revision':1}]))
                call(socket,'team_memory_review',dict(project='atlas',run_id='r1',memory_id='step',
                    expected_revision=1,reviewer='laptop',status='accepted',reason='Independent result agrees.'))
            finally:
                stop(server, thread)
            server, thread = start()
            try:
                result = worker('team_memory_context',dict(project='atlas',run_id='r2',query='integration'))
                self.assertEqual(result['memories'][0]['memory_id'],'step')
                self.assertEqual(result['checkpoints'],[])
                saved = worker('team_checkpoint_get',dict(project='atlas',run_id='r1',owner='dell2:worker'))
                self.assertIn('stable',saved['summary'])
                self.assertEqual(len(call(socket,'team_inbox',dict(run_id='r1',recipient='laptop'))['messages']),1)
                # Run the deployment harness through the same real transport;
                # only SSH is substituted with our local worker adapter.
                with patch.object(memory_smoke,'ROOT',root), patch.object(memory_smoke,'remote_call',
                        side_effect=lambda cfg,action,args:worker(action,args)), patch('sys.stdout',io.StringIO()), \
                        patch('sys.argv',['memory_smoke','smoke','--host','dell1','--host','dell2','--host','spark1']):
                    # The harness expects the normal .state socket path.
                    (root/'.state/bridge.sock').symlink_to(socket)
                    memory_smoke.main()
                fixture = call(socket,'team_memory_get',dict(project='atlas',memory_id='smoke:transport'))
                self.assertEqual(fixture['status'],'retired')
                report = json.loads((root/'.state/smoke-memory-smoke.json').read_text())
                self.assertTrue(report['success'])
                self.assertEqual(len(report['hosts']),3)
            finally:
                stop(server, thread)


if __name__ == '__main__': unittest.main()
