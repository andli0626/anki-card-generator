> 分轨参考。两字段批量制卡以 [主流程](../SKILL.md) 为准。下文中直接合并、修改 gen、导入、维护和历史五字段命令只适用于相应的独立任务，不能用于已启用台账的专题。Anki 同步失败（「集合文件过大」）、类型数量暴涨等自愈见 [集合体检与同步自愈](sync-recovery.md)。

## 故障处置

| 现象 | 原因 | 处置 |
|---|---|---|
| `meta_missing: 作者,发布时间` | 页面结构变了或非公众号站点，脚本没抓到 | 解读稿写「未获取」，**不要猜**；确实需要时在 md 文件头手工补 `> 作者：…` 再重跑 ingest |
| atoms 里写了 `layer` / `image_origin`，`cards.json` 里却没有 | 旧版 `merge` 的 `build_card()` 不透传这两个字段 | 已修（1.3.0）：有则透传、无则不写键；确认用的是新版 `plan_cards.py` |
| 卡片 `source` 里没有原文链接 | 元信息写在文件级 `files[].meta`，旧版只读 `chunk["meta"]` | 已修：merge 改读文件级 meta；抓取头要写 `> 原文地址：…`（不是 `> 来源：…`） |
| 抓下来的 md 里有一个只有「来源：链接」的碎块 | 旧版文件头用 `> 来源：`，不在 `META_KEYS` 里 | 已修：文件头改用 META_KEYS 键，该行会被 ingest 抽进元信息、不再进正文块 |
| 一图流 / 长图文章抓完只有图、没有文字 | 信息全在图里 | 跑 A0.5 `article_ocr.py --source $OUT/source`；OCR 文本标「待校对」，事实条目标 `status: ocr` |
| `article_ocr.py` 退出码 3 | 没有 `swiftc` / 非 macOS | 按提示降级：Read 打开图人工读，或走外部 OCR 技能；不要在没有文字依据时硬拆点 |
| `--quote-source` 报 `quote_not_verbatim`，但引用其实来自图片 | OCR 文本与原图排版有出入 | 解读稿注明出处为 OCR；引用改短或改成转述 |
| 推广话术被当成作者主张出了卡 | `promo_signals` 只标记、不自动删 | 看 `source/fetch.json` 的 `promo_signals`，推广段落不出卡；按软文可信度分级处理 |
| `check_cards --profile article` 报 `layer_missing`（硬错误） | article 档要求每卡标分层 | 补 `layer=source/read/mine`；历史文章包不传 `--profile article` 即保持旧行为 |
| `no such collation sequence: unicase` | 新版库 `decks` 表用了自定义排序 | 连接后 `create_collation("unicase", ...)`，`anki_profile.py` 已内置 |
| `User site-packages are disabled` | 该机禁 `pip --user` | 用 `--target`（脚本已自动） |
| 导入后多出一个 `Default` 牌组 | genanki 固定写入 id=1 | 出包后删该 deck 再压包（`build_apkg.py` 已做） |
| 导入后类型重复 | 模型 id 与既有不同 | 复用既有 `model.id` 与 `fields` |
| 导入后卡片进了别的牌组 | `deck_id` 变了 | 沿用上次的 `deck_id` |
| 导入后图片不显示 / 显示「缺失媒体文件」 | ① 图片没进包（`media` 为空或重打包时漏掉数字序号文件）② 字段里留了本地路径，Anki 只认 `collection.media` 里的文件名 ③ CSS 里 `img` 没设宽度，图撑破卡片 | 用现在的 `build_apkg.py`：自动收集、改名、写入 `media`、重打包全量条目；校验看 `media.in_package` 与 `absent_local_path`；CSS 已内置 `img{max-width:100%}` |
| 图片显示成破图但 `media.count` 正常 | 两个源文件同名被覆盖，或引用名与包内名不一致 | 脚本已用「哈希前缀-原名」防重名；手改过 `front/back` 就别再手写文件名，重跑脚本 |
| 图片点不动 / 放不大 | ① 模型模板里没有放大脚本（旧包导入的模型）② 字段里手写了 `<img>` 且被 CSS 裁掉 | 用 `build_apkg.py` 重出包并重导（同 deck+front 只更新字段）；脚本在 `qfmt/afmt` 末尾注入点击放大逻辑，点图全屏、再点/按 Esc 还原 |
| 想画工程目录/模块/包结构图，手画太乱 | 没有绘图能力 | 用 `scripts/tree_diagram.py --from-dir <根> --depth 2` 自动扫描；要把关键文件写进图里用 `--spec tree.json`；画完 `--attach cards.json --cards 3,7` 直接挂卡 |
| 想画架构图/设计图/流程图/时序图/ER/类图/状态机 | 目录树与概念图画不了正式代码结构 | 用 `scripts/code_figure.py render --type ... --spec ... --out ...`：按 dialect 路由 drawio（设计图 `groups`+`nodes`+`edges`，可编辑 `.drawio`+校验；`--from python <pkg>` 建源码依赖图）/ archify（泳道图，`legend:false` 关英文图例）/ graphviz（`code_diagram.py` 六类 spec，从 `tests/code_diagram/specs/` 改写）；先 `code_figure.py doctor --json`；样例在 `tests/code-figure/specs/`；路由表与坑见 `references/code-diagrams.md` |
| 组合/聚合箭头方向画反 | 菱形要在「整体」端 | `code_diagram` 类图把整体写在 `from`、部分写在 `to`；`inherit/implements` 三角指向父/接口 |
| 时序图消息错位、note 斜穿生命线 | actors id 与 messages 对不上 / note 未同行 | `from/to` 必须是 `actors[].id`（脚本会报错）；note 用 `after` 指消息序号，脚本自动水平挂到该行 |
| 状态图终态不显示文字 | `kind=end` 的 `label` 留空 | 填 `label` 自动用「◉+粗边框」画法；要纯终止符才留空 |
| 结构图/代码图里中文变成方框 | dot 默认字体无 CJK 字形 | `--font "PingFang SC"`（macOS）/ `"Noto Sans CJK SC"`（Linux）；或装 `fonts-noto-cjk` |
| 结构图太宽/太高，手机看不清 | 节点过多或层深 + 横向布局 | 降 `--depth`、拆成 2–3 张（总览/内部/包结构）、或 `--rankdir TB`；节点 >25 一律拆 |
| 一张结构图挂了 5 张卡 | 图册化，不是记忆卡 | 一图最多 3 卡且问法不同（分几组/这层放什么/改动落哪）；超了就把图拆细 |
| 卡检报 `topic_illustration_required` | 每次专题至少 1 条笔记要带 专题总结图（`image_origin=ai` + `image_scope=topic` + 图注「专题图：」开头） | 跑 `card_illustration.py topic --atoms OUT/plan/atoms/part-*.json`（旧式独立 merge 用 `--cards OUT/gen/cards.json`）默认本机离线模型可用就直出 ai_local、不可用降级本地非 AI 并写回；旧专题兼容可加 `--allow-no-topic-image`（`--allow-no-self-image` 同义别名） |
| 卡检报配图比例过高／过低 | 默认按需配图时仍按 `--profile` 给建议区间告警 | 按 `image.ratio` 与建议区间（tech 15–45% / book 20–50% / article 20–45%）检查；只补真正需要图解的卡，不要为凑比例加图 |
| 卡检报 `image_required` | 只有显式开启 `--require-all-images` 才报 | 专题确实要求每张卡都有图时再补齐，否则去掉 `--require-all-images`；`--allow-missing-image` 仅为旧命令兼容 |
| 同内容出现两张 | 更换了 `front` 文案 | 稳定 guid 依赖 `front`，改写文案即视为新卡 |
| `ingest` 报 `low_text` | 扫描件/图片型 PDF，抽不出正文 | 先 OCR（`verified-image-ocr` / mediakit），再喂 md |
| 切块把整节吞进表格 | 段落紧贴表格行，没有空行 | 源文件表格前后留空行；脚本已做「短引导句并入表格」的兜底 |
| PDF 抽取失败 | 该机没装 `pypdf` | 按脚本提示 `pip install --target <Caches>/pypdf pypdf` |
| `plan_cards.py merge` 提示 chunk 不存在 | atoms 里的 `chunk_id` 写错/串批 | 只用 `part-XX.md` 列出的 id，重新 merge |
| 公众号/网页抓下来全是字、没有图 | 图片是 `data-src` 懒加载 + Referer 防盗链，`web_fetch` 只返回正文 | 先跑 A0 `fetch_web.py --url`，再拿产出的 md + media 走 ingest |
| 所有卡的 `source` 都是一模一样的文章标题 | 原文没有小节标题（`headings: 1`），切块只继承了 H1 | 抓取阶段看 `headings:` 输出；正文其实是「一、」「二.」「写在最后」这类中文序号时新脚本已能识别，仍为 1 就在 md 里手工补 `##`，再重跑 ingest→split→merge |
| `headings: 0`、`candidates: N` | 小节是**裸短句**（无编号无标记，和正文一样一行） | 看候选文本确认是标题后重抓加 `--promote-candidates`；候选有误就手工补 `##` |
| 公众号抓完 media 目录几十 MB、apkg 巨大 | 原文配图是**动图 GIF 被存成 .jpg**（上百帧、单张 7–9MB） | 已修：`fetch_web.py` 下载后嗅探真实格式、动图取首帧、>900KB 重编码、超宽缩放；旧目录用 `rm -rf source ingest plan` 重抓即可 |
| 抓技术站/博客，正文里混着导航条和目录树 | 页面没有 `#js_content`，旧版直接取 `<body>` | 已修：按 class/id 找正文容器 + 丢弃纯链接行；`images` 只剩 logo/二维码时说明正文选对了但原文确实没配图 |
| 抓下来的代码缺花括号、缩进乱 | 旧版把单独一行 `}` 当「残留标点」删掉 | 已修：`<pre>` 抽成占位符再还原成 ``` 围栏，代码原样保留 |
| 图片能看到但 Anki 里不显示 | 扩展名与真实格式不符（GIF 存成 .jpg），Anki 渲染失败 | 同上，重抓让扩展名与文件头一致 |
| `source` 太长、手机信息条被撑爆 | 出处把文档级 H1（文章标题）也拼进去了 | 已修：只有一个层级的标题视为文档标题，不进 `source`；拼出的出处压到 42 字内 |
| 配图清单看不出哪张图属于哪一节 | 旧版只平铺 24 条路径、第 25 张起折叠 | 已修：每行带像素/体积/所在 chunk/挂卡提示，上限 60 张；仍找不到就 Read 打开图看 |
| 一张图挂了 4 张以上卡 | 图册化，不是记忆卡 | `check_cards.py` 报 `image_overused`；拆成不同图或改文字判据，一图最多 3 卡 |
| 归档 `卡片总表.md` 里判据粘成一行 | 旧版 md 导出直接剥 `<li>`，没有换行 | 已修：`<li>` 还原成「- 」列表行，重跑 `build_preview.py` 即可 |
| 预览 HTML 里没有图，Anki 里却有 | `build_preview.py` 旧版只渲染 front/back，没读 `image` 字段 | 已修：预览会拼 `.figure` 并收集 `image`；`media` 输出应等于配图卡数 |
| 导入报 `Close the affected editor before this API write` | Anki 里有编辑/浏览器窗口占着集合 | 先关掉浏览窗口（⌘W）或退出编辑器，再 `importPackage` |
| 来源只显示「（一）信息处理」，看不出是哪一章 | 旧版只取标题栈最后一级 | 已修：`source` 取最后两级（`01 痛点 > （一）信息处理`），重跑 merge 即可 |
| 题型比例和 `--type-mix` 差很多但没提示 | 旧版只报偏差，不告警 | 已修：`type_mix_off` 在偏差 >12pp 时提示，补拆/删减对应题型 |
| `check_cards.py` 退出码 1 | 有硬问题（结构/原子性/grounding…） | 看 `problems` 逐条改 atoms，别绕过校验出包 |
| 卡片背面只有一句散文 | 拆点没做判据化 | 按 `references/note-methods.md` 补 2–4 条可勾选判据 |
| `anki_import.py --ping` 退出码 2 | Anki 没开 / 插件没装 / 装了没重启 | 先 `open -a Anki` 等 5–10 秒；确认 `addons21/2055492159/__init__.py` 在；刚装完必须完整退出 Anki 再打开（`open -a` 连点两次只会开两个窗口，不会加载新插件） |
| 导入后牌组不在「F10 开发」下面 | 牌组名用了 `>` 或 `-` | 牌组名统一 `::`；已导入的用 `createDeck` + `changeDeck` 迁移卡片，再 `deleteDecks` 删旧牌组，别重新出包 |
| 导入后卡片翻倍 | 牌组名变了，guid（牌组名+正面）跟着变 | 改名前先迁移牌组再删旧包；同名的重复导入只会更新字段。**把旧的单牌组专题直接改成 `父::章节` 子牌组同样会翻倍**：先在 Anki 内 `createDeck`+`changeDeck` 迁移，或接受一次性重建并清理旧牌组；新专题无此历史包袱 |
| 手机上宽表格/长链接把卡片撑出屏幕 | 旧 CSS 无断词与横滑容器，预览页也缺 viewport | 已修：`_align.css` 加 `overflow-wrap:anywhere`、表格/代码块卡内横滑、安全区；预览模板加 `viewport-fit=cover`。重出包/重新生成预览即可；写作上仍应把超宽表拆成多条列表卡（见 `note-methods.md` 手机写作规则） |
| 手机上长行代码滑不动、右边被裁掉 | 共享规范被 `white-space:pre-wrap !important` + `overflow-x:hidden !important` 覆盖（逐行 span 又是 `white-space:pre`，既不折行也不横滑） | 已经定为「单行 + 块内横滑」：`mobile_check.py` 看 `code_clipped`（>0 即被裁），`anki_import.py --sync-styling --dry-run` 看模型是否 `stale` 再 `--sync-styling`；别再往 `pre.code` 加 `pre-wrap`/`hidden`，`tests/code/test_code_mobile_css.py` 会拦 |
| 卡片里出现两个代码框（代码一个、输出一个） | 还在用 `<pre class="out">` 单独放运行结果 | `scripts/inline_code.py --cards <cards.json> --normalize` 并进代码块末尾写成 `// 输出：…`，幂等可反复跑 |
| `// 输出：1` 和真跑结果不一致 | 凭印象写的运行结果 | 真跑 `demo/DNN_*.java` 再抄；散在各卡的断言集中到 `demo/verify/` 一个程序里跑 |
| 子牌组只有两三张卡、牌组树很碎 | 章节切得太细或该章内容本来就少 | `check_cards.py` 的 `subdeck_too_fragmented` 仅警告不阻断；把该章并回上一级（merge 用 `--subdeck-level` 调高层级，或 atoms 用 `deck` 指定父名），不要为凑章节硬拆 |
| 装插件后「工具 → 插件」里多一条 | AnkiConnect 已生效 | 不需要就删掉该插件并重启；已导入的卡不受影响 |
| 导入成功、张数也对，但 Anki 主界面看不到新牌组 | 牌组名用了 `::`，但父牌组没有独立 deck 条目，牌组树整支不显示 | 用 `createDeck("父牌组名")` 补建父级；验证要看 `deckNames` 里父子两级都在，不能只看 `--expect` 通过 |
| 刚装完 AnkiConnect，端口仍连不上 | 插件需重启 Anki 才加载；`osascript ... to quit` 常被权限违例 (-10004) 拦截 | 用 `kill -TERM <PID>` 优雅退出（SIGTERM 让 Anki 自行保存），再 `open -a Anki`，等 8765 监听后 ping |
| 微信读书按键后页码不变 | 后台 HID 事件被丢弃 / 窗口未前置 / osascript 权限违例 | 用 C1 的 `weread_capture.py`（NSWorkspace 前置 + `CGEventPost(kCGHIDEventTap)`），不要走 osascript |
| 截图带粗黑边或切掉正文 | Retina 窗口边框 / 深色主题导致自动检测失效 | `--crop auto` 失败时显式 `--crop x,y,w,h`，或 `--crop none` 后手工裁 |
| `page_shots.py` 每页都截到同一条启动动画/加载条 | 无头模式下 rAF 驱动的开场动画被节流或冻结，等多久都不结束 | 顶层 `base` 直接给主界面 hash（启动钩子命中 hash 就跳过动画），加载态/登录页单独用 `phase:"boot"` + `base:""` 重载后短等再截 |
| 截图全是错误页/首页，`route` 明明写对了 | 单文件应用的状态对象是 `const S`，没挂 `window`，`evaluate` 里读写 `window.S` 拿到 undefined | `setup` 里统一写 `typeof S !== 'undefined' ? ... : 0`；且先进有权限的基线路由再调 `go(key)`，直接改 hash 会被渲染入口回落 |
| 截图是空壳页（建模/初筛/修复结果区都是占位） | 这些页面只展示完成态，缺前置状态 | 用 `setup` 置终态（完成标记、阶段、百分比）再 `go()`；空态与完成态各拍一张，`expect_route` 防拍错页 |
| 补一章后 `gen/cards.json` 里老卡全重写、配图字段没了 | 用 `merge` 全量重建，它不保留手挂的图与 kid | 补章走 `append_chapter.py`（只 merge 本章、正面查重、kid 续号、写前备份），不要重跑 `merge` |
| 章节边界判断错、多截一章 | 拼图缩略图误读页码 | 只用 `page-map.json` 的 OCR 复核 + 全尺寸图判定；删越界图后清 text/text2 重跑 |
| OCR 行尾断字、形近字、表格错位 | Vision 对低分辨率/多列排版识别有限 | 放大 2× + autocontrast + SHARPEN 已内置；仍错就对照原截图人工校对，表格/代码直接重建 |
| 图片引用 MISSING | 页码补零位数不一致（2 位 vs 3 位） | 截图统一 `--pad 3`，并逐个修正 Markdown 引用 |
| 体检报「media 清单中的文件未进包」但图其实在包里 | 旧版 `verify_apkg.py` 拿 media 的**值**（文件名）比对 zip，而 genanki 用**键**（数字序号 0/1/2…）命名文件 | 已修：键/值两种命名都兼容；并新增「字段引用了包内找不到的图片」检查（`dangling_refs`） |
| 填空卡配了图却不显示 | 旧版 `build_apkg.py` 只在非 cloze 分支处理 `image`，cloze 的 `_image` 没设置 | 已修：cloze 也收集媒体，图渲染到 `Extra` 答案面 |
| 填空卡面只有一个空【】、看不到答案 | 挖空内容本身是标签名（`{{c1::<applet>}}`），渲染前 `plain()` 先跑 `<[^>]+>` 去标签，把挖空整段吃掉 | 已修（1.2.4）：`plain()` 先把 `{{cN::…}}` 抽成占位符，处理完再还原，挖空里的 `< >` 转成 `&lt; &gt;` 按字面显示；`check_cards.py` 新增 `cloze_blank_vanished`，挖空为空或只剩排版标签就报错 |
| 技术站抓下来的 md 里出现 `## public void start()`、`## 序号 方法描述` 这类脏标题 | `--promote-candidates` 只按「短句 + 后接长段」判形状，代码行与表头形状相同 | 已修（1.2.4）：候选过滤新增字符集拦截（括号、尖括号、等号、分号、箭头、竖线）、代码关键字开头、表头词 + 空格；仍有残留就剥掉 `##` 只留 H1，页级溯源足够 |
| 重出包导入后卡片翻倍 | guid 基准被从「原始 front」改成「包装后的 HTML front」 | guid 固定用原始 `front`（cloze 用原始 `text`）；迁移历史包时把旧 apkg 的 guid 写进 `cards.json` 的 `guid` 字段 |
| 问题/答案仍然居中、①②③ 挤成一段 | 旧模板 CSS 写死 `text-align:center`；答案用分号连写不换行 | 已修：`styles/_align.css` 强制左对齐（`!important`）+ `card_format.normalize_answer()` 编号逐行；重出包即生效 |
| 章节笔记一张配图都没有 | 只把整屏截图嵌进 Markdown，没裁图挂卡 | 走 C3.5：`weread_figures.py --detect` 找书中图 + `concept_diagram.py` 自绘结构图；其余需要图解的卡按需用 `card_illustration.py diagram/render --point-id` 本地补图（0 积分，禁止单卡 AI）；专题必做的 专题总结图另用 `card_illustration.py topic` 生成 |
| 页码复核「看着都对」，其实进了错章 | 旧版把底部条里任何数字都算命中，页脚年份/图注数字会假通过 | 已修：左页码只认左半页、右页码只认右半页，或整屏出现成对 `N/N+1`；出现别的页码对记 `mismatch_pairs`；要阻断加 `--strict` |
| 重跑一次裁图，自绘图/结构图全没了 | 旧版 `--apply` 会清空所有已有 `image` | 已修：默认保留 + 写 `cards.pre-figures.json` 备份；整批替换要显式 `--replace` |
| 自绘图在手机上看不清、字被挤成一团 | 横版、节点过多、字号太小 | `concept_diagram.py` 默认竖排、宽 ≤1080px、节点 ≤12、标题 ≤14 字；超限会告警，按提示拆图 |
| 候选图检测出一堆整页/空白 | `--detect` 只是启发式，把页面噪声也当图 | 结果必须看 `figs/_review/candidates.png` 勾选；整页图版用 `full`，跨中缝用 `LR`，其余手写 `box` 精修 |
| 解读写成了摘抄 | 全章都是定义卡，没有主张/论证/边界 | 按 `references/weread-interpretation.md`：每章至少 1 张主张卡 + 1 张前提假设卡，写不出主线句就回读 |
| 解读交付没有书籍整体介绍 | 跳过 C0.6，只有解读稿与卡片，读者不知道这本书是什么、从哪读起 | 跑 `weread_intro.py` 生成 `notes/书籍介绍.md`，补全「这本书讲什么」「阅读建议」，`--check` 通过再交付 |
| 笔记导出入口没有封面 / 评分 | 笔记 txt 不带封面图，可能也不带推荐值 | `weread_intro.py` 对缺项写「未获取」；补一张微信读书详情页截图 → `weread_cover.py --image … --json > "$OUT/book-cover.json"` → 重跑 `--force`；不 AI 造封面、不用网图冒充、不换算 10 分制 |
| `weread_intro.py --check` 报 `placeholder_left` / `advice_no_chapter_ref` | 「待补充」没填，或阅读建议是空话没点名章号 | 补全「这本书讲什么」5 项与「阅读建议」6 项，先读/精读/可略读至少两项写「第 N 章」+ 理由 |
| 重导后张数对，但卡片还是旧内容/旧样式 | 只查了 `getDeckStats`；同 id 旧模型 CSS 没被覆盖、字段没更新 | `--import` 默认内容级校验会报 `fields_missing_in_anki` 或「CSS 缺共享排版规范」；CSS 残留加 `--sync-styling`，字段没更新查 guid 是否漂移 |
| 导完图是破图 | 图在 apkg 里，但没落到 `collection.media` | 内容级校验的 `media.missing` 会列出缺的文件；重新导入包（Anki 会补媒体），别手工改字段 |
| 想复核已导入的牌组、但不想再导一次 | — | `--apkg <包> --check-only --deck "<牌组名>" --expect <张数>`，退出码 5 即内容不符 |
| Anki 里找不到第 X 章、以为「导入失败」 | 换过配置档/清空过牌组，本机 collection 与上次会话不是同一份 | 先 `findNotes` 按内容关键词全局找，再看 `deckNames`；确认确实没有再按全新导入处理，别凭记忆判断「会翻倍」 |
| 子牌组名变成 `01 01 需求落地` | 章节标题自带序号，`merge` 又加了一次 `{idx:02d}` | 已修：与序号相同的前缀先剥掉再渲染；历史牌组改名会改 guid，别为了美化去动已导入的名字 |
| `build_apkg` 报 `Tag "0 基" contains a space` | 标签里有空格（genanki 硬限制） | 标签去空格（`0基`、`Getset`），atoms 写完先扫一遍 `tags` |
| `ingest_source.py` 报 `unrecognized arguments: --theme` | 该脚本没有 `--theme` 参数 | 主题只影响 `merge --deck` 与目录名，ingest 只收 `--in/--out` |
| `code_scan` 把示例工程/子包全扫进来，页面数虚高 | 工作空间根下套着多个应用，`--root` 指到了父目录 | 用 `--only "模块A,模块B,scripts,docs"` 裁作用域；判据是模块数与 `estimated_cards` 落到可交付量级，不是越大越全 |
| `check_cards` 报 `code_line_out_of_range`（宿主文件只有 13–25 行） | `refs` 按印象写了行号，真实逻辑在组件包文件里 | 以 Read 的行号为准，指向 `epoint-bug-vue/src/router/static.js` 这类承载逻辑的文件；宿主文件只在接入处引 1–2 行 |
| 代码轨道一堆 `ungrounded_term/number` 警告 | chunks 是中文解读稿，术语/数字来自源码与 SQL | 属预期噪声，以 `problems` 为准；真要压掉就把关键词写进解读笔记原句 |
| `code-map.md` 没有「目录骨架」/`lifecycle` 为空 | 旧版 `code_scan` 只统计规模，不采集目录与生命周期线索 | 重跑 `code_scan`（新版输出 `structure`/`lifecycle`）；`--only` 范围内本来没有测试/部署文件时为空属正常，章节里写「当前无」 |
| 目录职责一栏写成了「其他/资源」 | 目录名不在启发式关键词里，或用了前缀式命名（`xxx-component` 早期版本匹配不到） | 读码后人工改「每个目录负责什么」；规则只做初稿，不当作事实 |
| 目录结构图节点挤成一团 / 只看见一层 | 顶层模块太多、`--depth` 太大或没指定展开 | `--depth 2` + `--expand "模块A,模块B"`（只展开重点模块），顶层 >12 个先合并或分两张图 |
| 环境/部署章节全是「待确认」 | 只扫了代码，没读构建文件与配置 | 用 `code-map.md` 的「生命周期线索」按图索骥，读 `pom.xml`/`package.json`/`application*.yml`/`scripts/*.sh` 后补命令与成功标志 |
| 卡里写了端口/版本，换机器就错 | 把环境快照写成了知识 | 改写成「判断方法 + 出处」，或注明「以 `application.yml:12` 为准，换环境要改」 |


