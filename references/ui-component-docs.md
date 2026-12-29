# UI 组件文档 → Anki 卡片（方法论）

适用：给一个组件库文档站（如 form-create、Ant Design Vue、Element Plus 的某个板块），要求「按左侧菜单逐页解读，输出学习专题 Anki 笔记」，并且要**组件效果图 + 常用属性/事件/方法**。

与普通文档拆点的差别：组件文档的价值不在长段落，而在**三张表 + 一堆示例**。所以出卡单位不是「段落」，而是「一个组件的用法画像」。

---

## 一、流水线

```bash
OUT=<主题目录>

# 1) 侧边栏清单（26 条这种规模，先落 TSV，便于核对遗漏）
#    序号<TAB>短名<TAB>路径<TAB>标题

# 2) 抽取正文 + 表格 + 每个示例的渲染截图（一页一次，图不互相覆盖）
python3 $SKILL_DIR/scripts/ui_component_docs.py extract \
  --list /tmp/ui_list.tsv --base "https://form-create.com" --out $OUT/source \
  --content-selector ".vp-doc" --shot-selector ".rule-demo-render"

# 3) 之后完全接轨道 A：ingest → split --by-page → 写 atoms → merge → check → build/verify/preview → 导入
```

`ui_component_docs.py` 的产物：

| 文件 | 内容 |
|---|---|
| `source/NN-slug.md` | 标题、正文、Props/Events/Methods/Slots 表、每个示例的描述 + 截图 + 规则代码 |
| `source/media/NN-demo-KK.png` | 每个示例的真实渲染截图（element screenshot，不含代码与操作按钮） |
| `ui-map.json` | 每页的 tables（props/events/methods/slots）、demos（heading/code）、md 路径 |
| `ui-report.md` | 每页 props 表数 / 示例数 / 截图数 / 失败项；失败不阻断整批（退出码 2） |

关键参数：

- `--content-selector`：VitePress 用 `.vp-doc`；其他站点换成正文容器。
- `--shot-selector`：示例渲染区选择器。先人工看一页 DOM，选**只含组件本身**的那层，别选整个 demo 卡片（会带标题、代码、按钮）。
- `--viewport-width`（默认 780）、`--scale`（默认 2）：手机端卡片里图要清楚但不撑爆，780×2 足够。
- `--only 10,11` 只重跑指定页；`--no-shots` 只抽文字。

---

## 二、表格要按语义分开，不要一锅端

组件文档的表格至少有四类，出卡方式完全不同：

| 表 | 判定（表头关键词） | 怎么用 |
|---|---|---|
| Props | 参数 / 属性 / Props / 字段 / 名称 | 按「场景 → 属性组合」出卡，不逐行抄 |
| Events | 事件 / Event | 按「什么时候触发 → 回调参数」出卡，重点写参数形状 |
| Methods | 方法 / Method | 只在需要命令式调用时出卡（focus、clearValidate 这类） |
| Slots | 插槽 / Slot | 一般合并成一张「可定制点」卡，不单独成组 |

**不要**把 30 行 Props 表做成 30 张卡：那是抄文档，不是记忆卡。正确姿势是「一个使用场景 = 一张卡，背面给 2–5 个属性」。

---

## 三、卡片配方（每个组件 4–8 张）

1. **最小可用卡**：`type` 写什么、field/title/value/props 怎么摆、value 的类型是什么。
2. **场景属性卡**：如「只显示最后一级」「保留两位小数」「提交 Y/N」，正面是需求，背面是属性组合。
3. **事件卡**：触发时机 + 回调参数（`change(value, option)` 这种签名必须准确）。
4. **坑卡**：文档明确写的限制或实测踩到的（`enterButton` 与 `addonAfter` 冲突、`size` 在表单内被锁成 middle、`checkedValue` 与初始 value 必须同类型）。
5. **联动卡**：`change` 里通过 `inject.api` / `inject.self` 改其他字段，这是表单库真正的高频用法。
6. **效果图卡**：挂在「最小可用卡」或最有辨识度的场景卡上，一图一卡，不重复挂。

题型配比：qa 为主（约 90%），cloze 只挖**枚举/默认值/签名**这类必须逐字记住的点（约 6%），judge/mcq 专门收「常见误用」与易混淆项（各约 2%）。不要为了配比硬造填空。

---

## 四、配图策略（最容易做成图册）

