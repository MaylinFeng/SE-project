"""Adapt shared D2/D3/D4 services to the standalone planning contract.

目标环节来自 D1 全样本短板诊断；方案台账、
生成、核验、导出为本岗自建。仓储与 LLM 客户端通过依赖注入替换，
本期用内存仓储 + 模板兜底。

作者：赵帅臣（3240102154 · 软工 2402 班） · 方案生成岗
"""
import json
from src.leadership_service import diagnose_shortages
from src.query_service import enterprise_profile, list_enterprises, match_policies
from src.scoring.service import score_one
from .schemas import EnterpriseListItem, EnterpriseProfile, PolicyItem, ScoreResult, SegmentOption


class ServiceUpstreamRepository:
    def list_segments(self):
        diagnosis = diagnose_shortages()
        return [SegmentOption(
            segment=item['segment'], definition=item['definition'],
            candidate_count=item['count'],
        ) for item in diagnosis['shortages']]

    def list_candidates(self, segment=None):
        result, page = [], 1
        while True:
            data = list_enterprises(segments=segment, page=page, page_size=100)
            for item in data['items']:
                item = dict(item)
                for field in ('production_bases', 'tech_qualifications', 'investment_events'):
                    if isinstance(item.get(field), str):
                        item[field] = json.loads(item[field])
                result.append(EnterpriseListItem(**item))
            if len(result) >= data['total'] or not data['items']:
                return result
            page += 1

    def get_profile(self, enterprise_id):
        data = enterprise_profile(enterprise_id)
        if data is None:
            raise ValueError('企业不存在')
        return EnterpriseProfile(**data)

    def get_score(self, enterprise_id, target_segment):
        data = score_one(enterprise_id, target_segment)
        if data is None:
            raise ValueError('企业不存在')
        note = (f"资料覆盖度 {data['coverage']:.0%}；分数区间 "
                f"{data['total_score']}–{data['score_upper_bound']}，不代表落地成功概率。")
        return ScoreResult(
            enterprise_id=enterprise_id, fit_score=data['total_score'],
            reasons=[d['reason'] for d in data['dimensions']], risk_note=note,
            score_version=data['rule_version'], scored_at=data['as_of'],
        )

    def get_policies(self, enterprise_id, limit=5):
        data = match_policies(enterprise_id)
        if data is None:
            raise ValueError('企业不存在')
        return [PolicyItem(**item) for item in data['items'][:limit]]
