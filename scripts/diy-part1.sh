#!/usr/bin/env bash
# 在 feeds update 之前执行（当前工作目录为 immortalwrt 源码根目录）
set -euo pipefail

echo ">>> [diy-part1] 配置自定义 feeds..."

# 确保 rtl9617c 与 rtl9617c_toys 源存在（上游默认已包含，此处做兜底校验）
if ! grep -q 'rtl9617c-packages.git' feeds.conf.default; then
  echo 'src-git rtl9617c https://github.com/crysister/rtl9617c-packages.git;main' >> feeds.conf.default
fi
if ! grep -q 'rtl9617c-toys.git' feeds.conf.default; then
  echo 'src-git rtl9617c_toys https://github.com/crysister/rtl9617c-toys.git;main' >> feeds.conf.default
fi

# 引入 momo 透明代理插件源（适配 OpenWrt/ImmortalWrt firewall4 + sing-box）
if ! grep -q 'OpenWrt-momo.git' feeds.conf.default; then
  echo 'src-git momo https://github.com/nikkinikki-org/OpenWrt-momo.git;main' >> feeds.conf.default
fi

echo ">>> 当前 feeds.conf.default:"
cat feeds.conf.default
