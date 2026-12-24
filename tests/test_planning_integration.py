"""Integration checks against an isolated copy of the shared sample database."""
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from src.main import app
from src.planning.plan_repo import InMemoryPlanRepository


class PlanningIntegrationTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        folder = stack.enter_context(tempfile.TemporaryDirectory())
        stack.enter_context(patch('src.db.DB_PATH', Path(folder) / 'test.db'))
        stack.enter_context(patch('src.planning.api_routes._plan_repo', InMemoryPlanRepository()))
        self.client = stack.enter_context(TestClient(app))

    def create(self):
        tasks = self.client.get('/api/v1/planning/segments').json()['data']
        task = next(t for t in tasks if t['segment'] == '半导体设备')
        candidates = self.client.get('/api/v1/planning/candidates', params={'segment': task['segment']}).json()['data']['items']
        result = self.client.post('/api/v1/plans/generate', json={
            'enterprise_id': candidates[0]['id'], 'target_segment': task['segment'], 'mode': 'template',
        })
        self.assertEqual(result.status_code, 200, result.text)
        return task, result.json()['data']

    def test_segment_catalog_and_plan_uses_shared_score_and_policies(self):
        task, plan = self.create()
        diagnosis = self.client.get('/api/v1/leadership/shortages').json()['data']
        self.assertEqual(
            {t['segment']: t['candidate_count'] for t in self.client.get('/api/v1/planning/segments').json()['data']},
            {t['segment']: t['count'] for t in diagnosis['segments']},
        )
        company = plan['enterprise_id']
        score = self.client.get(f"/api/v1/enterprises/{company}/score", params={'target_segment': task['segment']}).json()['data']
        policies = self.client.get('/api/v1/policies/match', params={'enterprise_id': company}).json()['data']['items']
        self.assertEqual(plan['context_ref']['score']['fit_score'], score['total_score'])
        self.assertIn('资料覆盖度', plan['context_ref']['score']['risk_note'])
        self.assertEqual(plan['generator'], 'template')
        self.assertEqual(plan['status'], 'draft')
        self.assertTrue(plan['plan']['highlights'] and plan['plan']['negotiation_points'] and plan['plan']['action_steps'])
        self.assertEqual(
            [(p['policy_id'], p['source']) for p in plan['plan']['matched_policies']],
            [(p['id'], p['source_url']) for p in policies[:5]],
        )

    def test_review_and_export(self):
        task, plan = self.create()
        path = f"/api/v1/plans/{plan['plan_id']}"
        refused = self.client.put(path + '/status', json={'action': 'finalize'})
        self.assertEqual(refused.status_code, 409)
        self.assertEqual(refused.json()['detail']['code'], '40902')
        self.assertEqual(self.client.get(path).json()['data']['status'], 'draft')
        self.assertEqual(self.client.put(path + '/status', json={'action': 'submit'}).json()['data']['status'], 'in_review')
        self.assertEqual(self.client.put(path + '/status', json={'action': 'reject'}).status_code, 400)
        final = self.client.put(path + '/status', json={'action': 'finalize', 'comment': '演示核验'}).json()['data']
        self.assertEqual(final['status'], 'finalized')
        self.assertTrue(final['review']['reviewer'] and final['review']['reviewed_at'])
        self.assertEqual(self.client.put(path + '/status', json={'action': 'submit'}).status_code, 409)
        self.assertIn('演示核验', self.client.get(path + '/export').json()['data']['markdown'])
        tasks = self.client.get('/api/v1/planning/segments').json()['data']
        self.assertEqual(next(t for t in tasks if t['segment'] == task['segment'])['plan_done_count'], 1)

    def test_no_duplicate_routes_or_fake_model_mode(self):
        paths = [(r.path, method) for r in app.routes if hasattr(r, 'methods') for method in r.methods]
        self.assertEqual(len(paths), len(set(paths)))
        result = self.client.post('/api/v1/plans/generate', json={'enterprise_id': 1, 'target_segment': '半导体设备', 'mode': 'llm'})
        self.assertEqual(result.status_code, 422)

    def test_no_matching_policy_export_has_explicit_empty_state(self):
        rows = self.client.get('/api/v1/enterprises', params={'keyword': '杭州众硅电子科技有限公司'}).json()['data']['items']
        company = rows[0]
        result = self.client.get('/api/v1/policies/match', params={'enterprise_id': company['id']})
        self.assertEqual(result.json()['data']['items'], [])
        draft = self.client.post('/api/v1/plans/generate', json={
            'enterprise_id': company['id'], 'target_segment': '半导体设备', 'mode': 'template',
        })
        self.assertEqual((draft.status_code, draft.json()['code']), (200, 0))
        plan = draft.json()['data']
        self.assertEqual(plan['plan']['matched_policies'], [])
        path = f"/api/v1/plans/{plan['plan_id']}"
        self.assertEqual(self.client.put(path + '/status', json={'action': 'submit'}).status_code, 200)
        self.assertEqual(self.client.put(path + '/status', json={'action': 'finalize'}).status_code, 200)
        content = self.client.get(path + '/export').json()['data']['markdown']
        policy_section = content.split('## 二、匹配政策包', 1)[1].split('## 三、谈判策略', 1)[0]
        self.assertEqual(policy_section.strip(), '暂无匹配政策。')

    def test_unknown_segment_and_missing_plan_are_rejected(self):
        companies = self.client.get('/api/v1/enterprises', params={'chain_segment': '芯片设计'}).json()['data']['items']
        result = self.client.post('/api/v1/plans/generate', json={
            'enterprise_id': companies[0]['id'], 'target_segment': '样例未登记环节',
        })
        self.assertEqual(result.status_code, 400)
        self.assertIn('环节字典', result.json()['detail']['message'])
        self.assertEqual(self.client.get('/api/v1/plans').json()['data']['total'], 0)
        self.assertEqual(self.client.get('/api/v1/plans/not-found').status_code, 404)


if __name__ == '__main__':
    unittest.main()
