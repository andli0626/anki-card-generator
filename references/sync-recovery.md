# 集合体检与同步失败自愈

> 适用：Anki 同步失败（尤其「集合文件过大」）、类型数量暴涨、导入后体积失控。
> 工具：`scripts/anki_optimize.py`（本技能自带；桌面入口在 `99-工具/anki-optimize/一键体检压缩.command`）

## 导入后自动同步

`scripts/anki_import.py` 在导入及全部校验通过后默认调用 AnkiConnect `sync`（含媒体同步），并用只读方式核对当前牌组（不传 `--deck` 则全库）中 `notes.usn = -1` 是否归零，避免「导入成功但服务端没收到」。

```bash
python3 scripts/anki_import.py --sync-only --dry-run            # 只读：上次同步时间 + 未同步笔记数
python3 scripts/anki_import.py --sync-only --deck "<牌组名>"     # 补同步已导入但未同步的笔记
python3 scripts/anki_import.py --import deck.apkg --deck "<牌组名>" --expect <张数> --no-sync  # 只导入不同步
```

同步失败退出码 `6`，JSON 的 `hint` 指向对应处置：未登录同步账号、集合超过 300 MB（走下面体检压缩）、需要「检查数据库」、需要全量同步/超时（在 Anki 窗口按提示选「上传到 AnkiWeb」后重跑 `--sync-only`）。

## 一、先认症状，再决定动不动手

| 症状 | 判断 | 动作 |
| --- | --- | --- |
| 弹窗「集合文件过大，无法上传至 AnkiWeb… 328101888 > 314572800（未压缩）」 | 主库超过 300 MiB（314,572,800 B） | 体检 → 压缩 → 检查数据库 → 同步 |
| 同步后类型数/笔记数退回旧值 | 外部改库后没抬 `col.scm`，被 AnkiWeb 旧副本覆盖 | 不要重导；用工具压缩（自动抬 scm）→ 检查数据库 → 同步 |
| 同步时报「请使用检查数据库功能，然后再同步」 | 库被外部改过（脚本写入、类型合并） | Anki「工具 → 检查数据库」→ 同步；以后改库后都先做这一步 |
| 类型数几百上千、apkg 导入越来越慢 | 旧流程按书名/章节新建类型 | `--dedupe-styles` 合并；后续导入沿用台账或默认共用模型 `1800000000200`/`1800000000202`（口径统一在 `id_policy.py`） |
| 磁盘紧、媒体几个 GB | 媒体不进 300 MiB 额度 | `--media-report`，重复的用 `--dedupe-media`，再由 Anki「检查媒体」删文件 |
| 主库没超限但磁盘被 WAL 吃掉 | `-wal` 几百 MB | `--compress` 或菜单「只折叠 WAL」 |

阈值一律按**主库文件大小**算，`-wal` 不叠加（Anki 关闭时并回主库）。

## 二、自动执行流程（脚本化）

```bash
TOOL="$SKILL_DIR/scripts/anki_optimize.py"     # 运行副本里就是 ~/.agents/skills/anki-card-generator/scripts/anki_optimize.py

# 1) 体检 + 机器可读退出码
/usr/bin/python3 "$TOOL" --check
#   0 = 正常（<85%）；10 = 接近上限（85%–100%）；20 = 已超限（同步必失败）
/usr/bin/python3 "$TOOL" --json        # 需要结构化数据时
/usr/bin/python3 "$TOOL" --report      # 人看的完整报告（体积/附件/笔记/类型/表占用）

# 2) 超限或接近上限：压缩（默认 dry-run 只在快照上估算、不关 Anki；加 --yes 才关 Anki、备份、抬 scm、VACUUM）
/usr/bin/python3 "$TOOL" --compress --merge-models --purge-days 365          # dry-run 预览
/usr/bin/python3 "$TOOL" --compress --merge-models --purge-days 365 --yes     # 真实执行
#   只想折 WAL 不动数据：--compress --purge-days 0? 不支持；用菜单第 4 项或下面这条
/usr/bin/python3 - "$HOME/Library/Application Support/Anki2/账户 1/collection.anki2" <<'PY'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1]); c.execute("pragma wal_checkpoint(TRUNCATE)"); c.close()
PY

# 3) 类型重复（同步上限够但想瘦身；不加 --yes 一律只预览）
/usr/bin/python3 "$TOOL" --dedupe-styles              # 默认预览会并哪几组（--dry-run 等价）
/usr/bin/python3 "$TOOL" --dedupe-styles --yes

# 4) 附件
/usr/bin/python3 "$TOOL" --media-report --csv /tmp/anki-media.csv
/usr/bin/python3 "$TOOL" --dedupe-media --yes          # 只改引用，不删文件
```

执行完固定三步收尾：

1. Anki 里「工具 → 检查数据库」
2. 有附件去重则「工具 → 检查媒体」→ 删除未使用文件
3. 点同步；压缩过会走**全量上传**（`col.scm` 被抬高），网慢时别中断

## 三、什么情况下不要自动跑

- 用户正在答题、明确说「等会儿再弄」：只体检（`--report`），不改库。
- `--check` 返回 0 且体积没异常：同步失败另有原因（账号、网络、AnkiWeb 故障、代理），不要瞎压缩。先看 AnkiWeb 状态与错误原文。
- 备份盘不可写（外置盘没挂、`~/anki-备份` 空间不足）：工具会中止，先解决空间，不要绕开备份。

## 四、工具的保护与限制

1. **只有显式 `--yes` 才进入写库流程**：不加 `--yes`（或加 `--dry-run`）时 `--compress` / `--dedupe-*` 一律只在临时快照上预览/估算，绝不关 Anki、不 fold_wal、不改库。真实写入（`--yes`）前必须退出 Anki（先 `osascript quit`，卡住再 TERM/KILL）；退不掉就中止。
2. 改前把 `collection.anki2` + `-wal` 复制到 `90-备份/collection快照/anki-backup-<时间戳>/`，大小不符直接中止。
3. 改前改后各做一次 `pragma integrity_check`，失败就报错并给出备份路径。
4. 改完抬 `col.scm`，让 Anki 判定本地较新、走全量上传；不做这步就会被旧副本覆盖（2026-12-13 实测发生过一次）。
5. 所有连接注册 `unicase` 排序规则，否则 `decks.name`/`notetypes.name` 查询直接报错。
6. 不处理媒体文件本体：去重只改引用，删文件交给 Anki「检查媒体」，避免 `media.db2` 与媒体同步错乱。
7. 只做减法：删旧复习记录、合并语义相同的类型、VACUUM。**不动笔记正文**——正文是体积的大头，删了就是内容损失。

## 五、回滚

把备份目录里的 `collection.anki2`（连同同名 `-wal`）复制回
`~/Library/Application Support/Anki2/账户 1/`，覆盖后打开 Anki 即可。

## 六、实测数据（2026-12-13，供判断量级）

- 313 MB 超限库：`--compress` 后 275 MB；再合并类型 + 删 2025 复习记录 → 212 MB，全量上传成功。
- 样式去重：574 → 171 个类型，省 5.3 MiB，逐组语义比对无差异。
- 附件：56,080 个 / 6.2 GiB，未引用 13 个 / 1.1 MiB，精确重复 223 个 / 20.8 MiB。
- 体积地板：正文 `flds` 103.1 MiB + `sfld` 14.6 MiB，不删卡片压不到 100 MiB 以下。
