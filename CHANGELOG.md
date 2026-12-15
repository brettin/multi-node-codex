# Change log

## 2026-12-09 — provider profiles

- Kept AmSC MAG as the default and added opt-in, experimental ALCF Minerva support. The bridge validates one provider across its hosts and passes only the selected credential over SSH stdin. Legacy MAG bootstrap still works.
- Fresh provisioning generates the selected provider's worker config and packages only its catalog. Both profiles exclude both credential variables and keep the 1,020-second MCP tool timeout. Code-only updates leave configs and catalogs alone.
- Added sanitized settings examples and a manual switching procedure for existing installations. ALCF live coordinator/worker validation on the pinned Codex version is still pending.

## 2026-12-09 — bridge transport reliability

- Raised the requested listener backlog to 128 and added bounded retries for transient connection failures. No request is replayed after sending begins.
- Raised socket I/O timeouts to 900 seconds on the adapter and 960 seconds on the handler. New laptop and remote MCP registrations use a 1,020-second tool timeout; [existing registrations need a separate update](docs/deployment.md#upgrade-the-bridge-transport-on-an-existing-installation).
- Offline tests cover a burst of 64 pending Unix-socket connections, retry limits, and a committed task claim whose reply is lost. These tests do not establish throughput over SSH or validate a live 64-worker run.

## 2026-12-05 — read-only memory browser

- Ported the Memory Atlas browser from source commit `d079362` into the standalone distribution without changing bridge, MCP, remote-adapter or provisioning behavior.
- Added a dependency-free, loopback-only browser for memories, participant checkpoints, revision provenance, creator/host attribution and hash-verified pinned evidence. It opens `.state/team.sqlite3` with SQLite read-only and query-only controls and exposes no mutation, review, deletion, dispatch or interrupt actions.
- Added bundled static assets, macOS double-click startup, cross-platform CLI startup and documentation for alternate database/settings paths. The browser remains laptop-only and is not included in remote deployment archives.
- Passed the 50 standalone bridge/deployment tests, seven isolated browser tests and JavaScript syntax validation. The tests use temporary state and make no model calls or live-memory writes.

## 2026-12-02 — persistent shared unit memory

- Ported the shared-memory implementation from source commit `2e948c9` into this standalone distribution, preserving its provisioning, registration and rollback safeguards.
- Added project-scoped persistent knowledge, immutable participant checkpoints, pinned artifact evidence, independent review, FTS5 search and bounded context retrieval. Dispatch supplies current memory as participant data on new and resumed turns.
- Added eight MCP tools and memory status reporting. MCP server version is `0.3.0`, with 19 laptop tools and 16 remote-worker tools; only the laptop adapter exposes memory review. The pinned Codex binary and provider are unchanged.
- Updated deployment, startup, shutdown, restart, architecture and recovery instructions together. Added an upgrade sequence, checkpoint/review workflow, memory-preserving code rollback and a private SQLite backup example that refuses a missing source database.
- Added coordinator memory instructions, the unit-memory reference and a model-free deployed transport smoke test. Native Codex local memory remains separate; checkpointing is cooperative.
- Passed 50 offline tests, including memory migration/revisions/review, cross-run recall, real local MCP/Unix-socket recovery and code-only deployment packaging. Validated documentation links, tool-call/JSON examples, shell syntax, the FTS5 probe and the backup example against committed WAL data and saved memory.
- The source installation previously passed live memory transport checks on dell1, dell2 and spark1. These standalone tests made no network or model calls and did not deploy, restart or re-register that installation. Full worker-capacity throughput and model adherence to checkpoint cadence remain untested.

## 2026-11-25 — standalone repository

- Exported bridge, CLI, provisioning, registration, rollback, administrator scripts and tests from the verified multi-host setup at source commit `ba9ec3d`.
- Added deployment, lifecycle, architecture and rollback guides, including desktop refresh versus daemon restart versus bridge restart.
- Added example settings/dispatch inputs. Excluded live settings, credentials, snapshots, logs, databases and private backups.
- Added read-only pre-installation inventory to record fresh-host baselines and hash project snapshots. Common credential paths, caches and symlinks are excluded and reported for review.
- Added provisioning checks for supported layout/baselines, project path traversal, symlink ancestors and changed source hashes. First-time MCP registration now creates its private backup directory.
- Generalized coordinator/tool descriptions to configured host aliases. Deployment still supports the pinned MAG provider and initial `atlas` project key.
- The source setup passed bounded live tests on dell1, dell2 and spark1. This repository is a separate distribution; packaging changes have not been applied to those running hosts. Full 64-worker throughput is not load-tested.
- Passed 27 offline tests, including a simulated fresh-host inventory/provisioning flow, plus shell syntax checks and documentation/example validation. No model calls or live installation changes were made for this packaging task.

No provider credentials, model catalog, private coordination history or project snapshots are included. Scripts retain private receipts and backups as described in the guides.
