#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""代码解读场景的「页面实证 + 增量追加」回归测试。

覆盖本轮三个新脚本的非交互部分（不启动浏览器、不连 AnkiConnect）：
  - page_shots：spec 校验、压缩落盘、报告条目结构
  - append_chapter：默认号推导、重复正面拦截、kid 续号、备份、dry-run 不改文件
  - deck_align：HTML 去标签归一化（判断重复用的键）

运行：
  python3 -m unittest discover -s tests/code -p "test_*.py"
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
SCRIPTS = os.path.join(SKILL, "scripts")
sys.path.insert(0, SCRIPTS)

import deck_align    # noqa: E402
import page_shots    # noqa: E402


def write(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def base_cards():
    return {
        "title": "测试 · 卡片总表",
        "deck": "测试牌组",
        "deck_id": 1800000000100,
        "style": "paper",
        "category": "测试",
        "decks": [{"id": 1800000000201, "name": "测试牌组::01 基础"}],
        "cards": [
            {"type": "qa", "front": "第一张卡问什么？", "back": "<ul><li>答</li></ul>",
             "deck": "测试牌组::01 基础", "category": "测试", "kid": "K-0001"},
            {"type": "qa", "front": "第二张卡问什么？", "back": "<ul><li>答</li></ul>",
             "deck": "测试牌组::01 基础", "category": "测试", "kid": "K-0002"},
        ],
    }


class TestPageShots(unittest.TestCase):
    def test_spec_rejects_duplicate_names(self):
        tmp = tempfile.mkdtemp()
        p = os.path.join(tmp, "spec.json")
        write(p, {"shots": [{"name": "a", "route": "x"}, {"name": "a", "route": "y"}]})
        with self.assertRaises(SystemExit):
            page_shots.load_spec(p)

    def test_spec_accepts_plain_list(self):
        tmp = tempfile.mkdtemp()
        p = os.path.join(tmp, "spec.json")
        write(p, [{"name": "a", "route": "dashboard"}, {"name": "b", "phase": "boot"}])
        spec = page_shots.load_spec(p)
        self.assertEqual([s["name"] for s in spec["shots"]], ["a", "b"])

    def test_compress_limits_width(self):
        try:
            from PIL import Image
        except Exception:
            self.skipTest("无 Pillow")
        tmp = tempfile.mkdtemp()
        src = os.path.join(tmp, "big.png")
        Image.new("RGB", (1600, 900), (20, 30, 40)).save(src)
        size, kb = page_shots.compress(src, os.path.join(tmp, "out.jpg"), "jpeg", 80, 1400)
        self.assertEqual(size[0], 1400)
        self.assertGreater(kb, 0)


class TestAppendChapter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cards = os.path.join(self.tmp, "cards.json")
        write(self.cards, base_cards())
        self.chunks = os.path.join(self.tmp, "chunks.json")
        write(self.chunks, {"version": 1, "generated_at": "2026-12-14 00:00",
                            "files": [{"rel": "01.md", "status": "ok", "meta": {}}],
                            "chunks": [{"id": "c-1", "rel": "01.md", "heading": ["01 章", "小节"],
                                        "chars": 100, "line_start": 3, "line_end": 6,
                                        "text": "这是用来测试第二层小节的原文，包含一个数字 5。"}]})
        self.atoms = os.path.join(self.tmp, "atoms.json")
        write(self.atoms, {"atoms": [{"type": "qa", "chunk_id": "c-1",
                                      "front": "新章里的卡问什么？",
                                      "back": "<ul><li>答</li></ul>",
                                      "source": "01.md:5", "tags": ["测试"]}]})

    def call(self, *extra, atoms=None, cards=None):
        return subprocess.run([sys.executable, os.path.join(SCRIPTS, "append_chapter.py"),
                               "--cards", cards or self.cards, "--chunks", self.chunks,
                               "--atoms", atoms or self.atoms,
                               "--subdeck-name", "测试牌组::02 新章", *extra],
                              capture_output=True, text=True)

    def test_dry_run_does_not_touch_cards(self):
        before = open(self.cards, encoding="utf-8").read()
        r = self.call("--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["cards_after"], 3)
        self.assertEqual(open(self.cards, encoding="utf-8").read(), before)

    def test_append_keeps_old_cards_and_continue_kid(self):
        r = self.call()
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.load(open(self.cards, encoding="utf-8"))
        self.assertEqual(len(d["cards"]), 3)
        self.assertEqual(d["cards"][0]["front"], "第一张卡问什么？")
        self.assertEqual(d["cards"][-1]["kid"], "K-0003")
        self.assertEqual(d["cards"][-1]["deck"], "测试牌组::02 新章")
        decks = [x["name"] for x in d["decks"]]
        self.assertIn("测试牌组::02 新章", decks)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "cards.before-append-02.json")))

    def test_duplicate_front_blocks(self):
        dup = os.path.join(self.tmp, "atoms-dup.json")
        write(dup, {"atoms": [{"type": "qa", "chunk_id": "c-1",
                              "front": "第一张卡问什么？", "back": "<ul><li>答</li></ul>"}]})
        r = self.call(atoms=dup)
        self.assertEqual(r.returncode, 1)
        self.assertIn("重复", r.stderr)
        self.assertEqual(len(json.load(open(self.cards, encoding="utf-8"))["cards"]), 2)

    def test_existing_subdeck_reuses_id(self):
        d = base_cards()
        d["decks"].append({"id": 1800000000301, "name": "测试牌组::02 新章"})
        target = os.path.join(self.tmp, "cards2.json")
        write(target, d)
        r = self.call(cards=target)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.load(open(target, encoding="utf-8"))
        names = [x["name"] for x in out["decks"]]
        self.assertEqual(names.count("测试牌组::02 新章"), 1)
        self.assertEqual([x["id"] for x in out["decks"] if x["name"] == "测试牌组::02 新章"],
                         [1800000000301])


