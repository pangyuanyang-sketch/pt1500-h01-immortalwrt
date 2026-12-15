#!/usr/bin/env bash
# 在 feeds install 之后执行（当前工作目录为 immortalwrt 源码根目录）
set -euo pipefail

REPO_ROOT="${REPO_ROOT:?REPO_ROOT env var is required}"
LAN_IP="${LAN_IP:-192.168.1.1}"
HOSTNAME="${HOSTNAME:-PT1500-H01}"
SINGBOX_VERSION="${SINGBOX_VERSION:-latest}"

echo ">>> [diy-part2] 使用 rtl9617c feed 覆盖主树内建 PON 包以获取最新版本..."
./scripts/feeds install -a -f -p rtl9617c
./scripts/feeds install -a -p rtl9617c_toys
./scripts/feeds install -a -p momo

sync_singbox_upstream() {
  local mk="feeds/packages/net/sing-box/Makefile"
  if [ ! -f "${mk}" ]; then
    echo "::warning::${mk} not found, skipping sing-box upstream sync"
    return 0
  fi

  if [ "${SINGBOX_VERSION}" = "feed" ]; then
    local cur_ver
    cur_ver="$(sed -n 's/^PKG_VERSION:=//p' "${mk}" | head -n1)"
    echo ">>> [diy-part2] 保持 feed 原版 sing-box: ${cur_ver}"
    [ -n "${GITHUB_ENV:-}" ] && echo "SINGBOX_RESOLVED_VERSION=${cur_ver}" >> "${GITHUB_ENV}"
    return 0
  fi

  local curl_auth=()
  if [ -n "${GITHUB_TOKEN:-}" ]; then
    curl_auth=(-H "Authorization: Bearer ${GITHUB_TOKEN}")
  fi

  echo ">>> [diy-part2] 同步 immortalwrt/packages 主线 net/sing-box 打包目录（含 Makefile/files/patches）..."
  local tmp_pkg_dir
  tmp_pkg_dir="$(mktemp -d)"
  if git clone --depth=1 --filter=blob:none --sparse -b master \
    https://github.com/immortalwrt/packages.git "${tmp_pkg_dir}" && \
    git -C "${tmp_pkg_dir}" sparse-checkout set net/sing-box && \
    [ -f "${tmp_pkg_dir}/net/sing-box/Makefile" ]; then
    rm -rf feeds/packages/net/sing-box
    cp -a "${tmp_pkg_dir}/net/sing-box" feeds/packages/net/sing-box
  else
    echo "::warning::Failed to sparse-checkout immortalwrt/packages master net/sing-box, keeping feed version"
  fi
  rm -rf "${tmp_pkg_dir}"

  local tag=""
  local api_json=""
  if [ "${SINGBOX_VERSION}" = "latest" ]; then
    echo ">>> [diy-part2] 查询 SagerNet/sing-box 最新正式版 Release..."
    api_json="$(curl -fsSL "${curl_auth[@]}" -H "Accept: application/vnd.github+json" \
      "https://api.github.com/repos/SagerNet/sing-box/releases/latest" || \
      curl -fsSL -H "Accept: application/vnd.github+json" \
      "https://api.github.com/repos/SagerNet/sing-box/releases/latest")"
    tag="$(printf '%s' "${api_json}" | jq -r '.tag_name')"
  elif [ "${SINGBOX_VERSION}" = "prerelease" ]; then
    echo ">>> [diy-part2] 查询 SagerNet/sing-box 最新版本（含预发布版）..."
    api_json="$(curl -fsSL "${curl_auth[@]}" -H "Accept: application/vnd.github+json" \
      "https://api.github.com/repos/SagerNet/sing-box/releases?per_page=1" || \
      curl -fsSL -H "Accept: application/vnd.github+json" \
      "https://api.github.com/repos/SagerNet/sing-box/releases?per_page=1")"
    tag="$(printf '%s' "${api_json}" | jq -r '.[0].tag_name')"
  else
    tag="v${SINGBOX_VERSION#v}"
  fi

  if [ -z "${tag}" ] || [ "${tag}" = "null" ]; then
    echo "::error::无法解析 SagerNet/sing-box 目标版本号 (input=${SINGBOX_VERSION})"
    exit 1
  fi

  local target_ver="${tag#v}"
  local cur_ver
  cur_ver="$(sed -n 's/^PKG_VERSION:=//p' "${mk}" | head -n1)"
  echo ">>> [diy-part2] SagerNet/sing-box 目标版本: ${target_ver} (当前 Makefile: ${cur_ver})"

  if [ "${cur_ver}" != "${target_ver}" ]; then
    local tar_url="https://codeload.github.com/SagerNet/sing-box/tar.gz/v${target_ver}?"
    local tmp_tar="/tmp/sing-box-${target_ver}.tar.gz"
    echo ">>> [diy-part2] 下载 SagerNet/sing-box v${target_ver} 源码并计算 SHA256..."
    curl -fsSL "${tar_url}" -o "${tmp_tar}"
    local target_hash
    target_hash="$(sha256sum "${tmp_tar}" | awk '{print $1}')"
    rm -f "${tmp_tar}"

    echo ">>> [diy-part2] 更新 ${mk}: PKG_VERSION=${target_ver}, PKG_HASH=${target_hash}"
    sed -i "s|^PKG_VERSION:=.*|PKG_VERSION:=${target_ver}|" "${mk}"
    sed -i "s|^PKG_RELEASE:=.*|PKG_RELEASE:=1|" "${mk}"
    sed -i "s|^PKG_HASH:=.*|PKG_HASH:=${target_hash}|" "${mk}"
  fi

  # 清理包索引缓存并刷新 packages/sing-box 链接，确保 OpenWrt 重新解析更新后的 Makefile
  rm -rf tmp/.packageinfo tmp/.config-package.in
  ./scripts/feeds install -f -p packages sing-box

  local final_ver
  final_ver="$(sed -n 's/^PKG_VERSION:=//p' "${mk}" | head -n1)"
  echo ">>> [diy-part2] 最终将编译 SagerNet/sing-box 版本: ${final_ver}"
  [ -n "${GITHUB_ENV:-}" ] && echo "SINGBOX_RESOLVED_VERSION=${final_ver}" >> "${GITHUB_ENV}"
}

