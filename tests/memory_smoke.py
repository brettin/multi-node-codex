"""Cross-host memory transport check; no models, native workers or research edits.

Requires the updated bridge, deployed adapters and connected SSH tunnels.
Creates explicitly labeled test records, then retires the accepted test memory.
"""
import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from atlas_cluster.settings import load_settings, for_host
from teamctl import call


def remote_call(settings, action, args):
    root = settings['remote_root']
    command = shlex.join(['python3',root+'/code/teamctl.py','--socket',root+'/bridge.sock','mcp','--worker'])
    request = {'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':action,'arguments':args}}
    output = subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=10',settings['host'],command],
        input=json.dumps(request)+'\n',text=True,capture_output=True,check=True,timeout=45)
    response = json.loads(output.stdout)
    if 'error' in response: raise RuntimeError(response['error'])
    result = response['result']
    if result.get('isError'): raise RuntimeError(result['content'][0]['text'])
    return json.loads(result['content'][0]['text'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_id',help='Fresh unique ID; test creates durable records.')
    parser.add_argument('--host',action='append',required=True,help='Repeat for every connected host to verify.')
    parser.add_argument('--project',default='atlas')
    args = parser.parse_args()
    settings = load_settings(ROOT)
    run, project = args.run_id, args.project
    socket = ROOT/'.state/bridge.sock'
    local = lambda action, payload: call(socket,action,payload)
    memory_id = run+':transport'
    accepted = False
    report = {'run_id':run,'project':project,'hosts':{},'success':False}
    try:
        for host in args.host:
            cfg = for_host(settings,host)
            owner = host+':memory-smoke'
            remote_call(cfg,'team_checkpoint_put',dict(project=project,run_id=run,owner=owner,
                summary='Infrastructure-only unit-memory transport checkpoint.',next_steps=['Verify peer recall'],
                notify=['laptop-memory-smoke']))
            remote_call(cfg,'team_artifact_put',dict(run_id=run,artifact_id=host+':memory-evidence',author=owner,
                content='Infrastructure smoke fixture; not research evidence.'))
            report['hosts'][host] = {'checkpoint_write':True,'artifact_write':True}
        first = args.host[0]
        remote_call(for_host(settings,first),'team_memory_put',dict(project=project,run_id=run,memory_id=memory_id,
            author=first+':memory-smoke',kind='procedure',title='Infrastructure memory transport fixture',
            content='This fixture tests persistence and cross-host recall. Do not use it as project guidance.',
            tags=['infrastructure-smoke'],sources=[{'run_id':run,'artifact_id':first+':memory-evidence','revision':1}]))
        assert not any(m['memory_id']==memory_id for m in local('team_memory_search',dict(project=project,run_id=run))['memories'])
        local('team_memory_review',dict(project=project,run_id=run,memory_id=memory_id,expected_revision=1,
            reviewer='laptop-memory-smoke',status='accepted',reason='Transport fixture; retire immediately after readback.'))
        accepted = True
        for host in args.host:
            cfg = for_host(settings,host)
            found = remote_call(cfg,'team_memory_search',dict(project=project,run_id=run,query='transport'))['memories']
            assert any(m['memory_id']==memory_id and m['revision']==2 for m in found),found
            record = remote_call(cfg,'team_memory_get',dict(project=project,memory_id=memory_id))
            assert record['sources'][0]['run_id']==run
            peer = remote_call(cfg,'team_checkpoint_get',dict(project=project,run_id=run,owner=first+':memory-smoke',revision=1))
            assert peer['revision']==1
            remote_call(cfg,'team_checkpoint_put',dict(project=project,run_id=run,owner=host+':memory-smoke',
                summary='Infrastructure-only memory transport verified.',next_steps=[],status='complete',expected_revision=1))
            report['hosts'][host].update(shared_recall=True,peer_checkpoint_read=True)
        inbox = local('team_inbox',dict(run_id=run,recipient='laptop-memory-smoke'))
        assert len(inbox['messages'])==len(args.host)
        local('team_ack',dict(run_id=run,recipient='laptop-memory-smoke',message_ids=[m['id'] for m in inbox['messages']]))
        report['success'] = True
    finally:
        if accepted:
            local('team_memory_review',dict(project=project,run_id=run,memory_id=memory_id,expected_revision=2,
                reviewer='laptop-memory-smoke',status='retired',reason='Infrastructure test finished; exclude from project recall.'))
        (ROOT/'.state'/f'{run}-memory-smoke.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(report,indent=2))


if __name__ == '__main__': main()
