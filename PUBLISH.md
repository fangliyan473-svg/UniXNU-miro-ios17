# 发布到 GitHub

本地仓库已完成验证并提交（`f900d46`），8 个文件，1389 行。当前机器没有 GitHub 认证，以下步骤需要在已登录 GitHub 的环境执行。

## 前置

```sh
# 方式一：GitHub CLI
gh auth login

# 方式二：Personal Access Token
export GITHUB_TOKEN=ghp_xxxx
```

## 创建仓库并推送

```sh
cd /path/to/UniXNU-miro-ios17

gh repo create OWNER/UniXNU-miro-ios17 \
  --public \
  --source . \
  --remote origin \
  --push
```

若使用 token 而不装 CLI：

```sh
git remote add origin https://OWNER:${GITHUB_TOKEN}@github.com/OWNER/UniXNU-miro-ios17.git
git push -u origin main
```

`OWNER` 替换为你的 GitHub 用户名或组织名。仓库名建议保持 `UniXNU-miro-ios17`。

## 添加 topic

```sh
gh repo edit OWNER/UniXNU-miro-ios17 --add-topic unixnu
gh repo view OWNER/UniXNU-miro-ios17 \
  --json repositoryTopics \
  --jq '.repositoryTopics[].name'
```

输出必须包含 `unixnu`。UniXNU 目录工作流每天 UTC 00:00 和 12:00（北京时间 08:00 / 20:00）扫描带该 topic 的公开仓库。

## 立即触发扫描

需要 UniXNU 仓库的写权限：

```sh
gh workflow run sync-devices.yml --repo UniXNU/UniXNU
```

否则等待下一次定时扫描。生成结果可在 https://unixnu.com/zh/devices/ 确认。

## 发布后检查

- `Porting record` workflow 通过
- 仓库 About 的 Topics 包含 `unixnu`
- 设备页链接到已发布的 `f900d46` 或更新提交
- `board.toml` 与 `porting.toml` 的 `name`、`soc`、`os_profile` 一致
