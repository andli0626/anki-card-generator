# AI 代码工程解读方案：多维度框架、输入包与提示词模板库

> 适用场景：让 AI（或带文件读取/检索能力的 Agent）系统解读一个已有代码工程，输出可核对、可交接、可复习的解读材料；可直接接入 `anki-card-generator` 轨道 D，生成解读笔记与 Anki 牌组。
>
> 使用方式：先读第 1–3 节确定方法与输入；第 4 节直接复制提示词模板；第 5 节给出 4 个基于真实源码的完整示例 + 6 个 WK-Project 跨工程类型案例（原生小程序、uni-app/M8 多端、传统多页 H5/M7 混合 OA、Android Gradle 多模块、Java Spring 多模块、多端矩阵）；第 6–7 节用于质检和接入出卡流程；第 9 节是可直接拿去练手的工程样本索引。
>
> 案例覆盖范围：原生微信小程序 `jt_login`（WK-H5）与 `wechat.xcx.lijiang-release`、uni-app/M8 `ejs.m8.mobileframe-wechat`、传统多页 H5/M7 `OA-上海奉贤`、Android Gradle `luohe_syzl-luoxiaozi`、Java Spring `epoint-njtalent-parent`、多端矩阵 `qhzw-study`（均在 `WK-Project` 下；路径在案例内相对 `WK-Project`）。

---

## 0. 快速开始

一次可用的 AI 代码解读，最小流程只有四步：

1. **先定界**：给出工程根目录、本轮解读范围（3–6 个模块或 1–2 条业务链路）、输出落点。
2. **先侦察再读码**：先让 AI 看目录树、模块清单、页面/接口/实体线索；不要直接把整个仓库丢进去。
3. **分维度提问**：按第 2 节的 D1–D10 逐项解读，每一轮只带与本维度相关的源码切片。
4. **用证据验收**：每个结论必须落到 `相对路径:行号`；没有证据的内容标「待确认」，不许补写。

三条铁律：

1. **证据三件套**：结论 + 源码 `file:line` + 代码片段/截图/图。
2. **事实分层**：区分 `[代码事实]`、`[运行态需验证]`、`[业务口径待确认]`、`[AI建议]`。
3. **覆盖透明**：明确写出已覆盖模块、未覆盖模块、证据缺口与下一步。

**第 0 步先判工程类型**：同样是「读代码」，原生小程序、uni-app/M8 跨端、传统多页 H5、Android Gradle、Java Spring 多模块、混合 OA、多端矩阵的入口、路由和证据口径完全不同。先看顶层目录/构建文件，用第 2.11 节矩阵判定类型与子应用边界，再选第 4.4 节的专项提示词；类型混在一起时（如一个目录里有 M7、M8、uni-app 多套子应用）先拆边界，不要一上来全仓扫。

> 本方案配套样例库：`/Volumes/SanDis1TB/WK/WK-Project`（下称 `WK-Project`），覆盖 7 类真实工程；第 5 节新增案例均可直接回源码核对。

---

## 1. 总体方法：五阶段闭环

| 阶段 | 目标 | 关键动作 | 产出 | 退出标准 |
|---|---|---|---|---|
| ① 定界 | 防跑偏、防全仓硬读 | 明确工程根、模式（业务承接/技术精讲/资产盘点）、范围、输出目录、禁止项 | 一页 `00-scope.md` | 范围可闭口：本轮只覆盖哪些目录/链路 |
| ② 侦察 | 得到地图与线索 | 目录树、构建形态、模块/页面/接口/实体/入口扫描、规模预估 | 目录树、模块清单、候选页面与接口表 | 能回答「先读哪 3 个文件」「哪些模块先做」 |
| ③ 多维读码 | 沿链路理解，不割裂知识 | 按 D1–D10 逐维度收集证据；每条链路按「入口→处理→存储→外部依赖→异常」读 | 各维度证据表、流程图/状态表 | 每条关键结论都有 `file:line`，分支和异常无漏项 |
| ④ 证据化产出 | 变成可读、可复习的文档 | 写解读笔记、缺陷清单、页面/代码截图说明、待确认清单；按需转 Anki atoms | Markdown 笔记 / 卡片 / 图表 / 截图 | 人读能懂，机器可校验，引用行号可回查 |
| ⑤ 质检与复习化 | 查错、补漏、可复用 | 反幻觉抽检、行号复核、覆盖率统计、变更复跑、按需出 APKG | 质检报告、验收记录、卡包 | 无未支撑数字/结论；存疑项单列；验证通过 |

**每轮读码的推荐节奏**：一次只处理 1 条业务链路或 1 个模块；先写「全景 + 主链路」样板并确认口径，再批量推进其余模块，避免一开始就生成大量浅层概述。

---

## 2. 多维度解读框架（D1–D10）

每个维度统一按「要回答的问题 → 输入材料 → 输出结构 → 质量门槛 → 常见误区」组织。

### D1 工程全景与模块地图

- **要回答的问题**：工程解决什么问题？由哪些分包/模块组成？入口在哪？新人第一天先读哪 3 个文件？哪些是本轮不覆盖的？
- **输入材料**：目录树、构建文件（`pom.xml`/`package.json`/`app.json`）、`code-map`、入口文件、README。
- **输出结构**：一句话定位；模块职责表（路径/职责/入口/依赖/优先级）；入口清单；推荐阅读顺序；未覆盖清单。
- **质量门槛**：每个模块职责能指到目录或入口文件；不得把类名/目录名直接翻译成业务结论。
- **常见误区**：把示例工程、`node_modules`、构建产物算进规模；只列目录不讲职责；漏掉入口与未覆盖范围。

### D2 业务主链路与角色场景

- **要回答的问题**：谁在什么场景触发？依次调用了什么？每步输入输出是什么？走哪些分支？失败会怎样？改了会影响谁？
- **输入材料**：入口/路由/页面事件、Service/请求封装、持久化写入、外部接口调用、错误处理。
- **输出结构**：链路文字摘要 + 步骤表（序号/动作/代码位置/输入输出/异常）+ 分支表 + 失败路径 + 复现/验收用例。
- **质量门槛**：每一步有 `file:line`；异常分支与成功分支分开列；外部依赖写清调用点与返回码处理。
- **常见误区**：只写「成功路径」；把注释里的规划当已实现；漏掉异步失败、空数组、未选中状态。

### D3 页面与交互状态

- **要回答的问题**：有哪些页面/视图？页面状态从哪来？控件绑定了哪些事件？哪些按钮/事件实际没有实现？界面声明与代码执行是否一致？
- **输入材料**：页面模板（WXML/Vue/JSX/HTML）、样式、页面 JS、路由配置、页面清单。
- **输出结构**：页面清单（路由/角色/状态）；字段与数据来源表；事件绑定核对表（控件/事件/处理函数/是否存在/实际效果）；UI 声明 vs 代码执行差异表。
- **质量门槛**：事件必须回到 JS 确认是否存在；空实现、占位数据、写死文案单独标记；静态复刻图注明 `page_mock`。
- **常见误区**：看到按钮就认为可用；把静态原型当真实功能；把页面复刻图写成「真机截图」。

### D4 接口契约与数据传递

- **要回答的问题**：调了哪些接口？请求方法/URL/入参/出参是什么？参数从页面字段到请求体的路径是什么？鉴权与错误码如何处理？
- **输入材料**：请求封装、API 调用点、DTO/类型定义、后端 Controller（若有）、返回码表。
- **输出结构**：接口清单表；关键接口的参数传递链；返回码/异常处理表；契约风险（缺字段、大小写、未判空、硬编码）。
- **质量门槛**：URL 与方法逐字来自源码；参数名保持原拼写；服务端实现不可见时标「待确认」，不猜测。
- **常见误区**：把注释当接口文档；忽略请求封装统一加前缀或统一解密；漏掉 `202/901` 这类非 200 成功码。

### D5 数据模型与存储

- **要回答的问题**：有哪些表/缓存/本地存储键？字段含义、来源、写入点、读取点是什么？哪些是原文、哪些是脱敏值？数据生命周期多长？
- **输入材料**：SQL/迁移脚本、实体类、`setStorageSync`/缓存读写、状态字典、接口返回样例。
- **输出结构**：存储键/表清单；字段表（字段/含义/写入点/读取点/原文或脱敏/默认值）；状态变化；一致性风险。
- **质量门槛**：每个字段至少有写或读的 `file:line`；空字符串、默认值与未赋值字段单列。
- **常见误区**：把脱敏字段当原文；只看写入不看读取；忽略「字段永远为空」「写 A 读 B」这类错位。

### D6 公共机制与横切能力

- **要回答的问题**：请求封装、登录鉴权、环境配置、加解密、埋点、统一错误处理分别怎么工作？失败语义是什么？影响哪些模块？
- **输入材料**：公共 `utils/`、请求拦截器、配置文件、鉴权工具、加解密模块、日志/埋点封装。
- **输出结构**：机制清单；一次请求/一次登录的完整生命周期；配置切换说明；横切风险表（硬编码、注释与实现不一致、失败静默）。
- **质量门槛**：只描述真实生效分支；注释和实现冲突时并列指出；敏感值只写位置不抄密钥。
- **常见误区**：把公共封装当黑盒；忽略统一前缀/统一解密；把注释中的超时或备用 CDN 说明当已实现。

### D7 工程生命周期（六段）

- **要回答的问题**：目录怎么分工？怎么装环境？怎么改代码和调试？怎么构建部署？怎么测试验收？怎么变更维护与回滚？
- **输入材料**：构建文件、配置、启动脚本、Docker/CI、测试目录、README、Git 历史。
- **输出结构**：六段表（目录/环境/开发调试/构建部署/测试验收/变更维护），每段给命令、成功标志、证据与待验证项。
- **质量门槛**：命令写清工作目录与成功标准；没有自动化测试就直说；环境值标注「以配置文件某行为准」。
- **常见误区**：编造端口/版本/部署流程；只写概念不给命令；把「应该可以」写成「已验证」。

### D8 代码质量与缺陷审计

- **要回答的问题**：哪些地方会崩溃、静默失败、绑定错位、硬编码、条件永远不命中？触发条件是什么？怎么修、怎么回归？
- **输入材料**：核心 JS/TS、事件绑定、异常分支、数据默认值、请求返回码处理。
- **输出结构**：缺陷表（编号/位置/触发条件/实际现象/证据/确定度/严重级/修复建议/回归验证）。
- **质量门槛**：每条必须给出可达触发路径和源码证据；区分「确定缺陷 / 风险 / 设计取舍」。
- **常见误区**：报代码风格代替缺陷；没有触发条件就下结论；把「未实现」误判为「已实现但有 bug」。

### D9 安全、隐私与合规

- **要回答的问题**：哪些敏感字段被采集、存储、打印或展示？是否存在明文展示、脱敏缺失、硬编码凭据、越权或超范围采集？
- **输入材料**：存储写入、日志打印、页面展示、请求头/token、配置与环境变量、权限校验代码。
- **输出结构**：敏感数据清单；流转路径；暴露点表（位置/风险/证据/严重级）；最小修复建议。
- **质量门槛**：只写位置与风险类别，不复制真实密钥；区分「已脱敏」「原文」「派生」。
- **常见误区**：只查网络层不查日志/本地存储；把测试 token 当安全；忽略 `console` 打印完整参数。

### D10 测试与二次开发落点

- **要回答的问题**：现在有没有自动化测试？手工冒烟怎么验？一个新需求该改哪些文件？影响面和回归范围是什么？
- **输入材料**：测试目录与脚本、入口清单、模块依赖、需求描述、历史缺陷。
- **输出结构**：测试现状；冒烟清单（步骤/预期/证据）；改动落点表（需求→文件/函数/影响模块/回归范围/回滚方式）；交接清单。
- **质量门槛**：测试命令可执行或标注未验证；改动落点有引用关系或调用链依据。
- **常见误区**：虚构覆盖率；只给「改这里」不给影响面；漏掉配置、路由、存储 key 等联动点。

### 2.11 工程类型 × 解读策略适配矩阵（结合 WK-Project）

先用 1 分钟判定工程类型，再决定「先看什么、专有维度、避开哪些坑」。类型不唯一时按子应用拆开，分别套模板。