## 6. 仓库模式：目录、命名与备份

适用：要长期维护、按技术栈成套出卡、并入本机 `/Volumes/SanDis1TB/anki笔记`。

```text
anki笔记/
├── 00-源料/                 # 原始文档，只读
├── 10-牌组/                 # 成品，按 00~07 分类
│   └── <分类>/<牌组>/
│       ├── <牌组>.apkg
│       ├── 卡片总表.md / .html
│       ├── figs/            # 手绘图解、截图
│       ├── gen/             # 构建脚本与 deck.json（存量牌组放在 _过程/）
│       ├── _过程/           # 批次 spec、测试包、旧版、构建脚本
│       ├── README.md        # 索引脚本生成，勿手改
│       └── 使用说明.md      # 可选，人工补充，索引脚本不覆盖
├── 20-脚本/                 # make_index.py / check_decks.py 等
├── 30-文档/                 # 规范、迁移日志
└── 90-备份/                 # 结构变更前的 tar.gz
```

分类只有八类，新牌组必须落进其中之一：`00-在建与归档`、`01-语言与前端基础`、`02-公司框架与平台`、`03-客户端与小程序`、`04-AI与智能体`、`05-全栈与后端`、`06-业务与解决方案`、`07-管理与角色`。

分类选择遵循 `SKILL.md`「先定笔记分类」规则：用户已指定分类直接采用；未说明时按内容自定并告知用户，或先让用户输入分类，不得静默套默认分类或留空。

