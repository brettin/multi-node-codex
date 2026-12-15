"""Read a credential once over SSH stdin, then exec Codex. No credential file."""
import json
import os
from pathlib import Path

if __package__:
    from .providers import CREDENTIAL_ENVS, DEFAULT_PROVIDER, PROVIDERS
else:
    from providers import CREDENTIAL_ENVS, DEFAULT_PROVIDER, PROVIDERS


def main():
    # Read exactly one line without buffering subsequent JSON-RPC messages.
    line = bytearray()
    while not line.endswith(b'\n'):
        char = os.read(0, 1)
        if not char or len(line) > 65536:
            raise SystemExit('Missing or oversized bootstrap envelope')
        line.extend(char)
    try:
        bootstrap = json.loads(line)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise SystemExit('Invalid bootstrap envelope') from None
    if not isinstance(bootstrap, dict):
        raise SystemExit('Invalid bootstrap envelope')
    credential_env = bootstrap.get('credential_env', PROVIDERS[DEFAULT_PROVIDER].credential_env)
    if credential_env not in CREDENTIAL_ENVS:
        raise SystemExit('Unsupported provider credential environment variable')
    credential = bootstrap.get('credential')
    if not isinstance(credential, str) or not credential or '\0' in credential:
        raise SystemExit('Invalid bootstrap credential')
    for key in CREDENTIAL_ENVS:
        os.environ.pop(key, None)
    os.environ[credential_env] = credential
    del bootstrap, line, credential
    os.environ['PATH'] = str(Path.home()/'.local/bin') + ':' + os.environ.get('PATH','/usr/bin:/bin')
    binary = str(Path.home()/'.local/bin/codex')
    os.execv(binary, [binary, 'app-server', '--stdio'])


if __name__ == '__main__': main()