| 工程类型 | 判定信号（先看什么） | 必读入口 | 专属解读重点（挂在 D1–D10 上） | 高频陷阱 | 对应提示词 |
|---|---|---|---|---|---|
| 原生微信小程序 | 根目录 `app.json`/`app.js`/`project.config.json` + `pages/`、`subpackage/`（`.wxml/.wxss/.js`），无前端构建链 | `app.json`（主包/分包/tabBar）、`app.js`、首个目标页、实际请求封装 | 主包/分包与页面路由；页面生命周期；`wx.request`/自研 fetch 封装；`setStorageSync` 读写；`onLaunch` 更新与环境开关 | 只读 `pages/` 漏掉 `subPackages`；把未被引用的请求文件当主网络层；把 README 模板当现状 | P2 |
| uni-app / M8 跨端 | `src/pages.json` + `src/manifest.json` + `package.json` 多端脚本；`src/modules/*/router.js` | `src/pages.json` 顶部约定、模块 `router.js`、`manifest.json`、`src/shared/config.js`、构建脚本 | 多端平台构建矩阵；路由由模块 `router.js` 构建时合并；`easycom`；`isAutoProxy`/token/`isMock`/调试面板开关；条件编译 | 只看 `pages.json` 导致页面漏一大半；把 H5 构建当全部端；沿用硬编码调试 token 而不标注风险 | P3 |
| 传统多页 H5 / M7 | `pages/` 下按业务分目录放多个 `.html`；`gulpfile.js`；`js/jsboot.js`/`config.js`；README 写「页面配置」 | README 页面配置、目标页 HTML+JS、`js/config.js`/`jsboot.js`、模块注册文件 | URL 入口参数→页面 JS 初始化→请求封装→渲染/跳转；宿主/原生桥接；页面配置与模块路由映射；旧栈（MUI/jQuery/gulp） | 用 SPA 路由思维找不到页面入口；把 M7 与 M8 页面结构混读；把 README 示例 URL 当线上地址 | P4 |
| 混合 OA 多子应用 | 同一目录下并存多个 `package.json`、多套 README/版本（如 M7 `7.1.6`、M8 `8.2.10`、uni-app `8.3.20-beta.3`） | 先做子应用边界表，再只读目标子应用；`plugin.json` / `package.json` / `README` | 先分治：子目录、框架/版本、构建命令、入口组织；再看跨子应用共享接口/组件 | 一次扫描全目录，把不同框架路由/构建混为一谈 | P4 |
| Android 原生 Gradle 多模块 | `settings.gradle`、`config.gradle`、`build.gradle`、`AndroidManifest.xml`、`app/src/main/java` | `settings.gradle`（生效模块）、`config.gradle`、`AndroidManifest.xml`（Application/Launcher）、目标 Activity/Fragment | 生效与停用模块；SDK/`versionCode`/构建类型/签名/混淆；启动链路与权限；宿主/框架基类与本仓应用层边界；插件/SDK 集成 | 把注释掉的 module 当生效；把 Manifest 中宿主框架类当成本仓源码；把 `encrypt.gradle`/`build.gradle` 里的密钥写进文档 | P5 |
| Java Spring 多模块 | 顶层多个 Maven/Gradle module；源码分 `rest`/`action`/`api`/`service`（`*Controller`、`IService`、`ServiceImpl`、DAO/Entity） | 目标 `Controller` → `api` 接口 → `ServiceImpl`/Service → Entity/DAO → 配置/SQL | 接口契约与鉴权；Controller 与 Service 双层参数校验；Redis/DB 双路径；状态流转与字段写入；异常映射；日志脱敏 | 只读 Controller 就下结论；无视 Service 里的长度/手机号校验与 TODO；把注释里的状态字典当实现；忽略 catch 中打印原始 `params` | P6 |
| 多端矩阵 / 同构工程 | 顶层按端分目录（`H5/`、`微信小程序/`、`微信公众号/`、`IOS版本/`、`docs/`），`H5/` 下还有多个同名不同版本子工程 | 端 × 子工程 × 版本矩阵；目标端 README/构建文件；既有 `docs/` 专题索引 | 一套源码覆盖哪些端；各端对应文件与差异；版本并存（可能现用/可能遗留）；共享脚本与公共 `js`；选一条跨端主链路做对照 | 把多个版本合并成一个工程；默认最新目录=线上；混淆各端独立实现与同构实现；把说明文件里的账号口令带入输出 | P7 |
| 单文件/演示 HTML | 单个 HTML 内同时有 `<style>` 与 `<script>`，或 vendored 库 | 文件分区（style / app script / vendored） | 启动钩子与路由、状态字典、核心算法、样板链路 | 逐行解读压缩库；把静态原型写成真实功能 | 专项 A |

**组合用法**：

1. 第 1 轮只让 AI 做「类型判定 + 子应用边界 + 先读文件」；确认无误后再进入具体维度。
2. 同一工程跨类型（例如 OA 混合仓里的 `ejs.m8.conversation-master` 是 uni-app、`email` 是 M7 多页）必须各用各的模板，不能共享一份页面清单。
3. 每类工程的输出都必须落到 `file:line`；框架自动生成/宿主依赖的内容明确标「框架产物/非本仓源码，待确认」。

---

### 2.12 D11 语法基础与编码基础

- **要回答的问题**：这段代码用到的语言/框架/构建语法本身是什么规则？在本工程里怎么用？哪些语法点是接手人最容易卡住的？
- **输入材料**：`code_profile` 输出的 `languages/frameworks/syntax_candidates[]`；真实源码片段（带 `file:line`）；构建/配置文件。
- **输出结构**：语法卡 6–12 张（占全套 10%–15%），三类各至少 1 张（不适用写依据）：
  1. 语言基础：模块导入导出、Promise/async-await、闭包、解构、异常、泛型/Lambda；
  2. 框架机制：小程序生命周期/`setData`/WXML 指令、Vue 响应式/路由、uni-app 条件编译、Spring 注解/DI/AOP/事务、Android Activity/Intent；
  3. 构建与配置：Gradle `include`/`buildTypes`/`minifyEnabled`、Maven 模块、package scripts、`UNI_PLATFORM`、`app.json` 主包/分包。
- **质量门槛**：每张语法卡绑定本工程真实 `file:line` 与 3–8 行代码片段；正面问「本工程这段代码用到了什么语法/为什么」，背面讲规则 + 本工程作用 + 误区；语法卡讲规则、代码卡讲业务逻辑，不重复。
- **常见误区**：纯教科书概念搬运、无工程出处、把代码逻辑题伪装成语法卡、为了凑数拆同一语法点。

### 2.13 七维内容产出标准（功能 / 架构 / 代码 / 语法 / 库表 / 接口 / 逻辑）

| 层面 | 必须产出 | 数量/验收 |
|---|---|---|
| 功能 | 页面清单、角色入口、交互状态、核心链路、**前端页面截图**（`page_live` 实拍优先，跑不起来 `page_mock` 静态复刻） | 有前端页面则截图必含；核心页面每页 ≥1 张、一图 ≤3 卡；`plan/pages.json` 与候选对账 |
| 架构 | 整体架构图、目录结构图、核心流程图/时序图、状态机、ER 图 | 多模块至少 1 张架构图 + 1 张目录图；每个核心链路至少 1 张流程/时序图；渲染后看 PNG 与 warnings |
| 代码 | 8–12 张核心文字代码卡（≤18 行 + 逐行 `code_notes` + `code_ref`）+ 0–5 张关键上下文代码截图（20–50 行/多关注点） | 文字代码卡 12%–25%；代码截图涉及卡 ≤25%；`check_cards` 无 `code_*` 问题 |
| 语法 | 6–12 张语法卡（语言基础/框架机制/构建配置） | 每张绑定本工程真实 `file:line` 与代码片段；三类各 ≥1 或写明不适用 |
| 库表 | 表/实体字段、主键、索引、关联、ER 图、读写路径/SQL；无数据库写存储键与结构 | 有库：≥1 张 ER 图 + 核心表卡；无库：存储设计卡，不得留空 |
| 接口 | 接口清单（方法/路径/入参/出参/鉴权/错误码）、请求封装与调用链、环境差异 | 每个关键接口 ≥1 卡；至少 1 张按模块分组的接口表；前后端交互 ≥1 张时序/数据流图；无接口写清原因 |
| 逻辑 | 主流程、规则表/状态机、校验矩阵、权限、异常分支、幂等/缓存/锁、缺陷风险 | 每个核心链路 1 张流程图 + 3–8 张逻辑卡；规则/枚举/校验带 `file:line`；异常分支单列 |

任一维不适用时必须在解读笔记与 `plan/content-coverage.json`（或审计说明）写「不适用 + 依据」，不能静默缺失。

---

## 3. AI 输入包规范（Context Pack）

### 3.1 包目录建议

```text
context-pack/
├── 00-scope.md          # 工程根、本轮范围、包含/排除目录、输出要求
├── 01-tree.txt          # 目录树（排除 node_modules/dist/生成物）
├── 02-code-map.json     # 侦察结果：模块/页面/接口/实体/入口（可用 code_scan.py）
├── 03-excerpts/         # 按链路切好的源码片段，每行带原始行号
│   ├── login-flow.md
│   └── request-wrapper.md
├── 04-runtime/          # 运行命令、返回样例、截图/复刻说明（注明 page_live/page_mock）
└── 05-constraints.md    # 禁止项、输出格式、证据规则、术语表
```

### 3.2 切片规则

1. **按链路切片，不按字母序**：一条业务链路的入口、处理、存储、异常放在同一轮，便于 AI 建立因果。
2. **保留原始行号**：每段源码前标注 `file:start-end`，正文保留原行号，禁止重排后让行号失真。
3. **控制单轮体量**：建议 5–8 个关键文件、200–500 行核心片段；其余用函数签名 + 调用点摘要。
4. **排除噪声**：`node_modules/`、`dist/`、压缩库、二进制、生成的 bundle、无关示例工程。
5. **声明可见边界**：告诉 AI 哪些文件没给、哪些接口不能运行；未提供的内容一律写「待确认」。

### 3.3 通用上下文头（粘在每个提示词前）

```text
【工程】{{PROJECT_NAME}}（根目录：{{REPO_ROOT}}）
【本轮范围】{{MODULE_SCOPE}}
【已提供材料】{{MATERIALS}}
【不可见/未提供】{{NOT_PROVIDED}}
【证据规则】
1. 每个结论后用 `（相对路径:行号）` 标注出处；范围写法 `相对路径:起-止`。
2. 区分 [代码事实] / [运行态需验证] / [业务待确认] / [AI建议]。
3. 没有源码证据的内容写「待确认」，禁止补写接口、字段、返回码、端口或业务规则。
4. 注释与实现不一致时，以代码实现为准并单列差异。
【输出语言】中文，结构化 Markdown（需要时附 JSON）。
```

### 3.4 证据等级标签

| 标签 | 含义 | 使用要求 |
|---|---|---|
| `[代码事实]` | 可直接从源码读出的行为/字段/调用 | 必须带 `file:line` |
| `[运行态需验证]` | 依赖后端、真机、外部服务或运行时数据 | 写明验证方法与缺口 |
| `[业务待确认]` | 业务规则、口径、责任人未在代码中体现 | 写明向谁确认/影响什么 |
| `[AI建议]` | 改进或重构建议 | 不得冒充现状，需与事实分开 |

### 3.5 多工程目录的边界与安全清洗

WK-Project 这类「项目池」目录不能整包喂给 AI；先做边界与脱敏，再切 Context Pack。

1. **先分清 4 种「多」**：
   - **多真实目录 + 别名**：WK-Project 顶层混有 Mac Alias（如 `code-青海政务`、`H5-京通小程序`）与真实目录（`qinghai-zw`、`H5-TongGuan` 等）；以真实目录为准，别名只当索引线索。
   - **一仓多子应用**：如 `H5-OA/OA-上海奉贤` 同目录下有 `email`/`workmobileframeoa`（M7 多页）、`meeting`/`qyb`（M8 Vue CLI）、`ejs.m8.conversation-master`（uni-app M8）；先输出子应用边界表，每轮只给一个子目录。
   - **同端多版本/多分支**：如 `qinghai-zw/qhzw-study/H5` 并存 `app.m7.zwfw.qsb`、`app.m8.3.zwfw.qsb`、`app.m8.zwfw.qsb`、`ejs.m8.3.20.zwfw.qsb`、`ENX/...-8.4.5-beta.24` 等；**不得合并成一个工程**，先列「端 × 子工程 × 版本」矩阵并标注本轮选哪版；无法判断线上版本时标 `[业务待确认]`。
   - **子目录只是产物/参考**：`docs/`、`reverse-engineering-reports/`、`.svn/`、`node_modules/`、`unpackage/`、`dist/`、`PodsVendor/` 不是业务源码；可作为线索，但不计入页面/模块规模。

2. **排除与保留**：
   - 排除 `.svn/`、`.git/`、`node_modules/`、`unpackage/`、`dist/`、`build/`、`PodsVendor/`、二进制/压缩库（`.min.js`、`*.jar`、`*.so`）与 IDE 配置；需要时只给「库名 + 作用 + 行区间」。
   - 保留：`app.json`/`pages.json`/`manifest.json`/`settings.gradle`/`config.gradle`/`AndroidManifest.xml`/`pom.xml`/`package.json`/`plugin.json`/README/入口页/请求封装/路由注册/目标业务源码。
   - 旧版与新版并存时，在 `00-scope.md` 写清「本轮只看哪个目录、为什么、其他版本未覆盖」，避免 AI 把两条版本线揉在一起。

