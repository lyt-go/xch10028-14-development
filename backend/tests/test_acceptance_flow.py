#!/usr/bin/env python3
"""层序复核与探方完挖验收的端到端剧本测试。

场景：TREN-8021 东、西壁同在一张未结案的完挖验收申请 ACC-8021 里。
西壁两层原测点已核实；东壁第 3 层补报基准更正 DC-8021-01，影响共绘高程线。
剧本：批量复核 -> 资格核对 -> 西壁分段签署 -> 东壁更正核清 -> 同一张申请继续办 ->
东壁签署结案；另以 TREN-8023 验证整组送签与补测不抹掉原复核数据。

用法：python3 tests/test_acceptance_flow.py
（脚本自带临时数据库并启动一次 uvicorn，结束后清理。）
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 8123
BASE = f"http://127.0.0.1:{PORT}"

failures: list[str] = []
checks = 0


def req(method: str, path: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    url = BASE + urllib.parse.quote(path, safe="/?=&")
    request = urllib.request.Request(
        url, data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        body = exc.read()
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            return {"ok": False, "message": body.decode(errors="replace")}


def check(name: str, cond: bool, detail: str = "") -> None:
    global checks
    checks += 1
    mark = "PASS" if cond else "FAIL"
    line = f"[{mark}] {name}"
    if not cond:
        failures.append(name)
        if detail:
            line += f" -- {detail}"
    print(line)


def main() -> int:
    python = os.path.join(BACKEND, ".venv", "bin", "python")
    if not os.path.exists(python):
        python = sys.executable
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "WORKBENCH_DB": os.path.join(tmp, "test.sqlite3")}
        server = subprocess.Popen(
            [python, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
            cwd=BACKEND, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            for _ in range(60):
                try:
                    if req("GET", "/api/health").get("ok"):
                        break
                except urllib.error.URLError:
                    time.sleep(0.5)
            else:
                print("服务启动失败")
                return 1
            run_scenario()
        finally:
            server.terminate()
            server.wait(timeout=10)
    print(f"\n共 {checks} 项断言，失败 {len(failures)} 项")
    return 1 if failures else 0


def run_scenario() -> None:
    # --- A. 批量复核的边界与高程依据 ---
    r = req("POST", "/api/stratum-batch-review", {
        "trench_code": "TREN-8021", "wall_group": "西壁",
        "layer_ids": [22, 24], "survey_set": "SVY-8021-W", "reviewer": "技师小周"})
    check("邻探方同层编号不能并入本探方复核单",
          not r.get("ok") and "邻探方" in r.get("message", ""), r.get("message", ""))

    r = req("POST", "/api/stratum-batch-review", {
        "trench_code": "TREN-8021", "wall_group": "西壁",
        "layer_ids": [22, 21], "survey_set": "SVY-8021-W", "reviewer": "技师小周"})
    check("东壁层不能并入西壁层组复核单",
          not r.get("ok") and "不属于西壁层组" in r.get("message", ""), r.get("message", ""))

    r = req("POST", "/api/stratum-batch-review", {
        "trench_code": "TREN-8021", "wall_group": "西壁",
        "layer_ids": [22, 23], "survey_set": "SVY-8021-E", "reviewer": "技师小周"})
    check("同一套层序须用同一次高程依据，测点套不一致被拒",
          not r.get("ok") and "同一次高程依据" in r.get("message", ""), r.get("message", ""))

    r = req("POST", "/api/stratum-batch-review", {
        "trench_code": "TREN-8021", "wall_group": "西壁",
        "layer_ids": [22, 23], "survey_set": "SVY-8021-W", "reviewer": "技师小周"})
    sheet_w = r.get("sheet", {})
    check("西壁批量复核生成层序复核单", r.get("ok") and sheet_w.get("复核单号") == "RS-8021-01",
          r.get("message", ""))
    check("复核单区分层组并记录高程依据",
          sheet_w.get("壁面层组") == "西壁" and sheet_w.get("高程依据") == "SVY-8021-W"
          and sheet_w.get("层数") == 2)
    check("复核单关联到未结案的完挖验收申请", r.get("linked_application") == "ACC-8021")

    layer = req("GET", "/api/stratum_record/22")
    check("西壁层已复核并登记复核单号",
          layer.get("status") == "已复核" and layer.get("复核单号") == "RS-8021-01")
    check("复核后原测深与测点核对人保留",
          layer.get("测深读数") == "0.95m" and layer.get("测点核对人") == "测绘员钱工")

    r = req("POST", "/api/stratum-batch-review", {
        "trench_code": "TREN-8021", "wall_group": "东壁",
        "layer_ids": [19, 20, 21], "survey_set": "SVY-8021-E", "reviewer": "技师小周"})
    check("东壁批量复核生成层序复核单", r.get("ok") and r.get("sheet", {}).get("复核单号") == "RS-8021-02",
          r.get("message", ""))

    # --- B. 资格核对：西壁可先签，东壁待核清 ---
    r = req("GET", "/api/trench-acceptance/eligibility?trench_code=TREN-8021")
    qual = r.get("办理资格", {})
    groups = {g["层组"]: g for g in r.get("层组", [])}
    check("西壁可先行分段签署", qual.get("分段可签") == ["西壁"], json.dumps(qual, ensure_ascii=False))
    check("东壁更正未核清，整组暂不能送签", qual.get("整组可签") is False)
    check("东壁待核清更正是 DC-8021-01",
          groups.get("东壁", {}).get("待核清更正") == ["DC-8021-01"])
    check("东壁由测量负责人孙工核",
          groups.get("东壁", {}).get("更正核对人") == ["测量负责人孙工"])
    check("旧读数归原测点核对人核",
          groups.get("西壁", {}).get("旧读数核对人") == ["测绘员钱工"]
          and groups.get("东壁", {}).get("旧读数核对人") == ["测绘员赵工"])
    check("验收接口能交代各壁采用的测点套",
          r.get("测点交代") == {"东壁": "SVY-8021-E", "西壁": "SVY-8021-W"})

    # --- C. 分段签署：东壁被拦，西壁先签，申请不结案 ---
    r = req("POST", "/api/trench-acceptance/sign", {
        "trench_code": "TREN-8021", "scope": "segment",
        "wall_group": "东壁", "signer": "领班老王"})
    check("东壁更正未核清不能直接完挖签署",
          not r.get("ok") and "DC-8021-01" in r.get("message", ""), r.get("message", ""))

    r = req("POST", "/api/trench-acceptance/sign", {
        "trench_code": "TREN-8021", "scope": "segment",
        "wall_group": "西壁", "signer": "领班老王"})
    app = r.get("application", {})
    west = next((g for g in app.get("层组清单", []) if g["层组"] == "西壁"), {})
    check("西壁分段签署成功", r.get("ok") and not r.get("closed"), r.get("message", ""))
    check("西壁签署记录采用测点套",
          west.get("签署状态") == "已签" and west.get("采用测点") == "SVY-8021-W")
    check("原申请未结案，可继续办理", app.get("status") == "分段签署中")
    trench = req("GET", "/api/trench_layout?探方编号=TREN-8021").get("items", [{}])[0]
    check("探方尚未完挖", trench.get("status") == "发掘中")

    r = req("POST", "/api/trench-acceptance/sign", {
        "trench_code": "TREN-8021", "scope": "segment",
        "wall_group": "西壁", "signer": "领班老王"})
    check("已签层组不能重复签", not r.get("ok") and "已签署" in r.get("message", ""))

    # --- D. 东壁更正共绘线：补测核清 ---
    r = req("POST", "/api/stratum-depth-correction/1/verify", {"verifier": "技师小周"})
    check("更正须由指定核对人核清",
          not r.get("ok") and "测量负责人孙工" in r.get("message", ""), r.get("message", ""))

    r = req("POST", "/api/stratum-depth-correction/1/verify", {"verifier": "测量负责人孙工"})
    check("东壁基准更正核清", r.get("ok"), r.get("message", ""))
    layer = req("GET", "/api/stratum_record/21")
    check("核清后东壁第3层测点恢复已核实", layer.get("测点核实结果") == "已核实")
    check("补测不抹掉原测深与人员",
          layer.get("测深读数") == "1.85m" and layer.get("测点核对人") == "测绘员赵工"
          and layer.get("补测读数") == "1.79m" and layer.get("补测来源") == "BM-7水准点复测")

    # --- E. 同一张申请继续办，东壁签署后结案 ---
    r = req("GET", "/api/trench-acceptance/eligibility?trench_code=TREN-8021")
    check("核清后东壁可签", r.get("办理资格", {}).get("分段可签") == ["东壁"])

    r = req("POST", "/api/trench-acceptance/sign", {
        "trench_code": "TREN-8021", "scope": "segment",
        "wall_group": "东壁", "signer": "领班老王"})
    app = r.get("application", {})
    check("东壁签署后申请结案", r.get("ok") and r.get("closed") and app.get("status") == "已结案",
          r.get("message", ""))
    trench = req("GET", "/api/trench_layout?探方编号=TREN-8021").get("items", [{}])[0]
    check("探方完挖转入已发掘", trench.get("status") == "已发掘")

    r = req("POST", "/api/trench-acceptance/sign", {
        "trench_code": "TREN-8021", "scope": "whole", "signer": "领班老王"})
    check("已结案申请不能继续办理", not r.get("ok") and "已结案" in r.get("message", ""))

    # --- F. TREN-8023：整组送签 + 补测保护原复核数据 ---
    req("POST", "/api/stratum-batch-review", {
        "trench_code": "TREN-8023", "wall_group": "东壁",
        "layer_ids": [25, 26], "survey_set": "SVY-8023-E", "reviewer": "技师小周"})
    req("POST", "/api/stratum-batch-review", {
        "trench_code": "TREN-8023", "wall_group": "西壁",
        "layer_ids": [27, 28], "survey_set": "SVY-8023-W", "reviewer": "技师小周"})

    r = req("POST", "/api/stratum-depth-correction", {
        "trench_code": "TREN-8023", "layer_id": 27, "corrected_depth": "0.90m",
        "source": "BM-3水准点复测", "surveyor": "测绘员钱工",
        "verifier": "测量负责人孙工", "affects_shared_line": True, "shared_line": "LINE-8023-A"})
    correction = r.get("correction", {})
    check("补测登记测深更正并关联共绘线",
          r.get("ok") and correction.get("更正单号") == "DC-8023-01"
          and correction.get("影响共绘线") == "LINE-8023-A", r.get("message", ""))

    layer = req("GET", "/api/stratum_record/27")
    check("补测不抹掉西壁原复核的测深和人员",
          layer.get("测深读数") == "0.92m" and layer.get("测点核对人") == "测绘员钱工"
          and layer.get("复核单号") == "RS-8023-02")
    check("新测读数另有来源",
          layer.get("补测读数") == "0.90m" and layer.get("补测来源") == "BM-3水准点复测"
          and layer.get("测点核实结果") == "待核实")
    sheets = req("GET", "/api/stratum-review-sheets?trench_code=TREN-8023").get("sheets", [])
    west_sheet = next((s for s in sheets if s.get("壁面层组") == "西壁"), {})
    w1 = next((l for l in west_sheet.get("层清单", []) if l.get("层位编号") == "STRA-8023-W1"), {})
    check("复核单快照保留原测深与核对人",
          w1.get("测深读数") == "0.92m" and w1.get("测点核对人") == "测绘员钱工")

    r = req("GET", "/api/trench-acceptance/eligibility?trench_code=TREN-8023")
    qual = r.get("办理资格", {})
    check("补测未核清时整组不能送签、东壁可分段",
          qual.get("整组可签") is False and qual.get("分段可签") == ["东壁"],
          json.dumps(qual, ensure_ascii=False))

    r = req("POST", "/api/trench-acceptance/sign", {
        "trench_code": "TREN-8023", "scope": "whole", "signer": "领班老王"})
    check("整组送签被未核清更正拦截",
          not r.get("ok") and "DC-8023-01" in r.get("message", ""), r.get("message", ""))

    r = req("POST", f"/api/stratum-depth-correction/{correction.get('id')}/verify",
            {"verifier": "测量负责人孙工"})
    check("8023 补测更正核清", r.get("ok"), r.get("message", ""))

    r = req("POST", "/api/trench-acceptance/sign", {
        "trench_code": "TREN-8023", "scope": "whole", "signer": "领班老王"})
    check("两个壁面同时提交形成整组资格并结案",
          r.get("ok") and r.get("closed"), r.get("message", ""))
    check("整组签署交代各壁采用的测点套",
          r.get("采用测点") == {"东壁": "SVY-8023-E", "西壁": "SVY-8023-W"})
    trench = req("GET", "/api/trench_layout?探方编号=TREN-8023").get("items", [{}])[0]
    check("8023 探方完挖转入已发掘", trench.get("status") == "已发掘")

    # --- G. 内部单据仓不进入业务模块概览 ---
    overview = req("GET", "/api/overview")
    names = [m["name"] for m in overview.get("modules", [])]
    check("概览仍只统计18个业务模块",
          len(names) == 18
          and not {"strata_review_sheet", "depth_correction", "trench_acceptance"} & set(names),
          ",".join(names))


if __name__ == "__main__":
    sys.exit(main())