sync_argon_upstream() {
  local argon_dir="feeds/luci/themes/luci-theme-argon"
  local curl_auth=()
  if [ -n "${GITHUB_TOKEN:-}" ]; then
    curl_auth=(-H "Authorization: Bearer ${GITHUB_TOKEN}")
  fi

  echo ">>> [diy-part2] 查询 jerrykuku/luci-theme-argon 原作者最新正式版 Release..."
  local argon_tag=""
  local api_json=""
  api_json="$(curl -fsSL "${curl_auth[@]}" -H "Accept: application/vnd.github+json" \
    "https://api.github.com/repos/jerrykuku/luci-theme-argon/releases/latest" || \
    curl -fsSL -H "Accept: application/vnd.github+json" \
    "https://api.github.com/repos/jerrykuku/luci-theme-argon/releases/latest" || true)"

  if [ -n "${api_json}" ]; then
    argon_tag="$(printf '%s' "${api_json}" | jq -r '.tag_name // empty')"
  fi

  local clone_ref="${argon_tag:-master}"
  echo ">>> [diy-part2] 拉取 jerrykuku/luci-theme-argon (${clone_ref}) 覆盖 feed 版本..."
  local tmp_argon_dir
  tmp_argon_dir="$(mktemp -d)"
  if git clone --depth=1 -b "${clone_ref}" \
    https://github.com/jerrykuku/luci-theme-argon.git "${tmp_argon_dir}" && \
    [ -f "${tmp_argon_dir}/Makefile" ]; then
    rm -rf "${argon_dir}" feeds/luci/applications/luci-app-argon-config "${tmp_argon_dir}/.git"
    mv "${tmp_argon_dir}" "${argon_dir}"
    rm -rf tmp/.packageinfo tmp/.config-package.in
    ./scripts/feeds install -f -p luci luci-theme-argon
  else
    rm -rf "${tmp_argon_dir}"
    echo "::error::拉取 jerrykuku/luci-theme-argon (${clone_ref}) 失败"
    exit 1
  fi

  local final_ver
  final_ver="$(sed -n 's/^PKG_VERSION:=//p' "${argon_dir}/Makefile" | head -n1)"
  echo ">>> [diy-part2] 最终将编译 jerrykuku/luci-theme-argon 版本: ${final_ver} (ref=${clone_ref})"
  [ -n "${GITHUB_ENV:-}" ] && echo "ARGON_RESOLVED_VERSION=${final_ver}" >> "${GITHUB_ENV}"
}

sync_singbox_upstream
sync_argon_upstream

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