3. **输入前安全清洗（WK-Project 真实高发点）**：
   - 已发现以下位置存在明文凭据/环境账号，**写入 Context Pack 前必须替换为 `<redacted>`，输出物只写「位置 + 风险类别 + 修复建议」，不复制值**：
     - 小程序：`wechat.xcx.lijiang-release/app.js:64`、`:69` 含硬编码 token/密钥；`utils/util_public.js:2-3` 含硬编码 AES key/iv；`request/index.js:10` 含内网明文 HTTP 地址。
     - uni-app/M8：`H5-YK-QFT/ejs.m8.mobileframe-wechat/src/shared/config.js:41-48` 的 `getToken()` 返回硬编码 token（不抄值），同文件还有 `isMock`/`isDebugPanel` 调试开关。
     - Android：`H5-TongGuan/luohe_syzl-luoxiaozi/build.gradle` 含内部 Nexus 明文凭据；`encrypt.gradle:15-25`、`syzlworkarea/build.gradle:19-20` 含 `AESKey`/`pluginConfig` 注入与加密配置。
     - 多端说明文档：`qinghai-zw/qhzw-study/H5/readme.md`、`IOS版本/readme.txt` 含环境地址、账号与口令；`H5-OA/OA-上海奉贤/email/README.md` 含内网测试 URL。仅作为「文档里暴露凭据」的风险样例，不进入提示词正文。
   - 给公网 AI 的工具建议顺序：先本地 `rg`/脚本扫描 `token|password|passwd|secret|AESKey|Authorization|192\.168\.|10\.` 等关键字并脱敏，再上传；给本机模型也不能把凭据写进输出卡片或解读笔记。

4. **边界声明模板（放进 `00-scope.md`）**：

```text
【工程根】{{REPO_ROOT}}
【目录类型】别名 / 真实目录；单应用 / 子应用之一 / 多端之一
【本轮范围】{{SUBAPP_OR_MODULE}}；排除：node_modules/.svn/dist/其他版本目录（列出）
【版本假设】{{VERSION_ASSUMPTION}}（不确定则写「线上版本待确认」）
【脱敏】已移除：token/密码/AESKey/内部地址等（只保留文件名与行号）
【禁止】不得把未提供目录当已读；不得把宿主/框架代称当本仓源码；不得输出凭据值
```

---

## 4. 提示词模板库

### 4.0 占位符约定

| 占位符 | 含义 | 示例 |
|---|---|---|
| `{{PROJECT_NAME}}` | 工程名 | 京通微信小程序 |
| `{{REPO_ROOT}}` | 仓库根目录 | `.../wechat.xcx.jingtong` |
| `{{MODE}}` | 解读模式 | 业务承接 / 技术精讲 / 资产盘点 |
| `{{MODULE_SCOPE}}` | 本轮范围 | `jt_login/geren` 登录链路 |
| `{{MATERIALS}}` | 本轮提供的源码/文档/报告 | 附带的 `03-excerpts/*.md` |
| `{{NOT_PROVIDED}}` | 未提供材料 | 后端服务、真机运行环境 |
| `{{OUTPUT_FORMAT}}` | 期望输出 | Markdown 表格 + 步骤表 |
| `{{EXTRA_REQUIREMENT}}` | 额外约束 | 面向新人、控制 800 字内 |

### 4.1 主控提示词（一次完整解读）

```text
你是资深架构师 + 代码解读教练。请解读工程 {{PROJECT_NAME}}（根目录 {{REPO_ROOT}}），
目标模式：{{MODE}}；本轮范围：{{MODULE_SCOPE}}。

【已提供】{{MATERIALS}}
【未提供】{{NOT_PROVIDED}}

请按顺序完成，不要跳步：
1. 定界：列出本轮覆盖目录、明确不覆盖目录、成功标准。
2. 侦察：给出模块/分包清单（路径、职责、入口、依赖）、页面/接口/存储线索、推荐先读的 3 个文件。
3. 多维解读：按 D1 全景 → D2 业务主链路 → D3 页面交互 → D4 接口 → D5 数据存储 → D6 公共机制 → D7 生命周期 → D8 缺陷审计 → D9 安全隐私 → D10 测试与二次开发落点逐项输出；每项只写本轮有证据的部分，无证据写「本轮未覆盖/待确认」。
4. 证据表：把所有关键结论汇总为「结论 | 类型 | 证据(file:line) | 确定度」。
5. 缺口清单：列出未覆盖模块、运行态待验证项、业务待确认项、建议下一轮问题。

【硬性约束】
- 所有结论必须带 `file:line`；没有证据不写。
- 区分 [代码事实] / [运行态需验证] / [业务待确认] / [AI建议]。
- 禁止凭类名/目录名编造业务含义；禁止把注释当已实现。
- 输出使用中文，结构清晰，可直接进入解读笔记。
```

### 4.2 分维度提示词模板

#### D1 工程全景与模块地图

```text
你是架构师。基于以下目录树与侦察结果，为 {{PROJECT_NAME}} 产出「工程全景与模块地图」。
【输入】目录树：{{TREE}}；模块/页面/接口线索：{{CODE_MAP}}；入口文件：{{ENTRY_FILES}}；范围：{{MODULE_SCOPE}}。
【任务】
1. 一句话定位工程（面向谁、解决什么、技术栈）。
2. 模块表：路径 | 职责 | 关键入口(file:line) | 依赖 | 本轮优先级。
3. 列出全部入口（路由/页面/Controller/定时任务/MQ）及其触发方式。
4. 给新人推荐先读的 3 个文件，并说明每个文件回答什么问题。
5. 列出本轮未覆盖的目录/模块与原因。
【约束】职责必须能指到目录或入口文件；不确定的写「待确认」；不要复述整棵目录树。
【输出】Markdown 表格 + 3 条读码建议。
```

#### D2 业务主链路与角色场景

```text
你是业务分析师兼读码者。请还原 {{PROJECT_NAME}} 的这条业务链路：{{BUSINESS_CHAIN}}。
【输入】源码切片：{{SOURCE_EXCERPTS}}；入口：{{ENTRY}}；未提供：{{NOT_PROVIDED}}。
【任务】
1. 用 2–3 句话说清：谁触发 → 做什么 → 改了什么 → 调了什么外部系统。
2. 步骤表：序号 | 动作 | 代码位置(file:line) | 输入 | 输出/状态变化 | 异常处理。
3. 分支表：条件 | 走向 | 代码位置 | 备注。
4. 失败路径：列出静默失败、未捕获 Promise、非 200 返回码、空数据四类风险（有则列，无则写「未见」）。
5. 给 3 条可手工复现/验收的检查步骤。
【约束】每步必须有 file:line；成功路径与异常路径分开；禁止根据类名补写业务规则。
【输出】摘要 + 步骤表 + 分支表 + 失败路径 + 验收步骤。
```

#### D3 页面与交互状态

```text
你是前端代码审查者。请解读 {{MODULE_SCOPE}} 的页面与交互状态。
【输入】页面模板：{{TEMPLATE_FILES}}；页面逻辑：{{JS_FILES}}；路由/配置：{{ROUTES}}；页面清单：{{PAGES}}。
【任务】
1. 页面清单：路由/文件 | 角色/场景 | 关键状态 | 数据来源。
2. 字段表：页面字段 | 绑定表达式 | 来源(setData/接口/缓存) | 初始值。
3. 事件绑定核对表：控件文案 | 绑定事件 | 处理函数 | 是否存在(是/否) | 实际效果。
4. UI 声明 vs 代码执行差异：界面声称的功能 | 代码实际行为 | 证据 | 风险。
5. 页面复刻建议：应截哪些页/状态；若为静态复刻，注明 page_mock。
【约束】事件是否存在必须回 JS 核实；写死文案、占位数据、空实现单独标记。
【输出】4 张表 + 差异清单。
```

#### D4 接口契约与数据传递

```text
你是接口联调负责人。请梳理 {{MODULE_SCOPE}} 涉及的接口契约与数据传递。
【输入】请求封装：{{REQUEST_WRAPPER}}；API 调用点：{{API_CALLS}}；类型/DTO：{{TYPES}}；后端代码（可选）：{{BACKEND}}。
【任务】
1. 接口表：方法 | URL | 调用方(file:line) | 关键入参 | 关键出参 | 鉴权方式 | 错误处理。
2. 选 1–2 个核心接口画参数传递链：页面字段 → 组装函数(file:line) → 请求封装 → 最终发送体。
3. 返回码处理表：返回码/条件 | 框架层行为(resolve/reject) | 业务层是否判断 | 风险。
4. 契约风险：字段拼写不一致、缺字段、硬编码、未判空、超时/重试缺失。
【约束】URL 与方法逐字来自源码；参数名保留原拼写；后端不可见时标「待确认」。
【输出】接口表 + 参数链 + 返回码表 + 风险表。
```

#### D5 数据模型与存储

```text
你是数据流审查者。请梳理 {{MODULE_SCOPE}} 的数据模型与存储。
【输入】存储/表定义：{{STORAGE_SCHEMA}}；读写代码：{{READ_WRITE_FILES}}；接口样例：{{PAYLOAD_SAMPLES}}。
【任务】
1. 存储清单：Key/表名 | 类型(localStorage/缓存/数据库) | 写入点 | 读取点 | 生命周期。
2. 字段表：字段 | 含义 | 写入值/来源 | 读取点 | 原文/脱敏/派生 | 默认值。
3. 标出永久为空、默认值不安全、写读字段名不一致、原文与脱敏混存的字段。
4. 给出数据一致性风险和最小修复建议。
【约束】每行字段至少给写入或读取的 file:line；不要把脱敏字段当原文；不猜字段含义。
【输出】存储清单 + 字段表 + 风险表。
```

#### D6 公共机制与横切能力

```text
你是平台/基础设施审查者。请解释 {{MODULE_SCOPE}} 依赖的公共机制与横切能力。
【输入】公共模块：{{COMMON_FILES}}；调用点：{{CALL_SITES}}；配置：{{CONFIG_FILES}}。
【任务】
1. 机制清单：机制 | 入口 | 核心步骤 | 配置/开关 | 失败语义 | 影响范围。
2. 写一次完整生命周期（例如一次请求从组装到解密返回），每步给 file:line。
3. 对比注释与实现，列出不一致项。
4. 横切风险：硬编码凭据、环境切换、统一前缀/鉴权、加解密、统一错误码导致的调用方误判。
【约束】只写实际生效分支；密钥/token 只写位置不抄值；未提供配置写待确认。
【输出】机制表 + 生命周期步骤 + 不一致表 + 风险表。
```

#### D7 工程生命周期六段

```text
你是工程交付负责人。请为 {{PROJECT_NAME}} 产出「全生命周期六段」说明。
【输入】构建文件：{{BUILD_FILES}}；配置：{{CONFIG_FILES}}；脚本：{{SCRIPTS}}；测试：{{TEST_FILES}}；部署/CI：{{DEPLOY_FILES}}。
【任务】按六段输出，每段含「现状 | 关键文件/命令 | 成功标志 | 证据或待验证」：
① 目录结构 ② 环境搭建 ③ 开发与调试 ④ 构建与部署 ⑤ 测试与验收 ⑥ 变更维护与回滚。
【约束】命令写清工作目录；未实际运行的命令标「未验证」；没有自动化测试直说；不编造端口/版本/环境地址。
【输出】六段表 + 新人上手清单 + 待补验证项。
```

#### D8 代码质量与缺陷审计

```text
你是严格的高级代码审查员。请审计 {{MODULE_SCOPE}} 的缺陷与风险。
【输入】源码：{{SOURCE_EXCERPTS}}；绑定/配置：{{RELATED_FILES}}；已知线索：{{KNOWN_ISSUES}}；未提供：{{NOT_PROVIDED}}。
【任务】逐条输出候选缺陷：
编号 | 位置(file:line) | 触发条件 | 实际现象 | 证据 | 类型(确定BUG/风险/设计取舍) | 严重级 | 修复建议 | 回归验证。
优先检查：空数组/默认索引、硬编码、字段大小写、事件绑定、Promise 无 catch/永不 resolve、非 200 返回码、静默失败、写读字段不一致。
【约束】每条必须有明确触发路径和源码证据；没有触发条件的泛泛而谈删除；不要报纯风格问题。
【输出】缺陷表（按严重级排序）+ 建议优先修复的 3 项。
```

#### D9 安全、隐私与合规

```text
你是应用安全审查者。请审查 {{MODULE_SCOPE}} 的敏感数据与安全边界。
【输入】采集/存储：{{STORAGE_FILES}}；页面展示：{{VIEW_FILES}}；日志/网络：{{NETWORK_LOG_FILES}}；配置：{{CONFIG_FILES}}。
【任务】
1. 敏感数据清单：字段 | 类型(姓名/证件/手机号/token) | 采集点 | 存储点 | 展示/传输点 | 是否脱敏。
2. 暴露点表：位置(file:line) | 暴露形式(日志打印/明文展示/硬编码/未鉴权) | 证据 | 严重级。
3. 区分已脱敏、原文与派生字段，核对脱敏函数是否会被绕过。
4. 给最小修复建议（只改必要点，说明回归影响）。
【约束】不输出任何真实密钥/token/个人数据；只引用位置与字段名。
【输出】敏感数据表 + 暴露点表 + 修复建议。
```

