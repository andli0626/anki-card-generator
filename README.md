# anki-card-generator

把文档、文件夹或网页文章拆成知识点，产出「康奈尔笔记 + Obsidian 双链 + Anki 卡片」的完整技能。
问答为主，混填空/判断/选择；每张卡带分类、生成时间与来源；支持按需配图与图片点击放大。

## 安装

```bash
ln -s "$PWD" ~/.agents/skills/anki-card-generator
```

技能入口是 `SKILL.md`，Agent 按其中的 A0–A7 流程执行；脚本只做确定性部分（切块、校验、出包、导入），语义拆点由模型完成。

## 快速跑一遍

```bash
OUT=./tmp/run
python3 scripts/fetch_web.py --url "<文章链接>" --out $OUT/source      # 网页/公众号（含图片）
python3 scripts/ingest_source.py --in $OUT/source --out $OUT           # 或直接 --in <文档/文件夹>
python3 scripts/plan_cards.py split --chunks $OUT/ingest/chunks.json --out $OUT/plan --topic "<主题>"
# 按 part-01.md 写 $OUT/plan/atoms/part-01.json
python3 scripts/plan_cards.py merge --chunks $OUT/ingest/chunks.json --atoms $OUT/plan/atoms/part-*.json \
  --out $OUT --deck "<牌组名>" --deck-id <稳定id> --style classic
python3 scripts/check_cards.py --cards $OUT/gen/cards.json --chunks $OUT/ingest/chunks.json
python3 scripts/build_apkg.py --cards $OUT/gen/cards.json --out $OUT/<牌组>.apkg --style classic
python3 scripts/build_preview.py --cards $OUT/gen/cards.json --out $OUT/卡片总表 --style all
```

可选：`scripts/anki_import.py --ping / --import` 通过 AnkiConnect 直接导入本机 Anki。

## 目录

- `SKILL.md`：工作流、排版口径、故障处置
- `scripts/`：抓取、摄取、分批、合并、校验、出包、预览、导入
- `styles/`：classic / paper / cornell / code / dark 五套卡片样式
- `references/`：卡片笔记法与康奈尔笔记参考

## 依赖

Python 3.8+；`genanki` 由 `ensure_genanki.py` 自动装到缓存目录；PDF 需 `pypdf`；macOS 的 doc/docx 走 `textutil`。
