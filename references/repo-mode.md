# 仓库模式规范（anki笔记）

配合 `references/track-maintenance.md` 第 6–12 节使用。这里记录本机仓库的固定口径、ID 台账与历史坑，出包或整理目录前先扫一遍。

## 1. 仓库根与分类

根目录：`/Volumes/SanDis1TB/anki笔记`（实际使用前核对挂载目录）

| 目录 | 用途 |
|---|---|
| `00-源料/` | 原始开发文档、源码摘录，只读，不改 |
| `10-牌组/` | 成品 apkg + 总表 + figs + gen + _过程 |
| `20-脚本/` | `make_index.py`、`check_decks.py`、`normalize_decks.py`、`build_f10_*.py` |
| `30-文档/` | 目录规范、迁移日志 |
| `90-备份/` | 结构变更前的 tar.gz |

`10-牌组` 一级分类固定八类：

| 分类 | 放什么 | 已有例子 |
|---|---|---|
| `00-在建与归档` | 未成品、停更、书单批次 | `MySQL设计-在建` |
| `01-语言与前端基础` | HTML/CSS/JS、Vue、Python、鸿蒙 | `前端页面开发-代码精讲`、`鸿蒙开发-代码精讲` |
| `02-公司框架与平台` | EUI、移动 H5、F10 | `PC前端框架-代码精讲`、`移动端H5-M8.4-代码精讲` |
| `03-客户端与小程序` | 安卓、苹果、小程序 | `APP-安卓`、`微信小程序基础-代码精讲` |
| `04-AI与智能体` | Agent、模型、Skills | `WK-Agent-智能体开发`、`skills` |
| `05-全栈与后端` | Java、数据库、后端专题 | `后端Java`、`达梦8` |
| `06-业务与解决方案` | 经营分析、服务清单 | `经营分析`、`解决方案` |
| `07-管理与角色` | 项目管理、产品、个人管理 | `管项目`、`管产品`、`管个人` |

新建专题的一级分类（**一级牌组归属**，决定 `10-牌组` 落点与 `--deck` 归属）按 `SKILL.md`「先定笔记分类」规则确定：用户明确指定优先；用户未说明时由 Agent 按内容自定并告知用户，或先问用户，不得静默套默认分类，也不得新建第九类。注意一级归属不等于 atom/卡面 `category`——后者是细粒度知识主题分类（如「构建」「状态管理」），各卡按内容填写、可不同，也不与一级归属强求一致。

## 2. 单牌组目录规范

```text
10-牌组/<分类>/<牌组>/
├── <牌组>.apkg              # 唯一主包，名字与目录一致
├── 卡片总表.md
├── 卡片总表.html
├── README.md                # make_index.py 生成，不要手写覆盖
├── 使用说明.md              # 可选，人工维护，索引脚本跳过
├── figs/                    # <主题>_map.png、<主题>_pits.png、截图
├── gen/                     # deck.json、构建脚本、CSS（可选；存量项目在 _过程/）
└── _过程/                   # 批次 spec、测试-3张.apkg、旧版、构建脚本
```

硬规则：
- 目录名 = 主包文件名 = 包内牌组前缀；子牌组只多 `::01` 这类后缀。
- 一个目录只有一个顶层 apkg；测试包必须放 `_过程/`。
- `README.md` 由 `make_index.py` 重写，别把手工说明写进去；需要长期保留的背景写 `使用说明.md`（可选）。
- 改名/移动/合并前先打 `90-备份/10-牌组-整理前-<时间>.tar.gz`。

历史重命名映射（`normalize_decks.py` 留档）：`anki-达梦8→达梦8`、`APP安卓→APP-安卓`、`APP苹果→APP-苹果`、`前端Vue3TS→全栈开发-前端Vue3TS`、`MySQL设计→MySQL设计-在建`。

## 3. 已交付的代码精讲牌组（ID 台账）

