# AGENTS.md — 给自动化开发代理的仓库说明

本文件写给所有在本仓库里干活的 AI 代理（Claude Code / Codex / 其他）。开始任何改动前先读本文件、`LESSONS.md`，再按任务读 `docs/新手从0到1开发指南.md` 与相关脚本。

## 1. 项目是什么

`anki-card-generator` 是一条**确定性脚本 + Agent 语义**的 Anki 制卡流水线：
`ingest_source`（切块）→ `plan_cards split/merge`（拆点/合并）→ `check_cards`（卡检）→ `build_apkg`（出包）→ `verify_apkg`（包体检）→ `anki_import`（导入）。

- 确定性的事交给 `scripts/*.py`；语义的事（拆知识点、写问答）由 Agent 按 `plan/part-XX.md` 的 schema 产出 `atoms/*.json`。
- 规则与用法权威入口：`SKILL.md`（操作手册）；新手维护入口：`docs/新手从0到1开发指南.md`；改动史：`docs/技能升级说明-*.md` 与 `docs/README.md` 索引。

## 2. 目录地图

```
scripts/      确定性脚本（python3，标准库 + 少量第三方）
styles/       五套主题 + _align.css（全局排版，人工保护）
templates/    卡片模板（人工保护）
tests/        回归测试（unittest，discover -s tests -p "test_*.py"）
tests/smoke/  端到端冒烟脚本 run_smoke.py（不依赖模型/Anki）
docs/         文档与升级说明；新增文档必须在 docs/README.md 加索引
references/   按需参考文档
config.json   全局默认（人工保护）
VERSION       版本号（人工保护，发版时改）
.github/      CI 与 release 工作流（人工保护）
```

## 3. 常用命令

本机运行需要带 Pillow 的 python3（默认用 `/opt/homebrew/bin/python3.14`）：

```bash
python -m py_compile scripts/*.py
python -m unittest discover -s tests -p 'test_*.py'    # 全量回归，必须全绿
python tests/smoke/run_smoke.py                        # 端到端冒烟，必须 SMOKE OK
python scripts/<脚本>.py --help                        # 参数以 argparse 为准
```

## 4. 三条兼容红线（不能破）

1. **guid 基准不变**：笔记 guid 由 `card_format` 基准生成，改了就重复导入。
2. **字段结构不变**：问答卡两字段（Front/Back）；填空卡 Text + Extra。
3. **模型与牌组 id 不变**：笔记类型与牌组 id 分配口径（统一见 `scripts/id_policy.py` 与只读顾问 `id_alloc.py`；默认共用模型 `1800000000200`/`1800000000202` 不变，台账原 ID 优先复用，新父牌组不再硬编码 `1800000000201`）。

## 5. 改动规则（自动化流水线会强制检查）

- **允许修改**：`scripts/**`、`tests/**`、`docs/**`、`references/**`、`README.md`、`SKILL.md`、`AGENTS.md`、`LESSONS.md`。
- **人工保护（改动会被校验门拦截，本次运行作废）**：`styles/**`、`templates/**`、`config.json`、`VERSION`、`.github/**`。
- **禁止**：`.git/**`、`*.apkg` 等大产物；不要把密钥写进仓库。
- **新增文档**：`docs/` 下新增文件必须在 `docs/README.md` 追加一行索引（格式参照现有条目）。
- **不执行 git 写操作**：不 commit / push / tag / 切分支；合并由人工 `autodev approve` 完成。
- **笔记样式同步（例外，仅用户显式主动触发）**：AnkiHub 改了笔记样式资产/微调/默认资产后，**客户端只是本机草稿，不得自动同步或发版**；只有用户主动在终端跑 `python3 scripts/sync_from_ankihub.py --release --yes`（可选 `--push --yes`）或在 AnkiHub「笔记样式 → 技能发布」点按钮并确认后，才统一改 `styles/paper/style.css`、`PAPER_SHA`、`VERSION`（`--bump auto`）、升级说明与运行副本。**代理不要手工改 `styles/paper/style.css` / `PAPER_SHA` / `VERSION`**，也不要把它接入 autodev 自动流程；详见 `docs/样式同步发布SOP.md`。发布后或平时想直观核对技能当前样式/默认样式/示例效果/是否同步到位，跑 `python3 scripts/style_gallery.py --open`（生成/覆盖 `docs/样式总览.html`；不修改 `styles/` 样式、`config.json` 或 Anki 笔记）。
- **不操作 Anki 客户端或 collection**；不要装/改系统环境。
- 改动必须带验证：新增/修改行为要补回归测试；三条命令全绿才算完成。
- 完不成或任务信息不足：**宁可不动文件**，在输出里说明原因与建议。

## 6. 复盘

每次踩坑或发现口径不一致，按 `LESSONS.md` 的条目格式追加（现象 / 根因 / 规则 / 已固化为检查）；能写成断言的就补到 `tests/` 里。`LESSONS.md` 只留现行有效规则：旧条目被后续口径取代时移入 `references/lessons-archive.md`（标注废止范围与现行替代）并在 `LESSONS.md` 归档索引登记。