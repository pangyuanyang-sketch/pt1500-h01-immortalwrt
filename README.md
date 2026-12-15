# Youhua PT1500-H01 2.5G — ImmortalWrt 云编译仓库

面向 **友华 PT1500-H01 2.5G（Realtek RTL9617C / Taurus）** 的独立 GitHub Actions 云编译仓库。  
每次编译自动拉取上游 [crysister/rtl9617c-immortalwrt](https://github.com/crysister/rtl9617c-immortalwrt)（`master` 分支，Linux 6.18）最新代码与 [crysister/rtl9617c-packages](https://github.com/crysister/rtl9617c-packages) 硬件套件，并将固件自动发布至本仓库 **Releases**。

## 定位与内置清单

定位：**光猫 + 主路由一体机**，同时兼容切换为**纯桥接光猫**使用（默认 4 个 LAN 口为 `br-lan`，`pon0` 为 `wan`）。

| 分类 | 已内置组件 | 说明 |
| --- | --- | --- |
| **机型与底层** | `youhua_pt1500_h01_2p5g`（Linux 6.18，`-O2 -mcpu=cortex-a55`） | 精准匹配 H01 纯有线四核 A55 硬件（1×2.5G + 3×GE + 10G PON），精简无用的 Wi-Fi/FXS 驱动，保留 `aarch64_cortex-a53` 软件源兼容 |
| **光猫核心** | `rtl9617c-pon-control` + `luci-app-rtl9617c-pon` | 10G-EPON（非对称）/ XG-PON 认证、LOID/SN、A2h 光功率 DDMI 遥测、CPU 动态调频 |
| **硬件加速** | `rtl9617c-pe-offload` + `luci-app-rtl9617c-pe` | 唤醒双核 800 MHz Taroko MIPS 协处理器有线数据面卸载 |
| **流控与多业务** | `luci-app-rtl9617c-qos-v2`（含首包 DPI）、`luci-app-rtl9617c-multiwan` | 硬件 QoS 限速 + 统一光口/电口桥接与拨号业务绑定 |
| **首页增强** | `luci-app-rtl9617c-status-temp`、`luci-app-rtl9617c-client-stats` | 首页 SoC 温度显示 + 硬件加速状态下的客户端速率/IPv6/总流量统计（零 LuCI 补丁） |
| **透明代理** | `momo` + `luci-app-momo` + `sing-box` | 引入 [nikkinikki-org/OpenWrt-momo](https://github.com/nikkinikki-org/OpenWrt-momo)，配齐 fw4 nftables TPROXY/TUN 内核模块 |
| **异地组网** | `zerotier` + `luci-app-zerotier` | 开箱即用的 ZeroTier 虚拟内网与 LuCI 管理界面 |
| **拥塞控制** | `kmod-tcp-bbr` | 开机自动启用 BBR，优化路由器本机发起的 TCP 连接（如 sing-box 代理出站、ZeroTier） |
| **界面与工具** | `luci-theme-argon`（jerrykuku 原作者最新版，默认关在线壁纸）、`default-settings-chn`、`luci-app-watchcat`、`luci-app-autoreboot`、`luci-app-ttyd`（含 lws 5.1 修复）、`luci-app-upnp`、`ethtool-full`、`iperf3`、`openssh-sftp-server` | 自动拉取 [jerrykuku/luci-theme-argon](https://github.com/jerrykuku/luci-theme-argon/releases) 最新正式版，含断网守护、定时重启、测速与 SFTP 支持 |

> **关于 `sing-box` 版本与变体说明**：
> - **自动合入原作者最新版**：编译时会自动同步 `immortalwrt/packages` 主线 `net/sing-box` 与 `libs/libcronet` 目录，并追踪 [SagerNet/sing-box](https://github.com/SagerNet/sing-box/releases) 最新正式版（`singbox_version=latest`），也可在触发页填入 `prerelease`（含测试版）、具体版本号（如 `1.14.9`）或 `feed`（保持源默认版本）。
> - **默认变体为 `full`（完整版）**：包含 NaiveProxy（`libcronet`）在内的全部协议特性。
> - 如需跳过 `libcronet` 编译以节省 30~40 分钟构建时长，可在触发 Actions 时将 `singbox_variant` 切换为 `tiny`（仍包含 Clash API、gVisor、QUIC/Hysteria2/TUIC、uTLS/Reality、WireGuard、gRPC、ACME、DHCP、Tailscale）。

## 如何触发云编译

1. 打开本仓库的 **Actions** 页面，选择 **Build ImmortalWrt for Youhua PT1500-H01**。
2. 点击 **Run workflow**，按需确认参数：
   - `lan_ip`：默认 `192.168.1.1`（如打算当纯桥接光猫，可改为 `192.168.100.1` 避免与下游主路由冲突）
   - `hostname`：默认 `PT1500-H01`
   - `singbox_version`：默认 `latest`（自动追更 `SagerNet/sing-box` 最新正式版；可选填 `prerelease`、指定版本号或 `feed`）
   - `singbox_variant`：`full`（默认完整版，含 `libcronet`）或 `tiny`（轻量快编版）
   - `enable_iptv`：是否额外编入 `luci-app-rtl9617c-iptv-v2`
   - `ssh_debug`：设为 `true` 时会在 `make defconfig` 后暂停并给出 `tmate` SSH 连接串，供手动执行 `make menuconfig` 微调配置
   - `publish_release`：默认 `true`，编译完成后自动在 **Releases** 页面发布固件
3. 编译完成后前往 **Releases** 下载 `*-squashfs-sysupgrade.itb` 及 `SHA256SUMS.txt`。

## 使用模式切换参考

- **光猫 + 主路由模式（默认）**：在 **网络 → PON** 填入运营商 LOID/SN 注册上线后，直接用 `pon0`（或带 VLAN 的 `pon0.x`）配置 PPPoE 拨号即可；配合 `momo`（sing-box）、`ZeroTier` 和 `BBR` 全家直出。
  - *提示*：开启 `momo` 透明代理时，如发现被代理流量未经过 sing-box，可在硬件加速/QoS 界面确认代理流量未绕过 nftables（按需调整硬件流表卸载或仅对直连流量卸载）。
- **纯桥接模式**：在 **网络 → Multi-WAN / 端口绑定** 或接口设置中将 `pon0`（或运营商互联网 VLAN `pon0.x`）与指定 LAN 口（如 2.5G `lan1`）桥接，并将管理口 LAN IP 改为不冲突网段（如 `192.168.100.1`）关闭 LAN DHCP 即可；停用 `momo` / `zerotier` 即可作为纯高速透明桥接光猫使用。

## 刷机与安全须知

1. **线路制式**：RTL9617C 激光头仅支持 **10G-EPON（非对称）** 与 **XG-PON**，老旧 GPON 线路无法物理握手。
2. **首次迁移必须备份**：从原厂系统迁移需配合 `lyq1996` 三件套（`rtl9617c-migration-tools`、`rtl9617c-uboot`、`rtl9617c-factory`），**务必完整备份原厂分区**并制作保留 MAC/SN/BOSA 校准参数的 `factory` 卷。
3. **进 U-Boot 恢复页插千兆口**：按住 Reset 进入 `192.168.0.1` 救援页时，网线必须插在 **普通千兆 LAN 口**（不支持 2.5G 口）。
4. **二次升级校验**：
   ```sh
   cat /tmp/sysinfo/board_name
   sysupgrade -T /tmp/*youhua_pt1500_h01_2p5g*sysupgrade.itb
   ```

## 目录结构

```text
.
├── .github/workflows/build-pt1500-h01.yml  # GitHub Actions 云编译 & 自动发布 Release 流水线
├── configs/pt1500-h01.config               # PT1500-H01 编译配置种子
├── files/etc/uci-defaults/                 # 固件内置首次启动脚本（默认切换 Argon 主题）
└── scripts/
    ├── diy-part1.sh                        # feeds update 前置脚本（注入 momo 源）
    └── diy-part2.sh                        # feeds install 后置脚本（更新 rtl9617c 包、同步最新 sing-box 与 Argon、IP/主机名/files）
```
