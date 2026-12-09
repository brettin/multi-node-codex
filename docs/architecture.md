# Architecture and trust boundaries

```mermaid
flowchart LR
    L[Laptop coordinator and native workers] --> M[atlas_team MCP]
    M --> B[Python bridge and SQLite store]
    B <-->|SSH stdio and Unix socket forwarding| D1[Remote coordinator and workers]
    B <-->|SSH stdio and Unix socket forwarding| D2[Remote coordinator and workers]
    B <-->|SSH stdio and Unix socket forwarding| D3[Remote coordinator and workers]
```

## Processes

1. The laptop Codex client launches `teamctl.py mcp` as an adapter forwarding tool requests to a private local Unix socket.
2. `teamctl.py serve` is the manually started laptop bridge. It owns SQLite coordination state and one SSH connection per configured host.
3. SSH invokes `remote_launch.py`. The bridge sends a one-line credential envelope through encrypted stdin. The launcher clears the known provider credential variables, sets only the selected one, and replaces itself with `~/.local/bin/codex app-server --stdio`. A legacy envelope without a credential variable name selects MAG.
4. Remote coordinators create native subagents. Their MCP adapter reaches the laptop store through a reverse-forwarded private Unix socket.

No TCP listener is opened by the bridge. Connecting starts no model work. The bridge is independent of the desktop app's managed app-server daemon and is not a login service.

## Coordination

Execution state is keyed by `(run_id, host)`; messages, tasks and artifact revisions are shared by `run_id`. There is one active coordinator per remote host and at most 16 native workers per coordinator. The laptop limit is configured separately. Active-thread inventory reads loaded sessions, including attached native children.

The default host uses mailbox `remote-coordinator`; others use `remote-coordinator:HOST`. Worker names must be unique across the run, preferably `HOST:ROLE-NUMBER`. Host-specific task and artifact names should also have prefixes. Intentionally shared work uses common task or artifact IDs.

Within a host, agents use native collaboration. Across hosts, use durable inboxes with explicit acknowledgement. Poll at checkpoints and between substantial steps, with at most a 30-second wait. Long work can delay message processing. Only active remote coordinator mailboxes support push through `turn/steer`; workers and laptop chats must poll. This coordinates separate native sessions.

Claims are atomic, exclusive and bounded to 1800 seconds. Completion requires the matching owner and token before expiration. Deadlines do not kill processes; the coordinator enforces them. Artifacts use immutable text revisions, author, SHA-256 and optimistic `expected_revision` checks. Text is limited to 512 KiB; larger files should be staged and hash-verified before canonical import.

Disconnection marks affected active runs uncertain and never automatically repeats model work. Reconcile saved state/events before continuing. Laptop project files are canonical; remote snapshots can diverge and are not automatically synchronized.

## Persistent unit memory

The same laptop bridge owns project-scoped memory in `.state/team.sqlite3`.
Remote adapters forward memory requests through the existing SSH Unix sockets;
they do not open a remote database or require another service. SQLite FTS5 is
required by the laptop's Python interpreter. Startup adds these structures to
the existing coordination database:

| Structure | Purpose |
| --- | --- |
| `memory_runs` | Bind each run ID to one project across all hosts |
| `checkpoints` | Immutable progress revisions per `(project, run, owner)` |
| `knowledge` | Immutable content and review revisions per `(project, memory_id)` |
| `knowledge_search` | FTS5 index of latest knowledge revisions |

Checkpoints capture goals, progress, decisions, blockers, next steps and optional
pinned evidence. They survive shutdown, but saving them is cooperative: the
bridge does not snapshot agent reasoning on each step or when `stop` is called.
Retrieving a checkpoint does not restart a process or renew a task claim.

Knowledge must cite existing artifact revisions from the same project. The
bridge records their hashes; it does not verify the truth of the evidence or
external material described in an artifact. A content write creates a
`candidate`. Independent review can accept or reject a candidate; accepted
knowledge can be retired. Every change creates a revision and requires the
current `expected_revision`. Correcting accepted content creates a new candidate
and immediately removes the old accepted revision from default recall until
the correction is reviewed. Historical revisions remain retrievable.

Revision writes, search-index changes, audit events and optional mailbox
notifications commit in one transaction. Notifications carry revision
references and require ordinary inbox polling and acknowledgement. They do not
automatically wake another agent. The database has no automatic expiry or
retention/deletion policy for memories.

MCP server `0.3.0` adds eight tools:

- `team_checkpoint_put`, `team_checkpoint_get`, `team_checkpoint_list`;
- `team_memory_put`, `team_memory_review`, `team_memory_get`,
  `team_memory_search`, `team_memory_context`.

The laptop adapter exposes 19 tools. Remote worker adapters expose 16, omitting
dispatch, interrupt and memory review. Acceptance requires a reviewer identity
different from the author. These identities are trusted participant labels, not
authenticated roles; hiding review from the worker adapter is a workflow
boundary, not isolation from a malicious machine owner.

## Retrieval and native Codex memory

Before each new or resumed remote turn, dispatch retrieves a bounded packet of
the current run's checkpoints and relevant accepted project knowledge. It
records selected revisions and hashes in a `memory_context_loaded` event. The
packet is participant data in the turn input, never developer instructions or
new authorization. The laptop coordinator calls `team_memory_context` explicitly
on start/resume, after compaction and at phase boundaries. Running agents must
retrieve updates themselves; their context is not continuously synchronized.

Default recall includes only the latest accepted revision of each memory.
Search uses literal OR terms ranked by SQLite FTS5, without embeddings. Context
selects at most eight memories and eight recent participant checkpoints, with
the requesting owner's checkpoint preferred. Its default budget is 12,000
characters, configurable from 2,048 to 24,000. Excerpts and omission counts
indicate when full records or focused searches are needed.

Checkpoint payloads and knowledge content are limited to 32 KiB each; evidence
artifacts retain the 512 KiB limit. No automatic secret redaction, contradiction
detection, semantic deduplication or guaranteed exhaustive recall is provided.
See [Unit memory](../MEMORY.md) for schemas, review rules and retrieval limits.

This service is implemented by the bridge and connected through MCP. Native
Codex session histories, compaction and local memory files remain separate.
No native memory flag, lifecycle hook, model-provider change or Codex binary
upgrade is required. Existing histories are not automatically converted into
reviewed knowledge. Preserve the laptop database and remote session histories
according to the [backup and recovery guide](rollback.md).

## Credentials and sandboxing

This distribution supports trusted users and machines under one operator. It does not authenticate mutually untrusted tenants or enforce per-agent identity isolation.

The provider token travels through SSH stdin into the remote app-server
environment. The bridge does not write it into a file or arguments, and
removes both known provider tokens from its SSH subprocess environment.
Generated worker configs disable shell snapshots and login shells and
explicitly exclude `AMSC_TOKEN` and `ALCF_TOKEN` from native shell commands.
Sufficiently privileged remote processes can still access the token. Keep
runtime records and credentials private.

Native execution uses `workspace-write`; network access is enabled for authorized work. Internal MCP tools are preapproved for coordination. Unsupported interactive command/file approval and user-input prompts are declined and recorded; agents must report blocks.

Ubuntu namespace restrictions remain enabled. The optional administrator script installs only the reviewed bubblewrap AppArmor profile and retains an undo marker. See [Deployment](deployment.md).

## Compatibility

The implementation is pinned to Codex 0.166.0-alpha.6. MAG remains the
default, and ALCF Minerva is experimental pending bounded validation on the
pinned release. Direct SSH is implemented; PBS/Slurm allocation is not.
Extra hosts do not expand provider quotas or run the language model locally.
