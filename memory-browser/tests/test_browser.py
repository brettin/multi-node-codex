import http.client
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
sys.path.insert(0, str(APP.parent))
from server import MemoryReader, Handler, ThreadingHTTPServer, NotFound
from atlas_cluster.store import Store
from atlas_cluster.memory import Memory


class BrowserTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'memory.sqlite3'
        self.store = Store(str(self.path))
        self.memory = Memory(self.store)
        self.memory.checkpoint_put('atlas', 'run-one', 'laptop-coordinator', 'Initial plan', ['Read evidence'])
        self.store.artifact_put('run-one', 'evidence', 'dell2:worker', '<script>alert(1)</script> Evidence')
        self.sources = [{'run_id': 'run-one', 'artifact_id': 'evidence', 'revision': 1}]
        self.memory.memory_put('atlas', 'run-one', 'finding-one', 'dell2:worker', 'finding', 'Original finding',
                               'The boundary is zero.', self.sources, tags=['boundary'])
        self.memory.memory_review('atlas', 'review-run', 'finding-one', 1, 'spark1:reviewer', 'accepted', 'Verified evidence')
        self.reader = MemoryReader(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def test_origin_is_not_reviewer_or_latest_content_author(self):
        first = self.reader.detail({'project': 'atlas', 'id': 'finding-one'})
        self.memory.memory_put('atlas', 'later-run', 'finding-one', 'laptop:editor', 'decision', 'Revised finding',
                               'New boundary', self.sources, expected_revision=2)
        result = self.reader.listing({})
        row = result['items'][0]
        self.assertEqual(result['total'], 1)
        self.assertEqual((row['creator'], row['host'], row['author'], row['origin_run']),
                         ('dell2:worker', 'dell2', 'laptop:editor', 'run-one'))
        self.assertEqual(row['first_created'], first['first_created'])
        self.assertEqual(row['status'], 'candidate')
        self.assertEqual(self.reader.overview()['totals']['accepted'], 0)
        self.assertEqual(len(self.reader.detail({'project':'atlas','id':'finding-one'})['revisions']), 3)

    def test_filters_search_and_no_duplicate_reviews(self):
        self.assertEqual(self.reader.overview()['totals']['memories'], 1)
        for filters in [{'q':'boundary zero'}, {'host':'dell2'}, {'agent':'dell2:worker'}, {'status':'accepted'},
                        {'project':'atlas', 'run':'run-one', 'kind':'finding'}]:
            self.assertEqual(self.reader.listing(filters)['total'], 1)
        for filters in [{'q':'absent'}, {'host':'spark1'}, {'agent':'spark1:reviewer'}, {'status':'candidate'},
                        {'project':"atlas' OR 1=1 --"}, {'run':'review-run'}]:
            self.assertEqual(self.reader.listing(filters)['total'], 0)

    def test_checkpoint_revisions_and_host_mapping(self):
        self.memory.checkpoint_put('atlas', 'run-one', 'laptop-coordinator', 'Finished', [], expected_revision=1, status='complete')
        self.memory.checkpoint_put('atlas', 'run-two', 'laptop-coordinator', 'Another run', ['Resume'])
        listing = self.reader.listing({'type':'checkpoint'})
        self.assertEqual(listing['total'], 2)
        detail = self.reader.detail({'type':'checkpoint','project':'atlas','run':'run-one','id':'laptop-coordinator'})
        self.assertEqual(len(detail['revisions']), 2)
        self.assertEqual(detail['host'], 'laptop')
        for identity, host in [('remote-coordinator','dell1'),('remote-coordinator:spark1','spark1'),
                               ('newhost:worker','newhost'), ('unqualified-worker','unknown')]:
            self.assertEqual(self.reader.host(identity), host)

    def test_legacy_settings_host_attribution(self):
        self.memory.checkpoint_put('atlas', 'run-one', 'remote-coordinator', 'Remote work', [])
        settings = Path(self.temp.name) / 'settings.json'
        for config, expected_host in [({}, 'dell1'), ({'host': 'spark1'}, 'spark1'),
                                      ({'host': 'spark1', 'default_host': 'dell2'}, 'dell2')]:
            with self.subTest(config=config):
                settings.write_text(json.dumps(config))
                reader = MemoryReader(self.path, settings)
                listing = reader.listing({'type': 'checkpoint', 'host': expected_host})
                self.assertEqual(listing['total'], 1)
                self.assertEqual(listing['items'][0]['creator'], 'remote-coordinator')
                detail = reader.detail({'type': 'checkpoint', 'project': 'atlas',
                                        'run': 'run-one', 'id': 'remote-coordinator'})
                self.assertEqual(detail['host'], expected_host)
                hosts = {h['name']: h for h in reader.overview()['hosts']}
                self.assertEqual(hosts[expected_host]['checkpoints'], 1)
                self.assertEqual(hosts['laptop']['checkpoints'], 1)

    def test_paging_invalid_queries_and_empty_store(self):
        page = self.reader.listing({'page':'999', 'limit':'1'})
        self.assertEqual(page['page'], 1)
        self.assertEqual(self.reader.listing({'project':'missing'})['total'], 0)
        for params in [{'type':'artifacts'}, {'page':'oops'}, {'sort':'DROP TABLE knowledge'}]:
            with self.assertRaises(ValueError):
                self.reader.listing(params)
        with self.assertRaises(NotFound):
            self.reader.detail({'project':'missing','id':'finding-one'})

    def test_pinned_evidence_and_integrity(self):
        params = {'project':'atlas','id':'finding-one','revision':'2','source':'0'}
        evidence = self.reader.evidence(params)
        self.assertTrue(evidence['hash_matches'])
        self.assertEqual(evidence['revision'], 1)
        self.store.artifact_put('run-one','evidence','dell2:worker','Later version', expected_revision=1)
        self.assertEqual(self.reader.evidence(params)['content'], evidence['content'])
        with self.assertRaises(NotFound):
            self.reader.evidence({**params,'source':'1'})
        with self.store.db() as db:
            db.execute("UPDATE artifacts SET content='tampered' WHERE revision=1")
        self.assertFalse(self.reader.evidence(params)['hash_matches'])

    def test_readonly_and_new_writes_visible(self):
        with self.reader.db() as db:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute('DELETE FROM knowledge')
        self.memory.memory_put('atlas', 'run-one', 'finding-two', 'spark1:worker', 'finding', 'Second',
                               'Fresh live memory', self.sources)
        self.assertEqual(self.reader.overview()['totals']['memories'], 2)
        missing = Path(self.temp.name) / 'missing.sqlite3'
        with self.assertRaises(sqlite3.OperationalError):
            MemoryReader(missing).overview()
        self.assertFalse(missing.exists())

    def test_http_boundary(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.reader = self.reader
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        def request(path, method='GET', headers=None):
            conn = http.client.HTTPConnection('127.0.0.1', server.server_port)
            conn.request(method, path, headers=headers or {})
            response = conn.getresponse()
            result = response.status, response.getheaders(), response.read()
            conn.close()
            return result
        try:
            status, headers, body = request('/api/records')
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)['total'], 1)
            self.assertEqual(dict(headers)['Cache-Control'], 'no-store')
            self.assertIn("script-src 'self'", dict(headers)['Content-Security-Policy'])
            self.assertEqual(request('/api/overview', headers={'Host':'evil.example'})[0], 403)
            self.assertEqual(request('/api/overview', headers={'Origin':'https://evil.example'})[0], 403)
            self.assertEqual(request('/api/overview', headers={'Sec-Fetch-Site':'cross-site'})[0], 403)
            self.assertEqual(request('/api/records', method='POST')[0], 405)
            self.assertEqual(request('/../server.py')[0], 404)
            self.assertEqual(request('/.state/team.sqlite3')[0], 404)
            self.assertEqual(request('/api/records?type=other')[0], 400)
            for path in ['/', '/app.js', '/style.css', '/favicon.svg']:
                self.assertEqual(request(path)[0], 200)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == '__main__':
    unittest.main()
