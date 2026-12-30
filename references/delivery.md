# 审核、累计交付和五主题验收

<!-- STYLE-SYNC:START -->
> 样式同步状态（`scripts/sync_from_ankihub.py` 自动维护，请勿手改）：v1.33.0 · `paper-sheet-v2`（paper-sheet · 全端阅读优化 v2，v2.2.0）＋39 项微调覆盖层 · 29,871 字符 / 31,382 字节 / 669 行 · md5 `ca2df975…`、sha1[:8] `378f8ccc`（PAPER_SHA）· AnkiHub 微调更新于 2026-12-30 14:13:40
<!-- STYLE-SYNC:END -->

从技能根目录运行，`OUT` 指向一个专题根目录。新流程面向问答两字段和填空 Text/Extra 模型，保留现有模型 ID、牌组 ID、问答字段名以及 GUID 计算方式。旧版五字段代码精讲仍在独立轨道维护。仓库 VERSION 保持原值，以下是工作区升级内容。

## 从原文到累计包

```bash
python3 scripts/delivery.py plan --in "$SOURCE" --out "$OUT" --deck "$DECK" --per-1k 3-6 --max-cards 60
```

`--in` 可重复，`--by-page` 按来源页分批，`--budget-chars` 调节批次大小，`--profile tech|book|article` 透传给分批并决定 `writing-rules.md` 的场景补充规则（文章解读在 `plan` 就要加 `--profile article`）。`plan` 产出 `plan/brief.md`、`plan/writing-rules.md` 与紧凑 `plan/part-XX.md`（原 `part-XX.json`、`split-index.json` 照旧保留供机器读取）。默认只读 `brief.md` 处置失败、跳过与重复文件，并按其中当次有效批次清单工作，不把过期批次混入新稿；多次摄取不删除既有 atoms。外部自包含流程可用 `plan_cards.py split --inline-rules` 恢复旧式每批内嵌规则包。

Agent 先读 `plan/writing-rules.md`（一次）和当次批次的 `part-XX.md`，把预期考点写进 `plan/points.json`（无需为此通读 `source-inventory.json`；它在 `plan` 下作为机器清单保留，排查覆盖时再定点查），再按批次写题。知识点清单和卡片分开维护，否则只能发现未覆盖的块，无法发现同一块里漏写的第二个考点。下面是两个文件的示例，示例 ID 需替换成真实来源。

```json
[
  {"point_id":"cache-period","chunk_id":"CACHE-0001","goal":"缓存有效期"},
  {"point_id":"cache-note","chunk_id":"CACHE-0002","skip_reason":"仅为章节导航，无可考内容"}
]
```

```json
{"atoms":[{"point_id":"cache-period","chunk_id":"CACHE-0001","category":"缓存","type":"cloze","text":"缓存有效期为{{c1::30秒}}。","extra":"从写入时开始计时。"}]}
```

`point_id` 标识一条可复习的知识点，跨批次保持不变。`kid` 是展示编号。`guid` 只用于复用已核实的旧身份，新卡无需填写。输入支持 `{"atoms":[...]}` 及历史顶层数组。普通图片路径相对 `OUT/gen` 或 `OUT`，注意大小写和文件扩展名。

默认口径：**每次生成一个专题至少 1 条笔记要带专题总结图**（`image_scope=topic` + `image_origin=ai_local`（默认本机离线模型，可用即直出、0 公网积分）/ `self`（本机不可用时降级本地非 AI 绘制）/ `ai`（公网 AI 专题总结图，每专题最多 1 张，显式 `--ai-backend online` 才消耗 1 次积分）+ 图注以「专题图：」开头，自绘须含「（自绘）」），缺图会在卡检里报 `topic_illustration_required`；其余配图**按需**且**一律 0 积分本地/原文图，禁止单卡 AI 绘图**，不要求每张卡都有图。累计流程在 `prepare` 之前、atoms 写完后用一条命令直出并写回：

```bash
python3 scripts/card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json
# 如需手工定板块：追加 --outline outline.json；默认 auto 本机可用直出 ai_local、不可用降级非 AI；仅用户明确要求公网 AI 才加 --ai-backend online（出 topic-prompt.md → 出图 → attach --spec，每专题 1 张）
```