#### D10 测试与二次开发落点

```text
你是接手开发负责人。请给出 {{PROJECT_NAME}} 的测试现状与二次开发落点。
【输入】测试目录/脚本：{{TEST_FILES}}；入口与模块图：{{ENTRY_AND_MAP}}；需求/变更：{{REQUIREMENT}}。
【任务】
1. 测试现状：有无自动化测试、测试命令、覆盖范围、缺口。
2. 手工冒烟清单：步骤 | 操作 | 预期结果 | 证据/记录方式。
3. 改动落点表：需求点 | 要改的文件/函数(file:line) | 影响模块 | 回归范围 | 回滚方式。
4. 交接清单：必读文件、关键配置、常见坑、待确认事项。
【约束】测试命令未运行标「未验证」；影响面必须基于调用/引用关系；不虚构覆盖率。
【输出】测试现状 + 冒烟清单 + 落点表 + 交接清单。
```

#### D11 语法基础与编码基础

```text
你是带新人的工程师。请为 {{PROJECT_NAME}} 建立「语法基础」层。
【输入】语法候选：{{SYNTAX_CANDIDATES}}；代表源码：{{CODE_EXCERPTS}}；构建/配置文件：{{BUILD_FILES}}。
【任务】
1. 从语言基础 / 框架机制 / 构建配置三类各选 2–4 个本工程真实用到的语法点（总计 6–12 个）。
2. 每个语法点写一张语法卡：正面「本工程这段代码用到了什么语法/为什么这么写」；背面 2–4 条（语法规则、本工程作用、常见误区）；附 file:line 与 3–8 行代码片段。
3. 标出不应出卡的纯教科书概念；某类不适用写依据。
【约束】每张卡必须绑定本工程真实源码；语法卡讲规则、代码卡讲业务逻辑，不重复。
【输出】语法点表（语法点 | 类别 | 语言/框架 | file:line | 卡片正面）+ 语法卡 atoms 草稿。
```

### 4.3 专项提示词

#### 专项 A：单文件/演示工程模式

```text
这是一个单文件应用（HTML 内同时包含 style 与 script）。请按以下顺序解读：
1. 分区：style / app script / vendored 库 / 外部资源，各给行区间。
2. 启动钩子与路由入口；3. 状态字典与权限判定；4. 核心算法；5. 一条样板业务链路。
【约束】vendored 压缩库只说明「是什么库、哪一段、负责什么」，不逐行解读；界面为静态原型时，单列「UI 声明 vs 代码实际执行」。
【输入】{{SINGLE_FILE_EXCERPTS}}；【输出】分区表 + 路由/状态表 + 样板链路 + 差距清单。
```

#### 专项 B：增量改动影响分析

```text
请分析改动 {{CHANGE_DESCRIPTION}} 对工程的影响。
【输入】改动文件/行：{{DIFF}}；调用点与依赖：{{CALL_GRAPH}}；相关配置/存储：{{RELATED}}。
【任务】输出：直接改动点 → 一级影响（调用方/页面/接口）→ 二级影响（缓存/存储/配置/埋点）→ 回归清单 → 回滚步骤。
【约束】每个影响给 file:line；无法从代码确认的标「待确认」。
```

#### 专项 C：从解读笔记转 Anki 卡片（接入 anki-card-generator）

```text
你是 Anki 制卡编辑。请把以下解读笔记转成可复习的知识点清单（暂不落盘）。
【输入】解读笔记：{{NOTES}}；源码证据：{{CODE_REFS}}。
【任务】按主题输出 12–20 个知识点：类型(qa/cloze/code/judge/mcq) | 正面问题 | 背面要点(2–4 条) | 证据(file:line) | 对应 chunk。
【约束】一题一个知识点；数字/枚举必须有原文依据；答案标注生成日期时间与出处；代码卡片段 ≤18 行、单行 ≤72 字符。
【输出】知识点表 + 覆盖缺口。
```

#### 专项 D：解读结果质检（反幻觉审查）

```text
你是独立质检员。请审查以下解读稿是否有「无证据结论、错误引用、把注释当实现、遗漏异常分支」。
【输入】解读稿：{{DRAFT}}；可核对源码片段：{{SOURCE_EXCERPTS}}。
【任务】逐条列出：原文表述 | 问题类型 | 源码核对结果(file:line) | 修改建议。
【判定规则】
- 无法在提供材料中找到依据 → 标「缺证据，改为待确认」；
- 引用行号与内容不符 → 标「行号错误」并给正确位置；
- 结论超出代码可见范围 → 标「越界推断」并降级为 [运行态需验证]/[业务待确认]。
【输出】问题表 + 通过项统计 + 必须修复清单。
```

### 4.4 分工程类型的专项提示词

> 用法：先粘 3.3 通用上下文头，再选对应类型的一条提示词。P1 用于不确定类型或混合仓；P2–P7 对应 2.11 的 6 类主工程。

#### P1 类型判定与解读路线（先分类，再读码）

```text
你是代码工程侦察员。先不要解释业务，只判断工程类型与解读路线。
【输入】工程根目录树（≤3 层）、顶层 README/构建文件清单（package.json / app.json / src/pages.json / settings.gradle / pom.xml 等；敏感值已替换为 <redacted>）：{{SCAN}}
【任务】输出 4 项：
1. 类型判定：原生小程序 / uni-app-M8 跨端 / 传统多页 H5-M7 / 混合多应用 / Android Gradle 多模块 / Java-Spring 多模块 / 多端矩阵 / 单文件（可多选，每项给依据 file:line）。
2. 子应用边界表：子目录 | 框架与版本 | 构建入口 | 路由/页面入口 | 是否本轮范围（并标出注释停用、目录存在但未 include、同名多版本）。
3. 推荐先读 5 个文件 + 1 条建议主链路 + 应该选用的提示词编号（P2–P7 / 专项 A）。
4. 冲突与待确认项：版本并存、宿主/框架依赖不在本仓、缺少后端/运行环境等。
【约束】不要猜；类型判断必须落到文件证据；不得输出任何密钥/账号/口令；无法确认的线上版本写「待确认」。
```

#### P2 原生微信小程序（配置 → 路由 → 页面 → 请求 → 存储）

```text
你是微信小程序架构师。请按「配置→路由→页面→请求→存储→生命周期」解读 {{PROJECT_NAME}}（根 {{REPO_ROOT}}），本轮范围：{{MODULE_SCOPE}}。
【输入】app.json（或解析后的主包/分包摘要）；app.js 入口片段；目标页面 js/wxml/json；实际被引用的请求封装；未提供：后端、真机、其他分包。
【任务】
1. 页面地图：主包页面数、分包 root 与页面数、tabBar；列出本轮相关页面及入口 file:line；不逐个展开无关页。
2. 选 1 条主链路：入口页→事件→请求封装→成功/失败处理→存储/跳转；输出 D2 步骤表（含异常）。
3. 网络与环境：找出所有请求实现（如 request/index.js、utils/util_fetch.js、页面内直接 wx.request），用全仓检索确认哪些被 import/调用；列出 baseUrl/环境开关定义点，核对请求模块实际地址与 app.js 配置是否一致、是否有内网/明文 HTTP 残留。
4. 页面交互：bindtap/bindchange 等绑定表，检查 WXML 事件名与 JS 方法是否一致、字段大小写/默认索引是否安全。
5. 输出：确定BUG/风险表（带触发路径）、新人先读 3 文件、未覆盖与待确认项。
【约束】页面数写清统计口径（app.json vs 目录扫描）；README/package.json 可能是云开发模板，不得当现状；敏感 token/密钥只写位置不抄值。
```

#### P3 uni-app / M8 多端（先找路由来源，再谈页面）

```text
你是 uni-app/M8 跨端工程解读专家。请解读 {{PROJECT_NAME}}（根 {{REPO_ROOT}}），目标端：{{TARGET_PLATFORM}}（如 h5 / mp-weixin / ejs），本轮范围：{{MODULE_SCOPE}}。
【输入】package.json scripts；src/pages.json；src/manifest.json 摘要；src/modules/*/router.js；src/shared/config.js；目标模块源码；未提供：其他端真机/后端。
【任务】
1. 多端构建矩阵：script 名 | UNI_PLATFORM | 目标端 | 构建命令/产物说明（file:line）。
2. 路由真实来源：先检查 pages.json 顶部注释/约定；若路由由各模块 router.js 在构建时合并，逐条列出本轮模块的 routes/options（path、对应页面、autoSubPackages、isFirstModule 等）并给 file:line；不要只按 pages.json 报页面。
3. 公共配置：列出 isAutoProxy、isAutoFingerprint、isUseSelfToken、getToken、isMock、isDebugPanel 等开关的默认值与影响（只写位置/开关名/风险，不抄 token 值）；标明哪些是调试态，上线前需核对。
4. 业务与页面：选 1 条主链路按 D2 输出；再给关键页面字段/事件绑定表；标出跨端条件编译或平台差异。
5. 缺陷/风险表 + 待确认项（其他端是否同构、接口后端、构建缓存文件是否可作为路由证据）。
【约束】框架约定优先于目录直觉；未在目标端验证的结论标 [运行态需验证]；不得自行补写未找到的 router 条目。
```

#### P4 传统多页 H5 / M7 与混合 OA 多子应用（先分治，再读单页）

```text
你是传统多页 H5 / 企业 OA 前端解读专家。请先判定 {{REPO_ROOT}} 下的子应用边界，再只解读 {{SUBAPP_PATH}}。
【输入】顶层目录清单（各子目录 package.json/README 摘要）；目标子应用 package.json、gulpfile/webpack/vue 配置、pages 目录清单、README 页面配置、目标页面 HTML/JS、公共 jsboot/config/plugin.json；未提供：后端与宿主 App。
【任务】
1. 子应用边界表：子目录 | 框架/版本(name/version) | 构建命令 | 页面组织（多页 HTML / SPA / uni-app） | 路由/入口指针；明确列出本轮不读的兄弟子应用。
2. 页面地图：pages 业务目录→页面 HTML→对应 JS→入口 URL 参数/README 配置（尽量给 file:line）；统计页面模块数，不把 `common/gmodule` 等公共目录算业务页。
3. 选 1 条页面链路：URL/宿主入口→页面 JS 初始化→请求/鉴权→渲染/跳转/宿主调用；输出步骤表与失败分支。
4. 公共机制：jsboot/config/plugin.json/模块注册与页面配置（如 moduleName→indexURL），以及旧栈特有依赖。
5. 风险与待确认项；若目标目录实为 uni-app 或 Vue CLI 子应用（如 meeting/qyb/conversation-master），改用 P3 并明确说明。
【约束】不同子应用的 pages.json/plugin.json/README 不能混用；README 里的内网 URL 只作线索，不当作线上地址；不复制文档中的账号口令。
```

#### P5 Android 原生 Gradle 多模块（模块边界 → Manifest → 应用层）

```text
你是 Android 架构师。请解读 Android 工程 {{PROJECT_NAME}}（根 {{REPO_ROOT}}），重点在应用层源码而非宿主框架，本轮范围：{{MODULE_SCOPE}}。
【输入】settings.gradle、config.gradle、根与目标模块 build.gradle（敏感值已脱敏）、AndroidManifest.xml、Application/Launcher/目标 Activity/Fragment；未提供：宿主框架源码、真机、签名文件。
【任务】
1. 模块矩阵：生效 include | 目录/职责 | 类型(app/library) | 是否注释停用；单列「目录存在但未 include」的模块，不视为生效。
2. 构建配置：versionCode/versionName、compileSdk/targetSdk/minSdk、buildTypes、签名/混淆开关；指出加密/插件配置位置与风险（只给 file:line，不抄 AESKey/密码/账号）。
3. 启动链路：Manifest 的 application 类、Launcher Activity、权限/初始化→首页；明确标注哪些类来自宿主/框架依赖（本仓无源码，标 [待确认]），不要把宿主类写成已读实现。
4. 选 1 条业务交互/模块（如登录、扫码、TRTC、插件页）：输出 Activity/Fragment→方法→回调/状态变化步骤表。
5. 风险表：硬编码密钥/明文凭据、导出组件、权限、混淆遗漏、废弃模块；给修复/验证建议并区分 [代码事实]/[建议]。
【约束】只依据给定模块与 Manifest；不臆造依赖实现；命令与构建结论未运行标 [运行态需验证]。
```

#### P6 Java Spring 多模块（Controller → API → Service → DAO）

