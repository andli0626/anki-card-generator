#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""code_profile 工程画像回归：类型判定 / 路由与构建 / 开关 / 凭据只记位置 / 多端矩阵 / 语法与七维线索。"""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import code_profile as cp  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class ProfileBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cp_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)


class MiniProgramProfileTests(ProfileBase):
    def test_mini_app_pages_switches_secrets_and_candidates(self):
        write(self.path("app.json"), json.dumps({
            "pages": ["pages/index/index", "pages/detail/detail"],
            "subPackages": [{"root": "sub", "pages": ["pkg/a"]}],
            "tabBar": {"list": [{"text": "首页"}]},
        }, ensure_ascii=False))
        write(self.path("pages/index/index.js"),
              "const request = require('../request/index.js');\n"
              "const cfg = require('../utils/config.js');\n"
              "function login() {\n"
              "  request({url: '/api/login', method: 'POST'});\n"
              "  wx.setStorageSync('userInfo', 'x');\n"
              "}\n")
        write(self.path("request/index.js"),
              "function request(opt) { return new Promise((resolve, reject) => { wx.request(opt); }); }\n"
              "module.exports = request;\n")
        write(self.path("utils/config.js"),
              "export const isAutoProxy = true;\n"
              "export const isDebugPanel = 1;\n"
              "export const token = 'REAL_SECRET_TOKEN_123456';\n"
              "export const host = 'http://192.168.10.222:8080/api';\n")
        prof = cp.scan_profile(self.tmp)
        self.assertEqual(prof["project_type"], "mini_program")
        mini = prof["routes"]["miniprogram"]
        self.assertEqual(mini["main_pages"], 2)
        self.assertEqual(mini["sub_pages"], 1)
        self.assertEqual(mini["total_pages"], 3)
        self.assertEqual(mini["tabbar"], 1)
        names = {r["name"] for r in prof["risk_flags"]}
        self.assertIn("isAutoProxy", names)
        self.assertIn("isDebugPanel", names)
        kinds = {s["kind"] for s in prof["secrets"]}
        self.assertIn("token", kinds)
        self.assertIn("internal_ip", kinds)
        # 凭据只记位置/类别，绝不落原值
        raw = json.dumps(prof, ensure_ascii=False)
        self.assertNotIn("REAL_SECRET_TOKEN_123456", raw)
        self.assertNotIn("192.168.10.222", raw)
        # 请求封装与引用数
        wrappers = prof["api_inventory"]["wrappers"]
        w = next(x for x in wrappers if x["file"] == "request/index.js")
        self.assertEqual(w["references"], 1)
        self.assertEqual(prof["api_inventory"]["unused_wrappers"], [])
        # 页面来源：即使有 html，app.json 也不能因优先级丢
        ps = prof["content_candidates"]["page_sources"]
        self.assertTrue(any(x["file"] == "app.json" for x in ps), ps)
        # 语法候选与七维线索字段存在
        self.assertIsInstance(prof["syntax_candidates"], list)
        self.assertIn("data_model", prof)
        self.assertIn("content_candidates", prof)

    def test_html_page_sources_not_dropped_when_app_json_absent(self):
        write(self.path("index.html"), "<html><body>hi</body></html>")
        write(self.path("a.js"), "function f(){ var x = 1; return x; }\n")
        prof = cp.scan_profile(self.tmp)
        ps = prof["content_candidates"]["page_sources"]
        self.assertIn("index.html", [x["file"] for x in ps])

    def test_miniprogram_npm_is_not_treated_as_end_dir(self):
        write(self.path("app.json"), json.dumps({"pages": ["pages/index/index"]}))
        write(self.path("pages/index/index.js"), "Page({});\n")
        write(self.path("miniprogram_npm/fast/fast.js"), "module.exports = {};\n")
        prof = cp.scan_profile(self.tmp)
        self.assertEqual(prof["project_type"], "mini_program")
        self.assertNotIn("miniprogram_npm", [s["path"] for s in prof["subapps"]])
        self.assertNotIn("miniprogram_npm", [m["path"] for m in prof["routes"]["matrix"]])


