# 套餐额度合并库：其他 agent 上手说明

这个项目把 codingplan.fyi、modeldial.com、模真真（mozhenzhen.com）三站的订阅套餐额度放进一个 SQLite 数据库，再由数据库生成网页。
**数据库是唯一数据源。** 网页只负责展示，页面里内嵌的数据是数据库的导出，为了能直接用浏览器打开。改数据请改数据库（或 raw/ 快照、manual_* 表），然后重新生成页面。不要直接改 HTML 里的数据。

项目路径：`/workspace/plan-quota-db/`

## 1. 目录结构

```
plan-quota-db/
├── AGENTS.md              本文件
├── README.md              简短说明，指向本文件
├── db/
│   ├── plan_quota.db      SQLite 数据库（唯一数据源）
│   └── schema_archive.sql 归档表、手工维护表、更新日志的建表语句
├── raw/                   各来源的原始快照（导入脚本只读这里）
│   ├── codingplan_*.json
│   ├── modeldial_subscription_records.json, modeldial_overview_cells.json, md_sub_*.html
│   ├── mozhenzhen_github_coding-plans.md, mozhenzhen_plans_list_embedded.json,
│   │   mozhenzhen_mcp_items.json, mozhenzhen_mcp/, mozhenzhen_plan_md/, extra/
├── importers/             从 raw/ 导入三个来源的脚本（按顺序执行）
│   ├── build_db.py            重建当前表：sources / plans / quota_model / gaps
│   ├── enrich_mzz_plans.py    补模真真套餐级字段
│   └── load_mainstream_models.py  补模真真主流量套餐的模型级额度
├── scripts/
│   ├── rebuild.py         一键：重建 → 恢复归档和手工数据 → 归档 → 生成页面 → 校验
│   ├── archive.py         把旧数据移入归档表
│   ├── manage.py          添加来源 / 添加套餐 / 录入模型额度 / CSV 导入 / 查看记录
│   ├── build_pages.py     从数据库生成 web/ 下的三个页面
│   ├── build_subscription_ui.py  生成订阅档次视图的数据与页面（由 build_pages 调用）
│   ├── make_table_html.py 生成表格版总览（由 build_pages 调用）
│   ├── verify.py          校验当前与归档没有混在一起、页面来自数据库
│   ├── query.py           查询示例
│   └── pq_common.py       公共路径与函数
├── web/                   HTML 部分（全部由数据库生成，可随时重新生成）
│   ├── subscription_ui.html   当前数据：套餐 → 订阅档次 → 来源切换 → 模型 → 额度
│   ├── archive.html           归档数据（旧数据），与当前页分开
│   ├── plan_quota.html        表格版总览（当前数据）
│   ├── templates/             页面模板（改样式改这里，再重新生成）
│   └── data/subscription_ui_data.json  订阅档次视图的数据导出
├── docs/
│   ├── manual_quota_template.csv  手工导入模板
│   └── screenshots/               页面截图
└── legacy/                改成项目之前的旧文件、数据库备份、旧页面、旧截图（只作留存，不参与生成）
```

## 2. 常用命令

```bash
cd /workspace/plan-quota-db
python3 scripts/rebuild.py        # 从 raw/ 完整重建，并生成页面、校验（可重复执行）
python3 scripts/build_pages.py    # 只从当前数据库重新生成页面
python3 scripts/verify.py         # 只做校验，全部 PASS 才算正常
python3 scripts/archive.py --dry-run   # 看会归档什么，不写入
python3 scripts/archive.py --list      # 看归档批次
python3 scripts/manage.py list         # 看手工来源、手工套餐、手工模型行、更新日志
```

`importers/build_db.py` 会删掉数据库文件重新建，所以**不要单独运行它**来更新数据，要用 `scripts/rebuild.py`。rebuild 会先保存归档表、手工表和更新日志，重建后再恢复，然后重新应用归档规则。重建后再次导入的旧数据如果和已有归档内容相同，不会重复记一份。

依赖：Python 3 标准库（sqlite3 命令行工具没装，用 Python 查库）。页面测试用过 headless Chrome。

## 3. 数据库表

当前数据（只放当前在用的数据）：

