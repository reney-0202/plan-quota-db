# 套餐额度库自动更新（Make + GitHub Actions）

目标：定时采集 codingplan.fyi、模真真官方 GitHub 数据仓、modeldial.com 的公开数据，筛选出真正的变化，保护消失的旧套餐不被静默丢失，然后重建数据库、校验并发布站点。

## 分工

| 部分 | 负责 |
|---|---|
| Make | 定时检查来源是否变化、有变化才触发 GitHub；每日收集厂商公告线索并用 LLM 提取候选；接收构建结果并发简报/告警 |
| GitHub Actions | 运行 `scripts/auto_update.py`：拉取、校验、语义 diff、归档保护、替换 `raw/` 快照、`rebuild.py`、`verify.py`；校验通过才提交并部署 `web/` 到 GitHub Pages |
| SQLite | `db/plan_quota.db` 仍是唯一数据源，页面只由数据库生成 |

## 文件

| 文件 | 说明 |
|---|---|
| `scripts/auto_update.py` | 核心：采集 + 筛选/熔断 + 差异检测 + 消失套餐归档保护 + 重建校验 + 报告 |
| `scripts/filter_candidate_csv.py` | 校验 Make/AI 给出的候选 CSV/JSON，合法行写入 `automation/pending_candidates.csv` 待人工审阅 |
| `.github/workflows/update-plan-quota.yml` | GitHub Actions 工作流 |
| `automation/make/01_hourly_light_monitor.json` | Make 场景 A：每小时轻量监测 |
| `automation/make/02_daily_deep_monitor.json` | Make 场景 B：每日深度采集与 AI 线索筛选 |
| `automation/make/03_build_callback_digest.json` | Make 场景 C：构建回调、变更简报与异常告警 |
| `automation/last_run_report.json` | 最近一次运行报告 |
| `automation/staging/` | 最近一次下载的原始内容（供 `--skip-fetch` 使用，可不提交） |
| `legacy/backups/<UTC时间戳>/` | 每次实际更新前的旧快照和完整 `raw/`、`db/`、`web/` 备份 |

## auto_update.py 规则

- 来源：`--sources codingplan,mozhenzhen_github,modeldial` 或 `all`。
- 拉取带 40 秒超时、最多 3 次重试。
- modeldial：读取 `https://modeldial.com/subscriptions` 页面引用的 JS 数据包里的订阅记录，并解析页面上服务端渲染的分组总览表，分别写成 `modeldial_subscription_records.json` 和 `modeldial_overview_cells.json`。
- 模真真：只读取官方 GitHub 仓库的 `data/coding-plans.md`，不访问 mozhenzhen.com 的任何详情页。38 个主流套餐（`importers/mainstream.py`）有新增、变更或消失时，报告里 `mozhenzhen_mainstream_needs_mcp` 为 true，并列出 `mozhenzhen_mainstream_review`，需要时再用模真真 MCP 单条复核。
- 筛选与熔断：内容为空、JSON/表格格式不对、解析不出套餐时拒绝该来源；新套餐数比旧快照少 40% 以上时熔断，拒绝覆盖该来源；缺 provider / plan_name / status 的套餐过多也拒绝；无效行会被过滤并记入 warnings。各来源独立落盘，不互相合并，缺失值不补。
- 变化判断：先比文件 SHA256，再比语义哈希（忽略排序、空白和“更新时间”之类的噪音）。只有语义变化才更新。
- 归档保护：替换快照前，找出“旧快照里有、新快照里没有、目前仍在当前表且没标旧状态”的 `plan_id`，逐个执行 `scripts/archive.py --plan <plan_id> --reason "自动更新：新快照中不再出现"`。只比较同一来源自己的新旧快照，所以模真真由 MCP 补充、本来就不在 GitHub 表里的套餐不会被误判。
- 之后依次运行 `scripts/rebuild.py` 和 `scripts/verify.py`。任何一步失败都会把 `raw/`、`db/`、`web/` 恢复到更新前的备份，报告中 `verify_passed` 为 false，退出码为 1。

常用命令：

```bash
python3 scripts/auto_update.py --sources all --dry-run                 # 只拉取、比对、出报告
python3 scripts/auto_update.py --sources codingplan,mozhenzhen_github  # 实际更新
python3 scripts/auto_update.py --sources all --skip-fetch              # 用 staging 里上次下载的内容
python3 scripts/auto_update.py --sources all --report-json automation/last_run_report.json --webhook-url "$MAKE_CALLBACK_WEBHOOK_URL"
python3 scripts/filter_candidate_csv.py 候选.json --min-confidence 0.8
```

## 一次性配置

### 1. 放到 GitHub 仓库

把整个 `plan-quota-db` 目录推送到一个 GitHub 仓库（建议 private；如果用公开仓库，注意三个来源的许可以及模真真数据的 CC-BY-4.0 署名要求）。

### 2. GitHub Pages

