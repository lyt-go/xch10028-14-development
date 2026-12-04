"""考古发掘资料管理系统 后端服务入口。

启动：uvicorn app.main:app --host 127.0.0.1 --port 8000
健康检查：GET /api/health
跨模块查询：GET /api/cross-ref/{module}/{id}, GET /api/link-chain/{module}/{id}, GET /api/module-stats/{module}
"""
from __future__ import annotations
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import ROUTERS
from app.schemas import (
    AcceptanceSignPayload,
    BatchReviewPayload,
    DepthCorrectionPayload,
    VerifyCorrectionPayload,
)
from app.services import service_for
from app.services.completion_acceptance import acceptance_service
from app.store import store

app = FastAPI(title="考古发掘资料管理系统", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, object]:
    return {"ok": True, "app": settings.app_name, "modules": len(store.module_names())}


@app.get("/api/overview")
def overview() -> dict[str, object]:
    return store.overview()


# --- 跨模块数据链路 API ---


@app.get("/api/cross-ref/{module}/{entry_id}")
def cross_ref(
    module: str, entry_id: int, direction: str = "downstream"
) -> dict[str, Any]:
    """查询指定记录的上游/下游关联记录。direction=upstream|downstream"""
    svc = service_for(module)
    if svc is None:
        raise HTTPException(status_code=404, detail=f"未知模块：{module}")
    result = svc.cross_ref(entry_id, direction)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("message", "查询失败"))
    return result


@app.get("/api/link-chain/{module}/{entry_id}")
def link_chain(module: str, entry_id: int) -> dict[str, Any]:
    """构建从当前记录出发的完整数据链路。"""
    svc = service_for(module)
    if svc is None:
        raise HTTPException(status_code=404, detail=f"未知模块：{module}")
    result = svc.link_chain(entry_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("message", "链路构建失败"))
    return result


@app.get("/api/module-stats/{module}")
def module_stats(module: str) -> dict[str, Any]:
    """返回模块统计摘要（含跨模块引用计数）。"""
    svc = service_for(module)
    if svc is None:
        raise HTTPException(status_code=404, detail=f"未知模块：{module}")
    return svc.module_stats()


# --- 领域专用跨模块查询 ---


@app.get("/api/trench-grid")
def trench_grid(site_code: str = "") -> dict[str, Any]:
    """探方布局网格数据（供前端可视化）。"""
    svc = service_for("trench_layout")
    if svc is None:
        raise HTTPException(status_code=500, detail="探方服务未注册")
    return svc.generate_trench_grid(site_code)


@app.get("/api/stratum-profile")
def stratum_profile(trench_code: str = "") -> dict[str, Any]:
    """地层柱状图数据（供前端可视化）。"""
    svc = service_for("stratum_record")
    if svc is None:
        raise HTTPException(status_code=500, detail="地层服务未注册")
    return svc.stratum_profile(trench_code)


@app.get("/api/restoration-progress")
def restoration_progress() -> dict[str, Any]:
    """文物修复全局进度（供前端进度条可视化）。"""
    svc = service_for("restoration_record")
    if svc is None:
        raise HTTPException(status_code=500, detail="修复服务未注册")
    return svc.restoration_progress()


@app.get("/api/site-overview/{site_id}")
def site_complete_overview(site_id: int) -> dict[str, Any]:
    svc = service_for("site_register")
    if svc is None:
        raise HTTPException(status_code=500, detail="遗址服务未注册")
    return svc.site_complete_overview(site_id)


@app.get("/api/trench-overview/{trench_id}")
def trench_strata_overview(trench_id: int) -> dict[str, Any]:
    svc = service_for("trench_layout")
    if svc is None:
        raise HTTPException(status_code=500, detail="探方服务未注册")
    return svc.trench_strata_overview(trench_id)


@app.get("/api/artifact-lifecycle/{artifact_id}")
def artifact_lifecycle(artifact_id: int) -> dict[str, Any]:
    svc = service_for("artifact_register")
    if svc is None:
        raise HTTPException(status_code=500, detail="遗物服务未注册")
    return svc.artifact_lifecycle(artifact_id)


@app.get("/api/feature-media/{feature_id}")
def feature_media_overview(feature_id: int) -> dict[str, Any]:
    svc = service_for("feature_record")
    if svc is None:
        raise HTTPException(status_code=500, detail="遗迹服务未注册")
    return svc.feature_media_overview(feature_id)


@app.get("/api/sample-dating/{sample_id}")
def sample_dating_pipeline(sample_id: int) -> dict[str, Any]:
    svc = service_for("soil_sample_tag")
    if svc is None:
        raise HTTPException(status_code=500, detail="土样服务未注册")
    return svc.sample_dating_pipeline(sample_id)


@app.get("/api/survey-binding/{survey_id}")
def survey_coordinate_binding(survey_id: int) -> dict[str, Any]:
    svc = service_for("survey_mapping")
    if svc is None:
        raise HTTPException(status_code=500, detail="测绘服务未注册")
    return svc.survey_coordinate_binding(survey_id)


@app.get("/api/journal-export")
def journal_report_export(trench_code: str = "") -> dict[str, Any]:
    svc = service_for("daily_journal")
    if svc is None:
        raise HTTPException(status_code=500, detail="日志服务未注册")
    return svc.journal_report_export(trench_code)