命名硬规则：
- **目录名 = apkg 文件名 = 牌组名前缀**（`鸿蒙开发-代码精讲/鸿蒙开发-代码精讲.apkg`，包内 `鸿蒙开发·代码精讲::01 …`）。
- 不加 `anki-` 前缀；平台名统一 `APP-安卓` / `APP-苹果`；在建牌组加 `-在建` 后缀。
- 中文名用全角间隔号 `·` 连接主题与卡型，子牌组用 `::01`、`::02` 两位序号。

动目录结构（改名、移动、合并、拆包）前先备份：

```bash
cd "$REPO" && tar -czf "90-备份/10-牌组-整理前-$(date +%Y%m%d-%H%M).tar.gz" 10-牌组
```

## 7. 多子牌组 + 多笔记类型

> 轨道 A（文档拆点）的按章子牌组用 `plan_cards.py chapters` + `merge --subdeck chapter`，数据模型是顶层 `decks` + 卡级 `deck`（见 A1.5/A4、cards.json 结构）；本节是轨道 B 代码精讲的独立 `build_codewalk.py` schema（`decks` 字典 + 卡级 `deck` 代号 + Category/Chapter 字段）。两套流程不要混用脚本。

代码精讲固定 6 个子牌组，最后一个是改错题；每套 45–65 条笔记：

