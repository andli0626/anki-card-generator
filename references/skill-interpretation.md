# 技能工程解读 → 解读笔记 + Anki（轨道 E）

把一个**技能仓库 / 技能平台 / Agent 方法库**解读成能复习、能接手、能治理的笔记与牌组。
它和轨道 D（业务代码工程）的目标不同：轨道 D 关心「业务怎么跑」，轨道 E 关心
「这套 AI 工作方法怎么被组织、安装、路由、约束和演进」。

典型诉求：

- 「解读这个 skills 仓库，出 Anki 笔记」
- 「这套技能平台/命令库是怎么装的、技能包怎么发」
- 「盘点技能质量：描述、触发、命名、脚本、知识库是否成体系」

> 不适用：单个 `SKILL.md` 的写作教学（走技能创作文档）；普通业务 MVC 工程（走轨道 D）。

---

## E0 先定性：这是哪一类技能工程

| 形态 | 识别特征 | 解读重点 |
|---|---|---|
| 技能包仓库 | 根下有 `skills/*/SKILL.md`，可能带 `config/products.yaml` | 技能清单、包分组、frontmatter、安装路径 |
| 技能平台/方法层 | 还有 `commands/`、`agents/`、`rules/`、`knowledge/`、`scripts/bin/` | 分层架构、命令路由、IDE 适配、生命周期 |
| 单技能工程 | 只有一个技能目录，含 `scripts/`、`references/` | 触发边界、输入输出、脚本确定性、失败处理 |
| 技能市场/索引 | 多个来源、manifest、版本锁定 | 供应链、版本、校验、可恢复性 |

先确认三件事，再开读：

1. **交付落点**：默认放 anki 仓库 `10-牌组/04-AI与智能体/<主题>技能工程解读/`；若属于公司框架平台，放 `02-公司框架与平台/`。
2. **范围**：技能超过 40 个时，不要逐技能出卡。按「平台架构 + 包机制 + 生命周期 + 质量治理」出 45–60 张，技能明细放附录表。
3. **口径**：所有数量（技能数、包数、未入包数、描述长度）必须由脚本现算，并在笔记里写生成时间；禁止沿用旧总结里的数字。

产物目录沿用轨道 D：

```
<主题>/
├── 解读笔记/00-全景与导航.md ... 08-*.md
├── figs/                  # 架构图、生命周期图、部署拓扑、路由图
├── gen/skill-map.json/md  # skill_scan 产物
├── plan/atoms/            # 每章 atoms
└── 使用说明.md
```

## E1 自动侦察：skill_scan

```bash
SKILL_DIR=/Volumes/SanDis1TB/anki笔记/20-脚本/skills/anki-card-generator
python3 "$SKILL_DIR/scripts/skill_scan.py" \
  --root /path/to/skill-repo --theme "<主题>" \
  --out <主题目录>/gen
```

`skill-map.json/md` 给出：

- **summary**：技能目录数、技能包数、默认包、已入包/未入包数、命令/代理/规则数、描述长度、triggers/version 覆盖；
- **layers**：`commands/agents/rules/skills/knowledge/scripts/config/codex` 的文件与脚本量；
- **skills[]**：每个技能的 `description_len`、`version`、`triggers`、`references/scripts/assets` 数量、`issues`；
- **packs[]**：包名、`default_init`、`source`、技能列表；`unlisted_skills` 是目录有、配置没声明的漂移；
- **cli**：命令列表、bash/PowerShell 行数；
- **ide_targets**：从安装脚本里识别到的 IDE 目录；
- **risks**：http、`curl | bash`、无 checksum、`rm -rf`、双实现、无 tests 等线索。

口径提醒：

- `description_len` 是字符数，不是「质量分」；超过 300 字只说明**路由描述可能过载**，要回读是否把整段流程塞进了 frontmatter。
- `unlisted_skills` 不必然是错误：入口命令、子技能可能故意不放进包。但它必须能被解释，否则就是「装了也找不到」。
- 扫描是正则/启发式，不是 AST；脚本报的每个风险都要在笔记里给文件与行号。

## E2 六维读法：技能工程看什么

| 维度 | 必须回答 | 证据 | 典型卡 |
|---|---|---|---|
| ① 定位与分层 | 它和基础层/项目层是什么关系，覆盖了谁 | README、CLAUDE、安装脚本 | 为什么需要增强层、覆盖同名命令的代价 |
| ② 资产结构 | commands/agents/rules/skills/knowledge/scripts 各管什么 | 目录清单、文件头 | 改一条规则该放哪、为什么技能不等于命令 |
| ③ 包与安装 | 技能怎么分组、默认装哪些、装到全局还是项目 | `config/products.yaml`、`install_skill_pack_links` | 全局 symlink 与项目 copy 的差异、包清单漂移 |
| ④ 生命周期 | init/setup/restore/pull/skills/status/upgrade 各解决什么 | CLI `cmd_*`、README 步骤 | 新机器怎么还原、升级为什么能保留包 |
| ⑤ 技能规范 | frontmatter 是否齐、描述能否触发、是否渐进披露 | `skills/*/SKILL.md`、`references/scripts` | 描述写流程为什么难触发、name 带引号的后果 |
| ⑥ 治理与供应链 | 双实现是否一致、安装是否可校验、是否有测试 | bash/ps1、install-remote、tests | 为什么 `curl \| bash` 是治理问题、怎么发现漂移 |