@app.get("/api/report-aggregation/{report_id}")
def report_aggregation(report_id: int) -> dict[str, Any]:
    svc = service_for("field_report")
    if svc is None:
        raise HTTPException(status_code=500, detail="报告服务未注册")
    return svc.report_aggregation(report_id)


@app.get("/api/env-alerts")
def env_alert_summary() -> dict[str, Any]:
    svc = service_for("conservation_env")
    if svc is None:
        raise HTTPException(status_code=500, detail="环境服务未注册")
    return svc.env_alert_summary()


@app.get("/api/paper-materials/{paper_id}")
def paper_research_materials(paper_id: int) -> dict[str, Any]:
    svc = service_for("academic_paper")
    if svc is None:
        raise HTTPException(status_code=500, detail="论文服务未注册")
    return svc.paper_research_materials(paper_id)


@app.get("/api/team-contribution/{team_id}")
def team_contribution_map(team_id: int) -> dict[str, Any]:
    svc = service_for("cooperation_team")
    if svc is None:
        raise HTTPException(status_code=500, detail="团队服务未注册")
    return svc.team_contribution_map(team_id)


@app.get("/api/outreach-sources/{outreach_id}")
def outreach_material_sources(outreach_id: int) -> dict[str, Any]:
    svc = service_for("public_outreach")
    if svc is None:
        raise HTTPException(status_code=500, detail="传播服务未注册")
    return svc.outreach_material_sources(outreach_id)


@app.get("/api/ceramic-matrix")
def typology_matrix() -> dict[str, Any]:
    svc = service_for("ceramic_typology")
    if svc is None:
        raise HTTPException(status_code=500, detail="陶器服务未注册")
    return svc.typology_matrix()


@app.get("/api/dating-summary")
def dating_summary() -> dict[str, Any]:
    svc = service_for("dating_test")
    if svc is None:
        raise HTTPException(status_code=500, detail="测年服务未注册")
    return svc.dating_summary()


# --- 层序复核与探方完挖验收 ---


def _stratum_service():
    svc = service_for("stratum_record")
    if svc is None:
        raise HTTPException(status_code=500, detail="地层服务未注册")
    return svc


@app.post("/api/stratum-batch-review")
def stratum_batch_review(payload: BatchReviewPayload) -> dict[str, Any]:
    """批量复核：同一探方同一壁面层组的多条地层联合成一张层序复核单。"""
    return _stratum_service().batch_review(
        trench_code=payload.trench_code.strip(),
        wall_group=payload.wall_group.strip(),
        layer_ids=payload.layer_ids,
        survey_set=payload.survey_set.strip(),
        reviewer=payload.reviewer.strip(),
        review_date=payload.review_date.strip(),
    )


@app.get("/api/stratum-review-sheets")
def stratum_review_sheets(trench_code: str = "") -> dict[str, Any]:
    """层序复核单查询（单内层清单保留复核时的测深与人员快照）。"""
    return _stratum_service().review_sheets(trench_code)


@app.post("/api/stratum-depth-correction")
def stratum_depth_correction(payload: DepthCorrectionPayload) -> dict[str, Any]:
    """登记测深更正：补测读数另有来源，不抹掉原复核的测深和人员。"""
    return _stratum_service().submit_depth_correction(
        trench_code=payload.trench_code.strip(),
        layer_id=payload.layer_id,
        corrected_depth=payload.corrected_depth.strip(),
        source=payload.source.strip(),
        surveyor=payload.surveyor.strip(),
        corrector=payload.corrector.strip(),
        verifier=payload.verifier.strip(),
        affects_shared_line=payload.affects_shared_line,
        shared_line=payload.shared_line.strip(),
        correction_date=payload.correction_date.strip(),
    )


@app.post("/api/stratum-depth-correction/{correction_id}/verify")
def stratum_depth_correction_verify(
    correction_id: int, payload: VerifyCorrectionPayload
) -> dict[str, Any]:
    """核清测深更正：须由更正单指定的核对人办理。"""
    return _stratum_service().verify_depth_correction(
        correction_id, payload.verifier.strip(), payload.verify_date.strip())


@app.get("/api/trench-acceptance/application")
def trench_acceptance_application(trench_code: str) -> dict[str, Any]:
    """查看探方完挖验收申请及其关联的层序复核单、测深更正。"""
    return acceptance_service.application(trench_code)


@app.get("/api/trench-acceptance/eligibility")
def trench_acceptance_eligibility(trench_code: str) -> dict[str, Any]:
    """核对办理资格：分段可签哪些层组、能否整张送签、采用哪套测点、各由谁核。"""
    return acceptance_service.eligibility(trench_code)


@app.post("/api/trench-acceptance/sign")
def trench_acceptance_sign(payload: AcceptanceSignPayload) -> dict[str, Any]:
    """办理签署：scope=segment 签一个壁面层组，scope=whole 整张送签。"""
    return acceptance_service.sign(
        trench_code=payload.trench_code.strip(),
        scope=payload.scope.strip(),
        signer=payload.signer.strip(),
        wall_group=payload.wall_group.strip(),
        sign_date=payload.sign_date.strip(),
    )


# 资源路由含 /api/{module}，必须放在固定路径之后注册，
# 否则固定路径会被动态路径抢先匹配。
for module in ROUTERS:
    app.include_router(module.router)
