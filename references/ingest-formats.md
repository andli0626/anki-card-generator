# 输入摄取：格式、分块与回退

`scripts/ingest_source.py` 把「一个文档」或「一个文件夹」变成可复现的 `chunks.json`。目标是：任何一段原文都能回溯到「文件 + 章节 + 行/页」，且切块不切断代码与表格。

## 一、格式矩阵

| 格式 | 提取方式 | 依赖 | 质量 | 失败回退 |
|---|---|---|---|---|
| `.md` `.markdown` `.txt` | 直读，编码探测 `utf-8` → `utf-8-sig` → `gb18030` | 无 | 最好，标题栈完整 | 仍乱码则报 `encoding`，要求另存 UTF-8 |
| `.html` `.htm` | `HTMLParser` 取正文，保留 `h1–h4` | 无 | 好，样式脚本已剔除 | 正文过短（<200 字）报 `low_text` |
| `.docx` `.doc` `.rtf` | macOS `textutil -convert txt -stdout` | 系统自带 | 中，标题样式会丢层级，按空行与短行推断 | `textutil` 失败 → 报 `convert_failed`，要求另存 md/txt |
| `.pptx` | zip + XML，按 slide 抽 `<a:t>`，slide 标题作 heading | 无 | 中，图表与备注丢失 | 无文本 slide 计入 `empty_slides` |
| `.pdf` | `pypdf`（装到技能依赖缓存，`pip install --target`） | 需联网一次 | 中，双栏/表格易错行 | 无 pypdf 或抽出字符 < 200/页 → 判为扫描件，提示走 `pdf` 技能或 `verified-image-ocr` |
| `.csv` `.tsv` | 按行成表块，首行作表头 | 无 | 好 | — |
| `.xlsx` `.xls` | **不处理**，先交给 `sheet` 技能转 csv | — | — | 明确提示转换后重跑 |
| 图片 / 扫描 PDF | **不处理 OCR** | — | — | 提示走 `verified-image-ocr` |

> PDF 依赖只影响 PDF；其余格式装不上 pypdf 也能跑。

## 二、分块规则

1. **前沿 metadata**：文件开头 `> 原文地址 / 所属平台 / 导出时间 / 更新时间` 抽到文件级 `meta`，不进正文块；`原文地址` 会拼进出处。
2. **标题栈**：`#`→`h1`、`##`→`h2`…`h4` 封顶；每块记 `heading: ["一级", "二级", "三级"]`。
3. **代码块与表格整体成块**：``` 围栏、`<pre>`、markdown 表格、HTML 表格都不切；超长代码块（>2000 字）单独成块并标 `kind=code`。
4. **段落合并**：按空行切段，合并到 `--max-chars`（默认 800）；超限按句号/分号/换行切，保留 1 句重叠。
5. **最短块**：< `--min-chars`（默认 200）的块并入上一块，避免出一堆孤立标题。
6. **去噪**：连续空行、页码行（纯数字）、目录点线（`....`）、`导出时间：`、重复段落（同 sha1 只留一份）。
7. **图片**：`![](images/x.png)` 与 `<img src>` 抽到 `chunk.images`，正文保留原引用（出包时由媒体收集器处理），不写绝对路径。

## 三、文件夹遍历

- 白名单扩展名：`md markdown txt html htm docx doc rtf pptx pdf csv tsv`。
- 跳过：`.git/`、`node_modules/`、`.obsidian/`、`__pycache__/`、`.DS_Store`、隐藏文件、>20MB 文件。
- 排序：按路径自然序（数字段按数值比较），保证两次运行顺序一致。
- 去重：同内容（sha1 相同）只保留第一份，其余计入 `duplicates`。
- 上限：一次最多 200 个文件；超了先分批。

## 四、出处字段生成规则

```
<相对路径> §<最末一级 heading>
```

- 有 `原文地址` 时追加：`（原文：http://…）`，便于文档改版后回查。
- 行号区间写进 `chunks.json` 的 `loc`，卡片出处不展示行号（太长），只展示路径与章节。
- 同一文档多块出卡时，出处保持同一格式，便于按出处批量回改重出。

## 五、失败处置

| 现象 | 判定 | 处置 |
|---|---|---|
| 乱码（大量 `�`） | `encoding` | 要求另存 UTF-8，或指定 `--encoding gb18030` |
| 抽出字符 < 200/页 | `scanned` | 扫描件，走 `verified-image-ocr`；不要硬出门卡 |
| `textutil` 非 0 退出 | `convert_failed` | 让用户另存 md/txt，或改用 `word` 技能提取 |
| 长文无任何标题 | `flat` | 按每 800 字 + 首句成块，heading 记为 `第 N 段` |
| 表格错行 | `table_shift` | PDF 表格易错，建议核对后手工修；或改用原 Excel |
| 同一文件重复导入 | `duplicate` | 按 sha1 跳过，不重复出卡 |