| 表 | 内容 |
|---|---|
| `sources` | 数据来源：source、站点、数据地址、许可、抓取日期、来源数据日期、说明 |
| `plans` | 套餐/订阅档次：plan_id（`<来源>:<来源内键>`）、source、canonical_plan（跨站对齐键）、provider、plan_name、价格、status、region、来源链接、日期等 |
| `quota_model` | 模型额度行：plan_id、model_name、scope（model / mixed_models / plan_main_model）、five_hour_tokens、weekly_tokens、monthly_tokens、monthly_yi、API 等值字段、basis_class（official / measured / calculated 等）、record_status、source_date、source_url |
| `gaps` | 已知缺口说明 |

归档与维护（重建后保留）：

| 表 | 内容 |
|---|---|
| `archive_batches` | 每次归档一个批次：archived_at、reason、source、套餐数、模型行数 |
| `archive_plans` | 归档套餐：批次、归档时间、归档原因、orig_plan_id、来源、名称、价格、原状态、来源日期、抓取日期、`plan_json`（归档当时整行） |
| `archive_quota_model` | 归档模型行：批次、归档时间、原因、来源、plan_id、模型、五小时/每周/月 Token、API 等值、原记录状态、来源日期、抓取日期、`quota_json`（归档当时整行和数值） |
| `manual_plans` / `manual_quota_model` / `manual_sources` | 手工添加的套餐、模型额度、来源；rebuild 后会重新写回当前表 |
| `update_log` | 操作记录：rebuild、archive、add-plan、add-source、import-csv 等 |

视图：`v_model_quota`、`v_cross_site`、`v_mozhenzhen_plans`、`v_plans_all`（都基于当前表）。

状态含义：
- codingplan：plans.status = open / restricted 为当前，delisted 为旧数据
- modeldial：current / displayed / unspecified / no_sample 为当前，historical / archive 为旧数据。modeldial 标“旧订阅”但状态为 unspecified、页面仍展示的记录算当前
- mozhenzhen：listed / 正常在售 为当前
- 手工：manual

归档只看这些状态字段，不凭名字判断。

## 4. 更新某个来源的数据

1. 把该来源的新快照放进 `raw/`，覆盖同名文件。更新前可以把旧快照复制到 `legacy/backups/` 留底。
   - codingplan：`raw/codingplan_plans.json`、`raw/codingplan_platforms.json`、`raw/codingplan_config.json`
   - modeldial：`raw/modeldial_subscription_records.json`、`raw/modeldial_overview_cells.json`
   - 模真真：`raw/mozhenzhen_github_coding-plans.md`、`raw/mozhenzhen_plans_list_embedded.json`、`raw/mozhenzhen_mcp_items.json`、`raw/mozhenzhen_mcp/`（MCP 按套餐逐个查询的结果）、`raw/mozhenzhen_plan_md/`
   - 模真真的 robots.txt 和 /anti-scraping 声明禁止未经书面授权批量抓取、复制、存储。**不要批量抓它的详情页**；需要时用模真真 MCP（compare_subscription_plans）按套餐查询，并保存结果。
2. 运行 `python3 scripts/rebuild.py`。它会重建、恢复归档和手工数据、把来源新标为旧的数据归档、生成页面并校验。
3. 如果新快照里某个原来当前的套餐消失了、来源又没有标旧状态，它会随重建从当前表消失，不会自动进归档。需要保留时，先在旧库里用 `python3 scripts/archive.py --plan <plan_id> --reason "新快照中不再出现"` 归档，再替换快照并 rebuild。
4. 少量修正用 `scripts/manage.py add-quota` 或 CSV，写进 manual_quota_model，重建后仍保留。同一来源、套餐、模型、档位的手工行会替换原来源的那一行。

## 5. 添加套餐

```bash
python3 scripts/manage.py add-plan --source codingplan --provider "某厂商" --plan-name "Pro" \
    --monthly-price 20 --currency USD --canonical-plan "<对齐键，可选>" --region 国内 \
    --source-url "<原始链接>" --source-date 2026-12-21 --note "说明"
# plan_id 默认为 <来源>:<套餐名>，也可以用 --plan-id 指定
python3 scripts/manage.py add-quota --plan-id "codingplan:Pro" --model "某模型" \
    --five-hour-tokens 10000000 --weekly-tokens 100000000 --basis-class official --source-url "<链接>"
python3 scripts/build_pages.py && python3 scripts/verify.py
```

Token 按“个”填（1 亿 = 100000000）。来源没给的数值留空，脚本不会补。

批量导入用 CSV，模板在 `docs/manual_quota_template.csv`：`kind` 为 `plan` 或 `quota`；quota 行可以写 `plan_id`，也可以写 `source` + `source_plan_key`。
```bash
python3 scripts/manage.py import-csv 我的文件.csv
```