| 牌组 | 笔记 | 子牌组 id | 模型 id |
|---|---:|---|---|
| F10-Java代码精讲 | 68 | 1796297951712–1717 | 1796404004001/002 |
| Vue3基础-代码精讲 | 45 | 1796297951720–1725 | 1796404005001/002 |
| Vue2基础-代码精讲 | 43 | 1796297951726–1731 | 1796404006001/002 |
| 微信小程序基础-代码精讲 | 43 | 1796297951732–1737 | 1796404007001/002 |
| Python基础-代码精讲 | 44 | 1796297951738–1743 | 1796404008001/002 |
| FastAPI基础-代码精讲 | 43 | 1796297951744–1749 | 1796404009001/002 |
| 前端页面开发-代码精讲 | 50 | 1796297951750–1755 | 1796404010001/002 |
| PC前端框架-代码精讲（EUI） | 55 | 1796297951756–1761 | 1796404011001/002 |
| 移动端H5-M8.4-代码精讲 | 53 | 1796297951762–1767 | 1796404011003/004 |
| 移动端H5-M8.2-代码精讲 | 48 | 1796297951768–1773 | 1796404011005/006 |
| 鸿蒙开发-代码精讲 | 61 | 1796297951774–1779 | 1796404011007/008 |

下一套：子牌组 `1796297951780` 起连续 6 个；模型 `1796404011009`、`1796404011010`。不要复用上表任何 id。

注意：上表 11 套是 2026-12-04 之前出的**旧 4 字段**版本（没有 `Category`）。新牌组统一用 5 字段；旧牌组不强制重出。

旧牌组补分类的正确做法：
1. 从旧 apkg 导出笔记，转成 `deck.json`，按章节/知识点补 `category`。
2. **分配新的模型 id**（不要复用旧模型 id），子牌组 id 可复用。
3. 输出到 `_过程/` 新包，先导入预览确认；确认后再替换顶层 apkg，旧包留备份。
4. 跑 `validate_codewalk.py`，旧包只告警“4 字段”，新包必须 `OK`。

扫描已用 id 的命令：

```bash
cd "$REPO/10-牌组" && python3 - <<'PY'
import glob, json, os, sqlite3, tempfile, zipfile, shutil
used_d, used_m = [], []
for p in glob.glob("**/*.apkg", recursive=True):
    d = tempfile.mkdtemp()
    try:
        with zipfile.ZipFile(p) as z: z.extractall(d)
        c = sqlite3.connect(os.path.join(d, "collection.anki2"))
        c.create_collation("unicase", lambda a, b: (a.casefold() > b.casefold()) - (a.casefold() < b.casefold()))
        decks = json.loads(c.execute("select decks from col").fetchone()[0])
        mods = json.loads(c.execute("select models from col").fetchone()[0])
        used_d += [int(k) for k in decks if int(k) != 1]
        used_m += [int(k) for k in mods]
    finally:
        shutil.rmtree(d, ignore_errors=True)
print("deck max:", max(used_d), "model max:", max(used_m))
print("deck ids:", sorted(set(used_d))[-12:])
PY
```

## 4. 模型字段与 CSS

问答模型 `model_type=0`：

```text
Category 知识分类：HTML / CSS / JS / ArkTS / ArkUI / EUI 组件…
Front   题干：<pre class="code"> 代码块 + <div class="ask">问题</div>
Back    2–4 条判据 + <p class="tip">换写法…</p>
Source  文档相对路径 + §章节 + 　｜　笔记生成：YYYY-MM-DD HH:MM
Chapter 子牌组名，如「鸿蒙开发·代码精讲::02 ArkTS 与状态管理 V1」
```

填空模型 `model_type=1`：

```text
Category 知识分类，与问答卡同口径
Text    含 {{c1::答案}} 的原文
Extra   判断依据 / 易错点
Source  同上，必须带生成时间
Chapter 同上
```

卡面结构：
- 顶部两枚标签：橙色 `.cat` 显示 `Category`，蓝色 `.chaptag` 显示 `Chapter`；下面 `front`。
- 问答背面先重复正面再 `hr#answer`，最后 `src`；`Source` 末尾带「笔记生成：YYYY-MM-DD HH:MM」。
- 填空背面 `cloze:Text` + `Extra` + `Source`。
- CSS 关键类：`.card`、`.chaptag`、`.front`、`.back`、`.ask`、`pre.code`、`.src`、`.tip`、`.warn`、`img{max-width:100%}`。
- 代码块底色深色 `#0f172a`、浅色字；不要用 Anki 默认白底代码，长行会看不清。