六维不必平均：平台型工程 ③④⑥ 至少各 8 张；纯技能包 ⑤ 为主。

## E3 读码顺序（不要从第一个 SKILL.md 读起）

1. `README.md`：拿到命令表、目录结构、安装路径、与基础层的关系。
2. `config/products.yaml`：拿到 pack、默认包、来源、产品/框架清单；这是「配置真相」。
3. `scripts/install-remote.sh` 与 `scripts/bin/eai-zwbg`：拿到安装范围、清理范围、状态文件、命令路由。
4. `commands/*.md`：拿到入口命令怎么归一化输入、怎么路由到技能、哪里等用户确认。
5. 代表性 `skills/*/SKILL.md`：优先读「入口技能、生成型技能、只读子技能」各一个，避免 77 个平铺。
6. `rules/*.md`、`CLAUDE.md`：拿到硬约束、门禁、语言规范；这些决定「AI 不许做什么」。
7. `knowledge/`：只抽样看索引与一个产品目录，确认知识优先级如何落地。

## E4 四张图（够用，不追求 UML 全家桶）

技能工程的图要回答「层、流、装到哪、怎么选」，不是画类图：

1. **分层架构图**：基础层 → 增强层 → 项目运行层；每层放命令/技能/规则/知识。
   用 `tree_diagram.py --spec`，节点 ≤12。
2. **生命周期流程图**：`init → 检测 IDE → 部署规则/知识 → 拉产品 → 装技能包 → 写状态`；
   `restore` 从 `installed-packs.json` 反向还原。用 `concept_diagram.py --kind flow`。
3. **部署拓扑图**：`~/.eai-zwbg` 全局库 → Antigravity/Trae symlink；Claude 项目 `.claude/skills` 复制；
   其他 IDE `.agents/skills`。用 `concept_diagram.py --kind flow` 或 `tree_diagram.py`。
4. **路由决策图**：`ep:code` 输入归一化 → 读 project-context → 关键词/优先级 → `SCENE_TYPE` → 子技能。
   用 `concept_diagram.py --kind flow`。

出图后挂卡：一图最多 3 卡，问法要不同（分几层 / 这一步做什么 / 装错位置会怎样）。
图必须来自真实文件与命令，不要把「理想架构」画成「现状架构」。

## E5 出卡口径

- 总量 45–60 张；8 章左右，每章 5–8 张。
- 一张卡只考一个判断：**定位、边界、装到哪、为什么、坏了怎么查**。
- 数量卡只留「有治理含义」的：如「77 个技能只有 61 个入包」；不要为「5 个命令」单独出卡。
- 命令卡必须带可执行命令与成功标志；不要只写「执行安装」。
- 风险卡必须写「证据文件 + 影响 + 建议」，不要写「存在安全风险」这种空话。
- 技能名、命令名、配置键保留英文；解释用中文。

## E6 质量闸门

```bash
python3 "$SKILL_DIR/scripts/check_cards.py" --cards <主题>/gen/cards.json \
  --chunks <主题>/gen/chunks.json --code-root /path/to/skill-repo \
  --code-map <主题>/gen/skill-map.json --profile tech
```

- `--code-root` 会校验卡面引用的 `skills/.../SKILL.md`、`scripts/...` 是否真实存在；
- `--code-map` 只认 `code_scan` 的模块结构，技能工程没有模块时不要硬传，避免误报；
- 额外人工核对：`skill-map.json` 的 summary 与笔记里的每个数字逐项对得上；
- 改了技能仓库后重跑 `skill_scan.py`，数字变化要能解释（新增/删除/改包），不能静默漂移。

## E7 维护

- 技能仓库每次发版（版本号、包清单、默认包、安装路径变化）后，重跑扫描并更新「生命周期」「包机制」两章。
- 新增技能时先问：它属于哪个 pack？没有 pack 是否有意为之？frontmatter 的 description 是否能在 300 字内说清触发？
- 删除/改名技能时同步检查 `config/products.yaml`、`commands` 里的引用、`rules` 里的技能名，避免「文档还在、技能没了」。
- 维护记录写进 `使用说明.md` 的「版本与变更」一节，不覆盖旧记录。
