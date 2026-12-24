"""FR-10 v1.1: candidate API and plan eligibility use the same segment dictionary."""
import tempfile
import unittest
from contextlib import ExitStack, closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from src.db import connect
from src.main import app
from src.planning.plan_repo import InMemoryPlanRepository


class PlanningCandidateTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        folder = stack.enter_context(tempfile.TemporaryDirectory())
        stack.enter_context(patch("src.db.DB_PATH", Path(folder) / "planning.db"))
        stack.enter_context(patch("src.planning.api_routes._plan_repo", InMemoryPlanRepository()))
        self.client = stack.enter_context(TestClient(app))

    def candidates(self, segment="芯片设计", **params):
        return self.client.get("/api/v1/planning/candidates", params={"segment": segment, **params})

    def test_ranking_and_score_summary_match_d4_before_paging(self):
        expected = self.client.get("/api/v1/scoring/rankings", params={
            "target_segment": "芯片设计", "page_size": 100,
        }).json()["data"]["items"]
        items = self.candidates().json()["data"]["items"]
        self.assertEqual(len(items), 30)
        for item, score in zip(items, expected, strict=True):
            self.assertEqual(item["id"], score["enterprise_id"])
            for field in ("rank", "total_score", "coverage", "score_upper_bound", "rule_version", "as_of"):
                self.assertEqual(item[field], score[field])

    def test_pages_partition_the_full_order_and_keep_total(self):
        full = self.candidates().json()["data"]["items"]
        for size, params in [(20, {}), (7, {"page_size": 7})]:
            for start in range(0, len(full) + size, size):
                data = self.candidates(page=start // size + 1, **params).json()["data"]
                self.assertEqual(data["total"], len(full))
                self.assertEqual(data["items"], full[start:start + size])
        for params in ({"page": 0}, {"page_size": 0}, {"page_size": 101}):
            self.assertEqual(self.candidates(**params).status_code, 422)

    def test_unknown_segment_is_distinct_from_an_empty_registered_segment(self):
        for name in ("未登记测试环节", "", "芯片设计,晶圆制造"):
            self.assertEqual(self.candidates(name).status_code, 400)
        with closing(connect()) as conn, conn:
            conn.execute("UPDATE enterprise SET chain_segment = '芯片设计' WHERE chain_segment = '半导体材料'")
        response = self.candidates("半导体材料")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"], {"total": 0, "items": []})

    def test_any_registered_segment_is_allowed_but_company_must_match(self):
        tasks = self.client.get("/api/v1/planning/segments").json()["data"]
        self.assertEqual(len(tasks), 5)
        company = self.candidates(page=2).json()["data"]["items"][-1]
        url = "/api/v1/plans/generate"
        payload = {"enterprise_id": company["id"], "mode": "template"}
        wrong = self.client.post(url, json={**payload, "target_segment": "晶圆制造"})
        self.assertEqual(wrong.status_code, 400)
        self.assertIn("不一致", wrong.json()["detail"]["message"])
        self.assertEqual(self.client.get("/api/v1/plans").json()["data"]["total"], 0)
        draft = self.client.post(url, json={**payload, "target_segment": "芯片设计"})
        self.assertEqual(draft.status_code, 200)
        self.assertEqual(draft.json()["data"]["status"], "draft")
