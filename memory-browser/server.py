#!/usr/bin/env python3
"""A dependency-free, loopback-only, read-only browser for shared unit memory."""
import argparse
from collections import Counter
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import time
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
JSON_FIELDS = ('tags', 'sources', 'next_steps', 'decisions', 'blockers')
KINDS = ('finding', 'decision', 'procedure', 'failed_approach', 'open_question')


class NotFound(Exception):
    pass


class MemoryReader:
    def __init__(self, database, settings=None):
        self.database = Path(database).resolve()
        config = json.loads(Path(settings).read_text()) if settings and Path(settings).exists() else {}
        self.default_host = config.get('default_host', config.get('host', 'dell1'))
        self.hosts = list(dict.fromkeys(['laptop', *config.get('hosts', {}), self.default_host]))

    @contextmanager
    def db(self):
        # Do not instantiate Store or Memory: their constructors migrate/write.
        connection = sqlite3.connect(self.database.as_uri() + '?mode=ro', uri=True, timeout=3)
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA query_only=ON')
        connection.execute('BEGIN')  # Consistent snapshot, including during bridge writes.
        try:
            yield connection
        finally:
            connection.close()

    def host(self, identity):
        if identity == 'laptop-coordinator':
            return 'laptop'
        if identity == 'remote-coordinator':
            return self.default_host
        if identity.startswith('remote-coordinator:'):
            return identity.split(':', 1)[1] or 'unknown'
        if ':' in identity:
            return identity.split(':', 1)[0] or 'unknown'
        return 'unknown'

    @staticmethod
    def decode(row):
        data = dict(row)
        for key in JSON_FIELDS:
            if key in data:
                data[key] = json.loads(data[key])
        return data

    def records(self, db, record_type):
        if record_type == 'memory':
            sql = '''SELECT k.*, first.author AS creator, first.created AS first_created,
                     first.run AS origin_run FROM knowledge k
                     JOIN knowledge first ON first.project=k.project AND first.memory_id=k.memory_id
                     AND first.revision=(SELECT MIN(revision) FROM knowledge
                         WHERE project=k.project AND memory_id=k.memory_id)
                     WHERE k.revision=(SELECT MAX(revision) FROM knowledge
                         WHERE project=k.project AND memory_id=k.memory_id)'''
        else:
            sql = '''SELECT c.*, c.owner AS creator, first.created AS first_created,
                     c.run AS origin_run FROM checkpoints c
                     JOIN checkpoints first ON first.project=c.project AND first.run=c.run AND first.owner=c.owner
                     AND first.revision=(SELECT MIN(revision) FROM checkpoints
                         WHERE project=c.project AND run=c.run AND owner=c.owner)
                     WHERE c.revision=(SELECT MAX(revision) FROM checkpoints
                         WHERE project=c.project AND run=c.run AND owner=c.owner)'''
        result = []
        for row in db.execute(sql):
            item = self.decode(row)
            item['type'] = record_type
            item['host'] = self.host(item['creator'])
            item['id'] = item.get('memory_id', item.get('owner'))
            if record_type == 'checkpoint':
                item['title'] = item['goal'] or item['summary'].split('\n')[0][:180]
                item['content'] = item['summary']
                item['kind'] = 'checkpoint'
            result.append(item)
        return result

    def overview(self, project=''):
        with self.db() as db:
            all_memories = self.records(db, 'memory')
            all_checkpoints = self.records(db, 'checkpoint')
        projects = sorted({r['project'] for r in all_memories + all_checkpoints})
        memories = [r for r in all_memories if not project or r['project'] == project]
        checkpoints = [r for r in all_checkpoints if not project or r['project'] == project]
        records = memories + checkpoints
        hosts = list(dict.fromkeys([*self.hosts, *sorted({r['host'] for r in records})]))
        return {
            'projects': projects,
            'totals': {'memories': len(memories), 'checkpoints': len(checkpoints),
                       'agents': len({r['creator'] for r in records}),
                       'accepted': sum(r['status'] == 'accepted' for r in memories),
                       'candidate': sum(r['status'] == 'candidate' for r in memories)},
            'statuses': dict(Counter(r['status'] for r in memories)),
            'hosts': [{'name': h, 'memories': sum(r['host'] == h for r in memories),
                       'checkpoints': sum(r['host'] == h for r in checkpoints),
                       'agents': len({r['creator'] for r in records if r['host'] == h})} for h in hosts],
            'agents': sorted({r['creator'] for r in records}),
            'legacy_coordinator_host': self.default_host,
            'runs': sorted({r['origin_run'] for r in records}),
            'last_change': max((r['created'] for r in records), default=None),
            'fetched_at': time.time(),
            'attribution': 'Hosts come from participant-supplied agent identities, not verified machine telemetry.',
        }

    def listing(self, params):
        record_type = params.get('type', 'memory')
        if record_type not in ('memory', 'checkpoint'):
            raise ValueError('Unknown record type')
        try:
            page = max(1, int(params.get('page', '1')))
            limit = min(100, max(1, int(params.get('limit', '20'))))
        except ValueError:
            raise ValueError('Page and limit must be integers')
        with self.db() as db:
            records = self.records(db, record_type)
        for param, field in [('project', 'project'), ('host', 'host'), ('agent', 'creator'),
                             ('status', 'status'), ('kind', 'kind'), ('run', 'origin_run')]:
            if params.get(param):
                records = [r for r in records if r[field] == params[param]]
        words = params.get('q', '').casefold().split()
        if words:
            records = [r for r in records if all(w in ' '.join([
                r['title'], r['content'], r['id'], r['creator'], r.get('author', ''),
                r['origin_run'], ' '.join(r.get('tags', [])),
                ' '.join(r.get('next_steps', [])), ' '.join(r.get('decisions', [])),
                ' '.join(r.get('blockers', []))]).casefold() for w in words)]
        sort = params.get('sort', 'created')
        if sort not in ('created', 'updated', 'oldest', 'title'):
            raise ValueError('Unknown sort order')
        key = {'created': 'first_created', 'updated': 'created', 'oldest': 'first_created', 'title': 'title'}[sort]
        records.sort(key=lambda r: (r[key], r['project'], r['id']), reverse=sort in ('created', 'updated'))
        total = len(records)
        pages = max(1, (total + limit - 1) // limit)
        page = min(page, pages)
        items = []
        for item in records[(page - 1) * limit:page * limit]:
            item['excerpt'] = item['content'][:220]
            for field in ('content', 'summary', 'sources', 'next_steps', 'decisions', 'blockers', 'sha256', 'review_note'):
                item.pop(field, None)
            items.append(item)
        return {'items': items, 'total': total, 'page': page, 'pages': pages, 'limit': limit}

    def detail(self, params):
        project, key = params.get('project', ''), params.get('id', '')
        with self.db() as db:
            if params.get('type', 'memory') == 'memory':
                rows = db.execute('SELECT * FROM knowledge WHERE project=? AND memory_id=? ORDER BY revision DESC',
                                  (project, key)).fetchall()
            elif params['type'] == 'checkpoint':
                rows = db.execute('SELECT * FROM checkpoints WHERE project=? AND run=? AND owner=? ORDER BY revision DESC',
                                  (project, params.get('run', ''), key)).fetchall()
            else:
                raise ValueError('Unknown record type')
        if not rows:
            raise NotFound('This record was not found')
        revisions = [self.decode(row) for row in rows]
        for row in revisions:
            row['host'] = self.host(row.get('author', row.get('owner', '')))
            if row.get('reviewer'):
                row['reviewer_host'] = self.host(row['reviewer'])
        first = revisions[-1]
        return {'revisions': revisions, 'creator': first.get('author', first.get('owner')),
                'host': first['host'], 'first_created': first['created']}

    def evidence(self, params):
        # Only expose an artifact pinned by the requested memory/checkpoint.
        detail = self.detail(params)
        try:
            revision, source_index = int(params.get('revision', '0')), int(params.get('source', '-1'))
        except ValueError:
            raise ValueError('Invalid evidence reference')
        record = next((r for r in detail['revisions'] if r['revision'] == revision), None)
        if not record or not 0 <= source_index < len(record['sources']):
            raise NotFound('Evidence reference was not found')
        source = record['sources'][source_index]
        with self.db() as db:
            row = db.execute('SELECT run,artifact,revision,author,content,sha256,created FROM artifacts '
                             'WHERE run=? AND artifact=? AND revision=?',
                             (source['run_id'], source['artifact_id'], source['revision'])).fetchone()
        if row is None:
            raise NotFound('The pinned artifact is unavailable')
        data = dict(row)
        import hashlib
        data['hash_matches'] = source['sha256'] == data['sha256'] == hashlib.sha256(data['content'].encode()).hexdigest()
        return data


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # Search strings and memory identifiers do not belong in access logs.

    def reply(self, status, body, mime='application/json; charset=utf-8'):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        port = self.server.server_port
        hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
        if self.headers.get('Host') not in hosts:
            return self.reply(403, {'error': 'Only localhost requests are allowed'})
        origin = self.headers.get('Origin')
        if (origin and origin not in {'http://' + host for host in hosts}) or self.headers.get('Sec-Fetch-Site') == 'cross-site':
            return self.reply(403, {'error': 'Cross-origin requests are not allowed'})
        parsed = urlsplit(self.path)
        params = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        try:
            reader = self.server.reader
            if parsed.path == '/api/overview':
                return self.reply(200, reader.overview(params.get('project', '')))
            if parsed.path == '/api/records':
                return self.reply(200, reader.listing(params))
            if parsed.path == '/api/record':
                return self.reply(200, reader.detail(params))
            if parsed.path == '/api/evidence':
                return self.reply(200, reader.evidence(params))
            static = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'),
                      '/style.css': ('style.css', 'text/css'), '/favicon.svg': ('favicon.svg', 'image/svg+xml')}
            if parsed.path in static:
                filename, mime = static[parsed.path]
                return self.reply(200, (ROOT / 'static' / filename).read_bytes(), mime + '; charset=utf-8')
            return self.reply(404, {'error': 'Not found'})
        except NotFound as exc:
            return self.reply(404, {'error': str(exc)})
        except ValueError as exc:
            return self.reply(400, {'error': str(exc)})
        except sqlite3.Error:
            return self.reply(503, {'error': 'Memory database unavailable. Check the database path and that the bridge has initialized memory.'})

    def do_POST(self):
        self.reply(405, {'error': 'This memory browser is read-only'})

    do_PUT = do_POST
    do_PATCH = do_POST
    do_DELETE = do_POST


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, default=ROOT.parent / '.state' / 'team.sqlite3')
    parser.add_argument('--settings', type=Path, default=ROOT.parent / 'settings.json')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--open', action='store_true', help='Open the app in your default browser')
    args = parser.parse_args()
    reader = MemoryReader(args.database, args.settings)
    try:
        reader.overview()
    except (sqlite3.Error, ValueError) as exc:
        parser.exit(1, f'Cannot read the memory database: {exc}\n')
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    server.reader = reader
    print(f'Memory Atlas is running at http://127.0.0.1:{server.server_port}', flush=True)
    print('Read-only access. Press Ctrl+C to stop.', flush=True)
    if args.open:
        import webbrowser
        webbrowser.open(f'http://127.0.0.1:{server.server_port}')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