```text
<主题>·代码精讲::01 基础与工程
<主题>·代码精讲::02 核心语法
<主题>·代码精讲::03 组件与状态
<主题>·代码精讲::04 布局与交互
<主题>·代码精讲::05 路由、请求与数据
<主题>·代码精讲::06 改错题：……
```

两个模型，字段不许混：
- 问答/看图：`Category`、`Front`、`Back`、`Source`、`Chapter`
- 填空：`Category`、`Text`、`Extra`、`Source`、`Chapter`（`model_type=CLOZE`）
- `Category` = **笔记的分类**：可填仓库一级分类（`01-语言与前端基础`），也可填更细的知识分类（`HTML`、`CSS`、`JS`、`ArkTS`、`ArkUI`、`EUI 组件`）。卡面顶部渲染成橙色标签；`deck.json` 顶层给默认值，单卡可用 `category` 覆盖，同一套牌组保持同一口径。分类未由用户明确时按 `SKILL.md`「先定笔记分类」自定并告知或询问用户，不得留空或写「未分类」。
- `Chapter` 存子牌组名（含序号），旁边渲染成蓝色标签。
- `Source` 末尾**必须**追加 `　｜　笔记生成：YYYY-MM-DD HH:MM`（本地时间），这是用户的固定要求；总表页头和每张卡也要能看到。
- 两个标签都必须非空；校验器会拦空的 `Category` 和缺时间的 `Source`。