```text
你是 Java/Spring 后端架构师。请解读 {{MODULE_PATH}} 的一条接口链路：{{ENDPOINT}}。
【输入】Controller、api 接口、Service/ServiceImpl、DAO/Mapper/Entity、配置与 SQL 片段；未提供：中间件实例、Redis/数据库真实数据、网关、上游调用方。
【任务】
1. 分层图：rest/action→api→service→dao/entity，各层文件与职责（file:line）；说明接口与实现的委托关系。
2. 接口契约表：HTTP 方法+URL、请求体结构、鉴权方式、成功/失败返回结构、异常映射。
3. 参数校验矩阵：Controller 层与 Service 层分别校验了什么（非空/长度/格式/验证码），列出重复、遗漏，以及 TODO/注释与已实现逻辑的冲突。
4. 数据与外部依赖：写入/查询字段、状态流转、Redis/DB 双路径（键/类型参数逐字核对）、事务边界（如可见）；查询是否裁剪大字段。
5. 风险表：验证码类型/键不一致、常量 token/硬编码、日志打印敏感入参、异常吞掉、边界条件；每条给触发条件与证据行号。
【约束】不得根据表名/方法名补写业务；Redis/DB 实际状态写 [运行态需验证]；日志中可能出现的 token/手机号/验证码只写位置与风险，不复制值。
```

#### P7 多端矩阵 / 同构工程（先建矩阵，再选单端主链路）

```text
你是多端产品架构师。请为多端工程 {{PROJECT_NAME}}（根 {{REPO_ROOT}}）建立「端 × 子工程 × 版本」矩阵，不要合并各端源码。
【输入】顶层目录树 2–3 层；各端 README/package.json/manifest/Podfile/说明文件摘要（已脱敏）；docs 专题目录清单；本轮指定端：{{TARGET_END}}。
【任务】
1. 矩阵表：端 | 子目录 | 框架/技术栈 | 版本 | 入口/构建 | 说明文件 | 本轮是否覆盖；同名不同版本必须分行列出。
2. 同构关系：哪些端共享一套源码或公共脚本（如 H5 公共 js），哪些完全独立（微信小程序/公众号/iOS）；给依据。
3. 选一条跨端主链路：在目标端先读到元素级 file:line，再列其他端对应文件是否可见、差异与待确认点；不许用 A 端实现冒充 B 端实现。
4. 版本治理：根据 README/更新日志/目录命名标出「可能现用/可能遗留」，不要自行判定线上版本，写 [业务待确认]。
5. 安全与范围：只列含账号口令/密钥/环境地址的说明文件位置与风险，不抄写；列出本轮排除的端与原因。
【约束】先矩阵后细节；矩阵阶段不展开单行业务源码；既有 docs 专题只能当线索，仍要回源码核对。
```

---

## 5. 多工程完整示例（WK-H5 与 WK-Project）

5.1–5.4 为原生微信小程序 `jt_login`（WK-H5）的 4 个示例；5.5–5.10 为 `WK-Project` 下 6 类不同工程的实战示例。**5.5 起的路径均相对 `WK-Project` 根目录**（`/Volumes/SanDis1TB/WK/WK-Project`），5.1–5.4 路径相对 `wechat.xcx.jingtong` 根目录。示例只展示「填好的提示词 + 应输出的结构化结果」，不复制源码中的密钥/账号/口令。

### A. 原生微信小程序：京通 `jt_login`

### 5.1 示例 1：D2 业务主链路——个人人脸核身登录

**填好的提示词**

```text
你是业务分析师兼读码者。请还原 jt_login 的个人人脸核身登录链路。
【输入】
- jt_login/geren/pages/login/index.js:238-343（onLogin → faceAuthStart）
- jt_login/geren/pages/login/index.js:123-146（getSysOpenidByCode）
- jt_login/geren/pages/login/index.js:346-376（faceAuthParams 公共字段与 78 分支）
- utils/newUserConfig.js:8-60（asyncPersonUserData）
【任务】按 D2 模板输出：摘要、步骤表、分支表、失败路径、验收步骤。
【约束】每步 file:line；成功与异常分开；未提供的后端实现标待确认。
```

**AI 应输出的示例（节选）**

摘要：个人用户在登录页完成证件、姓名、证件号、有效期与协议校验后，触发人脸核身；依次获取活体 `userIdKey`、调起微信活体、用 `wx.login` 换取 `openid`、组装 `faceAuthParams`，提交 `login/sync`，成功后同步用户信息并返回上一页。

| 步骤 | 动作 | 代码位置 | 输入/输出或状态变化 | 异常处理 |
|---|---|---|---|---|
| 1 | 登录前校验 | `jt_login/geren/pages/login/index.js:239-282` | 校验证件类型、姓名、证件号、登录有效期、协议；通过后调 `faceAuthStart` | 校验失败设置 `isShowTips/showTipsText` 并 return；`certIndex` 默认 0，`<0` 分支实际不可达 |
| 2 | 获取活体 `userIdKey` | `jt_login/geren/pages/login/index.js:286-289` | GET `/jtprod/jt-gov-login-management-service/natural/v1/liveness/useridkey` | 只有 `.then`，没有 `.catch` 与失败提示 |
| 3 | 调起微信活体 | `jt_login/geren/pages/login/index.js:290-297` | 仅 `res?.code == 200` 时调用 `wx.startLivenessDetection`；成功取 `verifyResult` 并 `showLoading` | 未提供 `fail/complete`，取消或失败无提示 |
| 4 | 换取 `openid` | `jt_login/geren/pages/login/index.js:123-146` | `wx.login` 取 `code` → GET `useropenid/v1/getopenid?js_code=<code>`；成功 `resolve(res.msg)` | 非 200 或 `res.msg` 为空时不 `resolve`，Promise 永久挂起；`wx.login` 无 `fail` |
| 5 | 组装并提交核身参数 | `jt_login/geren/pages/login/index.js:298-304`、`:346-376` | `faceAuthParams` 取 `certTypeMap` 映射、组装公共字段与按证件附加字段，POST `login/sync`；`:300` 打印完整 `objParams` | `sexList[sexIndex].value` 在 `sexIndex=-1` 时可能抛 TypeError；`valueEn` 与写入的 `valueEN` 不一致导致 `durationCode` 为 `undefined` |
| 6 | 同步用户信息并返回 | `jt_login/geren/pages/login/index.js:305-333`、`utils/newUserConfig.js:8-60` | `res?.code == 200` 时调 `asyncPersonUserData(openid, sid)`，写入 `isAuth`、`user-session`、`ep-usertype`；随后 toast「认证成功，登录中...」并 1.5s 后 `navigateBack` | `asyncPersonUserData` 异常时 `resolve("")`，调用方不判断返回值仍提示成功；`202/901` 等非 200 成功码不会 resolve |

**验收步骤（示例）**

1. 断点/日志确认 `onLogin` 的校验顺序与 `certIndex=0` 时不会触发「请选择本人证件类型」。
2. 构造 `liveness/useridkey` 失败，确认页面无提示且 loading 状态可恢复。
3. 构造 `getopenid` 返回非 200，确认 `await getSysOpenidByCode()` 不返回（验证挂起风险）。
4. 选择需要性别/出生日期的证件但不勾选「性别/出生日期」就登录，确认 `faceAuthParams` 是否抛 TypeError。
5. 正常走通后检查本地存储 `isAuth`、`user-session`、`ep-usertype` 是否写入。

### 5.2 示例 2：D5 数据模型与存储——`user-session`

**填好的提示词**

```text
你是数据流审查者。请梳理 utils/newUserConfig.js 中 asyncPersonUserData 写入的数据模型。
【输入】utils/newUserConfig.js:8-60；jt_login/geren/pages/login/index.js:123-178；未提供：后端 user/info 真实返回样例。
【任务】按 D5 模板输出存储清单、字段表、风险表。
```

**AI 应输出的示例（节选）**

存储键：`isAuth`（`utils/newUserConfig.js:22`）、`user-session`（`:36`）、`ep-usertype`（`:38`）。

| 字段 | 含义/来源 | 写入值 | 原文/脱敏 | 风险 |
|---|---|---|---|---|
| `mobile` | 用户手机号 | `userData.mobileOriginal`（`:24`） | 原文 | 字段名未标明 original，读方可能误认为脱敏值 |
| `idCard` | 证件号码 | `userData.certNo`（`:25`） | 脱敏 | 与 `realIdCard` 并存，读方需明确选哪个 |
| `name` | 姓名 | `userData.certName`（`:26`） | 脱敏 | 同上 |
| `realName` | 真实姓名 | `userData.certNameOriginal`（`:27`） | 原文 | 本地存储保存未脱敏姓名 |
| `realIdCard` | 真实证件号 | `userData.certNoOriginal`（`:28`） | 原文 | 本地存储保存未脱敏证件号 |
| `sex`/`certType`/`cid_type`/`nation`/`passport_number`/`validity_period` | 附加账号字段 | 全部写 `""`（`:29-34`） | 空值 | 下游若依赖这些字段会得到空串 |

风险补充：

- 只有 `res?.code == 200` 时才会 `resolve(userData)`（`:19,54`）；`nowxrequest` 对 `202/901` 也会 resolve（`utils/ajaxRequest/nowxrequest.js:102-107`），但这里未处理，调用方 Promise 可能永不结束。
- `catch` 分支 `resolve("")`（`:56-58`），掩盖了请求失败；调用方未检查返回值，见 5.1 的步骤 6。

### 5.3 示例 3：D6 公共机制——`nowxrequest` 请求封装

**填好的提示词**

```text
你是平台审查者。请解释 utils/ajaxRequest/nowxrequest.js 的请求机制及其对业务调用方的影响。
【输入】utils/ajaxRequest/nowxrequest.js:1-110；utils/common/config.js:1-26；调用示例：jt_login/geren/pages/login/index.js:286-304。
【任务】按 D6 模板输出机制表、请求生命周期、注释与实现不一致项、横切风险。
```

**AI 应输出的示例（节选）**

- **请求前缀**：默认 `jkUrl = '/ebus' + options.url`；`options.scanCode` 为真时直接使用 `options.url`（`utils/ajaxRequest/nowxrequest.js:19-23`）。
- **签名头**：先生成 `timestamp1`、`nonce`、`signature1`（`:15-17`），带 `x-tif-paasid`、`x-tif-timestamp`、`x-tif-signature`、`x-tif-nonce`（`:62-69`）。
- **可选加密**：`options.isEncrypt` 时用 SM2 加密整个入参（`:25-27`）；`options.isParamsEncrypt` 时加密 `data.params`（`:29-31`）。
- **响应解密**：若 `res.data.data` 同时含 `randomuuid` 与 `encryptdata`，取 `randomuuid` 前 16 位为 key、后 16 位为 iv 做 AES 解密并 `JSON.parse`（`:73-79`）。
- **统一收尾**：先 `wx.hideLoading()`（`:80`），再按业务码分流：`AGW.1100` 限频提示并 `reject`（`:85-98`）；`code == 200` / `errcode == 0` / `custom.code == 1` resolve（`:99-101`）；`code == 202` 与 `code == 901` 也 resolve（`:102-107`）。

风险/不一致：

- 签名 `token` 在第 11 行按环境硬编码在源码中（此处不复制具体值），存在凭据泄露风险。
- 业务调用方如果只判断 `res.code == 200`，遇到 `202/901` 被 resolve 时可能永远不进入成功分支（例如 5.2 的 `asyncPersonUserData`）。
- 同一登录页的 `getCodeValue` 注释写「如果超时就请求备用的 cdn」，但实现中并未兑现：`jt_login/geren/pages/login/index.js:148-176` 只有 `wx.request` 的 `success` 回调，无 `fail`/备用域名，实际写法是 `timeout: 5000`。

### 5.4 示例 4：D8 缺陷审计——三处可核对缺陷

**填好的提示词**

```text
你是高级代码审查员。请审计 jt_login/geren/pages/login 的确定缺陷。
【输入】jt_login/geren/pages/login/index.js:14-42、:100-116、:148-177、:346-376；jt_login/geren/pages/login/index.wxml:80-105。
【约束】每条给触发条件、证据行号、修复建议与回归验证；只报确定缺陷。
```

**AI 应输出的示例（节选）**

| 编号 | 位置 | 触发条件 | 实际现象 | 证据 | 类型 | 修复建议 | 回归验证 |
|---|---|---|---|---|---|---|---|
| B1 | `jt_login/geren/pages/login/index.js:157-166`、`:358` | 选择任一登录有效期后触发人脸登录 | 写入字段是 `item.valueEN`，读取用 `loginValidityList[loginValidityIndex].valueEn`（小写 n），提交的 `durationCode` 为 `undefined` | 写入 `:159`、`:162`、`:165`；读取 `:358`、`:370` 等 | 确定BUG | 统一字段名为 `valueEn`（或同步改所有读取点），并对读取加兜底 | 选 7 天有效期，抓包/断点确认 `durationCode` 为 `"7d"` |
| B2 | `jt_login/geren/pages/login/index.js:37`、`:373` | 默认 `sexIndex: -1`，用户未展开/未选择性别即登录 516/511/414/700 证件 | `sexList[-1]` 为 `undefined`，读取 `.value` 抛 `TypeError` | 默认值 `:37`；读取 `:373`（及 389、419、450） | 确定BUG | `sex` 改为可选读取：`sexIndex >= 0 ? sexList[sexIndex].value : undefined`；或在 `onLogin` 校验 | 不选择性别直接登录，确认不再抛异常且参数缺省 |
| B3 | `jt_login/geren/pages/login/index.wxml:88`、`jt_login/geren/pages/login/index.js:103-110` | 在国籍选择器中选择一项 | `picker bindchange` 绑成 `changePickerloginValidity`，不会更新 `nationIndex`，反而改写 `loginValidityIndex` | 模板 `:88`；处理函数 `:103-110` | 确定BUG | 新增 `changeNation` 写入 `nationIndex`；picker 改为绑定它 | 选择国籍后检查 `nationIndex` 变化、`loginValidityIndex` 不变 |

