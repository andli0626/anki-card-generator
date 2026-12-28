# 语法基础卡（D11）写法与选点规范

> 目的：解读代码工程时，不只讲「业务怎么做」，还要把工程里**真实用到的语言/框架/构建语法**讲成可复习的编码基础卡。

## 1. 定位与边界

| 卡型 | 回答的问题 | 示例 |
|---|---|---|
| 代码精讲卡（`type: code`） | 这段业务代码在干什么、为什么这么写、改这里会怎样 | `render()` 为什么先卸载观察器再重绘整页 |
| 语法基础卡（`dim: syntax`） | 这段代码用到的语法/框架机制本身是什么规则、在本工程里怎么用 | `async/await` 怎样把 Promise 链写成同步风格；`setData` 为什么不能直接改 `this.data` |

- 每工程 **6–12 张语法卡**（占全套 10%–15%），不把整门语言搬进牌组。
- 每张卡必须绑定**本工程真实 `file:line` 与 3–8 行代码片段**；不允许「教科书定义 + 通用示例」且无工程出处。
- 语法卡讲规则，代码卡讲业务逻辑；同一段代码只选一种主卡，不重复出两张同义卡。

## 2. 三类覆盖（每类至少 1 张，不适用写依据）

1. **语言基础**：变量/作用域、函数/箭头函数、解构、模块导入导出、Promise/async-await、闭包、异常、类型（TS/Java/Kotlin）等。
2. **框架机制**：小程序 `Page/Component` 生命周期、`setData`、WXML 指令、事件传参；Vue 响应式/组件通信/路由守卫/指令；uni-app 条件编译/路由；React hooks/JSX；Spring 注解/DI/AOP/事务；Android Activity/Intent/Manifest；jQuery/layui 常见模式。
3. **构建与配置**：Gradle `include`/`implementation`/`buildTypes`/`minifyEnabled`、Maven 模块与依赖、`package.json` scripts、`UNI_PLATFORM`、`app.json` 主包/分包、环境变量/配置读取。

不适用示例：纯单文件 HTML 无构建配置 → 写「构建配置不适用：单文件零构建，无 package.json/Gradle」，并在 `plan/content-coverage.json` 标 `syntax_categories_not_applicable: ["build"]`（或笔记中写明）。

## 3. 选点来源

先跑 `code_scan.py`（内部调用 `code_profile.py`）：

```bash
python3 scripts/code_scan.py --root /path/to/repo --theme "<主题>" --out "$OUT/gen"
python3 -c 'import json;d=json.load(open("'$OUT'/gen/project_profile.json"));print(json.dumps(d.get("syntax_candidates"),ensure_ascii=False,indent=2))'
```

`project_profile.json` / `code-map.json` 的 `project_profile` 会给出：

- `languages`：扩展名与代码行；
- `frameworks`：命中的框架/技术；
- `syntax_candidates[]`：`{concept, label, category, lang, hits, examples:[{file,line}]}`。

只从出现次数 ≥2 或在核心链路上的候选中挑；优先选「读不懂就会卡住接手」的语法，而不是冷门语法。

## 4. atoms 字段与示例

语法卡默认 `type: qa`（也可用 `cloze`，但都要绑定代码出处），新增可选元数据字段：

- `dim`: `"syntax"`
- `lang`: `javascript | typescript | vue | wechat-miniprogram | uni-app | java | kotlin | sql | gradle`
- `syntax_concept`: 语法点名（如 `async-await`、`set-data`、`component-lifecycle`、`transactional`、`gradle-include`）
- `syntax_category`: `language | framework | build`（便于审计三类覆盖）
- 可选 `evidence_tag`、`confidence`

