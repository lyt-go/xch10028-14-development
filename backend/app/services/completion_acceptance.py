"""探方完挖验收 -- 层序复核单、测深更正与完挖验收申请的联合办理。

地层记录模块的批量复核产出层序复核单（以实际探方+壁面层组为边界），
完挖验收申请依据复核单与测深更正的核清情况，形成分段或整组的办理资格。
三个单据仓不作为独立业务模块注册，仅由地层记录与完挖验收服务读写。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.store import store

# 内部单据仓（不参与概览统计，见 app.store.INTERNAL_STORES）
REVIEW_SHEET_STORE = "strata_review_sheet"   # 层序复核单
DEPTH_CORRECTION_STORE = "depth_correction"  # 测深更正单
ACCEPTANCE_STORE = "trench_acceptance"       # 完挖验收申请

SIGN_SIGNED = "已签"
SIGN_PENDING = "待签"
APP_CLOSED = "已结案"
CORRECTION_PENDING = "待核清"
CORRECTION_VERIFIED = "已核清"


def _today() -> str:
    return date.today().isoformat()


def layers_of(trench_code: str, wall_group: str = "") -> list[dict[str, Any]]:
    """复核边界：只取实际探方（可选壁面层组）的地层记录。

    邻探方即使层位编号相同也不在此列，不能替本探方任何一层结案。
    """
    rows = [r for r in store.rows("stratum_record")
            if str(r.get("所属探方", "")) == trench_code]
    if wall_group:
        rows = [r for r in rows if str(r.get("壁面层组", "")) == wall_group]
    return rows


def latest_sheet(trench_code: str, wall_group: str) -> dict[str, Any] | None:
    """该探方该壁面层组最近一张层序复核单。"""
    sheets = [r for r in store.rows(REVIEW_SHEET_STORE)
              if r.get("所属探方") == trench_code and r.get("壁面层组") == wall_group]
    return sheets[-1] if sheets else None


def find_application(trench_code: str) -> dict[str, Any] | None:
    """该探方最近一张完挖验收申请（含已结案）。"""
    apps = [r for r in store.rows(ACCEPTANCE_STORE) if r.get("所属探方") == trench_code]
    return apps[-1] if apps else None


def open_application(trench_code: str) -> dict[str, Any] | None:
    """该探方尚未结案的完挖验收申请。"""
    app = find_application(trench_code)
    if app and app.get("status") != APP_CLOSED:
        return app
    return None


def pending_corrections(trench_code: str, wall_group: str = "") -> list[dict[str, Any]]:
    """该探方（可选层组）尚未核清的测深更正。"""
    rows = [r for r in store.rows(DEPTH_CORRECTION_STORE)
            if r.get("所属探方") == trench_code and r.get("核实状态") == CORRECTION_PENDING]
    if wall_group:
        rows = [r for r in rows if r.get("壁面层组") == wall_group]
    return rows


def assess_group(trench_code: str, group: dict[str, Any]) -> dict[str, Any]:
    """评估申请中一个层组的签署资格、采用测点与核对责任。"""
    name = group.get("层组", "")
    layers = layers_of(trench_code, name)
    sheet = latest_sheet(trench_code, name)
    reasons: list[str] = []
    if not layers:
        reasons.append("本探方该壁面没有地层记录")
    if sheet is None:
        reasons.append("缺少层序复核单，请先批量复核")
    unverified = [layer for layer in layers if layer.get("测点核实结果") != "已核实"]
    if unverified:
        codes = "、".join(str(layer.get("层位编号", "")) for layer in unverified)
        reasons.append(f"测点未核实：{codes}")
    corrections = pending_corrections(trench_code, name)
    for correction in corrections:
        line = correction.get("影响共绘线") or ""
        who = correction.get("指定核对人") or "测量负责人"
        line_note = f"，影响共绘高程线{line}" if line else ""
        reasons.append(f"测深更正{correction.get('更正单号')}{line_note}待{who}核清")
    signed = group.get("签署状态") == SIGN_SIGNED
    return {
        "层组": name,
        "签署状态": group.get("签署状态", SIGN_PENDING),
        "复核单号": sheet.get("复核单号") if sheet else "",
        "登记测点套号": group.get("测点套号", ""),
        "采用测点": (sheet.get("高程依据") if sheet else "") or group.get("测点套号", ""),
        "层数": len(layers),
        "待核清更正": [c.get("更正单号") for c in corrections],
        "更正核对人": sorted({c.get("指定核对人") for c in corrections if c.get("指定核对人")}),
        "旧读数核对人": sorted({layer.get("测点核对人") for layer in layers if layer.get("测点核对人")}),
        "可签": not reasons and not signed,
        "原因": reasons,
    }


class CompletionAcceptanceService:
    """完挖验收申请：资格核对与分段/整组签署。"""

    def application(self, trench_code: str) -> dict[str, Any]:
        """查看申请及其关联的层序复核单、测深更正。"""
        app = find_application(trench_code)
        if app is None:
            return {"ok": False, "message": f"探方 {trench_code} 没有完挖验收申请"}
        sheets = [r for r in store.rows(REVIEW_SHEET_STORE) if r.get("所属探方") == trench_code]
        corrections = [r for r in store.rows(DEPTH_CORRECTION_STORE) if r.get("所属探方") == trench_code]
        return {
            "ok": True,
            "application": app,
            "review_sheets": sheets,
            "depth_corrections": corrections,
        }

    def eligibility(self, trench_code: str) -> dict[str, Any]:
        """核对办理资格：分段可签哪些层组、能否整张送签、各由谁核。"""
        app = find_application(trench_code)
        if app is None:
            return {"ok": False, "message": f"探方 {trench_code} 没有完挖验收申请"}
        groups = [assess_group(trench_code, g) for g in app.get("层组清单", [])]
        closed = app.get("status") == APP_CLOSED
        segment_ready = [g["层组"] for g in groups if g["可签"]]
        whole_ready = (
            not closed
            and bool(groups)
            and all(g["可签"] or g["签署状态"] == SIGN_SIGNED for g in groups)
            and any(g["签署状态"] != SIGN_SIGNED for g in groups)
        )
        if closed:
            conclusion = "申请已结案，各壁签署齐全"
        elif whole_ready:
            conclusion = "各层组资格齐备，可整张送签，也可分段签署"
        elif segment_ready:
            names = "、".join(segment_ready)
            conclusion = f"{names}证据独立，可先行分段签署，不必等整张剖面查完；其余层组待核清后再办"
        else:
            conclusion = "各层组均待核清，暂不能签署"
        return {
            "ok": True,
            "探方": trench_code,
            "申请单号": app.get("申请单号"),
            "申请状态": app.get("status"),
            "授权签署方式": app.get("授权签署方式", ""),
            "层组": groups,
            "办理资格": {
                "分段可签": segment_ready,
                "整组可签": whole_ready,
                "结论": conclusion,
            },
            "测点交代": {g["层组"]: g["采用测点"] for g in groups},
            "核对责任": {
                "待核层组": {g["层组"]: g["更正核对人"] for g in groups if g["待核清更正"]},
                "旧读数核对人": {g["层组"]: g["旧读数核对人"] for g in groups},
            },
        }

    def sign(self, *, trench_code: str, scope: str, signer: str,
             wall_group: str = "", sign_date: str = "") -> dict[str, Any]:
        """办理签署：scope=segment 签一个壁面层组，scope=whole 整张送签。

        签署后若各壁齐全则申请结案，探方转入已发掘；未齐全则申请保持未结案，
        可用同一张申请继续办理。
        """
        app = find_application(trench_code)
        if app is None:
            return {"ok": False, "message": f"探方 {trench_code} 没有完挖验收申请"}
        if app.get("status") == APP_CLOSED:
            return {"ok": False, "message": f"申请{app.get('申请单号')}已结案，不能继续办理"}
        if not signer:
            return {"ok": False, "message": "缺少签署人"}
        auth = str(app.get("授权签署方式", ""))
        if scope == "segment" and "分段" not in auth:
            return {"ok": False, "message": f"申请{app.get('申请单号')}未授权分段签署"}
        if scope == "whole" and "整组" not in auth:
            return {"ok": False, "message": f"申请{app.get('申请单号')}未授权整张送签"}
        if scope not in ("segment", "whole"):
            return {"ok": False, "message": "scope 只能是 segment（分段）或 whole（整组）"}

        assessments = {g.get("层组", ""): assess_group(trench_code, g)
                       for g in app.get("层组清单", [])}
        if scope == "segment":
            if not wall_group:
                return {"ok": False, "message": "分段签署需指定壁面层组"}
            if wall_group not in assessments:
                return {"ok": False, "message": f"申请中不存在层组「{wall_group}」"}
            assessment = assessments[wall_group]
            if assessment["签署状态"] == SIGN_SIGNED:
                return {"ok": False, "message": f"{wall_group}已签署，不能重复签"}
            if not assessment["可签"]:
                return {"ok": False,
                        "message": f"{wall_group}暂不能签署：{'；'.join(assessment['原因'])}",
                        "assessment": assessment}
            targets = [wall_group]
        else:
            not_ready = [a for a in assessments.values()
                         if not a["可签"] and a["签署状态"] != SIGN_SIGNED]
            if not_ready:
                detail = "；".join(f"{a['层组']}：{'、'.join(a['原因'])}" for a in not_ready)
                return {"ok": False, "message": f"暂不能整张送签：{detail}"}
            targets = [name for name, a in assessments.items() if a["签署状态"] != SIGN_SIGNED]
            if not targets:
                return {"ok": False, "message": "没有待签层组"}

        sign_date = sign_date or _today()
        used_points = {name: assessments[name]["采用测点"] for name in targets}
        closed = False
        with store.edit(ACCEPTANCE_STORE):
            current = next(r for r in store.rows(ACCEPTANCE_STORE)
                           if r.get("申请单号") == app.get("申请单号"))
            for group in current.get("层组清单", []):
                if group.get("层组") in targets:
                    group["签署状态"] = SIGN_SIGNED
                    group["签署人"] = signer
                    group["签署日期"] = sign_date
                    group["采用测点"] = used_points[group["层组"]]
            if all(g.get("签署状态") == SIGN_SIGNED for g in current.get("层组清单", [])):
                current["status"] = APP_CLOSED
                current["结案日期"] = sign_date
                current["pending"] = False
                closed = True
            else:
                current["status"] = "分段签署中"
        if closed:
            with store.edit("trench_layout"):
                trench = next((t for t in store.rows("trench_layout")
                               if t.get("探方编号") == trench_code), None)
                if trench is not None:
                    trench["status"] = "已发掘"
                    trench["pending"] = False
        names = "、".join(targets)
        point_note = "、".join(f"{k}采用{v}" for k, v in used_points.items())
        message = f"{names}已签署（{point_note}）"
        message += "，探方完挖验收结案" if closed else "，申请未结案，可继续办理其余层组"
        return {
            "ok": True,
            "message": message,
            "closed": closed,
            "采用测点": used_points,
            "application": find_application(trench_code),
        }


acceptance_service = CompletionAcceptanceService()
