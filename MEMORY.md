# Persistent memory for the multi-node unit

The laptop bridge owns one project-scoped memory service for all configured hosts. Host aliases in examples are placeholders; use the hosts in settings.json. Codex agents on all
hosts access it through the existing `atlas_team` MCP adapter and SSH sockets.
This does not enable, edit or synchronize Codex's native local memory files,
require a new model provider, or require newer Codex lifecycle hooks.

## What persists

| Layer | Storage and interface | Use |
| --- | --- | --- |
| Current coordination | Existing messages, task claims, artifacts | Exchange findings and assign work within a run |
| Recovery checkpoints | `team_checkpoint_put/get/list` | Save each participant's progress and exact next steps |
| Reusable knowledge | `team_memory_put/review/get/search` | Recall reviewed findings, decisions, procedures, failed approaches and open questions across runs |
| Starting context | `team_memory_context` | Retrieve a bounded selection of checkpoints and accepted knowledge |

All layers persist in `.state/team.sqlite3`. No automatic expiry deletes memory.
The new tables and SQLite FTS5 index are additive; existing coordination records
are retained. The bridge owns all database writes, including on remote requests.
The optional [Memory Atlas browser](memory-browser/README.md) opens a separate
read-only connection for local inspection of memories, checkpoints and provenance.
Back it up with SQLite's backup API, not by copying only a live WAL database file.
Old history is not automatically converted into reviewed knowledge.

## Lifecycle

1. On a new run, retrieve context using the configured project and new run ID.
   Remote `team_dispatch` does this automatically on both new and resumed turns.
   The laptop calls `team_memory_context` explicitly. Dispatch records the exact
   memory and checkpoint revisions supplied in a `memory_context_loaded` event.
2. Checkpoint before long operations, after meaningful findings, at phase
   boundaries, after recovery and before finishing. Each `(project, run, owner)`
   has an independent immutable revision stream. Checkpointing is cooperative:
   a killed process can lose work since its last checkpoint. Bridge lifecycle
   events do not substitute for an agent's reasoning/progress checkpoint.
3. Publish evidence as versioned artifacts, then propose reusable knowledge
   with pinned artifact references. The bridge verifies each artifact revision
   exists in the same project and stores its SHA-256. For external references
   or larger files, publish an evidence manifest artifact with URLs, file hashes,
   provenance and uncertainty. The bridge verifies the manifest's hash, not the
   truth or availability of external material.
4. An independent participant reviews the candidate. The laptop records the
   reviewer and rationale with `team_memory_review`. Only accepted latest
   revisions appear in default search and automatic dispatch recall. Acceptance
   is a memory-management decision, not user scientific acceptance.
5. Retrieve new revisions at subsequent phases and after compaction. Notify
   affected participants explicitly when a finding changes.
6. At run completion, save final checkpoints, evaluate useful candidates and
   preserve unresolved questions. A later run can retrieve that knowledge
   without reopening every earlier thread.

## Tool examples

The CLI accepts request JSON through `--file`; the same arguments work in MCP.
Example checkpoint request for `team_checkpoint_put`:

```json
{
  "project": "atlas", "run_id": "example-run", "owner": "dell2:analysis-1",
  "expected_revision": 0,
  "goal": "Determine where the approximation is valid",
  "summary": "Computed the positive-coefficient case; boundary review pending.",
  "next_steps": ["Evaluate the zero-coefficient boundary"],
  "decisions": ["Keep the full numerical result as a pinned artifact"],
  "blockers": [], "status": "active",
  "notify": ["laptop-coordinator"]
}
```

For a candidate, first publish `boundary-evidence` via `team_artifact_put` in
the same run. Then call `team_memory_put` with:

```json
{
  "project": "atlas", "run_id": "example-run", "memory_id": "diffusion-boundary",
  "author": "dell2:analysis-1", "kind": "finding", "expected_revision": 0,
  "title": "Positive-coefficient restriction",
  "content": "The tested approximation requires a positive coefficient. The zero boundary remains unresolved; do not extrapolate to it.",
  "tags": ["diffusion", "boundary"],
  "sources": [{"run_id": "example-run", "artifact_id": "boundary-evidence", "revision": 1}],
  "notify": ["laptop-coordinator"]
}
```

The laptop can record a review using `team_memory_review`:

```json
{
  "project": "atlas", "run_id": "example-run", "memory_id": "diffusion-boundary",
  "expected_revision": 1, "reviewer": "spark1:review-1", "status": "accepted",
  "reason": "Reviewed the pinned derivation; retain its explicit unresolved boundary."
}
```

This creates revision 2. A later run calls `team_memory_context` with
`{"project":"atlas","run_id":"later-run","query":"diffusion boundary"}`.
Search results include excerpts; `team_memory_get` retrieves full content and
pinned evidence. Use `status="candidate"` to find work awaiting review.