## 6. 添加数据来源

1. `python3 scripts/manage.py add-source --source <新来源名> --site <网址> [--data-url ...] [--license ...] [--notes ...]`，写入 manual_sources，重建后保留。
2. 用 add-plan / add-quota / CSV 录入这个来源的套餐和模型额度，`source` 填新来源名。
3. 如果这个来源以后要定期批量导入：在 `importers/` 写一个导入脚本，读取 `raw/<新来源文件>`，写入 sources / plans / quota_model，并在 `scripts/rebuild.py` 的导入顺序里加上它。页面会直接用新来源名显示它的来源按钮，不改代码也能显示。想改显示名或排序，再改 `scripts/build_subscription_ui.py` 的 `SRC_NAME` / `SRC_ORDER` 和 `web/templates/subscription_ui.html` 的 `SRC`。新来源没有登记汇率（`USD_CNY`）时，页面不做币种换算，按原币种显示。手工套餐没填 `--canonical-plan` 时，页面按 provider 归到一个套餐下。
4. 新来源的数字和别的来源分开显示。页面在同一个订阅档次下放多个来源按钮，点击切换，不合并数字。

## 7. 旧数据归档

- 归档的位置：旧数据只放在 `archive_batches` / `archive_plans` / `archive_quota_model`，从当前表 `plans` / `quota_model` 移走。当前页面 `web/subscription_ui.html`、`web/plan_quota.html` 只读当前表；归档只在 `web/archive.html` 显示。
- 归档规则（`scripts/archive.py`）：
  - plans.status 为 delisted（codingplan 已下架/老套餐）、archive、historical（modeldial）的套餐，整档归档，连同它的全部模型行
  - 其余套餐里 record_status 为 historical / archive / delisted 的模型行，只归档这些行
- 归档记录保留：来源、归档时间、归档原因、原状态、来源日期、抓取日期、原始链接，以及归档当时的整行数值（plan_json / quota_json）。
- 已有的 historical / archive 记录已经按这个规则归档。
- 手工归档某个套餐：`python3 scripts/archive.py --plan <plan_id> --reason "原因"`
- 之后再 `python3 scripts/build_pages.py && python3 scripts/verify.py`。

## 8. 页面规则（不要改坏）

- 层级：套餐 → 订阅档次 → 模型 → 五小时 / 每周 / 月额度，另有 API 等值、API 相对订阅价格倍率
- 同一订阅档次有多个来源时用按钮切换，数字不合并
- 缺失值只在能由其他数据算出时补上，补上的要标出来；算不出就空着，不编造
- 口径注意：modeldial 的平均月 = 周额度 × 52 ÷ 12；codingplan 的月/周比例因套餐而异，不能套 52/12；codingplan 的“综合单价”是月费 ÷ 月 Token，不是 API 价格，不能用来算 API 等值
- 旧的“显示历史/归档来源”开关已经去掉，当前页不显示旧数据

页面样式和交互改 `web/templates/` 里的模板，字体调节控件在 `web/assets/fontctl.js`，改完运行 `python3 scripts/build_pages.py` 重新生成三个页面。

## 9. 自动化更新（Make + GitHub Actions）

- `scripts/auto_update.py`：拉取 codingplan.fyi 公开 JSON、模真真官方 GitHub `data/coding-plans.md`、modeldial.com 订阅页数据 → 校验与熔断（套餐数骤降超过 40% 拒绝覆盖）→ 语义 diff → 替换快照前把“原在售、新快照中消失”的套餐用 `archive.py --plan` 归档 → `rebuild.py` → `verify.py`，失败则回滚。报告写到 `automation/last_run_report.json`。模真真只监测官方 GitHub 文件，不抓详情页；38 个主流套餐有变化时报告标记 `mozhenzhen_mainstream_needs_mcp`。
- `scripts/filter_candidate_csv.py`：筛选 AI/Make 给出的候选 CSV/JSON，合法行写入 `automation/pending_candidates.csv`，人工确认后再 `manage.py import-csv`。
- `.github/workflows/update-plan-quota.yml`：响应 `repository_dispatch`（make-hourly-check / make-daily-check / make-manual-update）和手动运行；校验通过才提交和部署 Pages。
- `automation/make/`：三个可导入的 Make 场景；配置步骤见 `automation/README.md`。

```bash
python3 scripts/auto_update.py --sources all --dry-run
python3 scripts/auto_update.py --sources codingplan,mozhenzhen_github
python3 scripts/filter_candidate_csv.py 候选.csv
```
