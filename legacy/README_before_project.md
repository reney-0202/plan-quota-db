# 套餐实测/精算额度合并库

文件：
- `plan_quota.db`：SQLite 数据库
- `query.py`：命令行查询
- `plan_quota.html`：本地页面，浏览器直接打开即可搜索、筛选、排序
- `build_db.py`：从 `raw/` 里的原始快照重建数据库
- `make_html.py`：从数据库重新生成 HTML
- `enrich_mzz_plans.py`：补齐模真真 207 个套餐的套餐级字段（在 build_db.py 之后运行）
- `load_mainstream_models.py`：只为主流套餐（38 档，定义见 `mainstream.py`）写入模真真模型级额度，数据来自已保存的 MCP 按模型查询结果
- `raw/`：原始快照（codingplan JSON、modeldial 页面 JS 数据包与总览表、模真真官方 GitHub 数据表、4 个模真真套餐 .md 页）

抓取日期：2026-12-21。

## 表
- `sources`：每个来源站的数据地址、许可、数据日期、抓取日期
- `plans`：各站的套餐。`canonical_plan` 是跨站对齐键，只对齐名称，不合并数字；`variant` 标记旧版、历史或抽样变体
- `quota_model`：套餐 × 模型的额度。`scope` 取值：`model` 模型级；`mixed_models` modeldial 的“混合模型”实测；`plan_main_model` 模真真 GitHub 表里每档只列的主力模型
  - 统一单位 `monthly_yi`（亿 Token/月）。原始单位也保留：codingplan 的 `*_m`（百万 Token），modeldial 的 `*_tokens`
  - `basis_raw` 是来源原口径，`basis_class` 归一为 official_quota / official_formula / measured / estimated / third_party / unknown
  - `record_status`：current / historical / archive / displayed / no_sample / open / delisted / restricted / listed
  - `source_url`、`source_date`、`fetched_date` 保留来源与日期
- `gaps`：缺口说明
- 视图 `v_model_quota`、`v_cross_site`（只列出现在两个以上来源的对齐套餐）
- 模真真套餐级新增列：channel_id、region、audience、billing_period、paused、purchase_status、quota_summary、quota_source、nocache、night_discount、promo_text、night_rule、supported_models、model_count、score、github_listed、plan_data_origin、plan_observed_date、missing_plan_fields、mainstream_family
- 视图 `v_mozhenzhen_plans`（模真真 207 档套餐级）、`v_plans_all`（三站全部套餐）
- 模真真共 207 档（个人 171、团队/企业 36）；GitHub 表只列其中 140 档个人套餐

## 查询
```
python3 query.py stats
python3 query.py plan "MiniMax Explore"
python3 query.py model "GPT-6.3 Astra"
python3 query.py compare "chatgpt:intl:plus" --all
python3 query.py sql "select * from v_cross_site where model_norm='claudeopus5.5'"
python3 query.py gaps
python3 query.py mzz "Kimi"
python3 query.py mainstream
```

## 更新
重新下载 raw/ 中对应文件后运行 `python3 build_db.py && python3 enrich_mzz_plans.py && python3 load_mainstream_models.py && python3 make_html.py`。
- codingplan：`curl -O https://codingplan.fyi/plans.json`、`platforms.json`、`config.json`
- modeldial：下载 https://modeldial.com/subscriptions 及其 JS 包，重新抽取 `JSON.parse('...')` 数据
- 模真真：从官方公开数据仓 https://github.com/mozhenzhen/ai-pricing-and-free-quota 取 data/coding-plans.md。模型级页面不要批量抓取，该站声明禁止未经授权的批量抓取

## 订阅额度界面（类似 modeldial）
- `subscription_ui.html`：本地页面，浏览器直接打开。左侧选套餐，档次可展开/收起；同一档次下多个来源用按钮切换（不合并数字）；可切换 五小时/每周/月、币种、按档次展开/档次对照表；历史/归档来源默认隐藏。
- 生成：`python3 build_subscription_ui.py` 生成 `subscription_ui_data.json`，再把数据嵌入 `subscription_ui_template.html` 得到 `subscription_ui.html`。
