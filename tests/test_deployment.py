import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from prepare_deployment import inventory,validate_layout
from provision import snapshot_file,remote_config
import tomllib
import json
import tarfile
import shutil
from unittest.mock import patch
import prepare_deployment
import provision


class DeploymentTests(unittest.TestCase):
    def test_fresh_checkout_builds_private_inputs_and_deployment_archive(self):
        for provider, model, key, context, url in (
            ('mag','gpt-6-astra','AMSC_TOKEN',272000,'https://mag.genesis.americansciencecloud.org/v1'),
            ('alcf','ergo','ALCF_TOKEN',1048576,'https://inference-api.alcf.anl.gov/resource_server/minerva/api/v1'),
        ):
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as temp:
                root=Path(temp);source=root/'project';source.mkdir();(source/'data.txt').write_text('approved content')
                (root/'atlas_cluster').mkdir();(root/'atlas_cluster/__init__.py').write_text('')
                (root/'teamctl.py').write_text('# entry point')
                local_home=root/'local-home';(local_home/'.codex').mkdir(parents=True)
                catalog=f'.codex/{provider}-models.json'
                other=f'.codex/{"alcf" if provider=="mag" else "mag"}-models.json'
                (local_home/catalog).write_text('{"fixture":"selected"}')
                (local_home/other).write_text('{"fixture":"not selected"}')
                h=str(root/'remote-home');r=h+'/.local/share/atlas-codex'
                settings={'default_host':'node1','model':model,'provider':provider,'credential_env':key,'hosts':{'node1':{'remote_root':r,'remote_codex':h+'/.local/bin/codex','projects':{'atlas':{'source':str(source),'remote_cwd':r+'/projects/atlas'}}}}}
                (root/'settings.json').write_text(json.dumps(settings))
                baseline={'remote_home':h,'system':'Linux','architecture':'aarch64','python':[3,12,3],'remote_root_preexisted':False,'remote_codex_home_preexisted':False,'remote_codex_preinstalled':False,'admin_profile_preexisted':False}
                with patch.object(prepare_deployment,'ROOT',root),patch('sys.argv',['prepare_deployment.py','--host','node1']),patch('prepare_deployment.subprocess.run') as remote,patch('builtins.print'):
                    remote.return_value.stdout=json.dumps(baseline)
                    prepare_deployment.main()
                    self.assertEqual((root/'.state/baseline-node1.json').stat().st_mode & 0o777,0o600)
                    with self.assertRaises(SystemExit):prepare_deployment.main()
                args=['provision.py','--host','node1','--baseline',str(root/'.state/baseline-node1.json'),'--manifest',str(root/'.state/manifest-node1.json')]
                with patch.object(provision,'ROOT',root),patch('sys.argv',args),patch('provision.subprocess.run') as remote,patch('provision.Path.home',return_value=local_home),patch('builtins.print'):
                    provision.main()
                    self.assertEqual(remote.call_count,2)
                    preflight=remote.call_args_list[0].args[0][-1]
                    (local_home/catalog).unlink()
                    remote.reset_mock()
                    with self.assertRaisesRegex(SystemExit, f'Missing {provider} model catalog'):
                        provision.main()
                    remote.assert_not_called()
                with tarfile.open(root/'.state/deploy-node1.tar.gz') as archive:
                    self.assertEqual(archive.extractfile('.local/share/atlas-codex/projects/atlas/data.txt').read(),b'approved content')
                    self.assertEqual(archive.extractfile(catalog).read(),b'{"fixture":"selected"}')
                    self.assertNotIn(other,archive.getnames())
                    self.assertNotIn('settings.json',archive.getnames())
                    config=tomllib.loads(archive.extractfile('.codex/config.toml').read().decode())
                    self.assertEqual(config['model_provider'],provider)
                    self.assertEqual(config['model'],model)
                    self.assertEqual(config['model_context_window'],context)
                    self.assertEqual(config['model_catalog_json'],f'{h}/{catalog}')
                    self.assertEqual(list(config['model_providers']),[provider])
                    profile=config['model_providers'][provider]
                    self.assertEqual((profile['base_url'],profile['env_key']),(url,key))
                    if provider == 'mag':
                        self.assertEqual(config['model_reasoning_effort'],'high')
                        self.assertEqual(profile['http_headers'],{'X-AmSC-MAG-Provider':'openai'})
                    else:
                        self.assertNotIn('model_reasoning_effort',config)
                        self.assertNotIn('http_headers',profile)
                    self.assertEqual(config['shell_environment_policy']['filters'],
                                     {'AMSC_TOKEN':'exclude','ALCF_TOKEN':'exclude'})
                    self.assertEqual(config['agents']['max_concurrent_threads_per_session'],16)
                    self.assertEqual(config['mcp_servers']['atlas_team']['tool_timeout_sec'],1020)
                receipt=json.loads((root/'.state/deployment-node1.json').read_text())
                self.assertEqual(receipt['host'],'node1')

                config_path=Path(h)/'.codex/config.toml'
                config_path.parent.mkdir(parents=True)
                command=['/bin/sh','-c',preflight]
                subprocess.run(command,env={'HOME':h},check=True)
                config_path.symlink_to('not-yet-present.toml')
                self.assertNotEqual(subprocess.run(command,env={'HOME':h},check=False).returncode,0)

    def test_code_only_upgrade_includes_memory_without_private_state(self):
        package=Path(provision.__file__).resolve().parent
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            shutil.copytree(package/'atlas_cluster',root/'atlas_cluster',
                            ignore=shutil.ignore_patterns('__pycache__'))
            shutil.copy2(package/'teamctl.py',root/'teamctl.py')
            h='/home/example';r=h+'/.local/share/atlas-codex'
            settings={'default_host':'node1','model':'ergo','provider':'alcf',
                      'credential_env':'ALCF_TOKEN','hosts':{'node1':{'remote_root':r,
                      'remote_codex':h+'/.local/bin/codex','projects':{'atlas':{
                      'source':str(root/'missing-project'),'remote_cwd':r+'/projects/atlas'}}}}}
            (root/'settings.json').write_text(json.dumps(settings))
            (root/'.state').mkdir();(root/'.state/team.sqlite3').write_bytes(b'private state')
            (root/'.env').write_text('PRIVATE_SENTINEL=do-not-package')
            with patch.object(provision,'ROOT',root),patch('sys.argv',
                    ['provision.py','--host','node1','--code-only']),\
                    patch('provision.subprocess.run') as remote,patch('builtins.print'):
                provision.main()
                self.assertEqual(remote.call_count,1)
                self.assertEqual(remote.call_args.args[0][:4],['ssh','-o','BatchMode=yes','node1'])
            prefix='.local/share/atlas-codex/code/'
            with tarfile.open(root/'.state/deploy-node1.tar.gz') as archive:
                expected={prefix+'teamctl.py'}|{
                    prefix+'atlas_cluster/'+p.name for p in (package/'atlas_cluster').glob('*.py')}
                self.assertEqual(set(archive.getnames()),expected)
                self.assertEqual(archive.extractfile(prefix+'atlas_cluster/memory.py').read(),
                                 (package/'atlas_cluster/memory.py').read_bytes())
            receipt=json.loads((root/'.state/deployment-node1.json').read_text())
            self.assertEqual(receipt['deployed'],'code')

    def test_inventory_excludes_credentials_caches_and_symlinks(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'data.txt').write_text('data')
            for name in ('.env','private.key','auth.json'):(root/name).write_text('secret')
            (root/'.git').mkdir();(root/'.git/config').write_text('private metadata')
            (root/'alias').symlink_to(root/'data.txt')
            files,excluded=inventory(root)
            self.assertEqual([r['path'] for r in files],['data.txt'])
            self.assertEqual(set(excluded),{'.env','private.key','auth.json','.git','alias'})
            self.assertEqual(snapshot_file(root,files[0]),b'data')
            (root/'data.txt').write_text('changed')
            with self.assertRaises(ValueError):snapshot_file(root,files[0])

    def test_snapshot_rejects_escape_and_symlink_parent(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'data.txt').write_text('data');(root/'link').symlink_to(root,target_is_directory=True)
            for path in ('../data.txt','/etc/passwd','link/data.txt'):
                with self.assertRaises(ValueError):snapshot_file(root,{'path':path,'sha256':hashlib.sha256(b'data').hexdigest()})

    def test_layout_and_generated_config_keep_sandbox_controls(self):
        h='/home/example';r=h+'/.local/share/atlas-codex'
        settings={'remote_root':r,'remote_codex':h+'/.local/bin/codex','model':'gpt-6-astra','provider':'mag','credential_env':'AMSC_TOKEN','projects':{'atlas':{'remote_cwd':r+'/projects/atlas'}}}
        validate_layout(settings,h)
        config=tomllib.loads(remote_config(settings))
        self.assertFalse(config['features']['shell_snapshot'])
        self.assertFalse(config['allow_login_shell'])
        self.assertEqual(config['shell_environment_policy']['filters']['AMSC_TOKEN'],'exclude')
        self.assertEqual(config['agents']['max_concurrent_threads_per_session'],16)
        with self.assertRaises(ValueError):validate_layout(settings,'/home/other')


if __name__=='__main__':unittest.main()
