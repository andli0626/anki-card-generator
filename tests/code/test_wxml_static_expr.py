# -*- coding: utf-8 -*-
import tempfile
import unittest
from pathlib import Path

from scripts import page_replica
from scripts import page_source_html as ps


class TestWxmlStaticExpr(unittest.TestCase):
    def test_unary_not_before_identifier(self):
        self.assertIs(ps.eval_expr("!sexDateShow", {"sexDateShow": False}, "条件"), True)
        self.assertIs(ps.eval_expr("!sexDateShow", {"sexDateShow": True}, "条件"), False)

    def test_unary_not_in_compound_condition(self):
        ev = ps.eval_expr("a && !b", {"a": True, "b": False}, "条件")
        self.assertTrue(ev)


class TestWxmlRenderCompat(unittest.TestCase):
    """WXML 源码直出时常见写法的容错与语义（页面对照用）。"""

    def test_binop_string_concat_and_arithmetic(self):
        self.assertEqual(ps.eval_expr("'共' + n + '条'", {"n": 3}, "文本"), "共3条")
        self.assertEqual(ps.eval_expr("a + b", {"a": 2, "b": 3}, "文本"), 5)
        self.assertEqual(ps.eval_expr("price * 2", {"price": 4}, "文本"), 8)
        self.assertEqual(ps.eval_expr("total - 1", {"total": 10}, "文本"), 9)

    def test_missing_attribute_or_key_renders_empty(self):
        self.assertEqual(ps.eval_expr("user.name", {"user": None}, "文本"), "")
        self.assertEqual(ps.eval_expr("info.missing", {"info": {"a": 1}}, "文本"), "")
        self.assertEqual(ps.eval_expr("info['missing']", {"info": {"a": 1}}, "文本"), "")
        self.assertEqual(ps.eval_expr("list[9]", {"list": None}, "文本"), "")

    def _render(self, tmp, wxml, data=None):
        root = Path(tmp)
        (root / "mp/pages/demo").mkdir(parents=True, exist_ok=True)
        (root / "mp/pages/demo/index.wxml").write_text(wxml, encoding="utf-8")
        ctx = page_replica.Ctx("miniprogram")
        block = {"file": "mp/pages/demo/index.wxml", "data": data or {}}
        return ps.render_block(block, ctx, str(root), 375, "miniprogram"), ctx

    def test_wx_for_number_expands_by_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            html, ctx = self._render(tmp, '<view class="p"><view wx:for="{{3}}" class="dot">{{index}}</view></view>')
            self.assertEqual(html.count('class="dot"'), 3)
            self.assertEqual([t for t, _ in ctx.texts], ["0", "1", "2"])

    def test_wx_for_plus_wx_if_uses_loop_variable(self):
        with tempfile.TemporaryDirectory() as tmp:
            html, ctx = self._render(
                tmp,
                '<view class="p"><view wx:for="{{items}}" wx:if="{{index >= 1}}" class="n">{{item}}</view></view>',
                {"items": ["甲", "乙", "丙"]})
            texts = [t for t, _ in ctx.texts]
            self.assertNotIn("甲", texts)
            self.assertEqual(texts, ["乙", "丙"])
            self.assertEqual(html.count('class="n"'), 2)


if __name__ == "__main__":
    unittest.main()