仓库 Settings → Pages → Build and deployment → Source 选 **GitHub Actions**。工作流会把 `web/` 部署上去，`web/index.html` 会自动跳转到 `subscription_ui.html`。

### 3. GitHub Secrets

仓库 Settings → Secrets and variables → Actions：

| Secret | 用途 |
|---|---|
| `MAKE_CALLBACK_WEBHOOK_URL` | 场景 C 的 Custom Webhook 地址；不配置则跳过回调 |

工作流提交代码用自带的 `GITHUB_TOKEN`，不需要额外配置。

### 4. GitHub PAT（给 Make 用）

新建一个只授权该仓库的 fine-grained token，权限 Contents: Read and write（调用 repository_dispatch 需要）。填到场景 A、B 的 `YOUR_GITHUB_PAT`。

### 5. Make Data Store（场景 A）

新建一个 Data Store，数据结构只有一个文本字段 `value`。预先添加 4 条记录（值留空）：

| key | value |
|---|---|
| `codingplan_plans_md5` | （空） |
| `codingplan_platforms_md5` | （空） |
| `codingplan_config_md5` | （空） |
| `mozhenzhen_commit_sha` | （空） |

## 导入 3 个 Make 场景

在 Make 中 Create a new scenario → 右下角 “...” → Import Blueprint，分别选择三个 JSON。导入后替换占位符：

| 占位符 | 替换为 |
|---|---|
| `YOUR_GITHUB_OWNER` / `YOUR_REPO` | 仓库所有者和仓库名 |
| `YOUR_GITHUB_PAT` | 上面的 PAT |
| `YOUR_DATASTORE_ID` | 在 Data store 模块里重新选择你建的 Data Store |
| `YOUR_MAKE_WEBHOOK_ID` | 场景 C 里新建 Custom webhook，把它的地址填到 GitHub Secret `MAKE_CALLBACK_WEBHOOK_URL` |
| `YOUR_NOTIFY_EMAIL` | 接收简报和告警的邮箱 |
| `YOUR_EMAIL_CONNECTION_ID` | 在 Email 模块里选择你的邮箱连接 |
| `YOUR_VENDOR_FEED_URL_1` / `_2` | 厂商定价页或更新日志的 RSS/页面地址（不要填 mozhenzhen.com 详情页） |
| `YOUR_OPENAI_COMPATIBLE_BASE_URL` / `YOUR_LLM_API_KEY` / `YOUR_LLM_MODEL` | 兼容 OpenAI Chat Completions 的接口地址、密钥和模型名 |

定时设置：
- 场景 A：Schedule → Every 60 minutes。
- 场景 B：Schedule → Every day 07:30，并在 Scenario settings 把时区设为 Asia/Shanghai。
- 场景 C：Custom webhook，即时触发。

场景 A 流程：拉取 codingplan 三个 JSON（不解析，按原文算 MD5）和模真真 GitHub 最新 commit → 与 Data Store 比对 → 都没变化就在过滤器处结束 → 有变化则调用 `repository_dispatch`（`make-hourly-check`）并更新 Data Store。

场景 B 流程：调用 `repository_dispatch`（`make-daily-check`，sources=all，包含 modeldial）→ 抓取厂商 RSS/页面 → LLM 输出符合 `docs/manual_quota_template.csv` 字段的候选 JSON 和置信度 → 只把置信度 ≥ 0.8 的线索发邮件给你审阅，不写主库。你确认后把候选保存为 CSV/JSON，运行 `python3 scripts/filter_candidate_csv.py <文件>`，检查 `automation/pending_candidates.csv`，再运行 `python3 scripts/manage.py import-csv automation/pending_candidates.csv`。

场景 C 流程：收到工作流回调 → 成功且有数据变动：发送中文变更简报；失败或校验未通过：发送异常告警。成功但没有变化时不发消息。

## Make Pro 额度估算（每月 40,000 credits）

| 场景 | 频率 | 每次 credits（约） | 每月（约） |
|---|---|---|---|
| A 每小时 | 720 次/月 | 无变化约 9（4 次 HTTP + 1 次变量 + 4 次读 Data Store）；有变化再加 1 次 dispatch + 4 次写 Data Store | 6,500–7,500 |
| B 每日 | 30 次/月 | 约 6 + 候选条数 | 200–500 |
| C 回调 | 每次工作流 1 次 | 2 | 1,500–2,000 |
| 合计 | | | 约 8,500–10,000 |

远低于 40,000。Make Pro 到期后，可以取消注释工作流里的 `schedule`，改为纯 GitHub Actions 定时运行。

## 本地测试

```bash
cd plan-quota-db
python3 scripts/auto_update.py --sources codingplan,mozhenzhen_github --dry-run
python3 scripts/auto_update.py --sources all --dry-run
python3 scripts/verify.py
```

远程测试：GitHub 仓库 Actions → update-plan-quota → Run workflow，勾选 dry_run；或在 Make 里手动运行场景 A/B。
