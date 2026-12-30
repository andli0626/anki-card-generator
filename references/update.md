# 技能自更新（GitHub Release）

技能自带安全更新器 `scripts/update_skill.py`：读 GitHub 上最新的 Release，与本地 `VERSION` 比版本号，
下载资产包、校验 sha256 与包内版本、外部快照备份、staging 验证后原子写入。已安装用户不需要 git，也不需要重新 clone。

## 一句话用法

```bash
python3 scripts/update_skill.py            # 有新版就装，没有就退出（退出码 0）
python3 scripts/update_skill.py --check    # 只检查（有新版退出码 10，已最新 11，出错 2）
python3 scripts/update_skill.py --rollback # 回滚到上一次更新前的快照
```

脚本放在技能目录里，装在哪都能跑；也可以从任意位置指目录：

```bash
python3 ~/.agents/skills/anki-card-generator/scripts/update_skill.py --dir ~/.agents/skills/anki-card-generator
```

## 它会做什么（安全口径）

1. 读本地 `VERSION`，请求 `api.github.com/repos/<repo>/releases/latest` 拿最新正式版，比语义化版本号。
2. 选更新方式：
   - 技能目录是**干净的 git 仓库** → 只向规范远端 `https://github.com/<repo>.git` fetch 指定 tag
     （**不读本地 `origin` 配置**，避免从 Gitee 或本地 Gitea 拉到旧同名 tag），先用 `git ls-remote` 与
     `FETCH_HEAD^{commit}` 双重核对 commit SHA（含 annotated tag 剥离），再 `git merge --ff-only <sha>` 并复核
     `HEAD` 与 `VERSION`。任何一步不符都回退到 Release 资产模式。
   - 否则（拷贝安装、运行副本、工作区有改动）→ 下载 Release 里的 `anki-card-generator-vX.Y.Z.zip`（优先精确匹配资产名）。
3. 下载与包校验（任一不通过立即退出码 2，**一个文件都不改、也不建快照**）：
   - Release 资产若带 GitHub API 返回的 `digest`（`sha256:...`），或命令行传了 `--asset-sha256`，下载 zip 必须
     sha256 完全一致才解压；即使下载走 `--mirror` 加速前缀，sha256 仍对照 GitHub API 原始 digest 校验。
   - 解压前拒绝越界路径（`..`、绝对路径、盘符）和符号链接条目，并使用 `filter="data"`。
   - 包内必须有 `SKILL.md` 和 `VERSION` 文件，且 `VERSION` 去掉前导 `v` 后**必须严格等于 tag 版本**
     （旧版只是打警告继续装，现在硬中止）；包内全部 `.py` 必须在 staging 目录通过语法编译检查。
4. **staging 与同文件系统写入**：在 `<技能目录同级>/.anki-skill-update-*` 完整组装并验证目标内容，然后把 `config.json`
   放进去，再用「临时文件 + `os.replace`」逐文件原子写入 `dest`。写入或复核失败会**立即用快照自动还原**。
5. **外部快照与精确回滚**：
   - 快照存在 `dest` **外部**兄弟目录 `<dest.parent>/.anki-card-generator-backups/<时间戳>/tree/`（不递归、不随覆盖被删），
     并在 `latest.txt` 记录最新快照；兼容旧版 `<dest>/.update-backup/` 快照的回滚。
   - 快照在写文件前就会预写「计划新增文件」清单，回滚时精确恢复所有旧文件并**删除本次新增的文件**；
     旧快照兼容模式不删多余文件。
6. **不碰用户的东西**：
   - `config.json` 默认保留（`--reset-config` 才覆盖，且快照会备份它以便回滚还原）；
   - 默认不删 `dest` 里上游没有的文件（`.task/`、`.code-review-graph/`、用户自加脚本都保留）；
   - `--prune` 也只按上次写入的受控清单清理上游已删的受控文件，**绝不删未知文件**；
   - `.git`、`__pycache__`、`*.pyc`、`*.apkg` 绝不从 zip 复制进安装目录。