若 `topic` 输出 `status=keep`（该载体卡已有 `ai`/`ai_local` 专题图，或本机不可用而保留 `self` 旧自绘图）可直接进入 `prepare`，不会重复消耗 AI 积分；换一张无图卡或加 `--force` 可重画。若载体卡仍是 `self` 旧自绘图且本机模型可用，默认 `topic` 会自动升级重画为 `ai_local`（不返回 `keep`）。累计交付历史账本里已有专题图（`self`/`ai`/`ai_local`）会自动沿用。只有旧式独立 `merge` 已产出 `gen/cards.json` 时才改用 `--cards "$OUT/gen/cards.json"`。原文图/自绘结构图可直接挂在 atoms 上；单卡补图只用 0 积分本地绘制：结构图用 `diagram --point-id <id> --type … --spec …`（archify），纸感主题图用 `render --point-id <id> --provider drawio`（兜底 Pillow），单卡禁止 AI（`spec` 已停用、`attach --origin ai` 写回单卡会被拒绝）；`check_cards.py` / `delivery.py` 对非专题 AI 图报 `ai_image_non_topic`、超配额报 `ai_image_over_budget`，旧专题续写可显式加 `--allow-legacy-ai`。详见 [专题总结图与按需配图](topic-illustrations.md)。

```bash
python3 scripts/delivery.py prepare --out "$OUT" --deck "$DECK" --deck-id "$DECK_ID" --model-id "$QA_ID" --cloze-model-id "$CLOZE_ID"
```

新专题 ID 应先用 `python3 scripts/id_alloc.py --root "$REPO"` 核对。未提供 `--deck-id` 时先复用本专题台账 `gen/deck.json`，首次无台账则由 `id_policy.py` 扫描本地与只读 AnkiConnect 自动分配不冲突的父牌组 ID（默认模型仍为共用 `1800000000200`/`1800000000202`，也可显式传 `--model-id`/`--cloze-model-id` 覆盖）。`--chunks` 和 `--atoms` 可指定非默认输入。`--subdeck chapter` 按章节分套，补交延用同一设置。`--category` 是默认知识主题分类兜底（atom 自带细主题优先），`--deck-category` 可选记录一级牌组归属到台账顶层 `deck_category`（两者分离，不互相覆盖）。`--style` 取 paper、classic、cornell、code 或 dark，未指定时优先采用历史主题，首次取全局默认。`--profile` 与 `--claims`、`--code-root`、`--code-map`、`--quote-source`、`--figure-map`、`--web-media-root` 传给卡检。默认检查配图并要求至少 1 条专题总结图（`image_scope=topic`，本地 `self` 或 AI `ai` 均可；缺图报 `topic_illustration_required`），其余按需并按 `--profile` 给比例告警；只有专题明确要求每张卡都有图时才加 `--require-all-images`，旧专题兼容可用 `--allow-no-topic-image`（`--allow-no-self-image` 同义别名）与 `--allow-missing-image`。

**页面配图（`page_live` 实拍 / `page_mock` 静态复刻）**：`prepare`/`publish` 会自动校验 `plan/pages.json`（存在即校验；带 `--code-root`/`--code-map` 的代码解读交付**必须**有 `plan/pages.json`，确实没有前端页面时写空清单加 `reason`）：清单里每个 `selected=true` 的页面必须在 `gen/figs/pages/_report.json` 有成功截图、图片/HTML 哈希与文件一致、报告来源与清单一致，并且至少被一张卡引用；卡片引用静态复刻却标成 `page_live`（或反之）、图注与来源类型不一致都会硬拦。审核简报 `review/brief.md` 的「配图来源」行新增 page_live / page_mock 计数与清单校验行（选中/命中/已挂卡），`交付说明.md` 也写明两类页面图张数；累计交付冻结媒体时原样保留来源标记。旧专题放宽显式加 `--allow-missing-page-shots`（缺图/缺报告降为告警，冒充类仍拦）。

## 逐条语义审核

