# Deploy from a fresh clone

This workflow provisions new remote installations without replacing existing ones. For the already-running dell1/dell2/spark1 installation, use its existing checkout and operations guide; do not register a second bridge against the same hosts or sockets.

## Select a provider

| Profile | Settings example | Startup environment | Local catalog |
| --- | --- | --- | --- |
| AmSC MAG (default) | [MAG](../settings.example.json) | `AMSC_TOKEN` | `~/.codex/mag-models.json` |
| ALCF Minerva (experimental) | [ALCF](../settings.alcf.example.json) | `ALCF_TOKEN` | `~/.codex/alcf-models.json` |

Use the same provider on the laptop and all configured hosts. The bridge
selects it from `settings.json`, not from whichever tokens are present or
from the laptop's Codex config. If `credential_env` is supplied, it must
match the selected provider. Hosts cannot override either selection.

Supply the model catalog locally; no catalogs or credentials are included
in this repository. Configure laptop Codex separately with the matching
provider, model, catalog path, and shell filters for both credential variable
names. For ALCF, obtain an inference credential using the
[ALCF instructions](https://docs.alcf.anl.gov/services/inference-endpoints/api/).
The ALCF example selects Ergo on Minerva, with a 1,048,576-token context
window and no reasoning-effort override or MAG routing header. End-to-end
ALCF coordinator and worker execution has not been validated on the pinned
remote Codex release in this distribution; see [live validation](operations.md#agent-execution-with-model-calls).

## 1. Prepare the laptop

Clone this repository into its permanent location. MCP registration records absolute paths, so moving the checkout later requires updating the registration.

Install Python 3.11+ with SQLite FTS5 and Git. Configure Codex and confirm that
`~/.codex/config.toml` and the selected model catalog exist. Obtain the
matching credential through your provider's authentication mechanism. Do not
put its value in this repository, command arguments or a dispatch file.

Verify FTS5 using the same Python interpreter that will run the laptop bridge:

```sh
python3 - <<'PY'
import sqlite3
db = sqlite3.connect(':memory:')
try:
    db.execute('CREATE VIRTUAL TABLE probe USING fts5(content)')
    print('SQLite', sqlite3.sqlite_version, 'with FTS5 is available')
finally:
    db.close()
PY
```

If this fails with `no such module: fts5`, use a Python distribution whose SQLite
includes FTS5 before starting the bridge. There is no separate Python package
to install for this implementation. Only the laptop opens the memory database;
remote adapters forward requests to it. Use Python 3.11+ on each remote as before.

```sh
python3 --version
python3 -m unittest discover -s tests -v
python3 -m unittest discover -s memory-browser/tests -v
# For ALCF, use settings.alcf.example.json as the source instead.
cp settings.example.json settings.json
```

Tests need permission to open a temporary Unix socket and loopback HTTP server.
They use isolated temporary databases and do not contact hosts or call a model.

Edit `settings.json`:

- Replace `/home/REMOTE_USER` with each SSH user's actual home directory.
- Replace `/ABSOLUTE/PATH/TO/PROJECT` with the canonical laptop project folder.
- Keep, remove or add host entries using existing SSH aliases. Set `default_host` to one of them.
- Keep the initial remote layout at `REMOTE_HOME/.local/share/atlas-codex`, the launcher at `REMOTE_HOME/.local/bin/codex`, and the `atlas` snapshot at `REMOTE_HOME/.local/share/atlas-codex/projects/atlas`. The helper validates these paths.
- Keep the provider and credential variable consistent with the chosen example.

Configure the laptop's native worker limit separately in your existing Codex setup. Remote configs created here set `agents.max_concurrent_threads_per_session = 16`. Do not enlarge limits by launching extra independent coordinators on a host.

## 2. Check SSH and record the fresh-host baseline

The examples below use `dell2`. Repeat all per-host steps for each configured alias.

```sh
DEPLOY_HOST=dell2
ssh "$DEPLOY_HOST"
# Authenticate normally if needed, then exit back to the laptop.
```

From the laptop:

```sh
ssh -o BatchMode=yes "$DEPLOY_HOST" 'python3 --version; uname -sm'
python3 prepare_deployment.py --host "$DEPLOY_HOST"
```

Run this **before installing Codex or creating the remote setup directory**. It makes only read-only SSH calls and writes these private local inputs:

- `.state/baseline-HOST.json`: remote home/platform and what existed before installation.
- `.state/manifest-HOST.json`: project paths, sizes and SHA-256 hashes.
- `.state/excluded-HOST.json`: paths omitted from the snapshot.

It refuses an existing Codex installation or setup root, and refuses to overwrite earlier inputs. Keep the original baseline for rollback. Review the manifest/exclusions before transfer. Common credential names, Git metadata, runtime state, dependency caches and symlinks are excluded; filename filtering cannot identify every possible secret. Snapshot only a project directory you intend to send to these trusted computers.

If a remote already has Codex or a setup directory, stop here and plan an explicit migration with backups. Do not manufacture a “fresh” baseline or delete existing work to bypass the check.

## 3. Install the pinned remote Codex

Create the remote staging area and retain the recorded baseline immediately:

```sh
ssh "$DEPLOY_HOST" 'umask 077; mkdir -p "$HOME/.local/share/atlas-codex/installers"'
scp ".state/baseline-$DEPLOY_HOST.json" "$DEPLOY_HOST:.local/share/atlas-codex/setup-baseline.json"
```

Download and verify the official installer on that remote:

```sh
ssh -T "$DEPLOY_HOST" 'sh -s' <<'REMOTE_SCRIPT'
set -eu
umask 077
base="$HOME/.local/share/atlas-codex"
curl -fsSL https://chatgpt.com/codex/install.sh -o "$base/installers/install.sh"
printf '%s  %s\n' 44ac252c1b9a68c02bdf0de8e1c6cbfde36fc1afa8684624962eae7d4c461e70 "$base/installers/install.sh" | sha256sum --check --status
PATH="$HOME/.local/bin:$PATH" sh "$base/installers/install.sh" --release 0.166.0-alpha.6
"$HOME/.local/bin/codex" --version
REMOTE_SCRIPT
```

Expected version: `codex-cli 0.166.0-alpha.6`. The checksum pins the installer reviewed for the original deployment. If the official installer changes or the pinned release is unavailable, stop and review/update the pinned inputs rather than omitting verification. Prepending the launcher directory to PATH for this invocation avoids installer changes to shell startup files.

## 4. Deploy code, configuration and the snapshot

From the laptop:

```sh
python3 provision.py --host "$DEPLOY_HOST" \
  --baseline ".state/baseline-$DEPLOY_HOST.json" \
  --manifest ".state/manifest-$DEPLOY_HOST.json"
```

This refuses an existing project snapshot or remote `config.toml`, checks every source hash again, and deploys:

- the bridge code under `~/.local/share/atlas-codex/code/`;
- a minimal `~/.codex/config.toml` and only the selected provider's model catalog;
- the project snapshot and its hash manifest;
- the original per-host baseline for rollback.

The generated config names the provider's credential variable but contains no
token. Use a catalog without credentials. Both profiles exclude the two
provider credential variables from native shell tools and give the MCP worker
a 1,020-second tool timeout. The archive hash and result are recorded in
`.state/deployment-HOST.json`. Retain this receipt with the original manifest.
If copying fails partway through, inspect the receipt/remote files and archive
the partial installation before retrying; do not overwrite the original baseline.

Verify snapshot hashes from the laptop:

```sh
ssh -T "$DEPLOY_HOST" 'python3 -' <<'REMOTE_PY'
import hashlib,json
from pathlib import Path
root=Path.home()/'.local/share/atlas-codex'
rows=json.loads((root/'atlas-baseline.json').read_text())
bad=[r['path'] for r in rows if hashlib.sha256((root/'projects/atlas'/r['path']).read_bytes()).hexdigest()!=r['sha256']]
assert not bad,bad
print('Verified',len(rows),'snapshot files')
REMOTE_PY
```

## 5. Verify the Ubuntu sandbox

First try the harmless namespace probe:

```sh
ssh "$DEPLOY_HOST" 'bwrap --ro-bind / / --unshare-user --unshare-pid --proc /proc -- /usr/bin/true'
```

On the tested Ubuntu 24.04 machines, `bubblewrap` and `apparmor_parser` were already installed, but the unprivileged namespace restriction required Ubuntu's bubblewrap AppArmor profile. If these packages are missing, have the machine administrator install the distribution's prerequisites first.

If the namespace probe fails with the same AppArmor restriction, stage the profile without installing the profile package system-wide:

```sh
ssh -T "$DEPLOY_HOST" 'sh -s' <<'REMOTE_SCRIPT'
set -eu
umask 077
base="$HOME/.local/share/atlas-codex"
mkdir -p "$base/installers/apparmor" "$base/admin"
cd "$base/installers/apparmor"
apt download apparmor-profiles
dpkg-deb -x ./apparmor-profiles_*.deb extracted
profile=extracted/usr/share/apparmor/extra-profiles/bwrap-userns-restrict
printf '%s  %s\n' 11d39094f044f0cda0febb3ad517b830301da6b2ce929664af09ee9e4dd264f9 "$profile" | sha256sum --check --status
apparmor_parser --skip-kernel-load --skip-cache "$profile"
REMOTE_SCRIPT
scp admin/enable-bwrap.sh admin/disable-bwrap.sh "$DEPLOY_HOST:.local/share/atlas-codex/admin/"
ssh -t "$DEPLOY_HOST" 'sh "$HOME/.local/share/atlas-codex/admin/enable-bwrap.sh"'
```

Enter the sudo password in your terminal. If the profile checksum differs, review the changed Ubuntu profile before using it; the scripts intentionally pin the reviewed version. If the target system profile already exists, verify the existing administrator setup instead of overwriting it. The script installs only `/etc/apparmor.d/bwrap-userns-restrict`, loads it and records an undo marker. It does not disable the system-wide namespace restriction.

## 6. Register the laptop MCP server and validate

After all intended hosts are provisioned:

```sh
python3 register_local.py
python3 teamctl.py start
python3 teamctl.py connect --host dell1
python3 teamctl.py connect --host dell2
python3 teamctl.py connect --host spark1
python3 teamctl.py call team_status '{"run_id":"YOUR-RUN","refresh_remote":true}'
```

Use only hosts present in your settings. Registration appends one marked block, backs up the original config and preserves existing model/provider settings. It refuses a second `atlas_team` registration. If that registration already points to a working bridge, keep using that checkout; moving to this repository is a separate migration.

On its first startup the bridge creates the coordination and memory tables in
`.state/team.sqlite3`. A fresh installation starts with no learned knowledge.
Check `team_status` reports `unit_memory.version: 1` and `scope: "project"`.
Check that Codex exposes `team_dispatch` and `team_interrupt` with a `host`
argument, plus `team_checkpoint_put`, `team_memory_search`, `team_memory_context`
and `team_memory_review`. The laptop adapter exposes 20 tools; remote worker
adapters expose 17, omitting dispatch, interrupt and memory review. MCP server
version is `0.3.0`; it is separate from the pinned Codex version.

If the current chat already exposes the new tools, no refresh is needed.
Otherwise reload the chat/client and verify discovery again. Adapter discovery
refresh is separate from bridge restart and remote-server lifecycle. CLI calls
are available immediately after the bridge is upgraded. Native Codex memory
flags and hooks do not need enabling.

Verify deployed tools and SSH forwarding without model calls, using only your
configured hosts and a fresh run ID each time:

```sh
python3 tests/memory_smoke.py YOUR-UNIQUE-MEMORY-ID --host dell1 --host dell2 --host spark1
```

Require `success: true` and inspect `.state/YOUR-UNIQUE-MEMORY-ID-memory-smoke.json`.
The test creates labeled checkpoints/evidence, verifies candidate exclusion and
reviewed cross-host recall, and retires its knowledge fixture at the end. It
leaves auditable test records in the database; it edits no research files.

Run one explicitly bounded live validation per new host:

```sh
python3 tests/live_smoke.py YOUR-UNIQUE-SMOKE-ID --host dell2 --compute
```

It uses the configured model/provider, performs a read-only Python computation, and launches one native worker. Check the resulting `.state/YOUR-UNIQUE-SMOKE-ID-dell2-report.json` and `team_status`. Do not claim full-capacity validation from this small smoke test.

## Updating code or adding projects

### Switch an existing installation to another provider

Switch manually from the registered checkout. Keep private, known-good
copies of the bridge settings and each machine's Codex config. Laptop and
remote configs are not interchangeable: the remote MCP registration runs in
worker mode with its forwarded socket path.

1. Finish or checkpoint active work between runs. Stop the bridge and stop
   affected Codex clients and any separately managed laptop App Server.
2. Before selecting ALCF, update the bridge source and **every** remote
   launcher with `python3 provision.py --host HOST --code-only`. An old
   launcher always assigns the bootstrap credential to the MAG variable.
   Code-only updates do not rewrite config or copy catalogs; retain any
   local provider-specific changes before updating the launcher code.
3. Select the matching local bridge settings and Codex configs on all hosts.
   Verify the catalog on each machine, keep both token filters, and keep
   `tool_timeout_sec = 1020` in both providers' MCP registrations. If using
   symlinks, replace only known links after verifying the target files exist.
   Do not rerun initial provisioning or registration to switch providers.
4. Load the selected credential in your shell and follow
   [Start](operations.md#start) to start the bridge and reconnect the remotes.
   Reload the laptop Codex client or separate App Server so it uses the new
   config and credential; a bridge restart does not reload it. Validate in a
   fresh run. Preserve existing histories and do not assume that turns from
   one provider can be resumed on another.

### Upgrade the bridge transport on an existing installation

The laptop listener now requests a backlog of 128 connections (subject to the
OS limit). Adapters make at most five one-second connection attempts, with
jittered backoff on transient errors. They never replay a request once sending
starts. If a claim's reply is lost, check `team_status` for that run and
reconcile its owner, revision and expiry before trying again.

1. Schedule the upgrade between runs. Reconcile outstanding work, then stop
   the bridge from its registered checkout. Keep private backups of the old
   source, remote adapters, and each host's active Codex config. On the laptop
   also retain the original `.state/local-config.block` for rollback.
2. Update the registered checkout and deploy its adapters with
   `python3 provision.py --host HOST --code-only` for each configured host.
   **Code-only deployment preserves remote TOML, but replaces adapter and
   launcher code.** If the installation has provider-specific changes, port
   just the transport changes into its own source first; do not deploy an
   unmodified standalone archive over it. No provider switch is required.
3. **Existing MCP registrations keep their old timeout.** On the laptop and
   each remote, inspect `[mcp_servers.atlas_team]` in the active Codex config
   (normally `~/.codex/config.toml`). Record the previous value and change
   only `tool_timeout_sec` to `1020`; keep the command, arguments, provider
   settings and startup timeout intact. Do not rerun initial provisioning
   or `register_local.py`. With the default config path, verify on each host:

   ```sh
   python3 -c 'import pathlib,tomllib; print(tomllib.loads((pathlib.Path.home()/".codex/config.toml").read_text())["mcp_servers"]["atlas_team"]["tool_timeout_sec"])'
   ```

   Expect `1020`. This is the outer MCP call limit. The adapter's 900-second
   and handler's 960-second timeouts apply to socket I/O, not total bridge
   execution time.
4. Start the bridge and reconnect the remotes from the registered checkout.
   Reload the affected Codex clients so they launch fresh adapters and reread
   their MCP settings. Check `team_status` through MCP, not just the CLI. The
   [model-free transport smoke check](#6-register-the-laptop-mcp-server-and-validate)
   verifies connectivity; it does not establish full worker throughput.

To undo the upgrade, stop between runs, restore the prior code and individual
timeout settings, then restart and reconnect. Before an automated full
uninstall, restore the laptop registration line exactly as originally recorded
(including formatting); rollback matches the saved block byte for byte.
Do not overwrite subsequent unrelated config edits or modify the rollback
record to force a match.

### Upgrade to shared unit memory

Use the checkout already registered with the laptop MCP server. This standalone
repository is a separate distribution: creating a new clone, switching its
branch, or running its tests does not migrate the existing installation. Do not
run `register_local.py` again or start a second bridge against the same remote
socket paths. A move to another checkout also needs an explicitly planned
transfer of private settings, the current database and MCP registration.

1. Save checkpoints and evidence, finish or explicitly reconcile active and
   uncertain runs, and inspect all native children with
   `team_status(run_id=..., refresh_remote=true)`. On an older bridge without checkpoint
   tools, save recovery notes as artifacts and retain their run/revision IDs.
   Stop the bridge before changing its source or remote adapters.
2. Record the old source commit and preserve source/settings and each remote
   `code/` directory. Make a consistent SQLite backup using the
   [backup procedure](rollback.md#records-to-retain). Also retain remote Codex
   session histories if a whole-installation recovery is required. Do not copy
   a live database file without its WAL or overwrite existing backups.
3. Update source in the registered checkout to a reviewed version containing
   shared memory, including `atlas_cluster/memory.py`, both coordinator
   instruction files and the new tests. Re-run the FTS5 check and test suite
   above with the laptop bridge's Python interpreter. Preserve the standalone
   deployment helper's layout, baseline and snapshot validation.
4. Deploy matching adapters to every configured remote. For example:

```sh
python3 provision.py --host dell1 --code-only
python3 provision.py --host dell2 --code-only
python3 provision.py --host spark1 --code-only
```

5. Follow [Start](operations.md#start) from the registered checkout with the
   current provider credential. Startup adds memory tables and an FTS5 index to
   the existing database. Existing coordination records remain; earlier
   artifacts are not automatically promoted into accepted knowledge. Confirm
   memory status and tool discovery, then run the memory transport check above.
6. Before resuming work, retrieve checkpoints and accepted memory, reconcile
   expired claims and uncertain operations, and read unacknowledged messages.
   Existing coordinator histories may retain older developer instructions;
   include the current memory/checkpoint workflow in the next authorized task
   prompt. New threads receive the updated `REMOTE_INSTRUCTIONS.md` automatically.

`start` reports an already-running bridge without reloading its code. An actual
stop/start is needed for this upgrade; reconnecting hosts alone is insufficient.
Code-only deployment preserves remote configuration and research. The memory
change needs no Codex binary or provider change. Updating those separately
requires protocol/compatibility testing. For source rollback, follow
[Roll back a memory upgrade](rollback.md#roll-back-a-memory-upgrade).

### Add another project

For another project, copy it to a separate remote folder, add its `source` and `remote_cwd` under each host's `projects`, add the trusted path in the remote Codex config, and restart affected services. Pass its project key to `team_dispatch`. Initial `provision.py` remains specific to the `atlas` snapshot key. Preserve each project's canonical laptop copy and review remote changes before importing them.

Treat the project key as a stable memory namespace. Knowledge is shared across
its runs and hosts; checkpoints are scoped by project, run and owner. Use a run
ID for one project only. Renaming a key does not migrate its saved memory.
