# 笔记样式同步发布 SOP（AnkiHub → anki-card-generator）

> 适用：在 AnkiHub（`tools-anki-help/anki-deck-manager`）里调整了「笔记样式」——修改 `src-tauri/styles/**` 样式资产或 `manifest.json`、修改 `tweak.rs` 的微调默认值/白名单、切换默认资产，或在界面保存了新的微调参数——之后把当前有效样式同步进技能默认 `styles/paper/style.css` 并发布新版本。
>
> 一句话：**不要手工改 `styles/paper/style.css` / `PAPER_SHA` / `VERSION`；由用户显式主动触发 `scripts/sync_from_ankihub.py`（或 AnkiHub「笔记样式 → 技能发布」按钮并确认）。**
>
> **手动触发规则（v1.23.0 起）**：客户端（AnkiHub）保存微调 / 切换默认资产 / 一键替换只落到本机，**不会自动同步技能仓库、不会自动发版**；一次主动发布吸收截至当前的全部累积改动。写操作（`--sync` / `--release` / `--push`）必须带 `--yes`（交互终端会再问 `确认执行？[y/N]`，默认 N；非交互直接拒绝退出 2 且零写入）。

## 一、同步的是什么

| 侧 | 位置 | 说明 |
| --- | --- | --- |
| 真源 | `anki-deck-manager/src-tauri/styles/{manifest.json,paper_sheet_v2.css,...}` | 基础资产 + 清单指纹 |
| 真源 | `anki-deck-manager/src-tauri/src/styles/tweak.rs` | 微调参数白名单与确定性覆盖层生成（`normalize / override_css / render`） |
| 真源 | `~/Library/Application Support/AnkiHub/settings.json` | `default_style_asset_id`、`style_tweaks.<assetId>.params / updatedAt` |
| 导出器 | `anki-deck-manager/src-tauri/src/bin/style_export.rs` | 复用 `hash/assets/tweak`，输出 bundle JSON（与 `tweak::render` 字节一致） |
| 目标 | 技能 `styles/paper/style.css` | 基础 CSS + AnkiHub 微调覆盖层，字节等于 AnkiHub 写入 Anki 的 CSS |
| 联动 | `scripts/anki_restyle.py` | `PAPER_SHA` = `sha1(style.css)[:8]` |
| 联动 | `scripts/style_matrix.py` | `DIAG` 小字阈值（仅当 `metaFontPx` 更小时自动下调） |
| 联动 | `VERSION` | `--bump auto`（默认）：仅微调参数变化 → patch；默认资产 / 基础 CSS（manifest md5）/ 资产版本变化或首次 → minor；可 `--bump minor\|patch\|major` 强制覆盖 |
| 联动 | `scripts/style_sync_state.json` | 来源资产/微调 sha1/整文件 md5/技能版本/同步时间 |
| 联动 | `docs/技能升级说明-<日期>-v<版本>-同步AnkiHub默认样式.md` | 自动生成的升级说明（来源指纹、参数 diff、门禁结果、升级与回滚） |
| 联动 | `docs/README.md`、`styles/README.md`、`SKILL.md`、`references/delivery.md`、`README.md` | 索引行 + `<!-- STYLE-SYNC:START/END -->` 自动状态块 |

模板 `styles/paper/qfmt.html`（`class="sheet"`）与 `afmt.html`（`.divider`）**不自动改**：资产清单的 `requiresTemplate` 或 `.divider` 结构变化时脚本会报错中止，需人工同步模板、`card_render.templates()` 与 `anki_restyle.py` 的模板规则后再跑。

## 二、日常流程（3 步）

```bash
cd /Volumes/SanDis1TB/anki笔记/20-脚本/skills/anki-card-generator
PY=/opt/homebrew/bin/python3.14

# 1) 只读检查：有差异退出码 10（打印累积差异与预计版本）；已一致返回 0；永不写文件
$PY scripts/sync_from_ankihub.py --check
$PY scripts/sync_from_ankihub.py --check --json   # 机器可读状态（AnkiHub「技能发布」区用）

# 2) 预览将写入什么（不写任何文件，不需要 --yes）
$PY scripts/sync_from_ankihub.py --sync --dry-run

# 3) 由用户主动发布：同步 + 门禁 + commit/tag + 按受控清单安全同步运行副本 → 复核
$PY scripts/sync_from_ankihub.py --release --yes

# 4) 可选：本地发布后推 GitHub/Gitee 并等 GitHub Release（需本地已发布）
$PY scripts/sync_from_ankihub.py --release --yes --push --yes --remotes github,origin
# 或单独补推已发布版本（校验 tag 指向 HEAD 且工作树干净）
$PY scripts/sync_from_ankihub.py --push --yes --remotes github,origin
```

