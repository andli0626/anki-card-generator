# 工程结构图（graphviz）：目录树 / 模块分层 / 包结构

> 面向「代码工程、系统架构、目录结构」这类**原文没有图、但看图比读字快**的知识点。
> 脚本：`scripts/tree_diagram.py`。产物：PNG + 同名 `.json`（节点/边/尺寸，供复盘）。
> 默认配色 `paper`，与卡片默认样式同色系，挂到卡上不突兀。

---

## 1. 什么时候该画

| 该画 | 不该画 |
|---|---|
| 一个仓库/工程的目录怎么分（代码结构卡） | 只有两三个文件的简单改动 |
| 多模块依赖方向、分层职责 | 与卡片问题无关的装饰图 |
| Java 包结构（action/service/domain） | 纯概念、纯观点题（没有空间关系） |
| 请求链路、采集链路的阶段划分 | 原文已有清晰截图/官方图（直接用原图） |
| 系统子系统/功能地图 | 需要精确数值、却用图形示意代替表格 |

画图选择口径：**「不看图说不清、看了图一眼记住」才画**；画出来只是把文字搬到框里的，不画；需要配图的卡可按需用 `card_illustration.py --point-id`，不要求每张卡都有图。

---

## 2. 两种用法

### 2.1 自动扫描（目录树，最省事）

```bash
python3 scripts/tree_diagram.py --from-dir <工程根> --depth 2 \
  --out img/01-repo-tree.png --title "code/ 13 个工程"
```

- `--depth`：往下扫几层，默认 2（根 → 一层子目录 → 二层）。
- `src` / `main` / `java` 这类**结构性外壳目录自动跳过**，避免每个模块都挂一个 `src/` 叶子。
- 每个节点自动标注：`java N`（递归统计 .java 数）+ `N 项`（直接子项数）。
- `--expand <目录名>`：把这几个目录在节点内展开成表格（如 `--expand epoint-igs-web`），展开后不再画子节点，避免重复。
- `--no-java-count`：非 Java 工程（前端/文档）关掉 java 统计。
- 排除规则内置：`.git` `target` `node_modules` `dist` `build` `__pycache__` `logs` `tmp` 等。

### 2.2 声明式（模块分层 / 想把关键文件写进图里）

写 `tree.json`：

```json
{
  "title": "war 内部三块",
  "theme": "paper",
  "root": {"label": "epoint-igs-web", "note": "war · 唯一部署单元"},
  "nodes": [
    {"id": "java", "label": "src/main/java", "note": "仅 4 个类"},
    {"id": "res", "label": "src/main/resources",
     "rows": [["jdbc.properties", "主库连接"], ["jws.properties", "功能开关"]]},
    {"id": "web", "parent": "java", "label": "…"}
  ]
}
```

- `id` 唯一；`parent` 省略时挂在根下；`parent` 指向别的 `id` 即可画多层。
- `rows` 是二维数组，每行「左侧名称（加粗标题下第一行不算）+ 右侧弱化注释」，用来列关键文件/子目录。
- 一个节点要么 `note`（一行小字），要么 `rows`（表格），不要都塞。
- 想让某节点成为一组的底色，加 `"rows"` 即自动用 group 色。

```bash
python3 scripts/tree_diagram.py --spec tree.json --out img/02-war-tree.png
```

---

## 3. 参数速查

| 参数 | 说明 |
|---|---|
| `--theme paper/classic/code` | 配色。paper 与卡片默认样式同色系；code 深色适合终端截图混排 |
| `--rankdir LR/TB` | `LR`（左→右，适合树）为默认；`TB` 适合层级少的图 |
| `--font "PingFang SC"` | 中文缺字（方框/豆腐块）时显式指定本机字体 |
| `--dpi 200` | 默认 200；文字挤就 240，包体大就 160 |
| `--mermaid` | 额外输出 `.mmd`，可直接贴进 Markdown/文档 |
| `--attach cards.json --image img/x.png --cards 3,7 --caption "…"` | 把图挂到指定卡（1-based 卡号） |

