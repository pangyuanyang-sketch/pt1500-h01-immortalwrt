# Youhua RTL9617C (PT1500-H01 / PT1570-H10) — ImmortalWrt 云编译仓库

面向 **友华 PT1500-H01 2.5G（纯有线）** 与 **友华 PT1570-H10 2.5G（双频 Wi-Fi 6 + 开源 WFO 硬件加速）** 的独立 GitHub Actions 云编译仓库。  
每次编译自动拉取上游 [crysister/rtl9617c-immortalwrt](https://github.com/crysister/rtl9617c-immortalwrt)（`master` 分支，Linux 6.18）、[crysister/rtl9617c-packages](https://github.com/crysister/rtl9617c-packages)、最新版 [SagerNet/sing-box](https://github.com/SagerNet/sing-box/releases) 及最新版 [jerrykuku/luci-theme-argon](https://github.com/jerrykuku/luci-theme-argon/releases)，并将固件自动发布至本仓库 **Releases**。

## 支持机型与独立 Workflow

| Workflow | 配置文件 | 对应硬件与特点 | Release Tag 前缀 |
| --- | --- | --- | --- |
| **Build ImmortalWrt for Youhua PT1500-H01** | `configs/pt1500-h01.config` | 友华 PT1500-H01 2.5G（纯有线，无 Wi-Fi / 无 FXS，精简掉无线与语音驱动） | `pt1500-h01-*` |
| **Build ImmortalWrt for Youhua PT1570-H10 (Wi-Fi)** | `configs/pt1570-h10.config` | 友华 PT1570-H10 2.5G（双频 Wi-Fi 6 + WFO 硬件卸载、`Le964x` FXS 语音口、USB 3.0 自动挂载 + `unishare` 统一文件共享（Samba4 + WebDAV2）+ `hd-idle` 休眠；默认一次同时产出 **联通 CU** 与 **电信 CT** 双镜像） | `pt1570-h10-*` |

> **⚠️ PT1570-H10 联通版（CU）与电信版（CT）切勿混刷！**
> 电信版（CT）侧边未焊接物理 LED/Wi-Fi 按键，空焊 GPIO 默认呈低电平；若刷入联通版（CU）固件，每次开机都会误判为长按按键并掉进 Failsafe 模式。刷机前请务必按机身运营商版本选择对应的 `*_cu_2p5g*` 或 `*_ct_2p5g*` 固件。

## 定位与共用内置清单

定位：**光猫 + 主路由一体机**，同时兼容切换为**纯桥接光猫**使用（默认 4 个 LAN 口为 `br-lan`，`pon0` 为 `wan`）。

| 分类 | 已内置组件 | 说明 |
| --- | --- | --- |
| **底层优化** | Linux 6.18、`-O2 -pipe -mcpu=cortex-a55` | 针对 RTL9617C 真实四核 Cortex-A55 优化，保留 `aarch64_cortex-a53` 官方软件源兼容 |
| **光猫核心** | `rtl9617c-pon-control` + `luci-app-rtl9617c-pon` | 10G-EPON（非对称）/ XG-PON 认证、LOID/SN、A2h 光功率 DDMI 遥测、CPU 动态调频 |
| **硬件加速** | `rtl9617c-pe-offload` + `luci-app-rtl9617c-pe` | 唤醒双核 800 MHz Taroko MIPS 协处理器（PT1570-H10 可一键切换无线 WFO 模式） |
| **无线与语音（仅 PT1570-H10）** | `wpad-mbedtls`、`kmod-rtw89-8852ce`、`kmod-rtw89-8192xbe`、`kmod-rtl9617c-wfo`、`rtl9617c-wfo-firmware`、`luci-app-rtl9617c-fxs` | 开源双频 Wi-Fi 6 + 源码编译 `pe-radio.bin` 双核无线硬件加速 + 原生 ARM64 电话口（零 PE 占用） |
| **USB 存储与共享（仅 PT1570-H10）** | `automount`、`ntfs3-mount`、`kmod-fs-{ext4,exfat,ntfs3,vfat}`、`luci-app-unishare`（`samba4-server` + `webdav2`）、`luci-app-hd-idle` | USB 硬盘自动挂载（含中文编码防乱码）、图形化用户管理与 Samba4/WebDAV 统一文件共享、硬盘闲置休眠 |
| **流控与多业务** | `luci-app-rtl9617c-qos-v2`（含首包 DPI）、`luci-app-rtl9617c-multiwan` | 硬件 QoS 限速 + 统一光口/电口桥接与拨号业务绑定（显式排除冲突的 `mwan3`） |
| **首页增强** | `luci-app-rtl9617c-status-temp`、`luci-app-rtl9617c-client-stats` | 首页 SoC 温度显示 + 硬件加速状态下的客户端速率/IPv6/总流量统计（零 LuCI 补丁） |
| **透明代理** | `momo` + `luci-app-momo` + `sing-box` | 引入 [nikkinikki-org/OpenWrt-momo](https://github.com/nikkinikki-org/OpenWrt-momo)，自动追更 SagerNet 原作者最新版 `sing-box` |
| **异地组网** | `zerotier` + `luci-app-zerotier` | 开箱即用的 ZeroTier 虚拟内网与 LuCI 管理界面 |
| **拥塞控制** | `kmod-tcp-bbr` | 开机自动启用 BBR，优化路由器本机发起的 TCP 连接（如 sing-box 代理出站、ZeroTier） |
| **界面与工具** | `luci-theme-argon`（jerrykuku 最新版，默认关在线壁纸）、`default-settings-chn`、`luci-app-watchcat`、`luci-app-autoreboot`、`luci-app-ttyd`（含 lws 5.1 修复补丁）、`luci-app-upnp`、`ethtool-full`、`iperf3`、`openssh-sftp-server` | 含全套中文语言包、断网守护、定时重启、2.5G 测速与 SFTP 支持 |

> **关于 `sing-box` 版本与 `libcronet`（NaiveProxy）说明**：
> - **自动追更原作者最新版**：默认同步 `immortalwrt/packages` 主线打包模板，并自动拉取 [SagerNet/sing-box](https://github.com/SagerNet/sing-box/releases) 最新正式版（`singbox_version=latest`）。
> - **默认编译 `full` 全协议版（跳过耗时 3–4 小时的 Chromium `libcronet`）**：完整保留 `with_acme`、`with_clash_api`、`with_cloudflared`、`with_dhcp`、`with_gvisor`、`with_openconnect`、`with_openvpn`、`with_quic`、`with_tailscale`、`with_usbip`、`with_utls`、`with_wireguard` 全部 12 项 Go 原生特性，整机编译仅需约 30–45 分钟。
> - 若确需 NaiveProxy 出站，触发 Actions 时勾选 `singbox_with_naive=true` 即可启用 `libcronet`（构建耗时会显著增加）。

## 如何触发云编译

1. 打开本仓库的 **Actions** 页面，按需选择对应机型工作流：
   - **Build ImmortalWrt for Youhua PT1500-H01**
   - **Build ImmortalWrt for Youhua PT1570-H10 (Wi-Fi)**
2. 点击 **Run workflow**，按需确认参数：
   - `board_variant`（仅 PT1570-H10）：`both`（默认一次同时输出 CU + CT）、`cu`（仅联通）、`ct`（仅电信）
   - `lan_ip`：默认 `192.168.1.1`（如打算当纯桥接光猫，可改为 `192.168.100.1` 避免与下游主路由冲突）
   - `hostname`：默认 `PT1500-H01` / `PT1570-H10`
   - `singbox_version`：默认 `latest`（可选填 `prerelease`、指定版本号如 `1.14.9` 或 `feed`；统一编译 `full` 完整版）
   - `singbox_with_naive`：默认 `false`（关闭耗时 3–4 小时的 Chromium `libcronet`）
   - `enable_iptv`：是否额外编入 `luci-app-rtl9617c-iptv-v2`
   - `ssh_debug`：设为 `true` 时会在 `make defconfig` 后暂停并给出 `tmate` SSH 连接串，供手动执行 `make menuconfig`
   - `publish_release`：默认 `true`，编译完成后自动在 **Releases** 页面发布固件
3. 编译完成后前往 **Releases** 下载对应机型的 `*-squashfs-sysupgrade.itb` 及 `SHA256SUMS.txt`。

## 刷机与安全须知

1. **线路制式**：RTL9617C 激光头仅支持 **10G-EPON（非对称）** 与 **XG-PON**，老旧 GPON 线路无法物理握手。
2. **首次迁移必须完整备份**：从原厂系统迁移需配合 `lyq1996` 三件套（`rtl9617c-migration-tools`、`rtl9617c-uboot`、`rtl9617c-factory`），**务必完整备份原厂分区**并制作保留 MAC / SN / BOSA 光学校准 / Wi-Fi 射频校准（PT1570-H10 的 `wifi_cal_5g`、`wifi_cal_2g`）的 `factory` 卷。
3. **进 U-Boot 恢复页插千兆口**：按住 Reset 进入 `192.168.0.1` 救援页时，网线必须插在 **普通千兆 LAN 口**（不支持 2.5G 口）。
4. **二次升级校验**：
   ```sh
   cat /tmp/sysinfo/board_name
   sysupgrade -T /tmp/*sysupgrade.itb
   ```

## 目录结构

```text
.
├── .github/workflows/
│   ├── build-pt1500-h01.yml                # PT1500-H01 纯有线云编译 & 自动 Release 流水线
│   └── build-pt1570-h10.yml                # PT1570-H10 (Wi-Fi 6 + WFO) 独立云编译 & 自动 Release 流水线
├── configs/
│   ├── pt1500-h01.config                   # PT1500-H01 编译配置种子
│   └── pt1570-h10.config                   # PT1570-H10 (CU+CT 双变体 + Wi-Fi 6 + WFO + FXS) 配置种子
├── files/etc/uci-defaults/                 # 固件内置首次启动脚本（默认切换 Argon 主题）
└── scripts/
    ├── diy-part1.sh                        # feeds update 前置脚本（注入 momo 源）
    └── diy-part2.sh                        # feeds install 后置脚本（更新 rtl9617c 包、同步最新 sing-box 与 Argon、上游补丁）
```