用 `deck.json` 一次出多牌组（`scripts/build_codewalk.py`）：

```json
{
  "subject": "鸿蒙开发·代码精讲",
  "category": "ArkTS/ArkUI",
  "tag": "鸿蒙 HarmonyOS ArkTS",
  "parent": "鸿蒙开发·代码精讲",
  "out": "dist/鸿蒙开发-代码精讲.apkg",
  "media_dir": ".",
  "qa_model_id": 1796404011007,
  "cloze_model_id": 1796404011008,
  "decks": {
    "O1": {"id": 1796297951774, "name": "鸿蒙开发·代码精讲::01 工程与配置"},
    "O6": {"id": 1796297951779, "name": "鸿蒙开发·代码精讲::06 改错题：状态、路由与权限"}
  },
  "cards": [
    {"deck": "O1", "type": "qa", "category": "ArkTS",
     "front": "<pre class=\"code\"><code>@Entry @Component\nstruct Index {}</code></pre><div class=\"ask\">@Entry 与 @Component 各自管什么？</div>",
     "back": "<ul><li>@Entry 标记页面入口</li><li>@Component 标记可复用组件</li></ul><p class=\"tip\">换写法：去掉 @Entry 后只能被引用，不能独立成页。</p>",
     "source": "03-移动端/鸿蒙/01-工程结构.md §1.2"},
    {"deck": "O2", "type": "cloze", "category": "状态管理",
     "text": "@State 修饰的变量变化会触发 {{c1::UI 刷新}}。",
     "extra": "仅组件内部可改；跨组件用 @Link/@Provide。",
     "source": "03-移动端/鸿蒙/02-状态管理.md §2.1"},
    {"deck": "O6", "type": "img", "category": "ArkUI 布局",
     "front": "看图找错：为什么列表不刷新？",
     "image": "figs/hm_pits.png", "back": "<ul><li>数组元素直接赋值，引用没变</li></ul>",
     "source": "03-移动端/鸿蒙/06-改错题.md"}
  ]
}
```

