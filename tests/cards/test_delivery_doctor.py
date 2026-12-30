# -*- coding: utf-8 -*-
"""delivery.doctor：本地 config.json 覆盖差异不影响 same，代码差异仍报 differences。"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import delivery as D  # noqa: E402


class DeliveryDoctorTests(unittest.TestCase):
    def _mirror_copy(self, dst):
        dst = Path(dst)
        # 复制 doctor manifest 覆盖的全部受控文件，使 initially 完全一致
        for rel_dir in ("scripts", "styles", "templates", "references"):
            for p in (ROOT / rel_dir).rglob("*"):
                if p.is_file() and not p.name.startswith(".") and "__pycache__" not in p.parts:
                    out = dst / p.relative_to(ROOT)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, out)
        for name in ("SKILL.md", "config.json", "VERSION"):
            shutil.copy2(ROOT / name, dst / name)

    def test_config_json_diff_excluded_from_same_but_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            other = Path(tmp) / "copy"
            self._mirror_copy(other)
            (other / "config.json").write_text('{"local_user_override": true}', encoding="utf-8")
            r = D.doctor(str(other))
            self.assertTrue(r["same"], r)
            self.assertEqual(r["differences"], [])
            self.assertFalse(r["config_same"])
            self.assertEqual(r["config_overrides"], ["config.json"])
            self.assertEqual(int(not r["same"]), 0)

    def test_code_diff_still_breaks_same(self):
        with tempfile.TemporaryDirectory() as tmp:
            other = Path(tmp) / "copy"
            self._mirror_copy(other)
            (other / "VERSION").write_text("0.0.0-old\n", encoding="utf-8")
            r = D.doctor(str(other))
            self.assertFalse(r["same"])
            self.assertIn("VERSION", r["differences"])
            self.assertEqual(int(not r["same"]), 1)


if __name__ == "__main__":
    unittest.main()