`review/merge.json` 记录格式问题、合并来源和冲突，`review/quality.json` 记录确定性卡检。默认只读 **`review/review-packet.json`** 做语义复核：顶层 `evidence` 对共享原文只存一份精简 chunk（`text`/`heading`/`rel`/`loc`），每条任务含 `point_id`、16 位 `fingerprint`、`evidence_ids`、精简 `candidate`（去掉 `kid`/`guid`/`generated_at`/`media_snapshot`/`chunk_id`/`chunks`，填空去掉派生的 `front`/`back` 以 `text`/`extra` 为准）、精简 `warnings` 以及有改动时的 `previous`。`review/tasks.json` 与指纹完整字段保持原格式供脚本与旧测试兼容，正常 Agent 复核不用同时打开。是否同一知识点、错误选项为什么错、提取的数字属于哪个对象等需要语义判断。脚本不调用在线模型。不要用统一的通过理由代替复核。

将逐条结论写到 `review/decisions.json`。`fingerprint` 可填 `review-packet.json` 中的 16 位短指纹或 `tasks.json` 的完整指纹（短指纹要求 ≥16 位十六进制且在本批完整指纹中唯一，否则视为待审核）。通过必须附理由，其他决定、缺记录和过期指纹均留待处理。

```json
[
  {"point_id":"cache-period","fingerprint":"3f9a1c2e8b4d6071","decision":"pass","reason":"原文明确为写入后30秒，挖空范围包含单位。"},
  {"point_id":"cache-size","fingerprint":"8a4d6e0f19b2c3d4","decision":"pending","reason":"原文只说明了默认容量，缺少最大容量的依据。"}
]
```

```bash
python3 scripts/delivery.py publish --out "$OUT" --deck "$DECK" --deck-id "$DECK_ID" --model-id "$QA_ID" --cloze-model-id "$CLOZE_ID"
```

| 结果 | 处理办法 |
|---|---|
| 同题不同答案、缺图、数字无依据、未审核 | 查看 `review/待处理.md` 和 `pending.json`，其余可交付卡照常出包 |
| 上一版已合格，本次改稿未通过 | 保留上一版卡和配图，新稿单列待处理 |
| 仅修复一批卡 | 两次命令同时使用 `--atoms "$OUT/plan/atoms/part-02.json"`，沿用原 point_id，完整包包含此前交付的卡 |
| 更换配图 | 使用新路径，已有相同引用默认沿用冻结副本；重跑 `card_illustration.py` 时默认保留已有图，`--force` 才重画 |
| 无新增通过项 | 原包保持不变，`published=false`。查看本次 review 文件，旧交付说明对应旧版本 |
| 来源块 ID 冲突、牌组漂移、身份冲突或包体检失败 | 停止发布，核对原始资料和台账，保持旧成果。不要通过改 GUID 或删除旧卡解决 |

`review/brief.md` 汇总语义审核任务数、待处理明细（point_id + 原因）、problems/warnings 按 code 计数、变更计数和来源块覆盖率/未覆盖块，**日常验收只看它即可**。`plan/knowledge-points.json` 列已覆盖和未覆盖来源、失败文件、待处理和跳过项（覆盖率按有效来源块去重，不能替代语义核对）。`review/changes.json` 是本轮拟变更，`delivery/changes.json` 是已发布差异；只有定点排查时才打开这些大 JSON。`delivery.py` 的 stdout 输出紧凑单行 JSON，命令行遇到 `ValueError` 时在 stderr 输出单行 `{"ok":false,"error":"..."}` 并以退出码 1 结束，不再倾倒整段 traceback。

## 常见报错与退出码速查

| 现象 / 退出码 | 原因与处理 |
|---|---|
| stderr `error` 含 `topic_illustration_required`（`prepare` 退出码 1） | 缺专题总结图。对本批 `plan/atoms/part-*.json` 跑一条 `card_illustration.py topic --atoms "$OUT"/plan/atoms/part-*.json`（默认 auto：有 Chrome 优先 poster 排字合成，无 Chrome 降级本机 ai_local，再降级 draw.io/Pillow 并写 manifest，0 公网积分）后再 `prepare`（不要指向尚未生成的 `gen/cards.json`）；走公网 AI 三步（`--ai-backend online`）时才需要再走 `attach --spec` |
| `publish` 输出 `published:false` | 仍有 pending/待审核，或无新增通过项；看 `review/brief.md` 补 `decisions.json` 或修 atoms。只有 `published:true` 才替换包 |
| 卡片进入 `pending.json` 但历史卡仍在 | 正常保护：新稿未过审不会覆盖上一版合格卡；同题改答案/缺依据/指纹过期会单列原因 |
| `anki_import.py` 退出码 6 | 导入校验已通过但 AnkiWeb 同步失败或 `usn=-1` 未归零；联网后用 `--sync-only` 重试，勿重复导入生成额外副本 |
| `doctor` 退出码 1 | 除 `config.json` 外有代码文件 sha256 差异（`same:false`；本地 `config.json` 差异单列在 `config_overrides` 不影响退出码）。同步运行副本用 `sync_from_ankihub.py` 的受控清单同步或 `update_skill.py`（自动外部备份、保护 `config.json` 与 `.task/`），**不要手工 `rsync --delete`** |