```bash
python3 $SKILL_DIR/scripts/build_codewalk.py --spec gen/deck.json --check
python3 $SKILL_DIR/scripts/validate_codewalk.py dist/鸿蒙开发-代码精讲.apkg --prefix "鸿蒙开发·代码精讲"
```

`build_codewalk.py` 会：建多个子牌组、按 `type` 选模型、写入 `Category` 与 `Chapter` 双标签、收集 `figs/` 媒体、在每条 `Source` 末尾追加生成时间、剔除 `Default`、可选导出 `卡片总表.md/.html`；`--check` 出包后立即硬校验。

## 8. 代码精讲卡怎么写

卡面顶部固定两枚标签：橙色 `Category`（这条卡属于 HTML/CSS/JS 还是 ArkTS/ArkUI…）+ 蓝色 `Chapter`（第几章）；正文才是代码与问题。

问答卡正面 = 真实代码块 + 一句问题，背面 = 判据 + 换写法：

```html
<pre class="code"><code>const { data } = await request.get('/api/user')
if (!data) return</code></pre>
<div class="ask">这段请求代码少判了什么，会导致什么？</div>
```

背面 2–4 条，每条能被勾选：

```html
<ul>
  <li>少判 <code>code !== 0</code>：接口 200 但业务失败时仍往下走</li>
  <li>少判空数组：<code>data.list</code> 为 undefined 时渲染报错</li>
</ul>
<p class="tip">换写法：把判错收口到请求拦截器，页面只处理成功分支。</p>
```

