# Backups, rollback and recovery

Rollback is separate from routine shutdown. `teamctl.py stop` leaves everything installed. `rollback.py` removes selected setup entries and archives corresponding installations.

## Records to retain

Keep these private and outside Git:

- `settings.json`, source commit, original laptop config and exact MCP registration block;
- `.state/baseline-HOST.json`, snapshot manifests/exclusions and deployment receipts;
- `.state/local-config.block`, `.state/local-config-change.json` and registration backup;
- a consistent SQLite backup of `.state/team.sqlite3`, including coordination
  records, run/project bindings, checkpoint revisions, knowledge/review history
  and the FTS5 index;
- each remote's baseline, administrator marker/scripts, Codex home and project snapshot.

Use SQLite's backup API, rather than copying a live database without its WAL:

```sh
python3 - <<'PY'
import datetime,os,sqlite3
from contextlib import closing
from pathlib import Path
folder=Path('.state/backups');folder.mkdir(mode=0o700,parents=True,exist_ok=True)
folder.chmod(0o700)
stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
uri=Path('.state/team.sqlite3').resolve().as_uri()+'?mode=ro'
with closing(sqlite3.connect(uri,uri=True)) as source:
    path=folder/('team-'+stamp+'.sqlite3')
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    os.close(fd)
    with closing(sqlite3.connect(path)) as destination:
        source.backup(destination)
        assert destination.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
print(path)
PY
```

The source is opened read-only, so a missing database fails instead of silently
creating an empty one. The backup API includes committed WAL content and creates
a consistent database snapshot. It does not back up remote session files or
external evidence files referenced by artifacts.

Checkpoint and stop before coordinating a whole-installation backup or restoring files. Back up current state before recovery and reconcile work performed since the backup. Keep backups private: they contain participant content, task state and private claim tokens. Memory has no automatic secret redaction.

## Roll back a memory upgrade

Use this for a source-code regression. `rollback.py` is an installation removal
tool; it does not select earlier source versions.

1. Save checkpoints and evidence while the bridge is available. Record pending
   reviews, inspect active native children, and finish or reconcile uncertain
   work using [Operations](operations.md#shut-down-cleanly). Stop the bridge.
2. Preserve the current source/settings and make a consistent backup of the
   current database using the procedure above. Retain the current remote code
   and session histories. These may contain work newer than the pre-upgrade
   backup.
3. Restore the recorded pre-upgrade source in the registered laptop checkout
   and matching adapter code on every configured host. Restore both coordinator
   instruction files with that source version. Use the preserved remote code
   or its matching code-only deployment procedure; do not overwrite research
   snapshots or remote configuration.
4. Keep the current database in place. The pre-memory bridge ignores the
   additive memory tables. Its older adapters do not expose checkpoint or
   memory tools, so those records are retained but unavailable through them.
   Keep recovery notes as artifacts while running that version.
5. Start the bridge with the current credential, reconnect hosts, and refresh
   MCP discovery if needed. Check tool availability against the restored
   version and reconcile saved runs, claims and messages before resuming.
   Resumed coordinator histories can retain newer instructions; explain the
   restored version's available tools in the next authorized task prompt.

Do not restore an older database merely to roll back code: that would discard
new checkpoints, reviewed knowledge and coordination history. Reapplying the
memory-capable version reuses the retained records; retrieve context and review
its age and evidence before relying on it. See the
[upgrade procedure](deployment.md#upgrade-to-shared-unit-memory).

A whole-database restore is a separate disaster-recovery operation. With the
bridge stopped, preserve the current database and any WAL/SHM companions
together before replacing them with a verified backup. Never leave an old WAL
beside the restored database. Verify database integrity, restore compatible
source/settings and required remote histories, then reconcile all work since
the backup. A backup restores saved state, not live processes, valid leases or
external files. Retain the displaced state for recovery of newer records.

## Remove extra hosts

Preview without changing anything:

```sh
python3 rollback.py --host dell2 --host spark1
```

Checkpoint active work and stop the bridge. Run administrator undo only on hosts where this setup installed the profile and its marker still exists:

```sh
python3 teamctl.py stop
ssh -t dell2 'sh "$HOME/.local/share/atlas-codex/admin/disable-bwrap.sh"'
ssh -t spark1 'sh "$HOME/.local/share/atlas-codex/admin/disable-bwrap.sh"'
python3 rollback.py --host dell2 --host spark1 --apply
python3 teamctl.py start
python3 teamctl.py connect --host dell1
```

Use one `--host` to remove one extra machine. Targeted removal preserves the default host, its legacy mailbox, the laptop MCP registration and all shared history, including the removed host's checkpoints and contributed knowledge in the laptop database. Removing only the default host is refused while other hosts remain; plan that routing migration separately or uninstall all hosts.

Selected installations move into `REMOTE_HOME/.local/share/atlas-codex-undo-TIMESTAMP/`, with `codex-home/` and `setup/` directories. Known launcher symlinks are removed. Remote research and histories remain in the archives. Selected host entries are removed from settings. Original settings and completed remote archive records are retained in `.state/backups/rollback-TIMESTAMP/`.

The scripts check baseline ownership, expected launcher and administrator marker. Changed or unknown installations require review. Administrator undo verifies the profile hash before unloading/removing it; main rollback refuses while the marker remains.

## Full uninstall

```sh
python3 rollback.py
```

The preview lists all configured hosts and administrator undo commands. Stop the bridge, undo profiles installed by this setup, then:

```sh
python3 rollback.py --apply
```

Full uninstall archives all configured remote installations and removes only the exact managed laptop MCP block. A modified block causes refusal. Local source, project files, shared database and audit records remain. Reopen the desktop app if needed to refresh tool discovery.

Uninstall does not erase shared unit memory. Deleting native Codex local memory
files also does not delete the bridge's checkpoints or knowledge; those live in
the laptop database. Any later data-retention or deletion operation must account
for database backups and remote archives separately.

## Partial rollback or restore

Do not blindly repeat `--apply` after an error. Inspect `.state/backups/rollback-TIMESTAMP/remote-results.json` to see which hosts were archived. Verify remote paths/settings before finishing or reversing it. Keep every archive until the restored system is validated.

To restore an archived remote installation, ensure its original paths are unoccupied, restore `codex-home` and `setup` to their original locations, recreate the original launcher symlink, and restore the saved host entry. Re-enable the recorded administrator profile if required. Restore MCP registration only if full uninstall removed it. Reconnect and inspect saved runs before resuming. There is no automatic destructive restore command.

For an interrupted initial deployment, preserve the original baseline and archive partial files before a reviewed retry. Do not regenerate a baseline that loses the pre-installation facts.
