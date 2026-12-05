# Memory Atlas

A local browser app for the shared unit-memory database. It shows live
memories and recovery checkpoints from all projects, agents, and hosts.
It reads `.state/team.sqlite3`; it does not read Codex's native memory files.

## Run

On macOS, double-click **Start Memory Atlas.command**. On macOS or Linux, run
from the repository checkout:

```sh
python3 memory-browser/server.py --open
```

Open **http://127.0.0.1:8765**. Keep the terminal running and press Ctrl+C to stop.
Python 3.11+ is required; there are no dependencies to install. If the port is
already in use, use `--port 8766`. For another deployment, supply
`--database /path/to/team.sqlite3 --settings /path/to/settings.json`.
Existing records remain readable when the bridge is stopped.

## Explore

- Switch between reusable **Memories** and participant **Checkpoints**.
- Filter by project, creator host, creator identity, status, kind, or origin run.
- Search full current content, titles, tags, IDs, agent identities, and checkpoint
  next steps, decisions, and blockers. All entered words must match.
- Sort by first creation, latest update, oldest creation, or title.
- Open a record to inspect every revision, review rationale, and pinned evidence.
  Evidence is read at its pinned version and checked against its stored hash.
- Auto-refresh reads every 10 seconds while the tab is visible; open details are
  a snapshot. Close and reopen them to see later revisions.
- Filters are reflected in the URL for bookmarking. Press `/` to focus search.
  Timestamps use the browser's local timezone.

Counts represent distinct records at their latest revision, including all
statuses; reviews do not add to the memory count. A checkpoint is distinct by
project, run, and owner. The summary cards show project totals and the host
sidebar shows creator counts; the table reflects the remaining filters.

**Created by** is the first revision's author, even if later content is edited by
another agent. The details show the selected revision's content author and
reviewer separately. First creation and revision timestamps are distinct.
**Origin run** is the first revision's run, not its later review run.

Hosts are derived from participant-supplied identities: `HOST:agent`,
`laptop-coordinator`, and `remote-coordinator[:HOST]`. The legacy unqualified
remote coordinator maps to the configured default host. Unqualified identities
are shown as **unknown**. This is attribution, not authenticated host telemetry.
The app does not infer whether a host or agent is currently online.

## Data access

The app binds only to `127.0.0.1` and opens SQLite with `mode=ro` and
`query_only=ON`. It never initializes or migrates the database and needs no
bridge restart. It serves only its own static assets, record APIs, and evidence
pinned to those records. No editing, reviews, deletion, or dispatch is exposed.
It uses no external fonts, scripts, analytics, or network services.

Host and Origin checks reject cross-site access; API responses are not cached.
Record text is escaped, never executed or interpreted as HTML. The app is for
a trusted local user, with no remote access or user authentication.

## Verify

```sh
python3 -m unittest discover -s memory-browser/tests -v
```

Maintainers with Node.js installed can also check the bundled client script:

```sh
node --check memory-browser/static/app.js
```

Tests use temporary databases, covering creator provenance across reviews and
edits, filters, checkpoint scope, live visibility, read-only enforcement, pinned
evidence integrity, and the HTTP boundary. They do not write to live memory.