---

### B. WK-Project 跨工程类型示例（5.5–5.10，路径相对 `WK-Project`）

### 5.5 原生微信小程序 B：丽江 `wechat.xcx.lijiang-release`（D1/D6/D8/D9）

**工程事实（侦察先行）**：`app.json:2-57` 声明主包 `pages` 共 52 个页面，`app.json:58-101` 另有 `subPackages` 分包 `subpackage` 39 页，无 `tabBar`；`app.js` 148 行，含 `onLaunch` 更新管理与 `configData` 环境配置；仓库里存在两套请求实现（`request/index.js` 与 `utils/util_fetch.js`），README 仍是云开发模板。

**填好的提示词**

```text
你是微信小程序架构师。请按 P2 解读 H5-TongGuan/wechat.xcx.lijiang-release，重点先核对「实际生效的网络层与配置」，不要预设 request/index.js 就是主封装。
【输入】app.json:2-125；app.js:1-100；request/index.js:1-30；utils/util_fetch.js:1-241；utils/util_public.js:1-41；README.md:1-11；package.json:1-16；目标页 pages/houselord/**（本轮未提供全部页面源码）。
【任务】按 P2 输出页面地图、一条主链路、网络/环境核对表、页面绑定缺陷、安全风险与待确认项；对「未被引用的请求文件」明确标注，不要当现状解释。
【约束】敏感 token/密钥只写 file:line 不抄值；后端与真机写 [运行态需验证]。
```

**AI 应输出的示例（节选）**

页面地图：

| 层 | 统计 | 证据 | 说明 |
|---|---|---|---|
| 主包 `pages` | 52 页 | `app.json:2-57` | 根页面清单；本轮只细化 `pages/houselord/**` |
| 分包 `subpackage` | 39 页 | `app.json:58-101` | `root: "subpackage"`（`:59`），独立分包路径，漏读会少近一半页面 |
| 全局配置 | 无 `tabBar` | `app.json` 全文 | 进入方式应为页面跳转/扫码等，需在目标页事件中确认 |

网络层核对（这是本项目最值得讲的一点）：

| 候选实现 | 位置 | 是否被引用 | 实际行为 / 判定 |
|---|---|---|---|
| `request/index.js` | `request/index.js:1-30` | 全仓检索 0 处 import/require | `baseUrl` 硬编码为内网 HTTP 地址（`:10`），`:14` 直接拼接；`ajaxtimes` 计数统一 `showLoading`/`hideLoading`（`:1-8,21-27`）；判为「遗留/未验证文件」[代码事实 + 待确认] |
| `utils/util_fetch.js` | `app.js:1,73` 引入并挂为 `app.fetch`；`utils/util_fetch.js:27,80-101` | 被 `app.js` 引用 | `api = app.serverUrl()`（`:27`），统一 `wx.request`；`Authorization: 'Bearer ' + app.token`（`:71`）；403 时 `sendRequest` reject，外层 catch 触发 `freshToken()` 后重试（`:31-40,87-89,200-223`）；`resolve` 取 `res.custom` 或 `res`（`:101`） |
| 页面直接 `wx.request` | 全仓检索命中多个页面/工具文件（如 `pages/employ/add/index.js`、`pages/renter/renter_apply/renter_apply.js`） | 页面代码直接调用 | 绕过统一封装/鉴权逻辑，需逐页确认用途（文件上传/特殊接口？）[待确认] |

环境与安全发现：

| 编号 | 位置 | 事实 | 类型 / 建议 |
|---|---|---|---|
| L1 | `app.js:48-52,61-62,75-95` | `configData` 提供 `isFormal` 开关及 `serverTestUrl`/`serverFormalUrl`/`healthTestUrl`/`healthFormalUrl` 等多套地址，`serverUrl()` 按开关取 `health*`，`serverZWurl()` 取 `ystmh` | `[代码事实]` 多能力多地址，环境切换必须按方法逐个核对 |
| L2 | `request/index.js:10` | 硬编码内网 HTTP 地址（`http://<内网IP>:8081/lkg-rest/`，此处不写具体 IP），且未读取 `configData` | `[代码事实]` 若保留会被误用；建议删除或接入统一配置（`[AI建议]`） |
| L3 | `README.md:1-11`、`package.json:4` | README 标题「云开发 quickstart」、package description 也是云开发说明 | `[代码事实]` 文档与真实业务不符；新人指路不能引用 README，先读 `app.json`/`app.js`/`util_fetch.js` |
| L4 | `app.js:64,69`；`utils/util_public.js:2-3` | 源码含硬编码 token/密钥及固定 AES key/iv（此处不复制值） | `[代码事实]` D9 高风险；建议迁移到安全配置/密钥管理并轮换（`[AI建议]`） |

**验收要点**：用 `rg` 复核 `request/index.js` 0 引用；用 `rg "wx.request"` 列出全部直连页面；切 `isFormal` 验证 `serverUrl()` 返回；核对安全项时禁止把密钥值写入笔记或卡片。

### 5.6 uni-app / M8 多端：营口 `ejs.m8.mobileframe-wechat`（D1/D4/D6/D7）

**工程事实**：`package.json:2-3` 表明工程 `ejs.m8.mobileframe@8.3.17-beta.1`；`package.json:10-21` 同时提供 `app-plus`、`h5`、`mp-alipay`、`mp-weixin`、`ejs`、`custom` 构建脚本；`src/pages.json:1-3` 明确声明 v8.3.10 之后路由不再写在 `pages.json`，而在各模块 `router.js` 中，构建时合并到 `node_modules/@epoint-mrc/.cache/${UNI_PLATFORM}/pages.router.json`；`src/pages.json:23-45` 保留 5 个 tabBar 页面；`src/shared/config.js` 有多个调试/代理开关。

**填好的提示词**

```text
你是 uni-app/M8 跨端工程解读专家。请按 P3 解读 H5-TongBan/H5-YK-QFT/ejs.m8.mobileframe-wechat，目标端先选 h5，本轮范围：src/pages/home + src/modules/m8demo + src/shared/config.js + package.json + src/pages.json。
【输入】package.json:1-25；src/pages.json:1-72；src/modules/m8demo/router.js:1-35；src/shared/config.js 中配置开关片段（已脱敏）；未提供：其他模块 router、manifest.json 完整内容、后端。
【任务】先做多端构建矩阵与路由真实来源核对，再按 P3 输出开关风险与待确认项；不要只按 pages.json 报页面。
```

**AI 应输出的示例（节选）**

1）多端构建矩阵（摘自 `package.json:10-21`）：

| script | `UNI_PLATFORM` | 实际命令要点 | 目标端 |
|---|---|---|---|
| `build:app-plus` | `app-plus` | `pre-env vue-cli-service uni-build` | App |
| `build:h5` | `h5` | `uni-build`（默认 `build` 也走这里，`:8`） | H5 |
| `build:mp-alipay` | `mp-alipay` | `uni-build` | 支付宝小程序 |
| `build:mp-weixin` | `mp-weixin` | `uni-build` | 微信小程序 |
| `build:ejs` | `h5` | `uniapp-cli custom ejs` + `uni-build` | EJS 容器 |
| `dev:h5` | `h5` | `uni-serve` | 本地调试 |

2）路由真实来源：

- `src/pages.json:1-3` 说明：`pages`/`subPackages` 由各模块 `router.js` 提供，`pages.json` 只保留 `globalStyle`（`:5`）、`tabBar`（`:13-54`）、`easycom`（`:55-61`）、`insetLoader`（`:63-71`）等配置。
- 示例模块 `src/modules/m8demo/router.js:9,16` 声明 `modules/m8demo/list`、`modules/m8demo/detail` 两条路由；`:25` `autoSubPackages: true`，`:31` `isFirstModule: false`。因此页面清单必须遍历 `src/modules/*/router.js` + `src/pages/home/router.js`，只看 `pages.json` 会漏页面。
- tabBar 5 页见 `src/pages.json:23-45`：`pages/home/home_policy`、`home_apply`、`home_index`、`home_portrait`、`mine`；`easycom` 把 `em-*` 映射到 `@epoint-mrc/em-components`（`:55-61`）。

3）公共开关初核（只看默认值与风险，不抄 token）：

| 开关 | 位置 | 默认值 | 解读 |
|---|---|---|---|
| `isAutoProxy` | `src/shared/config.js:22` | `true` | 自动代理；请求级可覆盖（`:18` 注释） |
| `isAutoFingerprint` | `src/shared/config.js:28` | `true` | 自动加指纹（`:24-27` 注释） |
| `isUseSelfToken` + `getToken()` | `src/shared/config.js:37,41-48` | `true`，`getToken` 含硬编码 token | `[风险]` 本机调试用，上线/出卡前必须核对是否仍生效；禁止抄值 |
| `isDebugPanel` | `src/shared/config.js:77` | `1` | `[风险]` 调试面板开启，需确认是否仅开发态 |
| `isMock` | `src/shared/config.js:82` | `true` | `[风险]` Mock 开启时接口数据可能不是真实后端，解读接口行为要标 `[运行态需验证]` |

**验收要点**：让 AI 明确指出「页面清单来源不是 `pages.json`」；让 AI 用 `rg "router.js"`/遍历验证模块路由；逐项核对构建目标端与 `UNI_PLATFORM`；不得把 `getToken()` 返回的具体 token 写入输出。

### 5.7 传统多页 H5 + 混合 OA 多子应用：`H5-OA/OA-上海奉贤`

**工程事实**：顶层同时存在 5 个子目录，技术栈不统一：

| 子目录 | 判定依据 | 名称/版本 | 构建/入口线索 | 类型与建议模板 |
|---|---|---|---|---|
| `email` | `email/package.json:2,8-10`；`email/README.md:1-5` | `ejs.m7.mobileframe.oa@7.1.6` | `gulp default` / `gulp watch`；`pages/` 下有 38 个子目录（含 `common`/`gmodule` 公共目录），按业务模块放多个 HTML | 传统多页 H5（M7）→ P4 |
| `workmobileframeoa` | 同 `email` | `ejs.m7.mobileframe.oa@7.1.6` | 同上 | 传统多页 H5（M7）→ P4，视为另一子应用，不混扫 |
| `meeting` | `meeting/package.json:2,6-8`；`meeting/plugin.json:12-13` | `ejs.m8.mobileframe@8.2.10` | `vue-cli-service serve/build`，另有 `miniCard`；`plugin.json` 用 `moduleName`→`indexURL` 注册模块（如 `meeting`→`meeting/manage`） | Vue CLI / M8 SPA → P4 先分治，再按页面工程读 |
| `qyb` | `qyb/package.json` 同 `meeting` | `ejs.m8.mobileframe@8.2.10` | 同 `meeting` | 同上 |
| `ejs.m8.conversation-master` | `package.json` 有多端构建脚本（`build:app-plus`/`build:h5`/`build:mp-weixin`/`build:ejs` 等） | `ejs.m8.mobileframe@8.3.20-beta.3` | uni-app/M8；README 为移动前端 H5 AI 助手源码工程 | uni-app 多端 → 改用 P3 |

**填好的提示词（目标子应用 `email`）**

```text
你是传统多页 H5 / 企业 OA 前端解读专家。请按 P4 先判定 H5-OA/OA-上海奉贤 的子应用边界，再只解读其中的 email（ejs.m7.mobileframe.oa@7.1.6）。
【输入】顶层目录清单；email/package.json:1-28；email/gulpfile.js；email/README.md:1-153；email/pages 目录清单（38 个子目录）；目标页 pages/todo/todo_index.html、pages/todo/todo_detail_text.html 及对应 js；公共 js/jsboot.js、js/config.js；未提供：后端、宿主 App、其他子应用源码。
【任务】输出子应用边界表；email 页面地图（目录→HTML→JS→README 入口配置）；选「待办事宜」页面链路画步骤表；列 jsboot/config/宿主 bridge 公共机制；给风险与待确认项。
【约束】测试环境 URL 只作线索；不复制 README 中内网地址/账号；不把 meeting/qyb/conversation-master 的 Vue/uni-app 路由混入 email。
```

**AI 应输出的示例（节选）**

