# Multi-node Codex over SSH

Run a main coordinator on a laptop and a separate coordinator with native subagents on each remote Linux machine. A Python bridge shares durable mailboxes, exclusive task claims, versioned evidence, recovery checkpoints and reviewed knowledge across the teams. Canonical project files and the persistent memory store stay on the laptop.

With the example three remote hosts and a separately configured 16-worker laptop limit, capacity is **64 workers plus four coordinators**. This is a group of cooperating native sessions. Model calls still use the configured provider and share its quotas.

## Documentation

| Task | Guide |
| --- | --- |
| Deploy from a fresh clone onto new machines | [Deployment](docs/deployment.md) |
| Start, check status, shut down, restart, refresh credentials | [Operations](docs/operations.md) |
| Understand processes, communication and security boundaries | [Architecture](docs/architecture.md) |
| Save checkpoints, review knowledge and recall it across runs | [Unit memory](MEMORY.md) |
| Browse memory, checkpoints, revisions and pinned evidence | [Memory Atlas](memory-browser/README.md) |
| Undo deployment, back up state and recover | [Rollback and recovery](docs/rollback.md) |
| Direct the laptop coordinator | [Coordinator instructions](LAPTOP_COORDINATOR.md) |
| Understand what changed in this distribution | [Change log](CHANGELOG.md) |

## Supported configuration

- Laptop: macOS or Linux, Python 3.11+ with SQLite FTS5, OpenSSH with Unix-socket forwarding, and a configured Codex installation. The deployment guide includes an FTS5 check.
- Remote: Linux, Python 3.11+, OpenSSH server and a working Codex sandbox. Live validation used Ubuntu 24.04 on ARM64.
- Codex: **0.166.0-alpha.6**, pinned because the experimental App Server protocol can change.
- Provider: **AmSC MAG** by default, or **ALCF Minerva (experimental)**. A bridge uses one provider across its hosts. See [Select a provider](docs/deployment.md#select-a-provider) for credentials and model catalogs.
- Initial snapshot key: `atlas`. It can point to your chosen project folder. Initial deployment uses the documented standard home-relative layout. Additional projects can be configured afterwards.

No Python packages need installing: runtime and tests use the standard library. No cloud scheduler, PBS or Slurm integration is included. The bridge does not run at login and starts no research automatically.

This version exposes MCP server `0.3.0`: 20 laptop tools and 17 remote-worker
tools. Shared memory uses the existing bridge and database; native Codex memory
features and lifecycle hooks are not required. For an existing installation,
follow [Upgrade to shared unit memory](docs/deployment.md#upgrade-to-shared-unit-memory)
before deploying this source. Do not register a second checkout against hosts
already served by another bridge.

## Quick reference after deployment

Run from this repository's checkout, using a shell with the existing provider credential:

```sh
python3 teamctl.py start
python3 teamctl.py connect --host dell1
python3 teamctl.py connect --host dell2
python3 teamctl.py connect --host spark1
python3 teamctl.py call team_status '{"run_id":"YOUR-RUN","refresh_remote":true}'
```

`start` returns a small health response, not full history. Use
`python3 teamctl.py health` for bridge responsiveness and
`python3 teamctl.py status --run-id YOUR-RUN` for run-scoped status, optionally
with `--host HOST`. Health does not check the database or SSH. Replies are capped
at 64 MiB; unfiltered status remains available but grows with history. See
[Operations](docs/operations.md#status-size-and-health-checks) for filtering and
upgrading an already-running bridge.

To close all bridge-managed remote servers:

```sh
python3 teamctl.py stop
```

See [Operations](docs/operations.md) before stopping an active run. Native laptop workers are controlled by their own coordinator. Keep the laptop awake while using the bridge.

On startup, verify `team_status.unit_memory.version` is `1`. Before planning or
resuming work, the laptop coordinator retrieves `team_memory_context`. Remote
dispatch supplies a bounded memory packet automatically. Before shutdown, each
participant saves a checkpoint; `stop` does not create checkpoints itself.

Browse the laptop's live memory database without modifying it:

```sh
python3 memory-browser/server.py --open
```

The browser is a loopback-only laptop utility. It is included in the Git
checkout but is not copied to remote execution hosts by `provision.py`.

## Repository contents

- `atlas_cluster/`: SSH App Server transport, multi-host routing, SQLite coordination, persistent unit memory and MCP adapter.
- `teamctl.py`: lifecycle commands and tool-call CLI.
- `prepare_deployment.py`: read-only remote preflight and private snapshot/baseline generation.
- `provision.py`: initial config/code/snapshot deployment or code-only updates.
- `register_local.py`: exact, removable laptop MCP registration.
- `rollback.py`, `admin/`: conservative uninstall and Ubuntu sandbox profile undo.
- `memory-browser/`: dependency-free, read-only browser for memory and checkpoints.
- [MAG settings](settings.example.json), [ALCF settings](settings.alcf.example.json), and `examples/`: non-secret configuration and dispatch examples.
- `tests/`: regression tests, a model-free memory transport check, and a separately invoked agent smoke test.

Copy the chosen settings example to `settings.json` and edit it following the deployment guide. Keep active settings, local runbooks, model catalogs, credentials, and private runtime state out of Git. Project snapshots are not distributed.

## Validation

```sh
python3 -m unittest discover -s tests -v
python3 -m unittest discover -s memory-browser/tests -v
```

Tests cover cross-host routing, isolation, persistence, claims, artifact revisions,
memory review/revision rules, recovery checkpoints, search, context budgets,
conservative rollback and deployment input handling. The transport test opens a
temporary Unix socket; the test environment must permit local sockets. It uses
temporary state and makes no network or model calls. The browser tests also open
a temporary loopback HTTP server and never write to the live database.
Maintainers with Node.js installed can additionally validate the bundled client
with `node --check memory-browser/static/app.js`; Node.js is not needed to run
the browser.

`tests/memory_smoke.py` verifies deployed memory tools and SSH tunnels without
model calls. `tests/live_smoke.py` separately makes provider calls and spawns a
bounded native worker. See [Operations](docs/operations.md#validation) for both.
The source installation passed memory transport checks on dell1, dell2 and
spark1. This standalone package has been tested separately without changing the
running installation or its MCP registration. Full 64-worker throughput and
model adherence to checkpoint cadence have not been established by those tests.

Protocol references: [App Server](https://learn.chatgpt.com/docs/app-server), [MCP](https://learn.chatgpt.com/docs/extend/mcp), [sandboxing](https://learn.chatgpt.com/docs/sandboxing), and [security cookbook](https://learn.chatgpt.com/docs/enterprise/security-cookbook).
