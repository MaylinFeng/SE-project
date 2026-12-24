"""Integration checks against an isolated copy of the shared sample database."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from src.main import app
from src.planning.api_routes import _plan_repo


class PlanningIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_patch = patch('src.db.DB_PATH', Path(self.temp.name) / 'test.db')
        self.db_patch.start()
        _plan_repo._plans.clear()
        self.client_context = TestClient(app)
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        self.db_patch.stop()
        self.temp.cleanup()

    def create(self):
        tasks = self.client.get('/api/v1/planning/segments').json()['data']
        task = next(t for t in tasks if t['candidate_count'])
        candidates = self.client.get('/api/v1/planning/candidates', params={'segment': task['segment']}).json()['data']['items']
        result = self.client.post('/api/v1/plans/generate', json={
            'enterprise_id': candidates[0]['id'], 'target_segment': task['segment'], 'mode': 'template',
        })
        self.assertEqual(result.status_code, 200, result.text)
        return task, result.json()['data']

    def test_tasks_use_d1_and_plan_uses_real_d4(self):
        task, plan = self.create()
        diagnosis = self.client.get('/api/v1/leadership/shortages').json()['data']
        self.assertEqual({t['segment'] for t in self.client.get('/api/v1/planning/segments').json()['data']},
                         {t['segment'] for t in diagnosis['shortages']})
        score = self.client.get(f"/api/v1/enterprises/{plan['enterprise_id']}/score", params={'target_segment': task['segment']}).json()['data']
        self.assertEqual(plan['context_ref']['score']['fit_score'], score['total_score'])
        self.assertIn('资料覆盖度', plan['context_ref']['score']['risk_note'])
        self.assertEqual(plan['generator'], 'template')

    def test_non_shortage_cannot_create_task(self):
        diagnosis = self.client.get('/api/v1/leadership/shortages').json()['data']
        segment = next(s['segment'] for s in diagnosis['segments'] if s['status'] == 'covered')
        company = self.client.get('/api/v1/planning/candidates', params={'segment': segment}).json()['data']['items'][0]
        result = self.client.post('/api/v1/plans/generate', json={
            'enterprise_id': company['id'], 'target_segment': segment,
        })
        self.assertEqual(result.status_code, 400)
        self.assertIn('短板', result.json()['detail']['message'])
        self.assertFalse(self.client.get('/api/v1/plans').json()['data']['items'])

    def test_review_and_export(self):
        task, plan = self.create()
        path = f"/api/v1/plans/{plan['plan_id']}"
        self.assertEqual(self.client.put(path + '/status', json={'action': 'finalize'}).status_code, 409)
        self.assertEqual(self.client.put(path + '/status', json={'action': 'submit'}).json()['data']['status'], 'in_review')
        self.assertEqual(self.client.put(path + '/status', json={'action': 'reject'}).status_code, 400)
        self.assertEqual(self.client.put(path + '/status', json={'action': 'finalize', 'comment': '演示核验'}).json()['data']['status'], 'finalized')
        self.assertIn('演示核验', self.client.get(path + '/export').json()['data']['markdown'])
        self.assertEqual(next(t for t in self.client.get('/api/v1/planning/segments').json()['data'] if t['segment'] == task['segment'])['plan_done_count'], 1)

    def test_no_duplicate_routes_or_fake_model_mode(self):
        paths = [(r.path, method) for r in app.routes if hasattr(r, 'methods') for method in r.methods]
        self.assertEqual(len(paths), len(set(paths)))
        result = self.client.post('/api/v1/plans/generate', json={'enterprise_id': 1, 'target_segment': 'missing', 'mode': 'llm'})
        self.assertEqual(result.status_code, 422)

    def test_wrong_segment_and_missing_plan_are_rejected(self):
        task, plan = self.create()
        companies = self.client.get('/api/v1/enterprises', params={'chain_segment': '芯片设计'}).json()['data']['items']
        result = self.client.post('/api/v1/plans/generate', json={
            'enterprise_id': companies[0]['id'], 'target_segment': task['segment'],
        })
        self.assertEqual(result.status_code, 400)
        self.assertIn('不一致', result.json()['detail']['message'])
        self.assertEqual(self.client.get('/api/v1/plans/not-found').status_code, 404)


if __name__ == '__main__':
    unittest.main()
