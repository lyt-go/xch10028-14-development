# 考古发掘资料管理系统

考古学家、发掘技师和文物修复师共同管理考古发掘探方，记录出土遗物遗存，鉴定修复后按发掘规程编制报告归档。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 遗址登记 | `site_register` | 遗址档案 | 遗址编号、遗址名称、所属年代 |
| 探方布设 | `trench_layout` | 探方档案 | 探方编号、所属遗址、边长尺寸 |
| 地层记录 | `stratum_record` | 地层档案 | 所属探方、层位编号、土层描述 |
| 遗物登记 | `artifact_register` | 遗物档案 | 遗物编号、出土地点、出土层位 |
| 遗迹记录 | `feature_record` | 遗迹档案 | 遗迹编号、所属探方、遗迹类型 |
| 摄影记录 | `photography_log` | 照片档案 | 拍摄对象、拍摄类型、拍摄角度 |
| 绘图档案 | `drawing_archive` | 绘图记录 | 绘图编号、绘图对象、绘图类型 |
| 土样采集 | `soil_sample_tag` | 土样档案 | 样品编号、取样探方、取样层位 |
| 测年鉴定 | `dating_test` | 测年记录 | 送检样品、测年方法、测年结果 |
| 文物修复 | `restoration_record` | 修复档案 | 修复对象、病害类型、修复方法 |
| 保存环境 | `conservation_env` | 环境记录 | 保存空间、温度读数、湿度读数 |
| 陶器类型学 | `ceramic_typology` | 类型记录 | 器物编号、器型类型、纹饰描述 |
| 发掘日志 | `daily_journal` | 日志档案 | 发掘日期、所属探方、工作内容 |
| 测绘记录 | `survey_mapping` | 测绘数据 | 测绘对象、测绘方法、控制点数量 |
| 田野报告 | `field_report` | 报告档案 | 报告编号、所属遗址、报告章节 |
| 学术论文 | `academic_paper` | 论文档案 | 论文标题、研究遗址、作者团队 |
| 合作团队 | `cooperation_team` | 团队档案 | 团队名称、所属机构、参与人员 |
| 公众传播 | `public_outreach` | 传播资料 | 资料名称、传播主题、目标受众 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 层序复核与探方完挖验收

同一探方的多条地层记录可联合验收：`stratum_record` 的批量复核把同一探方、
同一壁面层组的地层合成一张**层序复核单**（区分层组、记录高程依据），
供**完挖验收申请**形成分段或整组的办理资格。复核单、测深更正、验收申请
存放在内部单据仓（`strata_review_sheet` / `depth_correction` / `trench_acceptance`），
不作为业务模块出现在工作台与概览里。

| 接口 | 说明 |
| --- | --- |
| `POST /api/stratum-batch-review` | 批量复核生成层序复核单；以实际探方和壁面为边界，邻探方同层编号不能替层结案；同一套层序须用同一次高程依据（测点套号） |
| `GET /api/stratum-review-sheets?trench_code=` | 查询层序复核单，层清单保留复核时的测深与人员快照 |
| `POST /api/stratum-depth-correction` | 登记测深更正；补测读数另有来源，不抹掉原复核的测深和人员 |
| `POST /api/stratum-depth-correction/{id}/verify` | 核清更正，须由更正单指定的核对人办理 |
| `GET /api/trench-acceptance/application?trench_code=` | 查看验收申请及其关联的复核单、测深更正 |
| `GET /api/trench-acceptance/eligibility?trench_code=` | 核对办理资格：分段可签哪些层组、能否整张送签、各壁采用哪套测点、东壁与旧读数各由谁核 |
| `POST /api/trench-acceptance/sign` | 办理签署：`scope=segment` 签一个壁面层组，`scope=whole` 整张送签；各壁签齐后申请结案，探方转入已发掘 |

规则要点：

- 探方完挖验收必须关联层序复核单与收到的测深更正；更正影响共绘高程线且
  未核清的层组（如 TREN-8021 东壁）不能直接完挖。
- 测点已独立核实的层组（如 TREN-8021 西壁）可凭原申请先行分段签署，
  不必等整张剖面查完；申请未结案前可用同一张申请继续办理其余层组。
- 两个壁面同时提交时，验收接口按原申请实际形成分段或整组的办理资格，
  并交代各壁采用了哪套测点。

场景回归测试（自带临时库，起一次 uvicorn 跑完整剧本）：

```bash
cd backend
.venv/bin/python tests/test_acceptance_flow.py
```