- 边界结论：`email` 与 `workmobileframeoa` 同为 M7 多页；`meeting`/`qyb` 是 M8 Vue CLI；`ejs.m8.conversation-master` 是 uni-app/M8——同一目录不能共享一份「页面清单」，本轮只读 `email`。
- 页面地图：`email/pages` 下有 38 个目录（含 `common`、`gmodule` 公共目录）；`email/README.md:1-5` 说明该文档是「移动OA标准版-页面配置」，按模块给页面 URL 与参数（例如 `待办事宜` 在 `:8-18`，`公务邮件` 在 `:42-47`），可作为入口线索，但实际页面文件是否存在还要回 `email/pages/**` 核对。
- 链路读法：从 `pages/todo/todo_index.html` 的脚本引入/页面初始化，追到 `js/` 下公共请求与 `js/jsboot.js` 启动逻辑；对宿主 App 注入的全局对象/桥接方法标 `[待确认]`（本仓看不到原生宿主源码）。
- 机制对照：`meeting/plugin.json:12-13` 这类 `moduleName → indexURL` 映射属于 M8 子应用；不要套用到 M7 的 `email/pages` 页面配置上。

**验收要点**：先让 AI 输出边界表再读码；核对 `email` 页面模块数与公共目录；对照 README 入口与页面文件是否一致；禁止复制测试地址/凭据。

### 5.8 Android 原生 Gradle 多模块：漯河 `luohe_syzl-luoxiaozi`（D1/D6/D7/D9）

**工程事实**：`settings.gradle:1-5` 生效 include `:syzlworkarea`、`:trtc`，同时注释掉 `:updateplugin`、`:msc`、`:idcardcamera`（对应目录仍在仓内）；`config.gradle:2-5` 定义 `versionCode=8`、`compileSdkVersion=33`、`minSdkVersion=23`、`targetSdkVersion=33`；`syzlworkarea/src/main/AndroidManifest.xml:16,28-37` 指定 Application 与 Launcher Activity；`syzlworkarea/build.gradle:19-20,29-46` 与 `encrypt.gradle:15-25` 涉及 `pluginConfig`/`AESKey`/签名/混淆。

**填好的提示词**

```text
你是 Android 架构师。请按 P5 解读 H5-TongGuan/luohe_syzl-luoxiaozi，本轮范围：settings.gradle + config.gradle + syzlworkarea 应用层（SyzlWorkAreaApplication.java、view/TRTCSyzlMainModuleFragment.kt），不读第三方宿主框架源码。
【输入】settings.gradle:1-5；config.gradle:1-6；syzlworkarea/src/main/AndroidManifest.xml:1-73；syzlworkarea/build.gradle（已脱敏）；encrypt.gradle（已脱敏）；SyzlWorkAreaApplication.java:1-75；未提供：宿主框架、真机、签名文件。
【任务】输出模块矩阵（生效/注释停用）、构建配置与安全、启动链路（区分本仓类与宿主类）、选 1 条 TRTC/插件业务链路、风险与待确认；不得抄写 AESKey/密码/内部仓库凭据。
```

**AI 应输出的示例（节选）**

1）模块矩阵：

| include 状态 | 模块 | 目录/职责（可见部分） | 说明 |
|---|---|---|---|
| 生效 | `:syzlworkarea` | App 应用模块，含 `SyzlWorkAreaApplication`、`TRTCSyzlMainModuleFragment` | 本轮主范围 |
| 生效 | `:trtc` | TRTC 相关库/模块 | 本轮只到调用点，不展开 SDK 内部 |
| 注释停用 | `:updateplugin`、`:msc`、`:idcardcamera` | 目录仍存在（如 `idcardcamera/.../CameraActivity.java`） | `[代码事实]` 未 include，不应计入当前 APK 生效模块；是否遗留待确认 |

2）构建配置：`config.gradle:2-5` 给出 `versionCode 8`、`compileSdk/target 33`、`min 23`；`syzlworkarea/build.gradle:39,41` 显示 release 使用 `config_release` 签名且 `minifyEnabled true`，`:45-46` 另一 buildType 为 `config_release` 签名且 `minifyEnabled false`；`:19-20` 用 `buildConfigField` 注入 `pluginConfig`/`AESKey` 的生成值，`encrypt.gradle:15-25` 计算 `AESKey` 并加密 `pluginConfig`——只能描述「有构建期密钥注入」，不能写出具体密钥值。

3）启动链路：

- `syzlworkarea/src/main/AndroidManifest.xml:16` 指定 `android:name="com.epoint.syzlworkarea.SyzlWorkAreaApplication"`；同文件 `:28-37` 的 LAUNCHER 是 `com.epoint.app.view.InitActivity`。
- `SyzlWorkAreaApplication.java:23-35` 继承 `WorkAreaApplication` 并注册 `ActivityLifecycleCallbacks`（如平板判断后设置屏幕方向）；`InitActivity` 在本仓源码检索为 0 个文件，属于宿主/框架依赖，启动到首页的剩余链路标 `[待确认]`，不得凭空补写。
- 风险：根 `build.gradle` 含内部仓库明文账号口令（不复制），`encrypt.gradle`/`build.gradle` 存在硬编码/注入密钥；建议迁移凭据到环境变量/密钥管理并在输出中脱敏（`[AI建议]`）。

**验收要点**：核对 `settings.gradle` 生效/注释模块与目录；确认 `InitActivity` 全仓 0 命中并标待确认；输出中只出现密钥位置，不出现密钥/账号值。

### 5.9 Java Spring 多模块：宁企通 `epoint-njtalent-parent`（D2/D4/D5/D8/D9）

**工程事实**：顶层 `epoint-njtalent-parent` 含 `epoint-njtalent-api`、`-rest`、`-service`、`-action` 等模块；`NqtEnterpriseDemandController` 暴露 `POST /nqtenterprisedemandcontroller/submit`，Controller 与 Service 双层校验，验证码读取有 Redis/数据库两条路径。

**填好的提示词**

```text
你是 Java/Spring 后端架构师。请按 P6 解读 ningqitong/nqt/宁企通/epoint-njtalent-parent 的企业需求提交接口 POST /nqtenterprisedemandcontroller/submit。
【输入】NqtEnterpriseDemandController.java:1-217；INqtEnterpriseDemandService.java:1-120；NqtEnterpriseDemandServiceImpl.java；NqtEnterpriseDemandService.java:1-328；未提供：Redis/数据库实例、网关、前端调用方。
【任务】输出分层图、接口契约表、Controller vs Service 参数校验矩阵、Redis/DB 验证码双路径对照、数据写入与查询字段、风险表；特别核对常量/类型参数（如 Redis hash 字段 "6" 与删除用 "3"）是否一致。
【约束】常量 token/验证码/日志中的敏感入参只写位置与风险；Redis/DB 真实状态标 [运行态需验证]；不要把 TODO 注释当已实现。
```

**AI 应输出的示例（节选）**

1）分层与调用关系：

| 层 | 文件 | 关键事实 |
|---|---|---|
| REST | `epoint-njtalent-rest/.../NqtEnterpriseDemandController.java:35-37,62-63` | `@RestController` + `@RequestMapping("/nqtenterprisedemandcontroller")`；`POST /submit` 接收 `@RequestBody String params` |
| API | `epoint-njtalent-api/.../INqtEnterpriseDemandService.java` | 声明 `submitDemand`、分页/详情/状态更新等；`:53` 注释状态 `0-已提交, 1-已签收, 2-已处理` |
| Service 实现 | `epoint-njtalent-service/.../NqtEnterpriseDemandServiceImpl.java` | 委托 `new NqtEnterpriseDemandService()` |
| 业务服务 | `epoint-njtalent-service/.../NqtEnterpriseDemandService.java:51-85,90-120,130-142` | 参数长度/手机号校验、UUID/状态 0/时间/IP 写入、`baseDao.insert`；分页查询裁剪大文本字段 |

2）接口契约：

| 项 | 内容 | 证据 |
|---|---|---|
| 方法与路径 | `POST /nqtenterprisedemandcontroller/submit` | `Controller:35-37,62-63` |
| 请求体 | JSON 字符串；顶层 `token`，`params` 对象含 `description`、`companyname`、`contactstel`、`verifycode` | `Controller:53-58,68-78` |
| 鉴权 | `YstConstant.SysValidateData.equals(token)`；失败返回「身份验证失败！」 | `Controller:71,171-174` |
| 成功返回 | `JsonUtils.ystRestReturn(ONE, "提交成功", {"rowGuid": ...})` | `Controller:166-170` |
| 失败分流 | 空字段分别返回提示；验证码不存在/错误；`IllegalArgumentException` 返回异常消息；其他异常返回「提交失败,请稍后重试」 | `Controller:81-99,135-143,175-185` |

3）参数校验矩阵：

| 校验项 | Controller | Service `validateSubmitParams` | 结论 |
|---|---|---|---|
| 描述/企业名/电话/验证码非空 | 有（`:81-99`） | 有（`:93-119`） | 重复但无害 |
| 描述 10–500 字 | 无 | 有（`:96-98`） | 依赖 Service 抛 `IllegalArgumentException`，由 Controller `:175-178` 转成业务失败 |
| 企业名 ≤200 字 | 无 | 有（`:104-106`） | 同上 |
| 手机号格式 `^1[3-9]\d{9}$` | 无 | 有（`:35,112-114`） | 同上 |
| 验证码匹配与删除 | 有（`:104-159`） | `:56` 仍是 `// TODO: 验证短信验证码有效性` | 注释过时/职责重叠，应以 Controller 已实现为准并清理 TODO（`[AI建议]`） |

4）验证码双路径与风险：

- Redis 已配置（`ConfigUtil.getConfigValue("redisSetting")` 非空，`Controller:109`）：先 `getByHashYstVcode(..., contactstel, "6")`（`:113`）；未命中再查数据库 `getVerifyCode(..., "3")`（`:115-117`）；验证成功后再 `delByHashYstVcode(contactstel, "3")`（`:148`）。
- 未配置 Redis 时只查数据库 `getVerifyCode(..., "3")`（`:129-131`），成功后按实体删除（`:158`）。
- **疑似不一致**：Redis 读取用 `"6"`、删除用 `"3"`（`:113` vs `:148`），需确认两者是同一缓存字段/验证码类型的编码还是参数错位；若同一字段，验证成功后可能删不掉验证码（`[待确认/风险]`）。

5）数据与安全：

- 写入：UUID `rowGuid`（`Service:62-63`）、`demandDesc`/`enterpriseName`/`contactPhone`（`:66-68`）、`status=0`（`:71`）、`submitTime`/`operateDate`（`:74-76`）、`ipAddress`（`:79`）、`baseDao.insert(demand)`（`:82`）。
- 查询：`queryDemandList` 只选 `rowguid, enterprisename, contactphone, status, submittime, signtime, processtime, ipaddress, operateuserguid, operateusername, operatedate`，不加载大文本（`Service:132-135`），再 `countDemand` 组 `PageData`（`:138-141`）。
- 安全：`Controller:181` 在通用异常日志里打印原始 `params`（可能含 token、手机号、验证码），属敏感日志风险；`:71` 使用 `YstConstant.SysValidateData` 与请求 `token` 做等值比较，其是否为全局固定常量/如何轮换需查该常量定义与配置（`[待确认]`）。

**验收要点**：先让 AI 给分层图而不是一上来讲代码；逐行核对 `:113` 与 `:148` 的 `"6"`/`"3"`；检查 Controller 与 Service 校验是否重复/遗漏；手工验证缺字段、错手机号、错验证码、Redis 开关切换四类用例。

### 5.10 多端矩阵工程：青海政务 `qinghai-zw/qhzw-study`（D1/D7）

**工程事实**：顶层按端分 `H5/`、`微信小程序/`、`微信公众号/`、`IOS版本/`、`docs/`；`H5/app.m8.3.zwfw.qsb/README.md:3-39` 说明 M8 是一套 Vue 代码可发布到 H5/EJS/微信小程序/支付宝小程序的跨端框架；但 `H5/` 同时并存多个版本/子工程（`app.m7.zwfw.qsb`、`app.m8.3.zwfw.qsb`、`app.m8.zwfw.qsb`、`ejs.m8.3.20.zwfw.qsb`、`ENX/ejs.m8.mobileframe.next-8.4.5-beta.24` 以及「青海智能问答2.0」等专题子目录、若干公共 `.js`）；`IOS版本/` 有 `Podfile`、`ios_workarea.xcodeproj`、`fastlane` 等；`docs/` 下有 7 个专题目录（各含 `ingest/manifest.json`）。

**填好的提示词**

```text
你是多端产品架构师。请按 P7 为 qinghai-zw/qhzw-study 建立「端 × 子工程 × 版本」矩阵，先不读具体业务源码；目标端暂定 H5 的 app.m8.3.zwfw.qsb（如你发现版本证据不足请标待确认）。
【输入】顶层目录树（H5/ 微信小程序/ 微信公众号/ IOS版本/ docs/ 各一层）；H5/app.m8.3.zwfw.qsb/README.md:1-39；docs 下 7 个专题目录名；未提供：各子工程源码、构建命令输出、线上发布记录。
【任务】输出端×子工程×版本矩阵（端/子目录/框架与技术/版本线索/入口与构建线索/说明文件/本轮是否覆盖）；判断同构与独立实现关系；列版本并存与可能遗留项；列安全风险文件位置（不抄账号口令）；给出下一轮读单端的 3 个先读文件。
【约束】不得把 H5 下多个版本合并为「一个 H5 工程」；不得自行判断线上版本；docs 专题只能当线索，要回源码核对。
```

