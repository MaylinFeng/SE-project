"""FastAPI 路由 · 规划人员看板 / D5 方案生成。

上游只读数据走数据岗 v1.0 接口（B1/B2/C1/C2）；方案台账、生成、核验、
导出为本岗自建。仓储与 LLM 客户端通过依赖注入替换，本期用内存仓储 + 模板兜底。

作者：赵帅臣（3240102154 · 软工 2402 班） · 方案生成岗
"""

from fastapi import APIRouter, Depends, HTTPException

from .plan_repo import InMemoryPlanRepository
from .plan_service import generate_plan
from .schemas import GenerateRequest, PlanDetail, StatusRequest
from .upstream import ServiceUpstreamRepository



router = APIRouter(prefix="/api/v1", tags=["planning"])

_upstream = ServiceUpstreamRepository()
_plan_repo = InMemoryPlanRepository()


def get_upstream() -> ServiceUpstreamRepository:
    return _upstream


def get_plan_repo() -> InMemoryPlanRepository:
    return _plan_repo


def get_llm():
    """返回 LlmClient 实现；未配置 Key 时返回 None，服务走模板兜底。"""
    return None


def _upstream_error(exc: ValueError) -> HTTPException:
    return HTTPException(status_code=400, detail={"code": 40010, "message": str(exc)})


# ---------- 上游只读（透传 / 聚合数据岗接口） ----------

@router.get("/planning/segments")
def list_segments(repo=Depends(get_upstream)):
    try:
        items = repo.list_segments()
        for item in items:
            item.plan_done_count = sum(p.status == "finalized" for p in _plan_repo.list_plans(item.segment))
        return {"code": 0, "message": "ok", "data": [s.model_dump() for s in items]}
    except ValueError as exc:
        raise _upstream_error(exc)


@router.get("/planning/candidates")
def list_candidates(segment: str | None = None, repo=Depends(get_upstream)):
    try:
        items = repo.list_candidates(segment)
        return {"code": 0, "message": "ok", "data": {"total": len(items),
                "items": [e.model_dump() for e in items]}}
    except ValueError as exc:
        raise _upstream_error(exc)


# ---------- 方案台账（本岗自建） ----------

@router.post("/plans/generate")
def create_plan(req: GenerateRequest,
                upstream=Depends(get_upstream),
                repo=Depends(get_plan_repo),
                llm=Depends(get_llm)):
    if req.mode not in ("auto", "template"):
        raise HTTPException(400, detail={"message": "本版本仅接入模板生成"})
    try:
        if req.target_segment not in {s.segment for s in upstream.list_segments()}:
            raise ValueError("请选择当前短板任务中的环节")
        if not any(c.id == req.enterprise_id for c in upstream.list_candidates(req.target_segment)):
            raise ValueError("企业与目标环节不一致")
        detail = generate_plan(
            plan_id=repo.next_plan_id(),
            enterprise_id=req.enterprise_id,
            target_segment=req.target_segment,
            repo=upstream,
            llm=llm,
            template_id=req.template_id,
            mode=req.mode,
            policy_limit=req.policy_limit,
        )
    except ValueError as exc:
        raise _upstream_error(exc)
    repo.save_plan(detail)
    return {"code": 0, "message": "ok", "data": detail.model_dump()}


@router.get("/plans")
def list_plans(segment: str | None = None, status: str | None = None,
               repo=Depends(get_plan_repo)):
    items = repo.list_plans(segment, status)
    return {"code": 0, "message": "ok", "data": {"total": len(items),
            "items": [p.model_dump() for p in items]}}


@router.get("/plans/{plan_id}")
def get_plan(plan_id: str, repo=Depends(get_plan_repo)):
    plan = repo.get_plan(plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail={"code": 40404, "message": "方案不存在"})
    return {"code": 0, "message": "ok", "data": plan.model_dump()}


@router.put("/plans/{plan_id}/status")
def change_status(plan_id: str, req: StatusRequest, repo=Depends(get_plan_repo)):
    plan = repo.get_plan(plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail={"code": 40404, "message": "方案不存在"})
    try:
        return {"code": 0, "message": "ok", "data": repo.apply_review(plan_id, req.action, req.comment).model_dump()}
    except ValueError as exc:
        code, _, msg = str(exc).partition(":")
        status = 409 if code == "40902" else 400
        raise HTTPException(status_code=status, detail={"code": code, "message": msg})


@router.get("/plans/{plan_id}/export")
def export_plan(plan_id: str, repo=Depends(get_plan_repo)):
    plan = repo.get_plan(plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail={"code": 40404, "message": "方案不存在"})
    return {"code": 0, "message": "ok", "data": {"markdown": repo.export_markdown(plan)}}