硬要求：
- 代码必须来自真实文档/源码，截 5–20 行，保留能看出问题的上下文；不写伪代码、不写整文件。
- 一卡只问一个点：这段为什么错 / 这行删了会怎样 / 这两个写法的差别。
- 答案要落到具体行/具体字段，禁止“注意规范”“整体良好”。
- 每套配 2 张手绘图解：`<主题>_map.png`（语法地图）、`<主题>_pits.png`（六个坑），用看图卡挂进去。
- `image` 写 `figs/x.png` 即可；出包时脚本把字段 src 改成 `<8位hash>-x.png` 并 stage 同名文件，Anki 只认包内文件名，不要手写 hash。
- 含泛型、自定义标签的代码一律转义：`Record&lt;string, Object&gt;`、`&lt;em-cell&gt;`；直接写 `<em-cell>` 会被 genanki 判为非法 HTML。
- 填空题一句只挖 1 个空，`Extra` 写判断依据，不重复原文。

## 9. ID 分配（不得冲突）

出包前先查已用段位，新牌组顺延，禁止复用：

| 用途 | 已用区间 | 下一个 |
|---|---|---|
| 代码精讲子牌组 | `1796297951687`–`1796297951779` | `1796297951780` 起，连续 6 个 |
| 代码精讲问答/填空模型 | `1796404010001`–`1796404011008` | `1796404011009` 起，每套 2 个 |
| F10 主体系列模型 | `1796404001001`–`1796404009002` | 不复用 |
| 其他历史牌组 | 按同族前缀各自段位（如 `18000000000xx`、`17965000000xx`） | 扫描同前缀最大值 +1，不跨族取全局 max |