也可以在 AnkiHub 客户端「笔记样式 → 技能发布」点「同步并发布技能…」并确认（默认勾选推送 GitHub/Gitee，可取消）；等价于上面的 `--release --yes --json [--push --yes --remotes github,origin]`。

> 如只想写工作树草稿不提交：`--sync --yes`（不带 `--yes` 会被拒绝）。
> 已一致且工作树干净、当前版本 tag 指向 HEAD 时，`--release --yes` 为真 no-op（不跑门禁/不提交/不动运行副本）。

### 常用参数

| 参数 | 作用 |
| --- | --- |
| `--check` | 默认动作；只读比对，输出累积参数 diff、原因、预计版本与手动发布提示；退出码 0 一致 / 10 有差异 / 2 错误 |
| `--sync` | 写样式/指纹/版本/升级说明/状态块（需 `--yes`）；幂等（无差异时不写不涨版本） |
| `--release` | `--sync` + 门禁 + 本地 commit/tag + 运行副本同步与复核（需 `--yes`；无改动时真 no-op） |
| `--push` | 推远端 main 与 tag 并等 GitHub Release（需 `--yes`；本地必须已发布且工作树干净）；可与 `--release` 组合 |
| `--yes` / `-y` | 显式确认写操作；交互终端不带时提示 `确认执行？[y/N]`（默认 N），非交互直接拒绝退出 2 且零写入 |
| `--json` | 机器可读输出：`--check` 输出状态 JSON（inSync/reasons/paramDiff/autoBump/nextVersion…）；`--release/--push` 输出结果 JSON（日志走 stderr） |
| `--dry-run` | 不写任何文件、不需要 `--yes` |
| `--asset <id>` | 显式指定同步的资产；缺省取 `settings.default_style_asset_id`。若它已切到别的资产（如 `paper-sheet-compact-v1`）而没加 `--asset`，脚本拒绝写入并提示 |
| `--settings <path>` | 指定 `settings.json`（默认本机 AnkiHub 配置） |
| `--no-tweak` | 忽略已保存微调，仅同步基础 CSS |
| `--bundle-file <json>` | 离线消费已导出的 bundle（不跑 cargo / 不依赖 AnkiHub 仓库） |
| `--bump auto\|minor\|patch\|major` | 版本号规则，默认 `auto`（仅微调→patch，否则→minor） |
| `--runtime-dir <dir>` | 运行副本目录，可重复；默认 `.user_skills/anki-card-generator` |
| `--python <path>` | 门禁使用的 Python，默认当前解释器 |

退出码：`0` 成功/一致、`10` 有差异（仅 `--check`）、`2` 错误或未确认（写操作缺少用户确认）。

## 三、脚本做了什么（发布时）

1. **导出 bundle**：`cargo run --quiet --manifest-path <AnkiHub>/src-tauri/Cargo.toml --bin style_export -- --out <tmp>`；失败时可直接用 `--bundle-file` 消费手工导出的 bundle。
2. **比对**：style.css 的 md5 / 覆盖层 `/* params: {...} */` 逐项 diff / `PAPER_SHA` / 同步状态；校验模板含 `class="sheet"` 与 `.divider`。
3. **写入**（先备份 `styles/paper/style.css` 到 `.sync-backup/<时间戳>/`）：`style.css`、`PAPER_SHA` 行、`VERSION`、`style_matrix.py` 阈值（仅下调时）、升级说明、`docs/README.md` 索引、四份文档的状态标记块、`style_sync_state.json`。
4. **门禁**：`py_compile scripts/*.py` → `unittest discover -s tests -p 'test_*.py'`（超时 1200s）→ `tests/smoke/run_smoke.py`；可选 `style_matrix.py --themes paper`（自动探测可 `import playwright.sync_api` 的解释器：门禁 python → `sys.executable` → `PY` → `/tmp/pw-venv/bin/python`；全部不可导入才记录「未执行」）。任一必需门禁或已执行矩阵失败立即中止，不提交、不打标、不动运行副本。
5. **本地发布**：`git status` 白名单校验（白名单外改动直接中止）→ `git add -f` 同步文件 → `git commit "release: vX.Y.Z 同步 AnkiHub 默认样式（asset version）"` → `git tag vX.Y.Z` → 按「受控清单」同步运行副本（清单存于运行副本 `.skill-managed-manifest.json`：只覆盖/新增包内受控文件，只删除「上次清单有、本次没有」的受控文件；**永不删除** `.task/`、`.code-review-graph/`、用户自加文件、`.git` 与软链，**永不覆盖/删除** `config.json`；首次无清单同步不删除任何已有文件；仅把本次会被覆盖/删除的文件备份到 `BACKUP_ROOT`）→ 复核运行副本 `VERSION` / md5 / `PAPER_SHA` / `config.json` 未变。
6. **发布后自检**：自动再跑一次 `--check`，必须返回 0（幂等）。
7. **可视核对（可选）**：运行 `python3 scripts/style_gallery.py --open` 生成（或覆盖更新）`docs/样式总览.html`——头部显示默认样式与「已同步到位 / 未同步」实时判定（对比 skill `styles/paper/style.css` 与 AnkiHub 当前默认样式），下方逐套样式给出 4 种题型示例与指纹。