```json
{
  "point_id": "syntax-async-await",
  "type": "qa",
  "dim": "syntax",
  "lang": "javascript",
  "syntax_concept": "async-await",
  "syntax_category": "language",
  "front": "本工程登录请求里的 `async/await` 解决了什么写法问题？",
  "back": "<ol><li><b>规则</b>：`async` 函数返回 Promise，`await` 暂停函数体等待 Promise 结果，异常可用 `try/catch` 捕获。</li><li><b>本工程用法</b>：登录提交按顺序等待授权/核身/接口三步，避免回调嵌套（<code>login.js:45-62</code>）。</li><li><b>误区</b>：`await` 写在非 `async` 函数里会直接语法错误；并发任务不要逐个 await 串行化。</li></ol>",
  "source": "pages/login/login.js:45-62",
  "refs": [{"path": "pages/login/login.js", "line_start": 45, "line_end": 62, "symbol": "onSubmit"}],
  "code": "async onSubmit() {\n  const auth = await getAuth()\n  const res = await request('/login', auth)\n  this.setData({ result: res.data })\n}",
  "code_lang": "javascript",
  "code_ref": "pages/login/login.js:45-62",
  "code_notes": [
    {"line": 47, "text": "先等待授权结果，失败会进入外层 try/catch"},
    {"line": 48, "text": "携带授权结果请求登录接口"},
    {"line": 49, "text": "setData 触发视图更新"}
  ]
}
```

> 若放完整 `code` 片段，必须满足代码卡硬指标（≤18 行、单行 ≤72 字符、逐行命中 `code_ref`）；不想放片段时背面仍需 `file:line` 与规则说明。

## 5. 七类工程常见语法候选

| 工程类型 | 语言基础 | 框架机制 | 构建/配置 |
|---|---|---|---|
| 原生小程序 | 模块导入导出、Promise/async、解构、异常 | `App/Page/Component` 生命周期、`setData`、WXML `wx:for/wx:if`、事件传参、`wx.request` | `app.json` 主包/分包、`project.config.json` |
| uni-app / M8 | async/await、解构、条件表达式 | Vue 生命周期、`pages.json`/`router.js`、条件编译 `#ifdef`、easycom | `UNI_PLATFORM`、package scripts |
| 传统多页 H5/M7 | jQuery 链式调用、闭包、事件绑定、全局变量 | 页面 JS 初始化、宿主 bridge、DOM 渲染 | gulp/配置读取、多页入口 |
| Android Gradle | Kotlin/Java 基础、Lambda、匿名类 | Activity 生命周期、Intent、Manifest、权限 | `settings.gradle` include、buildTypes、minifyEnabled |
| Java Spring | 注解、泛型、Lambda/Stream、异常 | DI（`@Autowired/@Resource`）、AOP、`@Transactional`、拦截器 | Maven/Gradle 模块依赖、`application.yml` |
| 多端矩阵 | 各端语言共性/差异 | 各端页面/路由机制 | 各端构建脚本与版本目录 |
| 单文件 HTML | `const/let`、箭头函数、模板字符串、解构 | `DOMContentLoaded`、事件委托、`innerHTML` 渲染 | 无构建；CDN/外链依赖说明 |

## 6. 反例

- ❌ 正面「什么是闭包？」背面抄 MDN 定义，没有任何本工程代码位置。
- ❌ 语法卡问「这段登录逻辑怎么校验手机号？」——这是代码卡/逻辑卡，不是语法卡。
- ❌ 把压缩库里的写法当语法候选（`code_profile.py` 不扫描 vendored/min 文件）。
- ❌ 为了凑 6 张把同一语法点拆成 3 张不同问法的卡。
- ❌ 语法卡里的代码引用对不上源码行（`check_cards` 会报 `code_snippet_mismatch`）。

## 7. 审计口径

`code_audit.py` 统计 `dim == "syntax"` 的卡：

- 数量：工程卡片总数 ≥30 时目标 6–12 张（10%–15%）；小专题至少 1 张；超上限给 warning。
- 出处：每张语法卡必须有 `source`/`refs`/`code_ref` 之一可回源码核对，否则 fail。
- 三类覆盖：`syntax_category`（或 `syntax_concept`/`lang` 推断）覆盖 `language/framework/build` 三类；缺类且无 `not_applicable` 依据时 `--strict` 失败。