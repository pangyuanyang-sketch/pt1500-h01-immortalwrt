#!/usr/bin/env bash
# 在 feeds install 之后执行（当前工作目录为 immortalwrt 源码根目录）
set -euo pipefail

REPO_ROOT="${REPO_ROOT:?REPO_ROOT env var is required}"
LAN_IP="${LAN_IP:-192.168.1.1}"
HOSTNAME="${HOSTNAME:-PT1500-H01}"

echo ">>> [diy-part2] 使用 rtl9617c feed 覆盖主树内建 PON 包以获取最新版本..."
./scripts/feeds install -a -f -p rtl9617c
./scripts/feeds install -a -p rtl9617c_toys
./scripts/feeds install -a -p momo

echo ">>> [diy-part2] 设定默认 LAN IP: ${LAN_IP}, 主机名: ${HOSTNAME}"
if [ -n "${LAN_IP}" ] && [ "${LAN_IP}" != "192.168.1.1" ]; then
  sed -i "s/192\.168\.1\.1/${LAN_IP}/g" package/base-files/files/bin/config_generate
fi

if [ -n "${HOSTNAME}" ]; then
  sed -i "s/hostname='ImmortalWrt'/hostname='${HOSTNAME}'/g" package/base-files/files/bin/config_generate
  sed -i "s/hostname='OpenWrt'/hostname='${HOSTNAME}'/g" package/base-files/files/bin/config_generate
fi

echo ">>> [diy-part2] 注入自定义 files/ 覆盖文件..."
if [ -d "${REPO_ROOT}/files" ]; then
  mkdir -p files
  cp -a "${REPO_ROOT}/files/." files/
  if [ -d "files/etc/uci-defaults" ]; then
    chmod 0755 files/etc/uci-defaults/*
  fi
fi

echo ">>> [diy-part2] 完成。"
