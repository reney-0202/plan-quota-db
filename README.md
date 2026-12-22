# 套餐额度合并库

codingplan.fyi、modeldial.com、模真真三站订阅套餐额度的合并项目。数据库在 `db/plan_quota.db`，页面在 `web/`，页面全部由数据库生成。

上手、更新数据、添加套餐、添加来源、归档旧数据：见 [AGENTS.md](AGENTS.md)。

```bash
python3 scripts/rebuild.py      # 从 raw/ 重建数据库，生成页面并校验
python3 scripts/build_pages.py  # 从数据库重新生成页面
python3 scripts/verify.py       # 校验当前数据与归档数据没有混在一起
```

打开 `web/subscription_ui.html` 看当前数据，`web/archive.html` 看归档数据。
