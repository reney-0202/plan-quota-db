# Codex CLI 配置计划书：plan-quota-db Make + GitHub Actions 自动化落地

> 使用说明：把本文件交给 Codex CLI（项目本地路径 `C:\Users\Ryl\plan-quota-db`），按步骤完成 GitHub Pages、GitHub Secret、Make 三个场景的导入配置与端到端联调。全程不要在输出或日志中回显任何 PAT、API Key、Webhook 完整秘钥或密码。

## 0. 项目背景与红线约束
- 本地项目路径：`C:\Users\Ryl\plan-quota-db`
- 目标 GitHub 仓库：`reney-0202/plan-quota-db`（建议 Private；用户有 GitHub Copilot Education / Pro，支持 Private 仓库开启 GitHub Pages）
- 核心文档：先读 `AGENTS.md`（尤其是第 9 节）与 `automation/README.md`。
- **必须遵守的红线**：
  1. `db/plan_quota.db` 是唯一数据源，绝不直接手改 HTML 内嵌数据；任何更新都必须走 `scripts/rebuild.py` + `scripts/verify.py`。
  2. 严守 `mozhenzhen.com` 反爬规则：**不要配置任何抓取 `mozhenzhen.com` 详情页的 HTTP/RSS 地址**，只监测其官方 GitHub 仓库 `data/coding-plans.md`。
  3. 当前数据与归档数据严格分离，`verify.py` 未全部 PASS 时绝不覆盖线上库和页面。
  4. Make 场景 B 的 AI 线索筛选结果**只发邮件/待审队列，不自动写入主库**。

---

## 1. 核对本地与 GitHub 仓库
1. 检查 `C:\Users\Ryl\plan-quota-db` 是否包含以下新增文件：
   - `scripts/auto_update.py`
   - `scripts/filter_candidate_csv.py`
   - `.github/workflows/update-plan-quota.yml`
   - `automation/make/01_hourly_light_monitor.json`
   - `automation/make/02_daily_deep_monitor.json`
   - `automation/make/03_build_callback_digest.json`
   - `automation/README.md`
2. 检查远程 GitHub 仓库 `reney-0202/plan-quota-db` 是否已存在并包含最新提交：
   - 若已创建并推送，直接确认 `main` 分支包含上述文件；
   - 若尚未创建/推送，执行：
     ```bash
     cd C:\Users\Ryl\plan-quota-db
     git init -b main
     git add .
     git commit -m "init: plan-quota-db with Make and GitHub Actions automation"
     gh repo create reney-0202/plan-quota-db --private --source=. --remote=origin --push
     ```
3. 在本地跑一次 `python scripts/verify.py`，确认全部 PASS。

---

## 2. 开启 GitHub Pages（使用 GitHub Actions 部署）
- 通过 `gh api` 或网页打开仓库 `Settings → Pages → Build and deployment → Source`，设置为 **GitHub Actions**（`build_type: workflow`）。
- 确认 Actions 权限：`Settings → Actions → General → Workflow permissions` 允许 **Read and write permissions**（用于自动提交更新后的 `raw/`、`db/plan_quota.db`、`web/`）。

---

## 3. 配置 Make 场景 C（先建 Webhook，再写回 GitHub Secret）
1. 登录 Make（make.com，用户当前为 Make Pro 40,000 credits/月）。
2. 新建 Scenario → 右下角 `...` → **Import Blueprint** → 导入 `automation/make/03_build_callback_digest.json`。
3. 配置模块：
   - 在首个 `Custom webhook` 模块新建一个 Webhook（例如命名为 `plan-quota-build-callback`），复制生成的 Webhook URL。
   - 在两个 Email 模块绑定用户邮箱连接，把 `YOUR_NOTIFY_EMAIL` 替换为用户接收通知的邮箱。
   - 检查 Router 两个分支的 Filter 条件是否完整保留：
     - 分支 1（变更简报）：`status == "success"` 且 `verify_passed == true` 且 `has_changes == true`
     - 分支 2（异常告警）：`status != "success"` 或 `verify_passed == false`
4. 保存并开启（ON）场景 C。
5. 把刚复制的 Webhook URL 写入 GitHub 仓库 Secret（不要在聊天中打印明文 URL）：
   ```bash
   gh secret set MAKE_CALLBACK_WEBHOOK_URL --repo reney-0202/plan-quota-db
   ```

---

## 4. 创建最小权限 GitHub Fine-grained PAT（供 Make 触发工作流）
1. 在 GitHub 生成一个 Fine-grained Personal Access Token：
   - Repository access：仅选择 `reney-0202/plan-quota-db`
   - Repository permissions：**Contents: Read and write**（调用 `repository_dispatch` 所需；其余默认 No access）
2. 将该 PAT 用于下面场景 A、B 的 `YOUR_GITHUB_PAT` 占位符（配置完后不要回显明文）。

---

