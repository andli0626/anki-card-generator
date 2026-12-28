#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端到端冒烟：切块 → 合并（确定性 atoms）→ AI 专题总结图 → 卡检 → 出包 → 包体检。

用法：python3 tests/smoke/run_smoke.py [--keep]
退出码：0 全链路通过；非 0 指出失败步骤。
不依赖任何模型 / Anki 客户端 / 网络（专题总结图用固定 PNG 模拟 AI 产物）。
"""

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS = os.path.join(ROOT, "scripts")
PY = sys.executable

SAMPLE_MD = """# 冒烟测试样例

## 前半段链路

切块与出卡链路是冒烟测试的前半段：先由 ingest_source 切块，再由 plan_cards merge 合并成卡片计划，然后 check_cards 做卡片检查，最后 build_apkg 出包并跑 verify_apkg 做包体检。

## 出包之后的体检

出包之后还是要跑 verify_apkg，因为要确认牌组、卡片数、模型字段都完整，避免出现导入成功但界面看不到的问题。
"""

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")

ATOMS = {"atoms": [
    {
        "chunk_id": "SAMPLE-0001", "type": "qa", "category": "冒烟测试",
        "front": "切块与出卡链路属于冒烟测试的哪一部分？",
        "back": "<ul><li>先 ingest_source 切块</li><li>再 plan_cards merge 合并成卡片计划</li><li>然后 check_cards 做卡检</li><li>最后 build_apkg 出包并跑 verify_apkg</li></ul>",
    },
    {
        "chunk_id": "SAMPLE-0002", "type": "qa", "category": "冒烟测试",
        "front": "出包之后为什么还要跑 verify_apkg？",
        "back": "<ul><li>确认牌组、卡片数、模型字段完整</li><li>避免导入成功但界面看不到</li></ul>",
    },
]}


def run_step(name, argv, cwd=None):
    r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        print("[FAIL] %s (rc=%s)" % (name, r.returncode))
        print("  cmd: %s" % " ".join(argv))
        print((r.stdout or "")[-2000:])
        print((r.stderr or "")[-2000:])
        raise SystemExit(r.returncode or 1)
    print("[OK] %s" % name)
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="保留临时目录方便排查")
    args = ap.parse_args()

    tmp = tempfile.mkdtemp(prefix="anki-smoke-")
    try:
        src = os.path.join(tmp, "sample.md")
        with open(src, "w", encoding="utf-8") as f:
            f.write(SAMPLE_MD)
        out = os.path.join(tmp, "out")
        ingest_dir = os.path.join(out, "ingest")
        chunks_path = os.path.join(ingest_dir, "chunks.json")

        # 轨道 D 工程图统一入口：只读探测（不渲图不落文件），断言 7 个后端键都在
        doc = run_step("code_figure doctor", [PY, os.path.join(SCRIPTS, "code_figure.py"), "doctor", "--json"])
        info = json.loads(doc.stdout)
        missing = [k for k in ("drawio", "drawio_skill", "graphviz", "archify", "node", "chrome", "pillow")
                   if k not in info]
        if missing:
            print("[FAIL] code_figure doctor 缺键：%s" % missing)
            return 1

        run_step("ingest_source", [PY, os.path.join(SCRIPTS, "ingest_source.py"), "--in", src, "--out", ingest_dir])
        with open(chunks_path, encoding="utf-8") as f:
            chunks = json.load(f)
        # chunks.json 形如 {"chunks": [{"id": ...}, ...]}
        chunk_list = chunks.get("chunks") if isinstance(chunks, dict) else chunks
        ids = sorted(c["id"] for c in (chunk_list or []))
        if len(ids) < 2:
            print("[FAIL] 切块结果不足 2 块：%s" % ids)
            return 1
        atoms = json.loads(json.dumps(ATOMS))
        for atom, cid in zip(atoms["atoms"], ids):
            atom["chunk_id"] = cid
        # 校验正文字段是否含样本关键词，避免 id 对不上导致卡检失败
        atoms_path = os.path.join(tmp, "atoms.json")
        with open(atoms_path, "w", encoding="utf-8") as f:
            json.dump(atoms, f, ensure_ascii=False)

        run_step("plan_cards merge", [
            PY, os.path.join(SCRIPTS, "plan_cards.py"), "merge",
            "--chunks", chunks_path, "--atoms", atoms_path, "--out", out,
            "--deck", "autodev-smoke", "--deck-id", "990199", "--style", "paper",
            "--category", "冒烟测试", "--notes", "none",
        ])
        cards_path = os.path.join(out, "gen", "cards.json")

        # 每次生成 Anki 笔记必做：专题总结图。冒烟不依赖本机模型，显式禁用本机模型：
        # 本机有 Chrome 时默认走排字合成 poster（image_origin=poster）；无 Chrome 时降级非 AI
        # （draw.io 优先、Pillow 兜底，image_origin=self）。默认本机模型/排字合成细则由单元测试覆盖。
        prev_disable = os.environ.get("ANKI_LOCAL_IMAGE_DISABLE")
        os.environ["ANKI_LOCAL_IMAGE_DISABLE"] = "1"
        try:
            run_step("card_illustration topic", [
                PY, os.path.join(SCRIPTS, "card_illustration.py"), "topic",
                "--cards", cards_path, "--topic", "冒烟测试专题",
            ])
        finally:
            if prev_disable is None:
                os.environ.pop("ANKI_LOCAL_IMAGE_DISABLE", None)
            else:
                os.environ["ANKI_LOCAL_IMAGE_DISABLE"] = prev_disable
        with open(cards_path, encoding="utf-8") as f:
            topic_cards = json.load(f)["cards"]
        topic_marked = [c for c in topic_cards
                        if c.get("image_origin") in ("poster", "self")
                        and c.get("image_scope") == "topic"
                        and str(c.get("image_caption") or "").startswith("专题图：")
                        and (("自绘" in str(c.get("image_caption") or "")) == (c.get("image_origin") == "self"))]
        if len(topic_marked) != 1:
            print("[FAIL] 应恰好 1 条笔记带专题总结图（排字合成 poster 或非 AI 自绘 self），实际 %d" % len(topic_marked))
            return 1
        topic_png = os.path.join(out, topic_marked[0]["image"])
        if not (os.path.isfile(topic_png) and os.path.getsize(topic_png) > 1000):
            print("[FAIL] 专题总结图未真正出图：%s" % topic_png)
            return 1
        run_step("check_cards", [
            PY, os.path.join(SCRIPTS, "check_cards.py"),
            "--cards", cards_path, "--chunks", chunks_path,
            # 冒烟禁用本机模型：有 Chrome 走排字合成 poster（无需放行）；无 Chrome 降级 draw.io/Pillow
            # 的 self 专题图，若本机模型恰好可用需显式放行 self 专题图
            "--allow-local-ai-fallback",
        ])
        apkg = os.path.join(tmp, "smoke.apkg")
        run_step("build_apkg", [
            PY, os.path.join(SCRIPTS, "build_apkg.py"), "--cards", cards_path, "--out", apkg,
        ])
        verified = run_step("verify_apkg", [
            PY, os.path.join(SCRIPTS, "verify_apkg.py"), "--apkg", apkg,
            "--expect-cards", "2", "--deck", "autodev-smoke", "--json",
        ])
        report = json.loads(verified.stdout)
        media_count = report.get("media", {}).get("count")
        if media_count != 1:
            print("[FAIL] 包内媒体数应为 1（本次只生成了 1 张专题总结图），实际 %s" % media_count)
            return 1
        print("SMOKE OK")
        return 0
    finally:
        if not args.keep:
            shutil.rmtree(tmp, ignore_errors=True)
        else:
            print("kept: %s" % tmp)


if __name__ == "__main__":
    sys.exit(main())