#!/usr/bin/env bash
# 在无 root 的 Debian 12 容器里准备 Playwright Chromium 运行所需的本地系统库
# 与 fontconfig 配置、中文字体（文泉驿）。不需要 sudo：deb 只下载并解包到
# 仓库内 .browser-deps/，walkthrough_page.py / walkthrough_restart.py 启动时
# 会自动把 .browser-deps/libs 加进 LD_LIBRARY_PATH 并使用生成的 fonts.conf。
#
# 用法： scripts/browser/setup_browser_deps.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
DEPS="${RR_BROWSER_DEPS:-$REPO_ROOT/.browser-deps}"
APT_DIR="${RR_APT_DIR:-/tmp/rr-apt}"

mkdir -p "$DEPS/libs" "$DEPS/fontcache" "$APT_DIR/lists" "$APT_DIR/cache/archives"

APT_OPTS=(
  -o Dir::State::Lists="$APT_DIR/lists"
  -o Dir::Cache="$APT_DIR/cache"
  -o Dir::Cache::archives="$APT_DIR/cache/archives"
  -o Debug::NoLocking=true
)

echo ">> apt-get update（自定义目录，不碰系统状态）"
apt-get update "${APT_OPTS[@]}"

PKGS=(
  # Chromium 运行时常见依赖（含 Playwright node 驱动需要的 libatomic1）
  libatomic1 libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 libcups2
  libdrm2 libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2
  libgbm1 libpango-1.0-0 libcairo2 libasound2 libatspi2.0-0
  libx11-6 libxcb1 libxext6 libglib2.0-0 libexpat1
  # 字体配置 + 拉丁字体 + 中文字体（否则中文页面绘制触发 SkFontMgr FATAL）
  libfontconfig1 fontconfig-config fonts-liberation
  fonts-wqy-microhei fonts-wqy-zenhei
)

echo ">> 下载并解包 ${#PKGS[@]} 个依赖包到 $DEPS/libs"
apt-get install -y --download-only "${APT_OPTS[@]}" "${PKGS[@]}"
shopt -s nullglob
for deb in "$APT_DIR/cache/archives"/*.deb; do
  dpkg-deb -x "$deb" "$DEPS/libs"
done

cat > "$DEPS/fonts.conf" <<EOF
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "fonts.dtd">
<fontconfig>
  <dir>$DEPS/libs/usr/share/fonts</dir>
  <cachedir>$DEPS/fontcache</cachedir>
  <config></config>
</fontconfig>
EOF

echo ">> 完成。字体配置：$DEPS/fonts.conf"
echo "   现在可以运行： /tmp/rr-venv/bin/python scripts/browser/walkthrough_page.py"
echo "   （脚本会自动发现 $DEPS；如用其他 Python 环境，请先 pip install playwright 并 playwright install chromium）"