## 历史迁移和恢复

1. 先备份旧专题。将原始两字段 `gen/cards.json` 和对应已交付 APKG 放在可读位置，按旧卡人工核实唯一 point_id。保持原样式、模型、牌组、字段和原始题干。自定义旧 GUID 要保留。已有图和音频须可读取。
2. 首次 prepare 与 publish 都带 `--baseline-apkg "$OLD_APKG"`。脚本从包中逐条核对 GUID、模型 ID 和牌组 ID。没有可靠旧清单或对应关系时停止，不猜配对。旧包可作为只读输入，不覆盖旧路径。
3. 此后保留 `gen/identity.json`、`gen/cards.json`、`gen/deck.json`、`gen/assets` 和 `delivery/cards.apkg`。重复发布时检查清单与包的摘要。必要时从同一份备份整体恢复。发布按文件同目录暂存、逐一替换，进程内失败逆序恢复。断电或进程被强杀无法保证整批原子性，需先核对备份和 `.delivery.lock`。
4. 问答 GUID 沿用实际牌组名和原始 front，填空沿用实际牌组名、cloze 和原始 text。已核实的同一知识点沿用保存的 GUID。导入时只使用最新完整 APKG，TSV 供查阅，不要再叠加导入。真实客户端的更新选项和本地修改可能影响结果。

## 主题维护与验收

日常出包读取实际 `styles`。v1.17.0 的默认 `paper` 启用 C「书卷阅读」，v1.19.0 起升级为「全端阅读优化 v2」，v1.20.0 起再叠加 AnkiHub 已保存的微调覆盖层（PC 宽屏与手机同款：题卡暖黄底＋左金棕条、答卡「答案」胶囊、选项逐行；题干宋体 19px/1.25、答案 17px/1.54、代码 13px/1.4、辅助信息 10px 浅灰斜体、零圆角零间距、文字块间距 0.6×；`PAPER_SHA e8973cbc`，`md5 1a83986c`），直接运行 `style_matrix.py --themes paper` 验收，无需再次应用补丁。五主题 CSS 和 Cornell HTML 的 [历史人工维护补丁](anki-themes.patch) 及 [C 方案补丁](paper-reading-c.patch) 仅用于对应旧基线，不要向已升级版本重复应用。新样式补丁由维护者独立审核，使用 `--patch-file <路径> --themes paper` 在临时副本验收；脚本不向受保护目录注入样式。已有客户端自定义样式和模板需分别核对，单独同步共享排版无法替换整套主题，升级技能也不会自动修改 Anki 现有笔记。

```bash
python3 scripts/style_matrix.py --patch --channel chrome --out "$REPORT/chrome"
python3 scripts/style_matrix.py --patch --channel msedge --out "$REPORT/edge"
python3 scripts/delivery.py doctor --copy "$RUNTIME"
```

`--patch` 只在临时副本应用并自动清理。人工合入后去掉该参数，直接验收本地样式。需本机具备 Python Playwright、目标浏览器、genanki 和 patch。只读 doctor 对比手册、脚本、主题、模板、版本和参考资料内容；本地 `config.json` 配置差异单独列在 `config_overrides`（并给出 `config_same`），不计入 `same` 与 `differences`。退出码 1 表示存在受控代码/样式差异，不会自动同步。

每个浏览器检查 5 主题 × 6 题型 × 5 宽度，覆盖双面及夜间。测试使用包内字段和模板，模拟本技能使用的字段展开，核查 HTML 预览、GUID、溢出、长行横滑及行号位置、宽表、图像、来源展开、数字与对比度。这里只覆盖合成样例和浏览器可见文字。真实 Anki Desktop、AnkiMobile、AnkiDroid 需要另外验证，尤其是翻面、夜间切换、图片放大和重导后的学习进度。

