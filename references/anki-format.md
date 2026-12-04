# Anki 库与包格式细节

只在排查包结构、跨平台路径、导入异常时读本文件。日常出卡看 `SKILL.md` 即可。

## 1. 数据目录在哪

| 平台 | 路径 |
|---|---|
| macOS | `~/Library/Application Support/Anki2/<profile>/collection.anki2` |
| Windows | `%APPDATA%\Anki2\<profile>\collection.anki2` |
| Linux | `~/.local/share/Anki2/<profile>/collection.anki2` |
| Linux（Flatpak） | `~/.var/app/net.ankiweb.Anki/data/Anki2/<profile>/collection.anki2` |

`<profile>` 是用户建的名字（中文系统常见「账户 1」）。同一台机可能有多个 profile，`anki_profile.py --list` 列全。

**永远不要直接打开原始库写入**：Anki 运行时持有句柄，写入会损坏或触发锁库。只读流程是 `copy2` 到临时目录 → 解析 → 删临时目录。

## 2. 两套 schema

| | 老库（schema 11/14） | 新库（ver ≥ 18） |
|---|---|---|
| 笔记类型 | `col.models` 一列 JSON 全包 | 独立表 `notetypes / fields / templates` |
| 笔记归型 | `notes.mid` | `notes.notetype_id` |
| 模板定义 | JSON 里 `qfmt/afmt` | `templates.config`（protobuf，不好读） |
| 牌组 | `col.decks` JSON 或 `decks` 表 | `decks` 表 |

判断：`select ver from col`。`col.models` 为空字符串基本就是新库。
新库读不到 qfmt 就只数模板个数，不要为此去解 protobuf——出卡用不到。

## 3. 必踩的三个坑

**① `unicase` collation。** 新库 `decks` 表排序用了自定义规则，Python 的 sqlite3 不认识，查询直接报 `no such collation sequence: unicase`。连接后立刻注册：

```python
conn.create_collation("unicase", lambda a, b: (a.casefold() > b.casefold()) - (a.casefold() < b.casefold()))
```

**② genanki 固定写入 `Default` 牌组（id=1）。** 用户把默认牌组重命名成「系统预置」后 id 仍是 1，导入本包时同 id 不同名会互相干扰（重名或改名）。出包后必须解开 zip、从 `col.decks` JSON 删掉除目标牌组以外的项，再压回。

**③ `pip --user` 可能被禁。** 报 `User site-packages are disabled for this Python`。改用 `pip install --target <dir> genanki` 并在脚本里 `sys.path.insert(0, dir)`。

## 4. 包（.apkg）结构

```
xxx.apkg (zip)
├── collection.anki2   # 单库 SQLite，内含 col.models / col.decks / notes / cards
└── media              # JSON，{"0": "filename.jpg", ...}；无媒体时为空对象
```

- `notes.flds` 用 **`\x1f`** 分隔字段，字段数必须等于类型字段数，否则导入后出现空字段或错位。
- 卡片去重靠 `notes.guid`：同 guid 再导入是更新；guid 通常由正文字段算得，**改了正面文案就等于新建一张卡**。
- 导入后牌组归并靠 `deck id`：同 id 同名 → 合并；同 id 不同名 → 容易多出一个牌组。所以批量必须复用 `deck_id`。

## 5. 校验命令（可直接粘）

```bash
APKG=xxx.apkg python3 - <<'PY'
import json, sqlite3, zipfile, tempfile, os, shutil
p = os.environ["APKG"]; d = tempfile.mkdtemp()
with zipfile.ZipFile(p) as z: z.extractall(d)
c = sqlite3.connect(os.path.join(d, "collection.anki2")); cur = c.cursor()
decks = json.loads(cur.execute("select decks from col").fetchone()[0])
models = json.loads(cur.execute("select models from col").fetchone()[0])
m = list(models.values())[0]
print("decks:", [v["name"] for v in decks.values()])
print("model:", m["name"], [f["name"] for f in m["flds"]])
print("notes:", cur.execute("select count(*) from notes").fetchone()[0],
      "cards:", cur.execute("select count(*) from cards").fetchone()[0])
print("bad fields:", sum(1 for (f,) in cur.execute("select flds from notes")
                         if len(f.split("\x1f")) != len(m["flds"])))
media = json.loads(open(os.path.join(d, "media"), encoding="utf-8").read() or "{}")
names = set(z.namelist())
print("media:", media, "| in zip:", all(str(k) in names for k in media))
PY
```

## 6. 媒体与图片

- genanki 的 `Package(deck, media_files=[...])` 才会打媒体；`media_files` 传文件路径，包内按 `0/1/2…` 存成独立 zip 条目，`media` JSON 是 `{"0": "文件名.png"}` 的索引表。
- **两个坑**：① 只传 `Package(deck)` 不传 `media_files`，包内 `media` 是 `{}`，图片全丢；② 出包后为了删 `Default` 牌组会重新压 zip，如果只写回 `collection.anki2` + `media`，数字序号条目会被丢掉，导入照样缺图。`build_apkg.py` 现在遍历整个解包目录重打包，两个坑都堵住了。
- 字段里必须是**包内文件名**：`<img src="ab12cd34-示例图.png">`。写 `/Users/...`、`./img/a.png` 这类本地路径，Anki 只会去 `collection.media` 里找同名文件，结果就是破图。
- 改名规则在 `scripts/media_util.py`：`sha1(文件内容)[:8]-原名`，空格转 `_`、非法字符转 `_`。用内容哈希的好处：项目目录搬家后文件名不变（guid 与媒体指针都不漂移），同一文件多次引用只打一份，同名不同内容不会互相覆盖。
- guid 用**改写前的正面原文**算，不要用带媒体文件名的版本，否则重新出包时媒体名一变就长出一张重复卡。
- 支持 `<img src>`、`<img src='...'>`、Markdown `![](...)`、`[sound:...]` 四种写法；`http(s)`、`data:` 外链不打包；找不到的本地文件会回报 `media.missing`。
- CSS 里加 `img{max-width:100%;height:auto}`，否则大图会撑破卡片（内置 `DEFAULT_CSS` 已带）。
- 官方库支持 `![](img.jpg)` 相对文件名，但那只对 Anki 已收录的媒体有效；出包阶段统一走「改名 + 打包」更稳。

## 7. 与既有库共存的原则

1. 新类型才分配新 id（如 `1800000000001`），别占用户的 id 段；
2. 有现成「正面/背面」类型在用，就复用它的 id 与字段名，导入即并进同一类型；
3. 牌组按用户既有命名风格（多为单层、按领域起名），子域用标签区分，不要造 `A::B::C` 深层嵌套；
4. 标签控制在 2–3 个（主题 + 域 + 等级），用户若本来不用标签，就别指望标签筛选，靠牌组分。