**AI 应输出的示例（节选）**

| 端 | 子目录/子工程 | 框架/技术线索 | 入口/构建线索 | 本轮覆盖 |
|---|---|---|---|---|
| H5 | `H5/app.m8.3.zwfw.qsb` | M8 跨端（README 声明可发 H5/EJS/微信/支付宝小程序） | `package.json`、`src/manifest.json` | 目标端，下一轮读 |
| H5 | `app.m7.zwfw.qsb`、`app.m8.zwfw.qsb`、`ejs.m8.3.20.zwfw.qsb`、`ENX/ejs.m8.mobileframe.next-8.4.5-beta.24` | M8 不同小版本/M7 并存 | 各自 `package.json`/README | 本轮只登记，不合并 |
| H5 | `智能问答功能/ejs.m8.zwfw.fangguanfu`、`青海智能问答2.0/ejs.m8.zwfw.znwdqh`、`青松办m8税务接口/app.m8.zwfw.qsb`、`青松办APP升级` | 专题/接口子工程 | 各自 README/package.json | 仅登记，待业务确认 |
| 微信小程序 | `微信小程序/project.dcloud.xcx.qinghai` | DCloud 小程序工程 | 待读 `manifest.json`/`project.config.json` | 矩阵占位 |
| 微信公众号 | `微信公众号/wechat.dcloud.qinghaizwfw` | 公众号 H5 工程 | 待读 | 矩阵占位 |
| iOS | `IOS版本`（`ios_workarea.xcworkspace`、`Podfile`、`fastlane`、`QH`） | 原生 iOS 工程/质量流程 | Podfile/Fastlane | 独立实现，非本轮 |
| 文档 | `docs/` 7 个专题（一件事代码详解、功能解读、模块图文解读、不同用户角色功能详解、办事预约功能详解、功能清单脑图、青海政务全流程业务线） | 已有解读沉淀 | 各含 `ingest/manifest.json` | 只作线索，需回源码验证 |

- 同构判断：H5 下多个 `app.m8*`/`ejs.m8*` 很可能同属 M8 体系但版本不同（需各自 `package.json`/README 核对）；微信小程序/公众号虽为 DCloud 工程，是否与 H5 共享业务代码需看源码，不能因为 README 说「一套代码多端」就默认全部同构。
- 版本治理：同名多版本并存，本轮先标「可能现用/可能遗留」为 `[业务待确认]`；下一轮先选 1 个 H5 子工程（如 `app.m8.3.zwfw.qsb`）读取 `src/pages.json`/模块 `router.js`/`manifest.json` 再开业务链路。
- 安全：`H5/readme.md`、`IOS版本/readme.txt` 含环境地址、账号/口令（此处不复制）；`H5/readme.md` 还指向外部文档，只能当线索。

**验收要点**：矩阵里每个端/版本单列；没有合并 H5 多版本；没有把 docs 专题当源码证据；没有输出任何说明文件中的账号口令/密钥。

---

## 6. 质量评估与反幻觉检查

### 6.1 评分表（建议每次解读后打分）

| 维度 | 检查项 | 合格线 |
|---|---|---|
| 证据覆盖 | 关键结论带 `file:line` 的比例 | ≥ 90% |
| 行号准确 | 随机抽 20 条引用回源码核对 | 100% 准确 |
| 覆盖完整 | 范围内模块/链路是否都有输出或明确未覆盖说明 | 100% 有说明 |
| 事实分层 | 是否区分代码事实、运行态待验证、业务待确认 | 无混写 |
| 可执行性 | 命令/复现步骤是否有工作目录与成功标志 | 关键命令齐全 |
| 可读性 | 是否按链路组织、表格列数克制、结论先行 | 新人可独立阅读 |

### 6.2 反幻觉检查清单

- [ ] 所有接口 URL、HTTP 方法、返回码、字段名可在源码逐字找到。
- [ ] 所有数字（数量、端口、超时、状态码）有原文依据。
- [ ] 注释描述与实现不一致的地方是否单列（注释不是证据）。
- [ ] 空数组、默认索引、未选中、失败回调、非 200 返回码是否检查。
- [ ] 是否把「静态复刻页面」写成「真机/运行截图」。
- [ ] 是否把建议写进「现状」而没有 `[AI建议]` 标签。
- [ ] 敏感信息是否只写位置不贴值。
- [ ] 未提供的后端/环境/业务规则是否标「待确认」。

### 6.3 分工程类型的验收补充清单

通用清单之外，每类工程再勾下面几项：

| 工程类型 | 必须核对的专属项 |
|---|---|
| 原生微信小程序 | `app.json` 主包 + 全部 `subPackages` 页面数口径；实际被 import 的请求封装 vs 未被引用文件；`app.js` 环境开关与请求模块实际 baseUrl 是否一致；WXML 事件名与 JS 方法逐项对应 |
| uni-app / M8 | 是否读了 `pages.json` 顶部路由约定；页面清单是否来自全部 `router.js`；目标端与 `UNI_PLATFORM` 对应关系；`isMock`/`isDebugPanel`/token 等调试开关默认值是否单列 |
| 传统多页 H5 / M7 | README 页面配置与 `pages/` 文件是否都存在；模块目录统计是否排除 `common`/`gmodule`；URL 入口参数、页面 JS 初始化、宿主 bridge 是否分开；测试地址/凭据是否脱敏 |
| 混合 OA 多子应用 | 是否先列子应用边界表并标明本轮只读哪个；是否错误混用不同子应用的 `pages.json`/`plugin.json`/README；每个子应用是否用了对应的 P3/P4 模板 |
| Android Gradle | `settings.gradle` 生效模块 vs 注释模块 vs 目录仍在的模块；Launcher/Application 是否来自 Manifest；宿主/框架类是否标「非本仓源码，待确认」；混淆/签名/AESKey 只写位置不抄值 |
| Java Spring 多模块 | 是否读到 `api`/`service`/DAO 而非只读 Controller；Controller 与 Service 校验矩阵是否逐项列出；Redis/DB 双路径键与类型参数是否逐字核对；异常日志是否含 token/手机号/验证码 |
| 多端矩阵 / 同构 | 矩阵是否按「端 × 子工程 × 版本」拆行；是否合并了不同版本；是否把「可能现用/可能遗留」标为需业务确认；跨端结论是否只在目标端有源码证据 |

---

## 7. 与 `anki-card-generator` 轨道 D 的衔接

本方案是「怎么让 AI 读懂并产出可信解读」的方法层；技能轨道 D 是「怎么落盘、校验、出卡」的工程层。对应关系：

| 本方案阶段/维度 | 技能轨道 D | 产物 |
|---|---|---|
| 定界与侦察 | D0–D1：`interpret_init.py`、`code_scan.py`、`code_profile.py`、`code_pack.py` | 主题目录、`gen/code-map.*`、`project_profile.*`、`plan/context-pack/` 骨架 |
| D1–D11 解读 | D2/D2.3：写 `解读笔记/` | `00-全景与导航.md` 等 Markdown（七维内容清单；D11 语法基础） |
| D3 页面、D6 机制等配图 | D2.1/D2.2：`code_shots.py`、`page_replica.py`、`code_figure.py` | `gen/figs/code/`、`gen/figs/pages/`、结构图 |
| 转知识点 | D4：写 `plan/atoms/` | `type: qa/cloze/code/judge/mcq` 原子 JSON |
| 质检 | D5：`plan_cards.py merge`、`check_cards.py`、`code_audit.py` | `review/quality.json`、`review/code-audit.*`、逐卡复核 `decisions.json` |
| 交付 | D6–D7：`delivery.py publish` | `delivery/cards.apkg`、`卡片总表.html`、`使用说明.md` |

使用建议：先用本方案主控提示词产出解读笔记并逐维度补齐证据，再按轨道 D 的 D4–D6 转卡、校验与出包。细节命令与字段口径见：

- `references/code-interpretation.md`
- `references/code-cards.md`
- `references/code-shots.md`

---

## 8. 最小可用提示词（赶时间时直接复制）

### 8.1 一页看懂一个工程

```text
请基于我提供的目录树、入口文件与关键源码，解读工程 {{PROJECT_NAME}}。
输出：1) 一句话定位；2) 模块职责表（路径|职责|入口 file:line）；3) 3 条主业务链路（每链 5 步内，带 file:line）；4) 5 个最值得注意的缺陷或风险（带触发条件与证据）；5) 新人先读的 3 个文件与未覆盖清单。
要求：每条结论带 `相对路径:行号`；无证据写「待确认」；区分 [代码事实] 与 [业务待确认]。
```

### 8.2 快速业务链路

```text
请沿链路 {{BUSINESS_CHAIN}} 解读代码：按「入口→校验→处理→存储/外部调用→返回」输出步骤表（序号|动作|file:line|输入输出|异常）；单列全部失败分支与静默失败；最后给 3 条手工验收步骤。禁止补写源码中不存在的业务规则。
```

### 8.3 快速缺陷审计

```text
请审查以下代码的确定缺陷，输出表：位置(file:line)|触发条件|现象|证据|修复建议|回归验证。重点检查：默认索引/空数组、字段大小写、事件绑定、Promise 无 catch 或永不 resolve、非 200 成功码被误判。没有触发路径的问题不要列出。
```

---

## 9. WK-Project 样本索引与练手任务

> 根目录：`/Volumes/SanDis1TB/WK/WK-Project`；以下路径均相对该根。建议按顺序练：先 P1 判类型 → 输出边界表 → 再选 1 个样本跑对应专项提示词。**所有样本输入前先脱敏；不要让模型输出明文凭据。**

| 样本（相对 WK-Project） | 类型 / 规模线索 | 推荐提示词 | 本方案对应示例 | 最值得练的一个点 |
|---|---|---|---|---|
| `H5-TongGuan/wechat.xcx.lijiang-release` | 原生微信小程序；`app.json` 主包 52 页 + 分包 39 页 | P2 | 5.5 | 用检索确认「未被引用的请求文件」不是主网络层；README 与实现不一致 |
| `H5-TongBan/H5-YK-QFT/ejs.m8.mobileframe-wechat` | uni-app / M8 多端；`package.json:10-21` 多端脚本 | P3 | 5.6 | 路由在模块 `router.js` 而非 `pages.json`；调试开关与 token 风险 |
| `H5-OA/OA-上海奉贤`（优先 `email`） | 混合 OA；5 个子应用横跨 M7 多页、Vue CLI、uni-app | P1 + P4 | 5.7 | 先分治再读码；38 个 pages 子目录与 README 页面配置对照 |
| `H5-TongGuan/luohe_syzl-luoxiaozi` | Android Gradle；`syzlworkarea` + `trtc`，3 个注释模块 | P5 | 5.8 | 区分生效/注释模块与宿主框架类；构建期 AESKey 只写位置 |
| `ningqitong/nqt/宁企通/epoint-njtalent-parent` | Java Spring 多模块；`action`/`rest`/`api`/`service` | P6 | 5.9 | Controller→Service 校验矩阵；验证码 Redis 读 `"6"`/删 `"3"` 核对；catch 日志泄露入参 |
| `qinghai-zw/qhzw-study` | 多端矩阵；H5 多版本 + 小程序 + 公众号 + iOS + docs | P7（进阶再 P3） | 5.10 | 不合并版本；先建端×子工程×版本矩阵；说明文件含凭据只标风险 |
| `H5-TongGuan/longgang-Xunishequ` | Java 后端（`epoint-zwzt-xxfb`、`epoint-zwzt-xxfb-sdk`、`szlg-ilg-*`）+ `H5/` + `doc/` 的混合仓 | P1 判定 → P6 或 P3 | — | 判断「后端模块 + 前端子应用」哪些入范围，避免把两个工程混读 |
| `H5-TongBan/H5-qinghai/政务服务公众版app` | 多端公众版（`H5`/`android`/`ios`/`支付宝小程序` + `【废弃代码】青松办APP升级` 目录） | P7 | — | 区分在维护代码与 `【废弃代码】` 目录，不把废弃代码写进现状 |
| `WK-H5` 侧（不在 WK-Project 根下）：`/Volumes/SanDis1TB/WK/WK-H5/xcx-jt/h5-bj-jingtong-study/wechat.xcx.jingtong` | 原生微信小程序；`jt_login` 登录专题 | P2 | 5.1–5.4 | 先用已有 4 个示例校验自己的输出口径，再换工程练手 |

**样本之外的通用规矩**：

1. 每个样本先写 `00-scope.md`：选哪一端/哪个子应用/哪些文件不读；对 `.svn`、`.git`、`node_modules`、`unpackage`、`PodsVendor`、`reverse-engineering-reports` 等只当线索或直接排除。
2. 输出物落盘前做一次「反向核对」：随机抽 10 条 `file:line` 回源码核对，再检查是否误抄了 token/密码/AESKey/内部地址/账号。
3. 若要把解读结果转 Anki 卡片，按专项 C 生成知识点，再走 `anki-card-generator` 轨道 D 的校验与出包；本方案不替代其校验步骤。