## 四、人工复核清单（脚本会提示）

- 四份文档（`styles/README.md`、`SKILL.md`、`references/delivery.md`、`README.md`）的自动状态块已更新，但正文里的**手写描述**（如「宋体」「零圆角」「答案 1.54」）如与新参数不符，请人工改措辞；
- `style_matrix.py` 阈值若需上调（`metaFontPx` 变大）脚本只提示不自动改；
- 模板若因 `requiresTemplate` 变化报错：人工改 `styles/paper/{qfmt,afmt}.html`、`card_render.templates()`、`anki_restyle.py` 后重跑；
- 升级说明里「验证记录」由脚本回填，若 `style_matrix` 显示未执行而本机有 Playwright 环境，可单独补跑。

## 五、故障与回滚

| 场景 | 处理 |
| --- | --- |
| 门禁失败 | 脚本已中止；修复失败项后重跑 `--release`（未提交，无残留版本） |
| 工作树有无关改动 | 先提交/暂存或清理这些文件，再重跑（脚本不会替你提交它们）；`--push` 要求工作树干净 |
| 本地发布后想回退 | 仅限未推远端且工作树干净：`git reset --keep <发版前提交> && git tag -d vX.Y.Z`；`styles/paper/style.css` 从 `.sync-backup/<时间戳>/style.css` 恢复；运行副本把 `BACKUP_ROOT` 下本次 `runtime-before-v<版本>-<时间戳>` 里的文件按相对路径复制回原处（备份目录含 `_backup-meta.json` 列明文件清单） |
| 远端推送失败 | 不影响本地 commit/tag/运行副本；按脚本输出补推，例如 `git push github main && git push github vX.Y.Z`（tag 必须推到 **GitHub** 才会触发 GitHub Release；`origin` 为 Gitee 镜像不会触发）。推 tag 用规范 GitHub 远端并注意本机 URL rewrite/凭据配置 |
| 导出器失败（cargo 不可用 / 编译失败） | 在 AnkiHub 侧修好导出器，或手工 `cargo run --quiet --manifest-path <AnkiHub>/src-tauri/Cargo.toml --bin style_export -- --out /tmp/bundle.json` 后用 `--bundle-file` 同步 |
| 已发布的版本重复执行 `--release` | 样式一致 + 工作树干净 + tag 指向 HEAD 时真 no-op（不跑门禁、不 commit/tag、不动运行副本）；若 tag 已存在但还有新改动或 tag 不在 HEAD，**拒绝 `--amend` / `tag -f`** 并提示 `--bump` 递增版本号；GitHub Release 侧同样拒绝覆盖已存在 Release 资产 |
| 非交互调用未带 `--yes` | 直接拒绝退出 2 且零写入；由用户手动加上 `--yes` 或改用 AnkiHub 确认弹窗 |

## 六、与 autodev 的关系

- `styles/**`、`VERSION` 在技能仓库属 autodev 保护路径（`protected_globs`），**本同步发布命令由人工在终端执行**，不接入 autodev 自动流水线，也不修改 autodev 配置；
- 因此一次发布包含：样式文件 + 指纹/版本/升级说明 + 门禁结果，可审计、可回滚；
- 任何自动化代理仍不得直接改 `styles/**` / `VERSION`；**也不得在客户端保存微调/切默认资产后自动调用本脚本**——只能由用户显式主动触发（终端 `--release --yes` 或 AnkiHub 确认弹窗），避免频繁发版。

## 七、相关文件

- 导出器与说明：`anki-deck-manager/src-tauri/src/bin/style_export.rs`、`docs/04-开发/修改说明-笔记样式同步技能导出器-2026-12-27.md`
- 同步脚本：`scripts/sync_from_ankihub.py`
- 回归测试：`tests/cards/test_style_sync.py`
- 同步状态：`scripts/style_sync_state.json`
- 最近升级说明：`docs/技能升级说明-<日期>-v<版本>-同步AnkiHub默认样式.md`
- 样式总览（可视核对）：`scripts/style_gallery.py`、`tests/cards/test_style_gallery.py`、产物 `docs/样式总览.html`