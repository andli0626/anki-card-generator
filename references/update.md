# 技能自更新（GitHub Release）

技能自带更新器 `scripts/update_skill.py`：读 GitHub 上最新的 Release，和本地 `VERSION` 比版本号，
下载资产包、备份、覆盖程序文件，一条命令完成。已安装的用户不需要 git，也不需要重新 clone。

## 一句话用法

```bash
python3 scripts/update_skill.py            # 有新版就装，没有就退出
python3 scripts/update_skill.py --check    # 只检查（有新版退出码 10，已最新 11）
python3 scripts/update_skill.py --rollback # 回滚到上一次更新前的快照
```

脚本放在技能目录里，装在哪都能跑；也可以从任意位置指目录：

```bash
python3 ~/.agents/skills/anki-card-generator/scripts/update_skill.py --dir ~/.agents/skills/anki-card-generator
```

## 它会做什么

1. 读本地 `VERSION`，请求 `api.github.com/repos/<repo>/releases/latest` 拿最新正式版。
2. 比语义化版本号（`1.0.0` ＞ `0.9.9`；`v1.0.0` 与 `1.0.0` 等价）。
3. 选更新方式：
   - 技能目录是**干净的 git 仓库** → `git fetch --tags` + `git merge --ff-only <tag>`，增量、最省流量；
     只快进、不动你的分支指针，分叉或本地有提交就自动改走资产包。
   - 否则（拷贝安装、软链装的运行副本、工作区有改动）→ 下载 Release 里的 `anki-card-generator-vX.Y.Z.zip` 覆盖。
4. 覆盖前把当前目录完整备份到 `<技能目录>/.update-backup/<时间戳>-before/`。
5. 校验包内 `VERSION` 与 Release tag 一致、包里有 `SKILL.md`，不通过就中止，一个文件都不改。
6. 同步文件：新增与覆盖；**默认不删**你目录里上游没有的文件（自己加的脚本不会被清掉），要清旧文件加 `--prune`。
   无论哪种方式都**保留** `config.json`（你的默认样式）、`.git`、`__pycache__`、`*.pyc`、`*.apkg`。
7. 写回新 `VERSION`，打印「新增 / 覆盖 / 删除」的文件数。

## 常用参数

| 参数 | 作用 |
|---|---|
| `--check` | 只报告，不落盘；有新版退出码 10 |
| `--force` | 同版本也重装一遍（修坏文件时用） |
| `--dry-run` | 演练：只打印将用哪种方式、下哪个地址 |
| `--rollback` | 用最近一次备份覆盖回来 |
| `--reset-config` | 连 `config.json` 一起恢复成仓库默认（默认会保留你的样式设置） |
| `--prune` | 清理上游已删除的本地文件（默认保留，宁可留旧文件也不误删你的东西） |
| `--channel prerelease` | 连预发布版本一起看 |
| `--mirror https://ghfast.top` | 下载走加速前缀（国内网络卡住时） |
| `--token <gh-token>` | 传 GitHub token，避免 API 限流（也可用 `GITHUB_TOKEN` / `GH_TOKEN` 环境变量） |
| `--repo owner/name` | 换仓库（默认 `andli0626/anki-card-generator`） |
| `--json` | 机器可读输出，给 Agent 或脚本用 |

退出码：`0` 成功 / `2` 出错 / `10` 有新版本（仅 `--check`）/ `11` 已是最新（仅 `--check`）。

## 维护者：怎么发一个版本

版本号只有一处来源：仓库根的 `VERSION` 文件。发版流程：

```bash
# 1. 改代码，改 VERSION（如 1.0.0 → 1.0.1）
echo 1.0.1 > VERSION
git add -A && git commit -m "feat: ..."
git push

# 2. 打 tag 并推（tag 必须等于 v<VERSION>）
git tag v1.0.1 && git push origin v1.0.1
```

推 tag 会触发 `.github/workflows/release.yml`：校验 `VERSION` 与 tag 一致 → 打包 zip →
创建 Release 并挂资产 `anki-card-generator-v1.0.1.zip`。已装用户下次跑 `update_skill.py` 就能升上去。

也可以手动发：

```bash
zip -r anki-card-generator-v1.0.1.zip . -x ".git/*" ".github/*" "*/__pycache__/*" "*.pyc"
gh release create v1.0.1 anki-card-generator-v1.0.1.zip --title "v1.0.1" --notes "..."
```

## 踩坑与处置

- **拿不到 Release**：仓库还没有发布版本。先按上面的流程打 tag；或检查是不是私有仓库（需要 token）。
- **API 限流（403）**：未登录每小时 60 次。传 `--token` 或设 `GITHUB_TOKEN`。
- **下载超时**：加 `--mirror https://ghfast.top` 重试；脚本本身对下载有 2 次重试。
- **更新后行为不对**：`python3 scripts/update_skill.py --rollback` 回到备份；备份目录在 `.update-backup/`，确认没问题再手动删。
- **git 仓库有未提交改动**：不会强拉，自动改走 Release 资产覆盖，改动前仍然先备份。
- **Windows**：没有 `rsync` 时走内置的文件同步实现，行为一致（保留名单相同）。
- **运行副本与仓库双份**：仓库版更新后，仍按既有约定 rsync 到 `.user_skills/` 运行副本；`update_skill.py` 更新的是它自己所在的那一份。
