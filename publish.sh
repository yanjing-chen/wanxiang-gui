#!/bin/bash
# 从本地把「万象拼音简化设置工具」推送到 GitHub
# 用法：cd 到项目目录后执行  ./publish.sh
# 仓库：https://github.com/yanjing-chen/wanxiang-gui
set -e

OWNER="yanjing-chen"
REPO="wanxiang-gui"
EMAIL="yanjing_chen@qq.com"
DESC="ibus-rime 万象拼音的 GNOME 风格简化设置工具"

cd "$(dirname "$0")"

echo "=========================================="
echo " 万象拼音简化设置工具 -> GitHub 发布脚本"
echo " 目标: https://github.com/$OWNER/$REPO"
echo "=========================================="
echo

# ---------- 1. 安装 git 和 gh ----------
echo "[1/6] 检查/安装 git 与 gh ..."
MISSING=""
command -v git >/dev/null 2>&1 || MISSING="$MISSING git"
command -v gh  >/dev/null 2>&1 || MISSING="$MISSING gh"
if [ -n "$MISSING" ]; then
    echo "需要安装:$MISSING"
    sudo apt-get update
    # shellcheck disable=SC2086
    sudo apt-get install -y$MISSING
else
    echo "git 和 gh 都已安装"
fi
echo "  git: $(git --version)"
echo "  gh:  $(gh --version | head -1)"
echo

# ---------- 2. 登录 GitHub ----------
echo "[2/6] GitHub 登录状态 ..."
if gh auth status >/dev/null 2>&1; then
    echo "已登录，跳过"
else
    echo "未登录，即将打开浏览器授权。"
    echo "请确认登录后回到这里继续（会要求选 GitHub.com -> HTTPS -> Login in web browser）。"
    gh auth login --hostname github.com --web --scopes "repo,workflow"
fi
echo

# ---------- 3. 初始化本地仓库 ----------
echo "[3/6] 初始化 git 仓库 ..."
if [ ! -d .git ]; then
    git init
else
    echo "已有 .git，跳过初始化"
fi
git config user.name "$OWNER"
git config user.email "$EMAIL"
# 确保主分支名为 main
git branch -M main 2>/dev/null || true
echo

# ---------- 4. 提交文件 ----------
echo "[4/6] 提交文件 ..."
git add .
if git diff --cached --quiet 2>/dev/null; then
    echo "没有需要提交的改动"
else
    git commit -m "初始提交：万象拼音简化设置工具"
fi
echo

# ---------- 5. 创建远端仓库 ----------
echo "[5/6] 检查/创建远端仓库 ..."
if gh repo view "$OWNER/$REPO" >/dev/null 2>&1; then
    echo "仓库已存在，复用"
    if git remote get-url origin >/dev/null 2>&1; then
        git remote set-url origin "https://github.com/$OWNER/$REPO.git"
    else
        git remote add origin "https://github.com/$OWNER/$REPO.git"
    fi
else
    gh repo create "$REPO" --public --description "$DESC" --source=. --remote=origin
fi
echo

# ---------- 6. 推送 ----------
echo "[6/6] 推送到 GitHub ..."
gh auth setup-git
git push -u origin main
echo

echo "=========================================="
echo " 完成！仓库地址："
echo " https://github.com/$OWNER/$REPO"
echo "=========================================="
