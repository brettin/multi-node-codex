# Start, shut down and restart

Run commands from the checkout registered with the laptop's `atlas_team` MCP server. Do not operate two bridge checkouts against the same remote socket paths. Replace example host aliases with your configured hosts.

## Start

Use a laptop shell with the current credential for the
[selected provider](deployment.md#select-a-provider), supplied through
your established authentication mechanism:

```sh
python3 teamctl.py start
python3 teamctl.py connect --host dell1
python3 teamctl.py connect --host dell2
python3 teamctl.py connect --host spark1
python3 teamctl.py call team_status '{"run_id":"YOUR-RUN","refresh_remote":true}'
```

`start` launches the laptop bridge; `connect` starts each SSH-managed remote app server. Neither starts agent model work. A repeat `start` reports an already-running bridge; it does not refresh that process's environment. `connect` leaves an already-connected host unchanged.

Status should show each intended host connected, no connection error, and no active threads when idle. Keep the laptop awake and online. The bridge starts no login service and has no scheduled work.

For this version, status must also report `unit_memory.version: 1` and
`unit_memory.scope: "project"`. Missing `unit_memory` indicates an older bridge
process. Follow the [upgrade procedure](deployment.md#upgrade-to-shared-unit-memory)
before relying on the new tools. A fresh database has no knowledge yet; an
empty memory search is normal. Existing memories and checkpoints remain after
normal shutdown and startup. Do not reinitialize or delete `.state/` to restart.

The laptop coordinator retrieves context before planning or resuming work:

```sh
python3 teamctl.py call team_memory_context '{"project":"atlas","run_id":"YOUR-RUN","owner":"laptop-coordinator","query":"the topic of the current task"}'
```

Use the same project and run ID when recovering the same work, or a fresh run
ID for independent work. Cross-run knowledge is recalled within the project;
checkpoints belong to the specified run. Remote dispatch retrieves a bounded
packet automatically. Retrieval does not start a model or continue a saved task.

## Status size and health checks

`start` uses `team_health` and prints only `status: "ok"` and the bridge PID.
`python3 teamctl.py health` performs the same check without launching a bridge.
It confirms request/response handling, not database or SSH health, and reads no
history or remote state.

For routine status, select the intended run ID (it need not exist yet):

```sh
python3 teamctl.py status --run-id YOUR-RUN
python3 teamctl.py status --run-id YOUR-RUN --host dell2
python3 teamctl.py call team_status '{"run_id":"YOUR-RUN","refresh_remote":true}'
```

Run filtering covers runs, tasks and artifacts. Host filtering covers runs only;
tasks and artifacts are shared within a run. Configured host connection details
remain visible. `refresh_remote` inspects all active native threads on the
selected host(s), regardless of the run filter. Unfiltered status is retained
for compatibility and deliberate history inspection. Responses are capped at
64 MiB. At 48 MiB, `team_status` includes a `response_warning`: an unfiltered
request recommends `run_id`, while a filtered request warns that one run can
also exceed the cap. If adding the warning would exceed the cap, the original
response is returned without the warning so an otherwise valid status remains
readable. Responses already over the cap still produce an explicit error
recommending run filtering. There is no pagination yet.

For an existing installation, checkpoint active work, stop the bridge and update
remote adapters using the existing code-only deployment procedure. Restart from
a shell with the selected provider credential, reconnect hosts, and reload MCP
clients to discover `team_health`. An older running bridge lacks this action;
`start` reports the health error rather than launching a duplicate. The larger
client limit and `--run-id` work with the older bridge immediately. Preserve the
database and lock file; neither needs deletion.

## Launch a coordinated task

Have the laptop coordinator read `LAPTOP_COORDINATOR.md`. Review and edit a copy of `examples/dispatch.json`, using a unique run ID, selected host, concrete scope, acceptance criteria and deadline:

```sh
python3 teamctl.py call team_dispatch --file YOUR-REQUEST.json
```

Dispatch to other hosts with the same run ID and project to share mailboxes,
tasks, artifacts and checkpoints. Reusing a completed `(run_id, host)` continues
that coordinator's history. A different run ID starts a separate history but
can recall reviewed knowledge from earlier runs in the same project. Omitted
`host` selects `default_host`.

Use host-prefixed worker identities. Poll inboxes at checkpoints and acknowledge handled messages. See `team_status` for each host's coordinator mailbox; `steer=true` sends live updates to an active remote coordinator. Worker and laptop inboxes require polling.

### Checkpoint and share memory during a run

Require every participant, including the laptop coordinator, to save
`team_checkpoint_put` before long operations, after meaningful findings, at
phase boundaries and before finishing. See the [checkpoint example](../MEMORY.md#tool-examples).
Read its current revision first when updating; pass `expected_revision` to avoid
overwriting a concurrent update. Checkpoint status describes progress only; it
does not finish a claimed task or renew its lease. Keep private claim tokens out
of checkpoints and artifacts.

Publish evidence as pinned artifacts, then submit useful findings/procedures
with `team_memory_put`. The laptop records independent review using
`team_memory_review`. Only latest accepted revisions enter default recall.
Acceptance does not replace scientific validation or grant new authorization.
Record unresolved reviews and questions; do not accept candidates solely to
finish a run. Use the same memory ID for corrections and retire invalid accepted
records. Earlier revisions remain available.

Use `notify` to enqueue checkpoint/memory revision references in this run's
mailboxes. Recipients must poll, fetch the record and check for newer revisions.
No automatic wakeup occurs. Retrieve `team_memory_context` again after compaction
and at phase transitions; use focused searches when the bounded packet omits
needed information. Automatic dispatch retrieval does not continuously refresh
already-running agents.

## Shut down cleanly

1. Ask coordinators and workers to save checkpoints, publish evidence, and record
   blockers, next steps and pending reviews. Wait for successful write receipts;
   if a participant is unreachable, identify its last durable checkpoint rather
   than assuming a final save happened. Finish active tasks where possible and
   inspect `team_status` with the shared `run_id` and `refresh_remote=true`. Review the saved checkpoints:

   ```sh
   python3 teamctl.py call team_checkpoint_list '{"project":"atlas","run_id":"YOUR-RUN"}'
   ```

   Follow `cursor` as `after` while `has_more` is true. `stop` and `disconnect`
   do not create reasoning/progress checkpoints automatically.
2. If a coordinator must be interrupted, name both run and host:

   ```sh
   python3 teamctl.py call team_interrupt '{"run_id":"YOUR-RUN","host":"dell2"}'
   python3 teamctl.py call team_status '{"run_id":"YOUR-RUN","host":"dell2","refresh_remote":true}'
   ```

3. Close one remote connection, or the whole bridge:

   ```sh
   python3 teamctl.py disconnect --host dell2
   # Or, for all hosts and the laptop bridge:
   python3 teamctl.py stop
   ```

`team_interrupt` targets the coordinator; inspect its native children afterwards. Closing its SSH app server stops bridge-managed execution on that host. Local native workers are controlled separately by their laptop coordinator. Detached compute jobs are not managed by the bridge; avoid them in bounded work.

The shared database, messages, artifact revisions, knowledge/review history,
checkpoints and remote session history persist after shutdown. In-flight runs
become `disconnected`, not silently completed. Preserve the laptop database and
remote histories; do not delete them or replay uncertain tasks. An abrupt failure
can lose progress since the last successful checkpoint. Follow the
[backup guide](rollback.md#records-to-retain) before upgrades or installation moves.

## Restart one remote server

After checkpointing that host's work:

```sh
python3 teamctl.py disconnect --host dell2
python3 teamctl.py connect --host dell2
python3 teamctl.py call team_status '{"run_id":"YOUR-RUN","host":"dell2","refresh_remote":true}'
```

Other hosts stay connected. Use this after a remote configuration/binary change or to recover that connection. It reuses the credential already held by the laptop bridge.

After reconnecting, inspect that host's saved checkpoints and task claims before
continuing. Memory is stored on the laptop, so this restart does not reset it.
If the remote adapter code changed, verify its new tools are visible to the
resumed session. Read [Recovery](#recover-after-sleep-network-loss-or-an-uncertain-turn)
before continuing an interrupted coordinator.

## Restart the entire bridge / refresh the provider token

Checkpoint active work first. From a shell containing the refreshed credential:

```sh
python3 teamctl.py stop
python3 teamctl.py start
python3 teamctl.py connect --host dell1
python3 teamctl.py connect --host dell2
python3 teamctl.py connect --host spark1
python3 teamctl.py call team_status '{"run_id":"YOUR-RUN","refresh_remote":true}'
```

Restarting is required to replace the bridge's inherited token. Reconnecting only the remote servers does not load a changed token from your current shell into an already-running bridge.
For a provider change, follow the [manual switch procedure](deployment.md#switch-an-existing-installation-to-another-provider) before restarting.

Verify memory status after restart, retrieve the same run's context/checkpoints,
and reconcile task/host state before dispatching further work. Reopening the
desktop app alone neither reloads this bridge nor restores its processes.

## Desktop refresh versus daemon restart versus bridge restart

| Action | What it affects |
| --- | --- |
| Quit and reopen the Codex desktop app | Refreshes the desktop client and its tool discovery; verify whether refreshed tools are needed first |
| `codex app-server daemon restart` | The managed daemon on the machine where that command runs |
| `teamctl.py disconnect/connect --host HOST` | One custom SSH-launched `codex app-server --stdio` |
| `teamctl.py stop/start` plus reconnects | This laptop bridge and its remote app servers |

The daemon command does not manage this bridge's remote servers. `remote_launch.py` receives a credential over SSH stdin and then replaces itself with `codex app-server --stdio` using `exec`. Seeing its path in an SSH command line does not mean a separate long-running Python launcher also needs a restart. See [Architecture](architecture.md).

## Recover after sleep, network loss or an uncertain turn

```sh
python3 teamctl.py status --run-id YOUR-RUN
python3 teamctl.py connect --host dell2
python3 teamctl.py call team_status '{"run_id":"YOUR-RUN","host":"dell2","refresh_remote":true}'
python3 teamctl.py call team_events '{"run_id":"YOUR-RUN","limit":50}'
python3 teamctl.py call team_checkpoint_list '{"project":"atlas","run_id":"YOUR-RUN"}'
python3 teamctl.py call team_memory_context '{"project":"atlas","run_id":"YOUR-RUN","owner":"laptop-coordinator","query":"the interrupted task topic"}'
```

If SSH authentication expired, open `ssh dell2`, authenticate normally, exit and reconnect. After reconnect, inspect the saved run and its events. Reconcile a disconnected/uncertain coordinator with `team_interrupt` before explicitly continuing it. A failed host blocks new dispatch only on that host. Read unacknowledged inbox messages with `after=0`; a cursor alone does not acknowledge them.

Task claims expire after at most 1800 seconds. This prevents stale completion but does not kill processes. Reconcile expired work and inspect native children rather than blindly retrying.

Compare checkpoint revision/status/age and pinned evidence with current claims,
events, remote state and canonical files. A saved `next_steps` list is a recovery
hint, not proof that an operation did or did not complete. Retrieve a full owner
checkpoint with `team_checkpoint_get` when the context packet is abbreviated.
The same run can resume its saved history after reconciliation; a new run must
explicitly inspect an old run's checkpoints if it needs that unfinished work.

Logs are in `.state/bridge.log` and `.state/ssh-HOST-stderr.log`. Never paste credentials when reporting errors. If `start` reports a running bridge but it has an outdated environment, use the full stop/start sequence. If a stale PID prevents `stop`, inspect its command and ownership before signaling anything; the CLI deliberately refuses PID mismatches.

## Validation

Run isolated tests before deployment:

```sh
python3 -m unittest discover -s tests -v
python3 -m unittest discover -s memory-browser/tests -v
```

These tests include a real temporary Unix-socket/MCP roundtrip and recovery
after restarting the test bridge. The browser suite opens a temporary loopback
HTTP server. They need local socket access and make no model or network calls.

### Memory transport without model calls

After upgrading and reconnecting all intended hosts:

```sh
python3 tests/memory_smoke.py UNIQUE-MEMORY-ID --host dell1 --host dell2 --host spark1
```

Use configured host aliases, one `--host` per tested machine, and a fresh short
run ID each time (at most 86 characters to leave room for the fixture suffix).
The test verifies remote checkpoint/evidence writes, candidate exclusion,
reviewed cross-host search, pinned peer checkpoint reads and laptop mailbox
delivery. Require `success: true` in `.state/UNIQUE-MEMORY-ID-memory-smoke.json`.
It preserves fixture records for audit and retires its knowledge fixture after
readback. If interrupted before retirement, inspect the fixture
`UNIQUE-MEMORY-ID:transport` with `team_memory_get` and retire it if still accepted,
using its current revision and an explicit infrastructure-test rationale.

This checks tools and transport. It does not prove that models consistently
checkpoint during long work or benchmark full worker capacity.

### Agent execution with model calls

Single host:

```sh
python3 tests/live_smoke.py UNIQUE-ID --host dell2 --compute
```

Two-host exchange: run these in separate laptop terminals at the same time, using one fresh shared run ID:

```sh
python3 tests/live_smoke.py UNIQUE-SHARED-ID --host dell2 --peer spark1 --compute
python3 tests/live_smoke.py UNIQUE-SHARED-ID --host spark1 --peer dell2 --compute
```

Each launches one coordinator and one worker. With `--compute`, require
both participants to confirm that their own native shell sees neither
provider credential variable, without printing any values. Reports are
`.state/RUN-HOST-report.json`. These tests check credential exclusion,
steering, claims and artifact revisions; the two-host variant also checks
peer exchange. They do not benchmark 64-worker capacity. A timed-out test
interrupts its coordinator and requires inspection of remaining child state.