## Revisions, scope and consistency

- Project keys form the persistent namespace. A run ID must belong to one
  project across all hosts. Referencing old artifacts requires an established
  run/project association, obtained from existing run records or a checkpoint.
- Every update requires the current `expected_revision`; new records use 0.
  Concurrent stale writers fail without producing a revision or notification.
- Updating content always creates a candidate. Even if the previous revision
  was accepted, it is immediately excluded from default recall pending review.
  This avoids automatically presenting a conclusion already being corrected.
- Accept/reject only candidates. Retire accepted records when no longer valid.
  Every review creates a revision. Historical revisions remain retrievable.
  The same memory ID's later revisions supersede earlier ones; use the content
  to reference related records when distinct IDs describe related conclusions.
- Acceptance requires a reviewer identity different from the author. Identities
  are participant-supplied under trusted OS accounts, not authenticated roles.
  The remote worker adapter omits the review tool; the laptop applies reviews.
- Checkpoint and knowledge writes atomically save their revision, search index
  (for knowledge), event and optional mailbox notifications. Notifications are
  references, not copies of full knowledge. Acknowledgment remains explicit.
- `team_checkpoint_list` returns latest checkpoints ordered by sequence, with
  `cursor`, `has_more` and `after` for incremental polling. Intermediate revisions
  can be fetched explicitly; list is a current-state feed, not an event log.

## Retrieval and limits

Search uses SQLite FTS5 literal terms, matched with OR and ranked with extra
weight on titles and tags. It has no embedding dependency. Empty queries list
the newest records. Search defaults to accepted latest revisions in one project;
optional kind/status/source-run filters narrow it. Results are limited to 50.
Generated dispatch queries use the first 4096 UTF-8 bytes of the task prompt and
search considers its first 32 distinct word tokens. Focused manual searches are
often better for a long prompt. This is a starting retrieval policy, not a
guarantee of exhaustive recall.

Context packets select at most eight memories and eight latest participant
checkpoints, preferring the requesting owner's checkpoint. Default total size is
12,000 characters, configurable from 2,048 to 24,000 through the context tool.
They contain excerpts and budget-omission counts; fetch full pinned records
when exact detail matters. Checkpoints can consume the packet budget before
knowledge entries. Context is supplied as participant data in turn input,
never placed in developer instructions. It does not grant permission or replace
current instructions. A review does not make remembered content authoritative.

Checkpoints are at most 32 KiB; memory content is at most 32 KiB, with 1–32 pinned
artifact sources. Existing artifact content limits remain 512 KiB. Store no
credentials, private task tokens or unnecessary sensitive data. The service
does not implement automatic secret redaction, memory retention/deletion rules,
semantic deduplication, contradiction detection or guaranteed immediate wakeup.

## Deploy, verify and recover

Follow [Deployment](docs/deployment.md) for a fresh installation or
[Upgrade to shared unit memory](docs/deployment.md#upgrade-to-shared-unit-memory)
for an existing registered checkout. The upgrade sequence is: test, checkpoint
and reconcile active work, stop, back up, update the laptop and all remote
adapters, then start and reconnect. Do not register or start a second checkout
against hosts already served by another bridge.

Startup adds the memory tables; verify `team_status.unit_memory.version: 1`.
Refresh MCP discovery only if the new tools are missing. The laptop adapter
exposes 19 tools and remote adapters expose 16; MCP server version is `0.3.0`.
See [Operations](docs/operations.md) for exact startup, shutdown, credential
refresh and recovery commands.

Verify deployed adapters and all reverse tunnels without model calls:

```sh
python3 tests/memory_smoke.py UNIQUE-RUN --host dell1 --host dell2 --host spark1
```

This writes labeled fixture checkpoints/artifacts, verifies candidate exclusion,
reviews one fixture for cross-host recall, and retires it after the readback.
It also verifies peer checkpoint reads and laptop notification delivery. The
report stays in `.state/`. It tests transport and persistence, not whether a
model follows the checkpointing instructions; that remains a separate bounded
agent integration check.

Do not blindly stop active/uncertain work. Reconcile its status first. Stopping
the bridge closes its SSH sessions; it does not stop unrelated detached jobs.
Recovery restores saved content, not live processes or expired task claims.

Use the [backup and recovery guide](docs/rollback.md#records-to-retain) to retain
a consistent database, source/settings and remote histories. For
[code rollback](docs/rollback.md#roll-back-a-memory-upgrade), preserve the current
database and its memory history; do not restore an old database over new
results. The pre-memory bridge ignores the additive tables. Reapplying this
version reuses the saved records.
