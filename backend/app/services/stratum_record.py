"""地层记录 -- 探方内各层位的地层描述。上游依赖探方布设，下游供遗物登记和土样采集引用。

批量复核把同一探方同一壁面层组的多条地层联合成一张层序复核单，
供探方完挖验收形成分段或整组的办理资格；测深更正登记补测读数，
不抹掉原复核的测深和人员。
"""
from __future__ import annotations
from datetime import date
from typing import Any
from app.services.base import BaseModuleService
from app.services.completion_acceptance import (
    ACCEPTANCE_STORE,
    CORRECTION_PENDING,
    CORRECTION_VERIFIED,
    DEPTH_CORRECTION_STORE,
    REVIEW_SHEET_STORE,
    open_application,
)
from app.store import store


class StratumRecordService(BaseModuleService):
    MODULE = "stratum_record"
    ENTITY = "地层档案"
    LIST_FIELDS = ["所属探方", "层位编号", "土层描述", "包含物特征", "土质土色", "层厚数据", "记录人", "备注说明"]
    REQUIRED_FIELDS = ["所属探方", "层位编号", "土层描述"]
    STATUS_ORDER = ["待记录", "已记录", "已复核", "需补充"]
    ACTION_RULES = {"确认层位": "已记录", "提交复核": "已复核", "补充信息": "需补充"}
    NEGATIVE_ACTIONS = []
    LINK_FIELD = "所属探方"
    LINK_TARGET = "trench_layout"
    LINK_TARGET_FIELD = "探方编号"
    CROSS_CHECK = [
        {"actions": ["确认层位", "提交复核"], "module": "trench_layout",
         "link_field": "所属探方", "target_field": "探方编号",
         "require_statuses": ["已布设", "发掘中"], "require_exists": True},
    ]

    def batch_review(self, *, trench_code: str, wall_group: str,
                     layer_ids: list[int], survey_set: str, reviewer: str,
                     review_date: str = "") -> dict[str, Any]:
        """批量复核：把同一探方同一壁面层组的多条地层联合成一张层序复核单。

        复核以实际探方和壁面为边界，邻探方的同层编号不能替其中一层结案；
        同一套有上下依赖的层序使用同一次高程依据（同一测点套号）。
        """
        if not trench_code or not wall_group:
            return {"ok": False, "message": "批量复核需指定探方与壁面层组"}
        if not layer_ids:
            return {"ok": False, "message": "批量复核至少选择一条地层记录"}
        if not survey_set:
            return {"ok": False, "message": "同一套层序验收须使用同一次高程依据，请指定测点套号"}
        if not reviewer:
            return {"ok": False, "message": "缺少复核人"}
        layers = []
        for layer_id in layer_ids:
            row = store.find(self.MODULE, layer_id)
            if row is None:
                return {"ok": False, "message": f"地层记录 {layer_id} 不存在或已归档"}
            if str(row.get("所属探方", "")) != trench_code:
                return {"ok": False,
                        "message": (f"地层{row.get('层位编号')}属于{row.get('所属探方')}，复核以实际探方和壁面为边界，"
                                    f"邻探方的同层编号不能替本探方任何一层结案")}
            if str(row.get("壁面层组", "")) != wall_group:
                return {"ok": False,
                        "message": f"地层{row.get('层位编号')}不属于{wall_group}层组，不能并入本张层序复核单"}
            if row.get("status") != "已记录":
                return {"ok": False,
                        "message": f"地层{row.get('层位编号')}状态为{row.get('status')}，需先确认层位再批量复核"}
            existing_set = str(row.get("测点套号", ""))
            if existing_set and existing_set != survey_set:
                return {"ok": False,
                        "message": (f"地层{row.get('层位编号')}采用测点套{existing_set}，"
                                    f"同一套层序验收须使用同一次高程依据")}
            layers.append(row)
        review_date = review_date or date.today().isoformat()
        app = open_application(trench_code)
        linked_no = ""
        if app and any(g.get("层组") == wall_group for g in app.get("层组清单", [])):
            linked_no = app.get("申请单号", "")
        seq = sum(1 for r in store.rows(REVIEW_SHEET_STORE)
                  if r.get("所属探方") == trench_code) + 1
        sheet_no = f"RS-{trench_code.split('-')[-1]}-{seq:02d}"
        sheet = {
            "复核单号": sheet_no,
            "所属探方": trench_code,
            "壁面层组": wall_group,
            "高程依据": survey_set,
            "复核人": reviewer,
            "复核日期": review_date,
            "层数": len(layers),
            "层清单": [
                {
                    "id": layer["id"],
                    "层位编号": layer.get("层位编号", ""),
                    "测深读数": layer.get("测深读数", ""),
                    "测点核对人": layer.get("测点核对人", ""),
                    "测点核实结果": layer.get("测点核实结果", ""),
                }
                for layer in layers
            ],
            "关联申请单号": linked_no,
            "status": "已复核",
            "pending": False,
            "abnormal": False,
        }
        with store.edit(REVIEW_SHEET_STORE):
            sheets = store.rows(REVIEW_SHEET_STORE)
            sheet["id"] = max((int(s.get("id", 0)) for s in sheets), default=0) + 1
            sheets.append(sheet)
        with store.edit(self.MODULE):
            for layer in layers:
                row = store.find(self.MODULE, layer["id"])
                row["status"] = "已复核"
                row["pending"] = False
                row["复核单号"] = sheet_no
                row["测点套号"] = survey_set
        if linked_no:
            with store.edit(ACCEPTANCE_STORE):
                current = next(r for r in store.rows(ACCEPTANCE_STORE)
                               if r.get("申请单号") == linked_no)
                for group in current.get("层组清单", []):
                    if group.get("层组") == wall_group:
                        group["复核单号"] = sheet_no
                current.setdefault("关联复核单", [])
                if sheet_no not in current["关联复核单"]:
                    current["关联复核单"].append(sheet_no)
        message = f"层序复核单{sheet_no}已生成（{wall_group}共{len(layers)}层，高程依据{survey_set}）"
        if linked_no:
            message += f"，已关联完挖验收申请{linked_no}"
        return {"ok": True, "message": message, "sheet": sheet,
                "linked_application": linked_no}

    def review_sheets(self, trench_code: str = "") -> dict[str, Any]:
        """层序复核单查询：按探方过滤，单内层清单保留复核时的测深与人员快照。"""
        sheets = store.rows(REVIEW_SHEET_STORE)
        if trench_code:
            sheets = [s for s in sheets if s.get("所属探方") == trench_code]
        return {"ok": True, "sheets": sheets, "count": len(sheets)}

    def submit_depth_correction(self, *, trench_code: str, layer_id: int,
                                corrected_depth: str, source: str, surveyor: str,
                                corrector: str = "", verifier: str = "",
                                affects_shared_line: bool = False,
                                shared_line: str = "",
                                correction_date: str = "") -> dict[str, Any]:
        """登记测深更正：补测读数另有来源，不抹掉原复核的测深和人员。

        更正影响共绘高程线时，该层组在核清前不能签署完挖验收。
        """
        layer = store.find(self.MODULE, layer_id)
        if layer is None:
            return {"ok": False, "message": f"地层记录 {layer_id} 不存在或已归档"}
        if str(layer.get("所属探方", "")) != trench_code:
            return {"ok": False,
                    "message": f"地层{layer.get('层位编号')}不属于探方{trench_code}，不能登记更正"}
        if not corrected_depth or not source or not surveyor:
            return {"ok": False, "message": "补测读数、补测来源、补测人均为必填"}
        correction_date = correction_date or date.today().isoformat()
        seq = sum(1 for r in store.rows(DEPTH_CORRECTION_STORE)
                  if r.get("所属探方") == trench_code) + 1
        correction_no = f"DC-{trench_code.split('-')[-1]}-{seq:02d}"
        correction = {
            "更正单号": correction_no,
            "所属探方": trench_code,
            "壁面层组": layer.get("壁面层组", ""),
            "层位编号": layer.get("层位编号", ""),
            "地层记录id": layer["id"],
            "原测深读数": layer.get("测深读数", ""),
            "更正读数": corrected_depth,
            "更正来源": source,
            "补测人": surveyor,
            "更正人": corrector,
            "影响共绘线": shared_line if affects_shared_line else "",
            "指定核对人": verifier,
            "核对人": "",
            "核实状态": CORRECTION_PENDING,
            "登记日期": correction_date,
            "核清日期": "",
            "status": CORRECTION_PENDING,
            "pending": True,
            "abnormal": False,
        }
        with store.edit(DEPTH_CORRECTION_STORE):
            corrections = store.rows(DEPTH_CORRECTION_STORE)
            correction["id"] = max((int(c.get("id", 0)) for c in corrections), default=0) + 1
            corrections.append(correction)
        with store.edit(self.MODULE):
            row = store.find(self.MODULE, layer_id)
            # 补测读数另有来源：只写补测字段，原测深读数与测点核对人不予抹掉
            row["补测读数"] = corrected_depth
            row["补测来源"] = source
            row["补测人"] = surveyor
            row["更正单号"] = correction_no
            row["测点核实结果"] = "待核实"
        app = open_application(trench_code)
        if app:
            with store.edit(ACCEPTANCE_STORE):
                current = next(r for r in store.rows(ACCEPTANCE_STORE)
                               if r.get("申请单号") == app.get("申请单号"))
                current.setdefault("关联更正单", [])
                if correction_no not in current["关联更正单"]:
                    current["关联更正单"].append(correction_no)
        line_note = f"，影响共绘高程线{shared_line}" if affects_shared_line and shared_line else ""
        return {"ok": True,
                "message": f"测深更正{correction_no}已登记{line_note}，待核清前该层组不能签署完挖验收",
                "correction": correction}

    def verify_depth_correction(self, correction_id: int, verifier: str,
                                verify_date: str = "") -> dict[str, Any]:
        """核清测深更正：须由更正单指定的核对人办理，核清后该层测点恢复已核实。"""
        correction = store.find(DEPTH_CORRECTION_STORE, correction_id)
        if correction is None:
            return {"ok": False, "message": f"测深更正 {correction_id} 不存在"}
        if correction.get("核实状态") != CORRECTION_PENDING:
            return {"ok": False, "message": f"测深更正{correction.get('更正单号')}已核清，不能重复办理"}
        if not verifier:
            return {"ok": False, "message": "缺少核对人"}
        expected = correction.get("指定核对人") or ""
        if expected and verifier != expected:
            return {"ok": False, "message": f"该更正应由{expected}核清"}
        verify_date = verify_date or date.today().isoformat()
        with store.edit(DEPTH_CORRECTION_STORE):
            row = store.find(DEPTH_CORRECTION_STORE, correction_id)
            row["核实状态"] = CORRECTION_VERIFIED
            row["核对人"] = verifier
            row["核清日期"] = verify_date
            row["status"] = CORRECTION_VERIFIED
            row["pending"] = False
        with store.edit(self.MODULE):
            layer = store.find(self.MODULE, correction.get("地层记录id"))
            if layer is not None:
                layer["测点核实结果"] = "已核实"
        return {"ok": True,
                "message": f"测深更正{correction.get('更正单号')}已由{verifier}核清",
                "correction": store.find(DEPTH_CORRECTION_STORE, correction_id)}

    def stratum_profile(self, trench_code: str = "") -> dict[str, Any]:
        """地层柱状图数据：按深度排序并附加包含物和土样信息。"""
        strata = store.rows(self.MODULE)
        if trench_code:
            strata = [s for s in strata if str(s.get("所属探方", "")) == trench_code]
        result = []
        for s in strata:
            stratum_code = s.get("层位编号", "")
            artifacts = [r for r in store.rows("artifact_register")
                         if str(r.get("出土层位", "")) == stratum_code]
            samples = [r for r in store.rows("soil_sample_tag")
                       if str(r.get("取样层位", "")) == stratum_code]
            result.append({
                "id": s["id"], "code": stratum_code,
                "trench": s.get("所属探方", ""),
                "description": s.get("土层描述", ""),
                "soil_color": s.get("土质土色", ""),
                "thickness": s.get("层厚数据", ""),
                "inclusions": s.get("包含物特征", ""),
                "recorder": s.get("记录人", ""),
                "status": s.get("status", ""),
                "artifact_count": len(artifacts),
                "sample_count": len(samples),
                "artifacts": [{"id": a["id"], "name": a.get("器物名称"), "type": a.get("遗物类型")} for a in artifacts[:5]],
                "samples": [{"id": sp["id"], "code": sp.get("样品编号"), "purpose": sp.get("取样目的")} for sp in samples[:3]],
            })
        return {"ok": True, "profile": result, "count": len(result)}