class UniAppProfileTests(ProfileBase):
    def test_pages_json_without_routes_falls_back_to_router_js_and_warns(self):
        write(self.path("package.json"), json.dumps({
            "name": "demo", "scripts": {"build": "npm run build:h5",
                                         "build:h5": "cross-env UNI_PLATFORM=h5 vue-cli-service uni-build"}
        }))
        write(self.path("src/pages.json"),
              "// 为了防止多人协作时出现冲突，在v8.3.10版本之后，pages.json不再生成路由pages和分包路由subPackages的信息。\n"
              "// 完整的pages.json信息在构建过程中会同步到 node_modules/@epoint-mrc/.cache/${UNI_PLATFORM}/pages.router.json中\n"
              "{ \"globalStyle\": { \"navigationBarTextStyle\": \"black\" } }\n")
        write(self.path("src/modules/login/router.js"),
              "export default [{ path: '/pages/login/index' }, { path: '/pages/login/face' }];\n")
        write(self.path("src/modules/home/router.js"),
              "export default [{ path: '/pages/home/index' }];\n")
        write(self.path("src/shared/config.js"),
              "export const isAutoProxy = true;\n"
              "export const isUseSelfToken = true;\n")
        prof = cp.scan_profile(self.tmp)
        self.assertEqual(prof["project_type"], "uni_app_m8")
        uni = prof["routes"]["uni_app"]
        self.assertEqual(uni["pages_json_pages"], 0)
        self.assertEqual(len(uni["router_files"]), 2)
        self.assertEqual(uni["router_pages"], 3)
        codes = [w["code"] for w in prof["warnings"]]
        self.assertIn("pages_json_no_routes", codes)
        ps = prof["content_candidates"]["page_sources"]
        self.assertTrue(any(x["file"] == "src/pages.json" for x in ps), ps)


class AndroidGradleProfileTests(ProfileBase):
    def test_included_commented_and_manifest(self):
        write(self.path("settings.gradle"),
              "include ':syzlworkarea', ':trtc'\n"
              "// include ':updateplugin'\n"
              "// include ':msc'\n")
        write(self.path("syzlworkarea/src/main/AndroidManifest.xml"),
              "<manifest xmlns:android=\"http://schemas.android.com/apk/res/android\">\n"
              "  <application android:name=\"com.epoint.syzlworkarea.SyzlWorkAreaApplication\">\n"
              "    <activity android:name=\"com.epoint.app.view.InitActivity\">\n"
              "      <intent-filter><action android:name=\"android.intent.action.MAIN\"/>"
              "<category android:name=\"android.intent.category.LAUNCHER\"/></intent-filter>\n"
              "    </activity>\n"
              "  </application>\n</manifest>\n")
        write(self.path("syzlworkarea/build.gradle"), "android {\n  minifyEnabled false\n  versionCode 12\n}\n")
        write(self.path("updateplugin/build.gradle"), "android { versionName '1.0' }\n")
        prof = cp.scan_profile(self.tmp)
        self.assertEqual(prof["project_type"], "android_gradle")
        self.assertEqual(prof["gradle"]["included"], ["syzlworkarea", "trtc"])
        self.assertEqual([x["module"] for x in prof["gradle"]["commented"]], ["updateplugin", "msc"])
        self.assertIn("updateplugin", prof["gradle"]["dirs_not_included"])
        summary = [b for b in prof["build_matrix"] if b.get("kind") == "summary"][-1]
        apps = summary["manifest_application"]
        self.assertEqual(apps[0]["name"], "com.epoint.syzlworkarea.SyzlWorkAreaApplication")
        self.assertEqual(summary["manifest_launchers"][0]["name"], "com.epoint.app.view.InitActivity")
        self.assertEqual(prof["subapps"][0]["path"], ".")


class MultiEndProfileTests(ProfileBase):
    def test_top_level_end_dir_with_nested_apps_still_in_matrix(self):
        # 顶层 H5 下有 package 子工程，过去会被跳过导致矩阵少 H5 行
        write(self.path("H5/app.m8.zwfw.qsb/package.json"),
              json.dumps({"name": "qsb", "dependencies": {"@dcloudio/uni-app": "3.0.0"}}))
        write(self.path("H5/app.m8.zwfw.qsb/src/pages.json"), "{ \"pages\": [{\"path\": \"pages/index/index\"}] }\n")
        write(self.path("微信小程序/project.xcx/package.json"),
              json.dumps({"name": "xcx", "dependencies": {"@dcloudio/uni-app": "3.0.0"}}))
        write(self.path("微信小程序/project.xcx/src/pages.json"), "{ \"pages\": [{\"path\": \"pages/home/home\"}] }\n")
        write(self.path("IOS版本/demo/package.json"), json.dumps({"name": "ios", "dependencies": {"vue": "2.6"}}))
        prof = cp.scan_profile(self.tmp)
        self.assertEqual(prof["project_type"], "multi_end_matrix")
        paths = [m["path"] for m in prof["routes"]["matrix"]]
        self.assertIn("H5", paths)
        self.assertIn("微信小程序", paths)
        self.assertIn("IOS版本", paths)


class RedactionTests(unittest.TestCase):
    def test_redact_and_find_secrets(self):
        line = "const token = 'abc123456'; const host = 'http://10.0.0.5:8080';"
        self.assertIn("token", cp.find_secrets_in_line(line))
        self.assertIn("internal_ip", cp.find_secrets_in_line(line))
        out = cp.redact_line(line)
        self.assertNotIn("abc123456", out)
        self.assertNotIn("10.0.0.5", out)
        self.assertIn("<redacted>", out)
        self.assertIn("<redacted-ip>", out)
        # 占位符不误报
        self.assertEqual(cp.find_secrets_in_line("const token = '<redacted>';"), [])


if __name__ == "__main__":
    unittest.main()