7. **跨进程锁与孤儿 staging 清理**：
   - 实际更新与回滚前在技能目录**外部同级**获取 `.anki-card-generator-update.lock`（`O_CREAT|O_EXCL` 原子锁，退出/异常自动按持有 token 释放）；若已有**仍存活进程**持有锁，立即报错退出码 2，不会强抢或双写同一技能目录。
   - 仅当锁内记录 PID 已退出，或无有效 PID 的锁超过 1 小时宽限期时才回收；锁路径为软链时拒绝操作。
   - 拿到锁后顺手清理同级超过 24 小时（按目录树内最新修改时间）的孤儿 `.anki-skill-update-*` staging 目录；新 staging、软链与目标目录本身绝不清理。`--check` / `--dry-run` 不加锁也不清理。

## 常用参数

| 参数 | 作用 |
|---|---|
| `--check` | 只报告，不落盘；有新版退出码 10，已最新 11 |
| `--force` | 同版本也重装一遍（修坏文件时用） |
| `--dry-run` | 演练：只打印将用哪种方式、下哪个地址，不落盘 |
| `--rollback` | 用最近一次快照精确还原（可配 `--dry-run` 预览、`--json` 输出） |
| `--reset-config` | 连 `config.json` 一起覆盖为仓库默认（默认保留你的样式设置） |
| `--prune` | 按上次托管清单清理上游已删除的受控文件（默认全保留，不碰未知文件） |
| `--asset-sha256 <hex>` | 显式指定资产 zip 的 64 位 sha256（优先于 API digest，或用于无 digest 的旧资产） |
| `--channel prerelease` | 连预发布版本一起看 |
| `--mirror https://ghfast.top` | 下载走加速前缀（sha256 仍按 GitHub API digest 校验） |
| `--token <gh-token>` | 传 GitHub token 避免 API 限流（也可用 `GITHUB_TOKEN` / `GH_TOKEN` 环境变量） |
| `--repo owner/name` | 换仓库（默认 `andli0626/anki-card-generator`） |
| `--json` | 机器可读输出（成功/失败都只输出一段 JSON，失败退出码 2） |

退出码：`0` 成功 / `2` 出错 / `10` 有新版本（仅 `--check`）/ `11` 已是最新（仅 `--check`）。

## 维护者：怎么发一个不可变版本

版本号唯一来源：仓库根的 `VERSION` 文件。**GitHub Releases 只由推送到 GitHub 的 `v*` tag 触发**——注意本仓库的
`origin` 远端指向 Gitee 镜像，往 `origin` 推 tag 不会触发 GitHub Release。

```bash
# 1. 改代码、跑测试、改 VERSION（如 1.32.0 → 1.32.1）
echo 1.32.1 > VERSION
# 提交并发到 GitHub main（origin 为 Gitee 镜像，github 为 GitHub 远端）
git commit -am "release: v1.32.1 ..."
git push github main          # 或用规范 URL：git push https://github.com/andli0626/anki-card-generator.git main

# 2. 打新 tag 并推到 GitHub（tag 必须等于 v<VERSION>；已发布的 tag 严禁 -f 强移或 amend）
git tag v1.32.1
git push https://github.com/andli0626/anki-card-generator.git v1.32.1
```

推 tag 到 GitHub 后 `.github/workflows/release.yml` 会：校验 `VERSION == tag` → 跑真实测试门禁 → 打包白名单 zip →
创建 Release 并挂资产 `anki-card-generator-v<VERSION>.zip`（GitHub 自动登记资产 `digest` sha256）。
若 tag 已存在但版本内容需要修正：**递增新的 patch 版本号发新版**，绝不要覆盖旧 tag 或 `--clobber` 旧资产（已装用户可能已下载旧哈希）。
