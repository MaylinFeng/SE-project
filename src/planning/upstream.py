"""Adapt shared D2/D3/D4 services to the standalone planning contract.

目标环节来自完整环节字典，短板仅作为移交入口；方案台账、
生成、核验、导出为本岗自建。仓储与 LLM 客户端通过依赖注入替换，
本期用内存仓储 + 模板兜底。

作者：赵帅臣（3240102154 · 软工 2402 班） · 方案生成岗
"""
import json
from src.leadership_service import diagnose_shortages
from src.query_service import enterprise_profile, match_policies
from src.scoring.service import ranked_rows, score_one
from .schemas import EnterpriseListItem, EnterpriseProfile, PolicyItem, ScoreResult, SegmentOption


class ServiceUpstreamRepository:
    def list_segments(self):
        diagnosis = diagnose_shortages()
        return [SegmentOption(
            segment=item['segment'], definition=item['definition'],
            candidate_count=item['count'],
        ) for item in diagnosis['segments']]

    def list_candidates(self, segment, page=None, page_size=None):
        ranked = ranked_rows(segment)
        total = len(ranked)
        # No paging parameters: keep the full set for local filtering and batch actions.
        if page is not None or page_size is not None:
            size = page_size or 20
            start = ((page or 1) - 1) * size
            ranked = ranked[start:start + size]
        items = []
        for row, score in ranked:
            item = dict(row)
            for field in ('production_bases', 'tech_qualifications', 'investment_events'):
                if isinstance(item.get(field), str):
                    item[field] = json.loads(item[field])
            candidate = EnterpriseListItem(**item, match_reasons=['环节=' + segment])
            items.append({
                **candidate.model_dump(),
                **{key: score[key] for key in ('rank', 'total_score', 'score_upper_bound',
                                              'coverage', 'rule_version', 'as_of')},
            })
        return {'total': total, 'items': items}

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