`--attach` 只改指定卡的 `image`/`image_caption`（可选 `--group`），不动其它字段，并回打印 `image_ratio`（按需配图时参考建议区间；显式 `--require-all-images` 时才逐卡必配）。

---

## 4. 画完必做的复核（不要跳过）

1. **看图**：用 Read 打开 PNG（大图先 `sips -Z 900` 缩小再读），确认三件事——中文没变方框、没有文字被框裁掉、父子关系一眼能看懂。
2. **看尺寸**：`sips -g pixelWidth -g pixelHeight`。宽 > 2000 或高 > 3000 时手机端要缩放很多，改用 `--depth 1` 或拆成两张图。
3. **看节点数**：脚本会打印 `nodes`。超过 ~25 个节点就该拆图或收一层，图册化没人背。
4. **挂卡**：同一张结构图最多挂 3 张卡，且问法必须不同（如「分几组」「这层放什么」「改动落在哪」）。

---

## 5. 常见坑

| 现象 | 原因 | 处置 |
|---|---|---|
| 报「未找到 graphviz 的 dot」 | 没装 graphviz | `brew install graphviz` / `sudo apt install graphviz` |
| 中文显示成方框 | dot 默认字体无中日韩字形 | `--font "PingFang SC"`（macOS）或 `"Noto Sans CJK SC"`（Linux） |
| 每个模块都挂个 `src/` | 未跳过结构外壳 | 默认已跳过；自定义工程名撞车时改 `COLLAPSE_DIRS` |
| 图超宽、手机看不清 | 节点太多或 rankdir=LR 且层级深 | 降 `--depth`、拆图、或改 `--rankdir TB` |
| 展开目录后出现重复节点 | 表格展开仍递归画子节点 | 已修：含 `rows` 的节点不再递归 |
| 图注写成「示意图」 | 没有可判据信息 | 图注写清「看哪几个分支/哪层放什么/数值是多少」 |
| 出包后图不显示 | `image` 用了绝对路径或文件不在 cards.json 同级目录 | `image` 用相对 cards.json 的路径；`build_apkg.py` 会自动改名为包内哈希名 |

---

## 6. 与出卡流程的衔接

```bash
# 1) 画图（放 <OUT>/img/）
python3 scripts/tree_diagram.py --from-dir <repo>/code --depth 2 --out "$OUT/img/01-tree.png"

# 2) 写卡时给卡加 image/image_caption（atoms 或 cards.json 均可）
#    或在 cards.json 成型后统一挂：
python3 scripts/tree_diagram.py --attach "$OUT/cards.json" --image img/01-tree.png \
  --cards 2,5 --caption "看四组模块与各自的 java 数量"

# 3) 预览 + 出包 + 体检（图会一起进包）
python3 scripts/build_preview.py --cards "$OUT/cards.json" --out "$OUT/卡片总表"
python3 scripts/build_apkg.py --cards "$OUT/cards.json" --out "$OUT/<牌组>.apkg"
python3 scripts/verify_apkg.py --apkg "$OUT/<牌组>.apkg" --expect-cards <张数> --deck "<牌组名>"
```

要点：结构图是主题配图的一种：**单图最多 3 张卡**；工程类笔记建议 2–3 张结构图（总览 / 内部 / 包结构），其余真正需要图解的卡按需用 `card_illustration.py diagram --point-id`（archify）或 `render --point-id --provider drawio`（兜底 Pillow）补本地单卡图（0 积分，禁止单卡 AI）；每次专题必须另生成 1 条专题总结图（默认 `card_illustration.py topic --atoms ...` 一条命令本机模型可用直出 ai_local、不可用降级本地非 AI 并写回，`image_origin=self`、`image_scope=topic`；显式 `--ai-backend online` 才走公网 AI，每专题最多 1 张），不要求每卡都有图（见 `references/topic-illustrations.md`）。