class TestDeckAlign(unittest.TestCase):
    def test_plain_strips_typetag_and_punctuation(self):
        a = deck_align.plain('<div class="typetag">问答题</div><div>25 个路由分几类？</div>')
        b = deck_align.plain("25个路由分几类")
        self.assertIn("25个路由分几类", a)
        self.assertEqual(a, b)

    def test_plain_keeps_ascii_terms(self):
        self.assertIn("render", deck_align.plain("<code>render()</code> 做了什么"))


# 与页面实证共用最小文档夹具，所有写操作都在临时目录或 mock 中完成。
from contextlib import redirect_stdout
import io
from pathlib import Path
from unittest.mock import patch
import zipfile
import sqlite3
import base64

PNG_1X1 = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')

import anki_import
import build_apkg
import card_format
import card_render
import card_quality as quality
import check_cards
import delivery
import id_alloc
import ingest_source
import plan_cards
import publish_files
import verify_apkg


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.atoms = self.root / 'plan/atoms/part-01.json'
        self.chunks = self.root / 'ingest/chunks.json'
        self.pkg = self.root / 'delivery/cards.apkg'
        self.cfg = self.root / 'gen/cards.json'
        self.data = {"chunks": [dict(id=k, rel=k+'.md', text=t, heading=[k], chars=500,
                                     loc={}, kind='text', images=[]) for k, t in
                                [('a', '缓存周期是30秒。'), ('b', '先尝试回忆，再核对原文。')]]}
        delivery.write(self.chunks, self.data)
        # 配图口径：夹具里 qa 带一条 AI 专题总结图（image_scope=topic），cloze 带普通自绘图。
        for name in ('card.png', 'card2.png'):
            (self.root / name).write_bytes(PNG_1X1)
        self.qa = dict(point_id='recall', chunk_id='b', type='qa', front='检索练习的步骤是什么？',
                       back='<ul><li>先尝试回忆</li><li>再核对原文</li></ul>',
                       image='card.png', image_caption='专题图：练习——一图看懂本专题的板块与核心概念',
                       image_origin='ai', image_scope='topic')
        self.cloze = dict(point_id='timeout', chunk_id='a', type='cloze', text='缓存周期是{{c1::30秒}}。', extra='按原文设置。',
                          image='card2.png', image_caption='自绘：缓存周期', image_origin='self',
                          image_scope='card')
        self.args = ['--out', str(self.root), '--deck', '练习', '--category', '练习', '--allow-local-ai-fallback']

    def command(self, action, *flags):
        buf = io.StringIO()
        with redirect_stdout(buf):
            delivery.main([action, *self.args, *flags])
        return json.loads(buf.getvalue())

    def accept(self, *flags):
        self.command('prepare', *flags)
        tasks = delivery.read(self.root/'review/tasks.json')
        votes = [dict(point_id=t['point_id'], fingerprint=t['fingerprint'], decision='pass', reason='测试夹具已逐条核对') for t in tasks]
        delivery.write(self.root/'review/decisions.json', votes)
        return self.command('publish', *flags)

    def test_partial_then_cumulative_and_reword(self):
        (self.root/'pic.png').write_bytes(b'snapshot')
        delivery.write(self.atoms, [dict(self.qa, image='pic.png'), dict(self.cloze, text='缓存周期是{{c1::3秒}}。')])
        report = self.accept()
        self.assertEqual((report['cards'], report['pending']), (1, 1))
        self.assertIn('3秒', delivery.read(self.root/'review/pending.json')[0]['reason'])
        first = delivery.read(self.cfg)['cards'][0]
        import genanki
        self.assertEqual(first['guid'], genanki.guid_for('练习', self.qa['front']))
        # 专题总结图字段经由 atoms → merge → 冻结 → 发布保留下来
        self.assertEqual(first.get('image_scope'), 'topic')
        self.assertEqual(first.get('image_origin'), 'ai')
        self.assertTrue(first.get('image_caption', '').startswith('专题图：'))
        (self.root/'pic.png').unlink()
        delivery.write(self.atoms, {'atoms': [self.cloze]})
        second = self.accept()
        self.assertEqual(second['cards'], 2)
        self.assertEqual(second['pending'], 0)
        cards = delivery.read(self.cfg)['cards']
        self.assertEqual(cards[0], first)
        self.assertEqual(cards[0].get('image_scope'), 'topic')
        self.assertEqual(cards[1]['guid'], genanki.guid_for('练习','cloze',self.cloze['text']))
        self.assertEqual(cards[1].get('image_scope'), 'card')
        self.assertEqual(verify_apkg.verify(str(self.pkg))['media']['count'], 2)
        before = self.pkg.read_bytes()
        self.assertFalse(self.command('publish')['published'])
        self.assertEqual(before, self.pkg.read_bytes())
        delivery.write(self.atoms, [dict(self.qa, front='如何练习检索？')])
        self.assertEqual(self.accept('--style','cornell')['changes']['updated'], ['recall'])
        self.assertEqual(delivery.read(self.cfg)['cards'][0]['guid'], first['guid'])
        self.assertEqual(verify_apkg.verify(str(self.pkg))['media']['count'], 2)
        self.assertTrue(all(len(l.split('\t'))==3 for l in (self.root/'delivery/cards.tsv').read_text().splitlines()))

    def test_approval_is_bound_to_source_and_card(self):
        delivery.write(self.atoms, [self.qa])
        self.assertFalse(self.command('publish')['published'])
        task = delivery.read(self.root/'review/tasks.json')[0]
        delivery.write(self.root/'review/decisions.json', [dict(task, decision='pass', reason='已复核')])
        self.data['chunks'][1]['text'] = '修订过的原文'
        delivery.write(self.chunks, self.data)
        self.assertFalse(self.command('publish')['published'])
        self.assertFalse(self.pkg.exists())

    def test_conflicts_and_all_invalid_preserve_outputs(self):
        delivery.write(self.atoms, [self.qa])
        self.accept()
        before = self.pkg.read_bytes(), self.cfg.read_bytes()
        delivery.write(self.atoms, [None, {}, dict(self.qa, type='other'), dict(self.qa, chunk_id='no'),
                                    self.cloze, dict(self.cloze, text='缓存周期是{{c1::3秒}}。')])
        self.assertEqual(self.command('publish')['pending'], 6)
        self.assertEqual(before, (self.pkg.read_bytes(), self.cfg.read_bytes()))
        self.data['chunks'][1]['id']='a'
        delivery.write(self.chunks, self.data)
        with self.assertRaises(ValueError):
            self.command('publish')
        self.assertEqual(before, (self.pkg.read_bytes(), self.cfg.read_bytes()))

    def test_bad_media_or_guid_preserves_pair(self):
        path = self.root/'cards.json'
        package, tsv = self.root/'test.apkg', self.root/'test.tsv'
        package.write_bytes(b'last'); tsv.write_bytes(b'last')
        for rows in ([dict(self.qa, image='absent.png')], [dict(self.qa, guid='same'), dict(self.cloze, guid='same')], []):
            delivery.write(path, {'deck':'测试', 'cards':rows})
            with self.assertRaises((SystemExit, ValueError)):
                build_apkg.build(str(path), str(package), str(tsv))
            self.assertEqual(package.read_bytes(), tsv.read_bytes())
            self.assertEqual(package.read_bytes(), b'last')

    def test_rollback_second_write(self):
        a,b,src = [self.root / x for x in ('a','b','src')]
        a.write_text('A'); b.write_text('B'); src.write_text('new')
        replace = os.replace
        def fail_second(s,d):
            if d == b:
                raise OSError('full')
            replace(s,d)
        with patch.object(os,'replace',side_effect=fail_second), self.assertRaises(OSError):
            publish_files.publish([(src,a),(src,b)])
        self.assertEqual((a.read_text(),b.read_text()), ('A','B'))

    def test_tampered_media_guid_and_deck(self):
        delivery.write(self.atoms, [self.qa,self.cloze])
        self.accept()
        with zipfile.ZipFile(self.pkg) as z:
            db = z.extract('collection.anki2', self.root)
        con = sqlite3.connect(db)
        con.execute("update notes set guid='same'")
        con.execute('update cards set did=32,nid=40')
        con.commit(); con.close()
        with zipfile.ZipFile(self.pkg,'w') as z:
            z.write(db,'collection.anki2'); z.writestr('media', 'not-json')
        issues = '\n'.join(verify_apkg.verify(str(self.pkg))['problems'])
        for phrase in ('GUID','未声明','不存在','读取包失败'):
            self.assertIn(phrase, issues)
        with self.assertRaises(ValueError):
            self.command('publish')

    def test_review_mixed_checks(self):
        rows = [dict(self.cloze,text='{{c1::30秒'), dict(self.cloze,text='{{c1::3秒}}'),
                dict(self.qa,type='mcq',front='哪项？\nA.甲\nA.乙\nA.丙\nA.丁',back='答案：Z<br>乙'),
                dict(self.qa, chunks=['a','b','xxx']), dict(self.qa, type='judge',front='复述等于抄写。',back='答案：错误<br>不对')]
        delivery.write(self.cfg, dict(deck='题库',cards=[dict(c,category='测',source='书') for c in rows]))
        r = check_cards.check(['--cards',str(self.cfg),'--chunks',str(self.chunks)])
        codes = {p['code'] for p in r['problems']}
        self.assertTrue({'cloze_empty','ungrounded_number','mcq_options','mcq_no_answer','unknown_chunk','judge_no_correction'}<=codes,codes)
        self.assertLessEqual(r['coverage']['rate'],1)
        delivery.write(self.cfg,dict(deck='题库',cards=[]))
        self.assertFalse(check_cards.check(['--cards',str(self.cfg)])['ok'])

    def test_merge_multiple_sources_and_technical_names(self):
        delivery.write(self.atoms, [self.qa, dict(self.qa,chunk_id='a'),
                                    dict(self.qa,front='C++ 怎么写？'),dict(self.qa,front='C# 怎么写？')])
        merged = []
        rows = plan_cards.load_atoms([str(self.atoms)],quality.index_chunks(self.data),[],merged)
        self.assertEqual(len(merged),1)
        self.assertEqual(rows[0]['chunks'],['b','a'])
        self.assertEqual(len(rows),3)

    def test_same_basename_no_report_reingest(self):
        for k in ['a','b']:
            dest=self.root/k/'README.md'; dest.parent.mkdir();dest.write_text('# 标题\n'+k*100)
        with patch.object(sys,'argv',['ingest_source','--in',str(self.root),'--out',str(self.chunks.parent),'--quiet']):
            ingest_source.main(); ingest_source.main()
        self.assertEqual(len(quality.index_chunks(delivery.read(self.chunks))),2)

    def test_budget_is_global(self):
        for limit, expected in [(1,1),(10,4)]:
            with redirect_stdout(io.StringIO()):
                plan_cards.main(['split','--chunks',str(self.chunks),'--out',str(self.root/'plan'),
                                 '--per-1k','4','--max-cards',str(limit),'--by-page'])
            parts=delivery.read(self.root/'plan/split-index.json')['parts']
            self.assertEqual(sum(p['budget_cards'] for p in parts),expected)

    def test_id_guard(self):
        out={}
        id_alloc.walk_ids({'subdecks':[{'id':501}],'model':{'id':500},'cloze_model':{'id':502}},out,'test')
        self.assertEqual(set(out),{500,501,502})
        for ident in [True,1,-10,500]:
            with self.assertRaises(ValueError):
                quality.validate_config({'deck':'d','deck_id':ident,'model':{'id':500}})

    def test_no_side_effects_dry_run(self):
        with patch.object(sys,'argv',['anki_import','--apkg',str(self.chunks),'--sync-styling','--dry-run']), \
             patch.object(anki_import,'sync_styling',return_value={}) as sync, patch.object(anki_import,'call') as call, \
             redirect_stdout(io.StringIO()):
            anki_import.main()
            sync.assert_called_once_with(str(self.chunks),dry_run=True)
            call.assert_not_called()

    def test_plan_and_skipped_points(self):
        source = self.root / '笔记.md'
        source.write_text('# 练习\n' + '先尝试回忆，再核对原文。' * 10)
        report = self.command('plan', '--in', str(source), '--max-cards', '2')
        self.assertEqual(report['plan']['chunks'], 1)
        cid = delivery.read(self.chunks)['chunks'][0]['id']
        delivery.write(self.atoms, [dict(self.qa, chunk_id=cid)])
        delivery.write(self.root/'plan/points.json', [dict(point_id='recall'), dict(point_id='absent'),
                                                     dict(point_id='intro',skip_reason='导航')])
        result = self.accept()
        self.assertEqual(result['cards'], 1)
        self.assertEqual(result['pending'], 1)
        pending = delivery.read(self.root/'review/pending.json')
        self.assertEqual(pending[0]['point_id'], 'absent')
        self.assertTrue((self.root/'gen/history/000001.json').exists())
        self.assertTrue((self.root/'notes/康奈尔/笔记.md').exists())
        self.assertTrue((self.root/'obsidian/source-笔记.md').exists())

    def test_migrate_legacy_with_custom_guid(self):
        cfg = dict(deck='练习',deck_id=9001,model={'id':9002,'fields':['Front','Back']},
                   cloze_model={'id':9003,'fields':['Text','Extra']},
                   cards=[dict(self.qa,guid='old-guid',source='旧资料',category='回忆')])
        delivery.write(self.cfg, cfg)
        old = self.root/'old.apkg'
        build_apkg.build(self.cfg,old)
        delivery.write(self.atoms, [self.cloze])
        with self.assertRaises(ValueError):
            self.command('prepare')
        self.assertEqual(self.accept('--baseline-apkg',str(old))['cards'],2)
        latest=delivery.read(self.cfg)
        self.assertEqual(latest['cards'][0]['guid'],'old-guid')
        self.assertEqual(latest['model'],cfg['model'])
        self.assertEqual(latest['cloze_model'],cfg['cloze_model'])
        with self.assertRaises(ValueError):
            self.command('publish','--deck-id','999')

    def test_import_wrong_deck_rejected_offline(self):
        delivery.write(self.atoms, [self.qa])
        self.accept()
        with patch.object(sys,'argv',['anki_import','--apkg',str(self.pkg),'--deck','错误牌组']), \
             patch.object(anki_import,'call') as call, patch.object(anki_import,'ping') as ping, self.assertRaises(SystemExit):
            anki_import.main()
        call.assert_not_called()
        ping.assert_not_called()

    def test_fields_compared_as_multiset(self):
        def fake(action, **kwargs):
            return {'findNotes':[1,2], 'notesInfo':[{'fields':{'Front':{'value':'A','order':0}}}]*2,
                    'findCards':[1,2], 'getMediaDirPath':''}[action]
        pkg={'flds':['A','B'],'notes':2,'cards':2,'model_names':[],'img_refs':[],'abs_paths':[]}
        with patch.object(anki_import,'read_apkg',return_value=pkg), patch.object(anki_import,'call',side_effect=fake):
            report=anki_import.content_check('package','deck',sample=0)
        self.assertEqual(report['fields_unexpected_in_anki'],1)
        self.assertEqual(report['fields_missing_in_anki'],1)

    def test_repeat_with_image_after_original_deleted(self):
        asset=self.root/'diagram.png'
        asset.write_bytes(b'fixture')
        delivery.write(self.atoms,[dict(self.qa,image=asset.name)])
        self.accept()
        asset.unlink()
        again=self.command('publish')
        self.assertFalse(again['published'])
        self.assertEqual(again['pending'],0)

    def test_technical_numbers_and_html(self):
        for raw in ['0.5 秒或 1.5 秒','v1.10.1', '192.168.0.1', 'x=2.5+3.4', '<code>1. A 2. B</code>']:
            self.assertEqual(card_format.normalize_answer(raw),raw)
        html = card_format.normalize_answer('1. <code>v1.1</code>；2. <b>重点</b>')
        self.assertEqual(html.count('class="enum-item"'),2)
        self.assertIn('<code>v1.1</code>',html)
        self.assertIn('<b>重点</b>',html)

    def test_cloze_both_sides_all_styles(self):
        cfg={'cards':[dict(self.cloze,front='30秒')]}
        prepared=card_render.prepare(cfg,str(self.root))[0]
        for theme in card_format.skill_config()['styles']:
            q,a=card_render.render(cfg,prepared,theme)[1][0]
            self.assertNotIn('30秒',q)
            self.assertIn('30秒',a)
            self.assertIn('{{cloze:Text}}',card_render.templates(cfg,theme)[2][1])


if __name__ == "__main__":
    unittest.main()