- 一个组件通常 4–11 个示例，**全挂会图册化**。每个组件选 2–3 张：基础示例（必选）+ 1–2 个最有辨识度的变体（多选、范围、拖拽、刻度、复选框树）。
- 同一张图最多挂 3 张卡，且问法要不同；`check_cards.py` 会报 `image_overused`。
- 每次专题必须生成 1 条 专题总结图（`card_illustration.py topic` 默认本机离线模型可用就直出 ai_local、不可用降级本地非 AI 并写回（`image_origin=self`、`image_scope=topic`；显式 `--ai-backend online` 才走公网 AI 生成 1 张/专题（缺省/auto 本机可用优先本机 ai_local）），缺图报 `topic_illustration_required`）；其余配图按需且单卡禁止 AI，不是每张卡都必须有图；关键组件/状态卡优先用组件截图或结构图，确需补单卡图的用 `card_illustration.py diagram --point-id`（archify）或 `render --point-id --provider drawio`（兜底 Pillow）（见 `references/topic-illustrations.md`），配图比例按建议区间告警。
- 挂图前先 Read 打开抽查：确认截到的是组件本身，不是空白、不是代码块、不是版本提示条。

---

## 五、按页分组 → 子牌组

文档站侧边栏的「指南页 + 组件页」不要平铺成一个牌组。按**能力域**合并成 6–9 个子牌组，例如：

```
父牌组
├─ 01-安装与表单配置      （安装、全局配置）
├─ 02-label与栅格布局      （label 布局、col 布局）
├─ 03-验证与工程化         （validate、按需导入、maker）
├─ 04-组件总览与Hidden     （内置组件说明、hidden）
├─ 05-输入类组件           （Input、InputNumber、AutoComplete）
├─ 06-选择类组件           （Radio、Checkbox、Select、Switch）
├─ 07-级联与日期时间       （Cascader、DatePicker、TimePicker）
├─ 08-上传评分滑块         （Upload、Rate、Slider）
└─ 09-树形与高级交互       （Tree、Mentions、Transfer、TreeSelect）
```

子牌组用 `父::序号 名称`；`cards.json` 顶层必须写 `decks`（含 name + id），否则 `check_cards` 报 `deck_not_declared`。卡级 `deck` 可以按 `category` 批量映射，不必在 atoms 里逐卡写。

内容极少的页（只有标题、或一段「已废弃」说明）允许只出 1–2 张卡，不要为凑数扩写；但「已废弃/不推荐」本身值得一张卡。

---

## 六、质量检查清单

- [ ] 侧边栏 26 条全部有对应 md，`ui-report.md` 无失败页
- [ ] 每个组件至少 1 张「最小可用卡」和 1 张「事件/坑卡」
- [ ] 事件回调参数与文档一致，不凭印象写
- [ ] 截图抽查无空白、无代码、无重复标题
- [ ] `check_cards.py` 退出码 0（`deck_not_declared` / `not_single_question` 必须先修）
- [ ] `verify_apkg.py` 通过，父牌组 + 全部子牌组都在 `deckNames` 里
- [ ] 导入后用 `anki_import.py --check-only` 做内容级复核，不只看张数

---

## 七、已踩的坑

| 现象 | 原因 | 处理 |
|---|---|---|
| 静态 HTML 里示例全是空的 | VitePress 示例是客户端渲染，SSR 只有占位 | 必须用 Playwright 打开页面后截图，不能只 curl |
| 示例标题重复出现两次 | heading 后紧跟同名 demo | 渲染 md 时若 heading 与 demo heading 相同，跳过重复的 `###` |
| 代码块前多出一行 `js` / `ts` | 语言标签是独立节点 | 渲染时过滤纯语言标签行；已生成的 md 用正则清洗 |
| `ReferenceError: arguments is not defined` | `page.evaluate` 箭头函数里用了 `arguments` | 改成 `(sel) => document.querySelector(sel)` 并由 evaluate 传参 |
| 截图带版本号/操作按钮 | 选择器选到了整个 demo 卡片 | 选最内层渲染容器（如 `.rule-demo-render`） |
| 多页截图互相覆盖 | 共用同一个 media 目录且文件名相同 | 文件名带页序号前缀（`NN-demo-KK.png`） |
| 导入后牌组树整支不显示 | 只有子牌组、缺父牌组 | `build_apkg.py` 会补父级；导入后仍要查 `deckNames` |