## 5. deck.json 全字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `subject` | 是 | 牌组主题，也是模型名与总表标题前缀 |
| `category` | 是 | 知识分类默认值；单卡 `category` 可覆盖（如 HTML/CSS/JS、ArkTS/ArkUI） |
| `tag` | 否 | 所有卡片的主题标签 |
| `parent` | 是 | 包内牌组前缀，如 `鸿蒙开发·代码精讲` |
| `out` | 否 | apkg 相对 spec 的路径，默认 `<subject>.apkg` |
| `media_dir` | 否 | 图片根目录，相对 spec，默认 `.` |
| `qa_model_id` / `cloze_model_id` | 是 | 两个模型 id，必须未占用 |
| `decks` | 是 | key → `{id, name, chapter?}`；`chapter` 缺省取 `name` 的 `::` 后半段 |
| `cards` | 是 | 每张 `{deck, type, ...}`，type 为 `qa/cloze/img` |

卡片字段：
- `qa`：`front`、`back`、`source`，可选 `category`、`tags`
- `cloze`：`text`（含 `{{c1::}}`）、`extra`、`source`，可选 `category`
- `img`：`front`、`image`（相对 `media_dir`，如 `figs/hm_map.png`）、`back`、`source`，可选 `category`；脚本把 src 改写为 `<8位hash>-文件名`，并把同名文件 stage 进包，避免不同目录同名图互撞
- `category` 缺省取 spec 顶层；顶层与单卡都为空时构建器直接报错退出。

生成时间由脚本统一追加，spec 里不要自己写“笔记生成”，否则会重复。

## 6. 校验矩阵

| 检查 | `check_decks.py` | `validate_codewalk.py` |
|---|---|---|
| 目录/apkg/总表/figs/README 齐全 | ✅ | — |
| 包内无 `Default` | ✅ | ✅ |
| 多子牌组前缀一致 | 部分 | ✅ `--prefix` |
| 字段结构正确 | 部分 | ✅ |
| Category 非空 | — | ✅ |
| Source 带生成时间 | — | ✅ |
| cloze 含 `{{c1::` | — | ✅ |
| 断裂 HTML 标签 | ✅ | ✅ |
| 图片都在 media 映射 | 部分 | ✅ |
| 卡片数/笔记数 | ✅ | ✅ |

出包后至少跑：

```bash
python3 $SKILL_DIR/scripts/validate_codewalk.py <牌组>.apkg --prefix "<牌组前缀>"
cd "$REPO" && python3 20-脚本/check_decks.py
```

## 7. 历史坑补充

1. **媒体数字名**：apkg 里图片条目叫 `0`、`1`，`media` JSON 才是 `{"0":"figs/hm_map.png"}`。校验必须走映射，直接比 zip 文件名会误报缺图。
2. **HTML 转义**：`Record<string, Object>`、`<em-cell>`、`<van-cell>` 会被 genanki 当非法标签。写进字段前统一 `html.escape`，或写成 `&lt;...&gt;`；`I()` 只用于确实要渲染的标签。
3. **断裂标签**：`</li></b>`、`<b>…</li>`、`</b></code>` 会让 Anki 从该处开始整段加粗；`validate_codewalk.py` 会拦。
4. **md 代码块**：先匹配 `<pre class="code">…</pre>` 转围栏，再剥其余标签，否则泛型被吞成空白。
5. **md 表格**：每张表必须有 `| --- |` 分隔行，否则 GitHub/飞书渲染错位。
6. **BrokenPipe**：`python build.py | head -1` 会让构建在后半段被杀，html 不生成；要截断用 Python 读前几行。
7. **字符串拼接**：`C("""…""")` 返回字符串，后面直接换行写字符串是语法错，必须 `+`。
8. **生成时间**：用户在 2026-12 明确要求每张卡背面标“笔记生成日期+时间”，批量同一分钟即可，别每张都取 now 导致跨分钟不一致。

## 8. 结构变更后的固定收尾

```bash
cd "$REPO"
python3 20-脚本/make_index.py
python3 20-脚本/check_decks.py
```

- `make_index.py` 递归找含顶层 apkg 的目录，按 00~07 分节重写根 `README.md` 与各牌组 `README.md`；`_过程/`、`gen/` 内测试包不计入统计。
- `check_decks.py` 可传完整相对路径或末级目录名；退出码非 0 表示有问题牌组。
- 交付汇报写清楚：牌组数、笔记数、卡片数、体检结果、备份路径。