规则：
- 子牌组 id 与模型 id 都必须是稳定正整数，同一套内唯一；重复导入靠 id 归并。
- 新专题先跑 `python3 scripts/id_alloc.py --root <牌组根或仓库根> --subs <预计子牌组数>`：递归汇总本地 `cards.json`/`deck*.json` 已用 ID，并默认只读查询 AnkiConnect（`--no-anki` 可关）的牌组与模型 ID 一并避让，输出空闲父 ID 与 `父+100` 起的子 ID 段；给 `--base` 时做冲突校验（有冲突退出码 1）。脚本只建议、不改文件。直接跑 `merge`/`delivery` 不传 `--deck-id` 时也会由 `id_policy.py` 按「台账 > 自动避让分配」解析，不再默认 `1800000000201`。
- `1800000000200`（问答模型）、`1800000000202`（填空模型）为当前默认共用模型 ID；字段结构兼容时不要每专题新造模型。
- 模型名带主题：`<主题>·代码精讲（<框架>）·问答` / `·填空`，避免导入后出现一堆同名类型。
- 续写既有牌组：复用原 deck id / model id，只加笔记，不新建。

## 10. 分类整理、索引与体检

结构变更后固定三步：

```bash
cd "$REPO"
python3 20-脚本/make_index.py       # 递归扫 10-牌组，重写根 README 与各牌组 README
python3 20-脚本/check_decks.py      # 递归体检：apkg/总表/figs/README、Default、字段、断标签
python3 20-脚本/check_decks.py "02-公司框架与平台/PC前端框架-代码精讲"
```

`check_decks.py` 支持传完整相对路径或末级目录名；退出码非 0 就是有问题牌组，修完再交付。`normalize_decks.py` 保存分类迁移映射，只用于追溯，不重复执行。

索引口径：只把**含顶层 apkg 的目录**算成品牌组；`_过程/`、`gen/` 里的测试包不计入统计。README 自动生成，人工说明写 `使用说明.md`。

## 11. 本仓库已知坑（出包前逐条排）

| 坑 | 现象 | 处置 |
|---|---|---|
| genanki 固定写 `Default` | 导入后多一个默认牌组 | 出包后解包删 id=1，再压回；`build_codewalk.py` 已内置 |
| 未转义标签 | `invalid html: <em-cell>` 警告，卡面错乱 | 代码统一 `html.escape` 或 `&lt; … &gt;` |
| 断裂标签 | `</li></b>`、`<b>…</li>`、`</b></code>` 导致整段残留加粗 | 出包前正则拦截，`validate_codewalk.py` 已查 |
| 媒体被改名 | apkg 内图片是 `0`、`1` 数字名 | 校验读 `media` JSON 映射，不能拿原名比 zip 条目 |
| md 导出吞代码 | 泛型 `<T>`、`<string>` 被当标签剥掉 | 先保护 `<pre class="code">` 再剥标签，最后还原为围栏代码块 |
| md 表格错行 | 表头下缺分隔行 | 每张表补 `| --- |` |
| `| head -1` | BrokenPipe，后面的 html 没生成 | 不接 `head`；需要截断用 Python 读前 N 行 |
| 字符串拼接 | `C("""…""")` 后直接跟字符串报语法错 | 显式写 `+` |
| 生成时间 | 用户要求每张卡可追溯 | `Source` 末尾统一追加本地 `YYYY-MM-DD HH:MM`，批量同一分钟 |

## 12. 新增一套代码精讲牌组：照做清单

> 本节是轨道 B（固定六段式框架教学）的清单。**解读真实业务工程/多模块仓库并产出解读笔记**走轨道 D：先读 `references/code-interpretation.md`，用 `code_scan.py` + `interpret_init.py` 起步，不要套用下面的固定 6 子牌组。

1. 读源料：`00-源料/<技术栈>/`，确认版本（M8.2 / M8.4 / 鸿蒙 API 版本），不同版本必须分开建牌组。
2. 定 6 个子牌组名，写 `deck.json`（放 `gen/`；存量项目的构建脚本在 `_过程/`），分配 id（第 11 节）。
3. 写 3 张样卡（qa / cloze / img 各 1），`build_codewalk.py --check` 通过后给用户抽检。
4. 按子牌组批量写卡，每批 15–20 张，随时 `validate_codewalk.py`。
5. 画 2 张图解（语法地图 + 六个坑），放 `figs/`，挂成看图卡。
6. 出正式包到 `10-牌组/<分类>/<牌组>/`，生成总表 md/html。
7. 视需要写 `使用说明.md`（版本差异、更新方式）；构建脚本与 spec 放 `gen/` 或 `_过程/`，不要散在根目录。
8. 跑 `make_index.py` + `check_decks.py`，0 问题再交付。