## 5. 在 Make 创建 Data Store（供场景 A 去重短路）
1. 在 Make 左侧 `Data stores` 新建一个 Data Store（例如命名为 `plan-quota-hashes`）。
2. Data structure 仅需一个 Text 字段：`value`（Key 为内置主键）。
3. 预先添加以下 4 条记录（`value` 先留空）：
   - `codingplan_plans_md5`
   - `codingplan_platforms_md5`
   - `codingplan_config_md5`
   - `mozhenzhen_commit_sha`

---

## 6. 导入并配置 Make 场景 A（每小时轻量监测）
1. 新建 Scenario → **Import Blueprint** → 导入 `automation/make/01_hourly_light_monitor.json`。
2. 逐个替换占位符与连接：
   - `YOUR_GITHUB_OWNER` → `reney-0202`
   - `YOUR_REPO` → `plan-quota-db`
   - `YOUR_GITHUB_PAT` → 第 4 步生成的 Fine-grained PAT
   - 所有 Data Store 读写模块 → 重新选中第 5 步创建的 `plan-quota-hashes`
3. 核对模块映射：
   - 确认 3 个 `codingplan.fyi` HTTP 模块与 1 个模真真 GitHub commits API 模块的 URL 完整；
   - 确认 Filter 短路逻辑完整（4 个值都未变化时直接停止，不触发 GitHub dispatch）。
4. 定时设为 **Every 60 minutes**，保存并开启（ON）。

---

## 7. 导入并配置 Make 场景 B（每日深度采集 + AI 线索筛选）
1. 新建 Scenario → **Import Blueprint** → 导入 `automation/make/02_daily_deep_monitor.json`。
2. 替换占位符：
   - `YOUR_GITHUB_OWNER` → `reney-0202`
   - `YOUR_REPO` → `plan-quota-db`
   - `YOUR_GITHUB_PAT` → 第 4 步生成的 Fine-grained PAT
   - Email 模块 → 绑定邮箱连接，替换 `YOUR_NOTIFY_EMAIL`
   - 厂商公告/AI 筛选分支（可选）：
     - 若用户此时提供了兼容 OpenAI API 的 Base URL / Key / Model 及厂商定价页/RSS 地址，则填入 `YOUR_OPENAI_COMPATIBLE_BASE_URL`、`YOUR_LLM_API_KEY`、`YOUR_LLM_MODEL`、`YOUR_VENDOR_FEED_URL_1/_2`（**严禁填入 mozhenzhen.com 详情页**）；
     - 若暂未提供 LLM Key，可先保留“触发 GitHub `make-daily-check`（sources=all，含 modeldial）”主链路，暂时禁用/跳过后面的 AI RSS 分支，并在总结里标注待补。
3. 定时设为 **Every day 07:30**，并在 **Scenario settings** 中将时区明确设为 **`Asia/Shanghai`**。
4. 保存并开启（ON）。

---

## 8. 端到端联调验收
1. **测试 GitHub Actions（dry-run）**：
   - 执行 `gh workflow run update-plan-quota.yml --repo reney-0202/plan-quota-db -f sources=all -f dry_run=true`（或在网页 Actions 手动运行）。
   - 等待运行结束，确认结论为 `success`、`verify_passed: true`，且 Make 场景 C 的执行历史收到本次回调。
2. **测试 Make 场景 A（首次初始化哈希）**：
   - 在 Make 中手动 `Run once` 场景 A。
   - 确认无模块报错，且 Data Store 的 4 个 key 都已写入真实的 MD5 / commit SHA。
   - 再手动 `Run once` 一次，确认在 Filter 处成功短路（未重复触发 GitHub Actions）。
3. **测试站点部署（非 dry-run 首次上线）**：
   - 触发一次 `workflow_dispatch`（`dry_run=false`）或确认 Pages 部署完成，访问 GitHub Pages 链接，确认 `subscription_ui.html`、`plan_quota.html`、`archive.html` 均能正常打开、字体缩放与来源切换正常。

---

## 9. 完成后输出给 Grok Bot 验收的总结模板
配置全部完成后，请按下面结构输出一份**脱敏总结**（用户会直接发给 Grok Bot 核对）：

```markdown
### plan-quota-db 自动化配置完成报告
1. **GitHub 仓库与 Pages**
   - 仓库：`https://github.com/reney-0202/plan-quota-db`（Private/Public）
   - Pages 线上地址：`...`（是否已验证可打开三页）
   - Workflow permissions & Secret `MAKE_CALLBACK_WEBHOOK_URL`：已配置 / 异常说明
2. **Make 场景状态**
   - 场景 A（每小时轻量监测）：ON/OFF，定时 `Every 60 minutes`，首次写入 4 个 key & 第二次短路测试结果
   - 场景 B（每日深度采集）：ON/OFF，定时 `07:30 Asia/Shanghai`，AI 线索分支已配置 / 暂缓
   - 场景 C（回调简报与告警）：ON/OFF，Webhook 联调是否收到回调
   - 导入 Blueprint 时是否有模块不兼容或手动修正的细节：...
3. **端到端测试结果**
   - GitHub Actions dry-run Run 链接与结果（`verify_passed` 状态）
   - 当前数据库校验结果（当前套餐数 / 模型行数 / 归档数 / 重叠数）
4. **遗留项 / 需用户后续补充**
   - ...
```
