# -*- coding: utf-8 -*-
"""省 Token 改造的可复现量化阈值、短指纹安全与 atoms 专题图闭环回归。"""
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import card_illustration  # noqa: E402
import delivery  # noqa: E402
import plan_cards  # noqa: E402
import token_report  # noqa: E402

def make_png(color=(200, 120, 40)):
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), color).save(buf, format="PNG")
    return buf.getvalue()


PNG_1X1 = make_png()


class TokenEstimatorTest(unittest.TestCase):
    def test_deterministic_and_monotonic(self):
        s = "# 规则\n- 参数 `NODE_OPTIONS` 默认 4096 MB。\n" * 20
        self.assertEqual(token_report.estimate_tokens(s), token_report.estimate_tokens(s))
        self.assertGreater(token_report.estimate_tokens(s * 2), token_report.estimate_tokens(s))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.md"
            p.write_text(s, encoding="utf-8")
            m = token_report.measure_files([p])["total"]
            self.assertEqual(m["est_tokens"], token_report.estimate_tokens(s))
            self.assertEqual(m["chars"], len(s))


def _greedy_parts(chunks, budget_chars):
    parts, cur, cur_chars = [], [], 0
    for c in chunks:
        if cur and cur_chars + c["chars"] > budget_chars:
            parts.append(cur)
            cur, cur_chars = [], 0
        cur.append(c)
        cur_chars += c["chars"]
    if cur:
        parts.append(cur)
    return parts


class SplitTokenBudgetTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.work = self.base / "work"
        (self.work / "ingest/media").mkdir(parents=True)
        self.img_dir = self.work / "ingest/media"
        # 每来源 8 张图（4 张正文引用、4 张未引用），120 块约 4 万字 -> 默认预算切 10 批
        self.files = []
        chunks = []
        idx = 0
        for d in range(10):
            rel = "doc%d.md" % d
            media = []
            for k in range(8):
                name = "%s-pic%d.png" % (rel[:-3], k)
                img_path = self.img_dir / name
                if not img_path.exists():
                    img_path.write_bytes(PNG_1X1)
                media.append("ingest/media/" + name)
            self.files.append({"rel": rel, "status": "ok", "media": media})
            for k in range(12):
                idx += 1
                cid = "DOC-%04d" % idx
                body = (
                    "构建阶段第%d步需要配置缓存参数与内存阈值，默认上限为 4096 MB，超时时间设为 30 秒。"
                    "当错误码为 EPIPE 或退出码为 137 时先检查容器内存限制，再调整 --max-old-space-size 参数。"
                    "回滚条件为连续三次健康检查失败，发布后观察窗口是 15 分钟，负责人需在变更单登记版本号 v2.4.%d。"
                    % (k, idx)
                )
                body = body * 2
                if k < 4:
                    body += "\n![流程图%d](media/%s)\n" % (k, Path(media[k]).name)
                chunks.append({"id": cid, "rel": rel, "heading": ["第%d章 构建与发布" % (d + 1)],
                               "text": body, "chars": len(body), "kind": "text", "images": [],
                               "loc": {"line_start": k * 10 + 1, "line_end": k * 10 + 8}})
        # 找一个预算使贪心切批恰好 10 批（避免夹具字数变化导致批数漂移）
        total = sum(c["chars"] for c in chunks)
        self.budget = next(
            b for b in range(total // 10 - 2000, total // 10 + 2000)
            if len(_greedy_parts(chunks, b)) == 10)
        (self.work / "ingest/chunks.json").write_text(
            json.dumps({"chunks": chunks, "files": self.files}, ensure_ascii=False), encoding="utf-8")
        (self.work / "ingest/manifest.json").write_text(
            json.dumps({"files": self.files, "stats": {
                "files_total": 10, "files_ok": 10, "files_failed": 0, "files_skipped": 0,
                "duplicates": [], "media": 80}}, ensure_ascii=False), encoding="utf-8")
        self.chunks_path = str(self.work / "ingest/chunks.json")
        self.source_tokens = sum(token_report.estimate_tokens(c["text"]) for c in chunks)

    def run_split(self, out, *extra):
        buf = io.StringIO()
        with redirect_stdout(buf):
            plan_cards.main(["split", "--chunks", self.chunks_path, "--out", str(out),
                             "--budget-chars", str(self.budget), *extra])
        return json.loads(buf.getvalue())

    def test_compact_package_saves_overhead_and_total_tokens(self):
        legacy_out = self.base / "legacy"
        new_out = self.base / "compact"
        legacy = self.run_split(legacy_out, "--inline-rules")
        compact = self.run_split(new_out)
        self.assertEqual(len(legacy["parts"]), 10)
        self.assertEqual(len(compact["parts"]), 10, "10 批对比夹具应切出 10 批")

        legacy_files = [legacy_out / ("part-%s.md" % p["part"]) for p in legacy["parts"]]
        new_files = [new_out / "writing-rules.md", new_out / "brief.md"] + [
            new_out / ("part-%s.md" % p["part"]) for p in compact["parts"]]
        legacy_tokens = token_report.measure_files(legacy_files)["total"]["est_tokens"]
        new_tokens = token_report.measure_files(new_files)["total"]["est_tokens"]
        overhead_old = legacy_tokens - self.source_tokens
        overhead_new = new_tokens - self.source_tokens
        overhead_saving = 1 - overhead_new / overhead_old
        total_saving = 1 - new_tokens / legacy_tokens

        # 打印实测比例供升级说明引用（unittest 默认输出中可提取）
        print("\n[SPLIT_BENCH] parts=10 source_tokens=%d legacy_tokens=%d new_tokens=%d "
              "overhead_saving=%.2f%% total_saving=%.2f%%" % (
                  self.source_tokens, legacy_tokens, new_tokens,
                  overhead_saving * 100, total_saving * 100))
        self.assertGreaterEqual(overhead_saving, 0.60, "非原文任务说明开销须下降至少 60%")
        self.assertGreaterEqual(total_saving, 0.30, "含原文总输入须下降至少 30%")

        sample_new = (new_out / "part-01.md").read_text(encoding="utf-8")
        sample_old = (legacy_out / "part-01.md").read_text(encoding="utf-8")
        self.assertNotIn("候选锚点", sample_new)
        self.assertIn("writing-rules.md", sample_new)
        self.assertIn("候选锚点", sample_old)
        self.assertIn("## 三条支柱", sample_old)
        # 紧凑模式每个 part 的图片清单最多 20 行（夹具本身引用 4 张），完整清单仍在 part-XX.json
        media_lines = [ln for ln in sample_new.splitlines() if ln.startswith("- `doc")]
        self.assertTrue(0 < len(media_lines) <= 20)
        self.assertEqual(len(json.loads((new_out / "part-01.json").read_text())["media"]), 8)
        self.assertIn("writing-rules.md", (new_out / "brief.md").read_text(encoding="utf-8"))

    def test_stale_part_excluded_by_brief_and_inline_profile(self):
        out = self.base / "repeat"
        first = self.run_split(out)
        # 用更大的字符预算把 10 个来源合并成更少批次（不开启 by-page）
        buf = io.StringIO()
        with redirect_stdout(buf):
            plan_cards.main(["split", "--chunks", self.chunks_path, "--out", str(out),
                             "--budget-chars", "80000"])
        second = json.loads(buf.getvalue())
        self.assertLess(len(second["parts"]), len(first["parts"]))
        brief = (out / "brief.md").read_text(encoding="utf-8")
        last_pid = second["parts"][-1]["part"]
        self.assertIn("`part-%s.md`" % last_pid, brief)
        stale_pid = "%02d" % (len(second["parts"]) + 1)
        self.assertNotIn("`part-%s.md`" % stale_pid, brief)
        self.assertIn("--profile article", plan_cards.PROFILE_RULES["article"])


class ReviewPacketAndFingerprintTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.atoms = self.root / "plan/atoms/part-01.json"
        self.chunks_path = self.root / "ingest/chunks.json"
        self.args = ["--out", str(self.root), "--deck", "缓存与检索", "--category", "缓存", "--allow-local-ai-fallback"]
        self.chunks = [
            {"id": "a", "rel": "a.md", "text": "缓存周期是30秒。" + "第一段缓存说明与边界条件。" * 120,
             "heading": ["缓存"], "chars": 620, "loc": {"line_start": 1, "line_end": 10}, "images": []},
            {"id": "b", "rel": "b.md", "text": "先尝试回忆，再核对原文。" + "主动检索能提升长期保持率。" * 120,
             "heading": ["检索"], "chars": 640, "loc": {"line_start": 12, "line_end": 22}, "images": []},
        ]
        delivery.write(self.chunks_path, {"chunks": self.chunks})
        for name in ("card.png", "card2.png"):
            (self.root / name).write_bytes(PNG_1X1)
        self.qa = {"point_id": "recall", "chunk_id": "b", "type": "qa",
                   "front": "检索练习的步骤是什么？",
                   "back": "<ul><li>先尝试回忆</li><li>再核对原文</li></ul>",
                   "image": "card.png", "image_caption": "专题图：练习与缓存要点",
                   "image_origin": "ai", "image_scope": "topic", "category": "缓存"}
        self.cloze = {"point_id": "timeout", "chunk_id": "a", "type": "cloze",
                      "text": "缓存周期是{{c1::30秒}}。", "extra": "按原文设置，勿超时。",
                      "category": "缓存"}

    def run_delivery_cli(self, action, *extra):
        return subprocess.run(
            [sys.executable, str(SCRIPTS / "delivery.py"), action, *self.args, *extra],
            capture_output=True, text=True)

    def test_packet_saves_at_least_half_tokens_with_shared_evidence(self):
        evidence = self.chunks
        tasks = []
        for i in range(12):
            cand = dict(self.cloze if i % 3 == 0 else self.qa)
            cand.update(point_id="pt-%02d" % i, chunk_id="a", chunks=["b"],
                        generated_at="2026-12-25 10:00", kid="K-%04d" % (i + 1), guid="g%d" % i,
                        media_snapshot={"card.png": {"sha256": "abc123", "size": 70}},
                        summary="核心概念")
            tasks.append({"point_id": cand["point_id"], "fingerprint": "%064d" % i,
                          "candidate": cand, "evidence": evidence, "previous": cand,
                          "warnings": [{"card": cand["kid"], "code": "w1", "msg": "图注提示"}]})
        packet = delivery.build_review_packet(tasks)
        with tempfile.TemporaryDirectory() as d:
            p1, p2 = Path(d) / "tasks.json", Path(d) / "packet.json"
            p1.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")
            p2.write_text(json.dumps(packet, ensure_ascii=False, indent=1), encoding="utf-8")
            old_t = token_report.measure_file(p1)["est_tokens"]
            new_t = token_report.measure_file(p2)["est_tokens"]
            saving = 1 - new_t / old_t
            print("\n[PACKET_BENCH] tasks=12 legacy_tokens=%d packet_tokens=%d saving=%.2f%%" % (
                old_t, new_t, saving * 100))
            self.assertGreaterEqual(saving, 0.50)
        self.assertEqual(list(packet["evidence"].keys()), ["a", "b"])
        for row in packet["tasks"]:
            self.assertEqual(len(row["fingerprint"]), 16)
            if row["candidate"].get("type") == "cloze":
                self.assertIn("text", row["candidate"])
                self.assertNotIn("front", row["candidate"])
                self.assertNotIn("back", row["candidate"])
            self.assertNotIn("media_snapshot", row["candidate"])

    def test_fingerprint_prefix_rules(self):
        fulls = ["a" * 20 + "0" * 44, "a" * 20 + "1" * 44, "b" * 16 + "2" * 48]
        self.assertTrue(delivery.fingerprint_ok(fulls[0], fulls[0], fulls))
        self.assertTrue(delivery.fingerprint_ok("b" * 16, fulls[2], fulls))
        self.assertFalse(delivery.fingerprint_ok("a" * 16, fulls[0], fulls), "歧义前缀必须拒绝")
        self.assertFalse(delivery.fingerprint_ok("a" * 15, fulls[0], fulls), "短于 16 位必须拒绝")
        self.assertFalse(delivery.fingerprint_ok("z" * 16, fulls[0], fulls), "非十六进制必须拒绝")

    def test_attach_infers_target_for_atoms_and_cards(self):
        # atoms：topic → 出图落盘 → attach 只传 --spec → 写回 atoms
        delivery.write(self.atoms, {"atoms": [dict(self.qa, image=""), dict(self.cloze)]})
        with redirect_stdout(io.StringIO()):
            card_illustration.main(["topic", "--atoms", str(self.atoms), "--provider", "ai", "--ai-backend", "online"])
        spec_path = self.root / "figs/illustrations/topic-spec.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        Path(spec["items"][0]["out"]).write_bytes(PNG_1X1)
        with redirect_stdout(io.StringIO()):
            card_illustration.main(["attach", "--spec", str(spec_path)])
        rows = json.loads(self.atoms.read_text(encoding="utf-8"))["atoms"]
        scoped = [r for r in rows if r.get("image_scope") == "topic"]
        self.assertEqual(len(scoped), 1)
        self.assertEqual(scoped[0]["image_origin"], "ai")
        self.assertTrue(scoped[0]["image_caption"].startswith("专题图："))

        # cards：同样只传 --spec 推断 cards.json
        cards_dir = self.root / "cards_case"
        cards_dir.mkdir()
        cfile = cards_dir / "gen/cards.json"
        cfile.parent.mkdir(parents=True)
        delivery.write(cfile, {"deck": "缓存与检索", "cards": [dict(self.qa, image="")]})
        with redirect_stdout(io.StringIO()):
            card_illustration.main(["topic", "--cards", str(cfile), "--out-dir", str(cards_dir / "figs"),
                                    "--provider", "ai", "--ai-backend", "online"])
        cspec = cards_dir / "figs/topic-spec.json"
        cdata = json.loads(cspec.read_text(encoding="utf-8"))
        Path(cdata["items"][0]["out"]).write_bytes(PNG_1X1)
        with redirect_stdout(io.StringIO()):
            card_illustration.main(["attach", "--spec", str(cspec)])
        self.assertEqual(delivery.read(cfile)["cards"][0]["image_scope"], "topic")

        # 无 --spec 又无目标：报错且不带 traceback
        r = subprocess.run([sys.executable, str(SCRIPTS / "card_illustration.py"), "attach"],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("必须同时传 --spec", r.stderr)

    def test_end_to_end_prepare_error_packet_short_fp_and_publish(self):
        # 1) 缺专题图：子进程退出码 1，stderr 单行 JSON，无 Traceback，错误带 code
        qa_no_img = dict(self.qa, image="", image_caption="", image_scope="", image_origin="")
        delivery.write(self.atoms, {"atoms": [qa_no_img, self.cloze]})
        r1 = self.run_delivery_cli("prepare")
        self.assertEqual(r1.returncode, 1, r1.stderr)
        self.assertNotIn("Traceback", r1.stderr)
        self.assertEqual(len(r1.stderr.strip().splitlines()), 1)
        err = json.loads(r1.stderr)
        self.assertIn("topic_illustration_required", err["error"])
        self.assertIn("card_illustration.py topic", err["error"])

        # 2) topic → 写回 atoms → prepare 成功；预先放入一个同名备份文件验证默认 glob 排除备份
        (self.root / "plan/atoms/part-01.json.before-illustration.json").write_text(
            json.dumps({"atoms": [dict(self.qa, point_id="stale-bak")]}, ensure_ascii=False), encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            card_illustration.main(["topic", "--atoms", str(self.atoms), "--provider", "ai", "--ai-backend", "online"])
        spec_path = self.root / "figs/illustrations/topic-spec.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        Path(spec["items"][0]["out"]).write_bytes(PNG_1X1)
        with redirect_stdout(io.StringIO()):
            card_illustration.main(["attach", "--spec", str(spec_path)])
        (self.root / "plan/atoms/part-01.json.before-illustration.json").write_text(
            json.dumps({"atoms": [dict(self.qa, point_id="stale-bak")]}, ensure_ascii=False), encoding="utf-8")
        self.assertTrue((self.root / "plan/atoms/part-01.json.before-illustration.json").exists())

        r2 = self.run_delivery_cli("prepare")
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertTrue((self.root / "review/review-packet.json").is_file())
        self.assertTrue((self.root / "review/brief.md").is_file())
        packet = json.loads((self.root / "review/review-packet.json").read_text(encoding="utf-8"))
        self.assertEqual({t["point_id"] for t in packet["tasks"]}, {"recall", "timeout"})

        # 短于 16 位指纹不通过 → publish 不发布
        short_votes = [{"point_id": t["point_id"], "fingerprint": t["fingerprint"][:12],
                        "decision": "pass", "reason": "故意给过短前缀"} for t in packet["tasks"]]
        delivery.write(self.root / "review/decisions.json", short_votes)
        r3 = self.run_delivery_cli("publish")
        self.assertEqual(r3.returncode, 0, r3.stderr)
        self.assertFalse(json.loads(r3.stdout)["published"])

        # 16 位短指纹通过 → publish 发布，核对三条红线（GUID / 字段 / 模型 id）
        votes = [{"point_id": t["point_id"], "fingerprint": t["fingerprint"],
                  "decision": "pass", "reason": "已对照共享原文复核"} for t in packet["tasks"]]
        delivery.write(self.root / "review/decisions.json", votes)
        r4 = self.run_delivery_cli("publish")
        self.assertEqual(r4.returncode, 0, r4.stderr)
        pub = json.loads(r4.stdout)
        self.assertTrue(pub["published"])
        cards = {c["point_id"]: c for c in delivery.read(self.root / "gen/cards.json")["cards"]}
        from build_apkg import deps_dir
        sys.path.insert(0, deps_dir())
        import genanki
        self.assertEqual(set(cards), {"recall", "timeout"}, "atoms 备份文件不得混入合并")
        self.assertEqual(cards["recall"]["guid"], genanki.guid_for("缓存与检索", self.qa["front"]))
        self.assertEqual(cards["timeout"]["guid"], genanki.guid_for("缓存与检索", "cloze", self.cloze["text"]))
        self.assertEqual(delivery.read(self.root / "gen/cards.json")["model"]["id"], 1800000000200)
        self.assertEqual(delivery.read(self.root / "gen/cards.json")["cloze_model"]["id"], 1800000000202)


class DocConsistencyAndCliTest(unittest.TestCase):
    def test_legacy_phrasing_removed_and_docs_indexed(self):
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        deliv = (ROOT / "references/delivery.md").read_text(encoding="utf-8")
        self.assertIn("review-packet.json", skill)
        self.assertIn("review-packet.json", deliv)
        self.assertNotIn("通读 `plan/source-inventory.json`", deliv)
        self.assertNotIn("通读 `plan/source-inventory.json`", skill)

        legacy_checks = [
            ("README.md", "每张卡默认至少一张说明当前主题的配图"),
            ("references/article-interpretation.md", "至少选 1 张适合图解的卡"),
            ("references/track-documents.md", "其余卡的主题图用 `card_illustration.py` 补齐"),
            ("references/weread-workflow.md", "至少选 1 张适合图解的卡"),
        ]
        for rel, needle in legacy_checks:
            self.assertNotIn(needle, (ROOT / rel).read_text(encoding="utf-8"), rel)

        index = (ROOT / "docs/README.md").read_text(encoding="utf-8")
        for doc in ("技能升级说明-2026-12-23-纸感双卡统一样式.md",
                    "技能升级说明-2026-12-25-v1.15.0-省Token与精简主流程.md"):
            self.assertIn(doc, index)
            self.assertTrue((ROOT / "docs" / doc).is_file(), doc)

        lessons = (ROOT / "LESSONS.md").read_text(encoding="utf-8")
        self.assertIn("test_token_budget.py", lessons)


if __name__ == "__main__":
    unittest.main()
