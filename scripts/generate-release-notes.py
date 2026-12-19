#!/usr/bin/env python3
"""Generate GitHub Release notes with automatic update benefits & changelog.

Compares the current build's upstream commits & key package versions against
the most recent previous GitHub Release of the same board, classifies each
change by benefit area and board relevance (PT1570-H10 CU vs PT1500-H01),
and emits a hidden <!-- BUILD_META {...} --> block for exact diffing next time.

Pure Python 3 standard library; network errors degrade gracefully so a build
never fails at Release-notes generation time.
"""

import argparse
import datetime
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_REPO = "pangyuanyang-sketch/pt1500-h01-immortalwrt"

BOARD_CONFIG = {
    "pt1570-h10-cu": {
        "title_tpl": "Youhua PT1570-H10-CU 2.5G (联通版 · Wi-Fi 6 + WFO) — ImmortalWrt (Linux {kernel_ver})",
        "board_desc": "友华 PT1570-H10-CU 2.5G（**仅联通版**，`youhua_pt1570_h10_cu_2p5g`）",
        "tag_prefixes": ("pt1570-h10-cu-", "pt1570-h10-"),
        "has_wifi": True,
        "has_fxs": True,
        "has_storage": True,
        "key_packages": [
            ("Linux 内核", "kernel"),
            ("sing-box", "sing-box"),
            ("Momo", "momo"),
            ("rtw89 无线驱动", "kmod-rtw89"),
            ("WFO 硬件卸载", "rtl9617c-wfo-firmware"),
            ("PON 控制", "rtl9617c-pon-control"),
            ("PON 界面", "luci-app-rtl9617c-pon"),
            ("Multi-WAN", "luci-app-rtl9617c-multiwan"),
            ("QoS v2", "luci-app-rtl9617c-qos-v2"),
            ("IPTV v2", "luci-app-rtl9617c-iptv-v2"),
            ("PE 卸载", "rtl9617c-pe-offload"),
            ("FXS 语音", "luci-app-rtl9617c-fxs"),
            ("首页客户端统计", "luci-app-rtl9617c-client-stats"),
            ("UniShare", "unishare"),
            ("Samba4", "samba4-server"),
            ("WebDAV2", "webdav2"),
        ],
    },
    "pt1500-h01": {
        "title_tpl": "Youhua PT1500-H01 2.5G — ImmortalWrt (Linux {kernel_ver})",
        "board_desc": "友华 PT1500-H01 2.5G（纯有线，`youhua_pt1500_h01_2p5g`）",
        "tag_prefixes": ("pt1500-h01-",),
        "has_wifi": False,
        "has_fxs": False,
        "has_storage": False,
        "key_packages": [
            ("Linux 内核", "kernel"),
            ("sing-box", "sing-box"),
            ("Momo", "momo"),
            ("PON 控制", "rtl9617c-pon-control"),
            ("PON 界面", "luci-app-rtl9617c-pon"),
            ("Multi-WAN", "luci-app-rtl9617c-multiwan"),
            ("QoS v2", "luci-app-rtl9617c-qos-v2"),
            ("IPTV v2", "luci-app-rtl9617c-iptv-v2"),
            ("PE 卸载", "rtl9617c-pe-offload"),
            ("首页客户端统计", "luci-app-rtl9617c-client-stats"),
        ],
    },
}

CATEGORY_META = {
    "critical_fix": ("🔥 稳定性 / 关键故障修复", 1),
    "network_perf": ("🌐 网络转发 / 2.5G 吞吐与硬件卸载", 2),
    "wifi_wfo": ("📶 Wi-Fi 6 / WFO 无线硬件加速", 3),
    "pon_omci": ("🔌 光猫 PON / OMCI 认证与控制", 4),
    "multiwan_bridge": ("🔀 Multi-WAN / 纯桥接与多业务", 5),
    "qos_dpi": ("📊 智能流控 QoS v2 / DPI / 审计", 6),
    "iptv": ("📺 IPTV 硬件组播", 7),
    "fxs": ("☎️ FXS 语音口", 8),
    "proxy": ("🚀 透明代理（sing-box / Momo）", 9),
    "storage": ("💾 USB 存储与 UniShare 文件共享", 10),
    "theme_ui": ("🎨 界面主题与首页挂件", 11),
    "ci_maint": ("🛠️ 构建 / 兼容 / 文档维护", 12),
}


def resolve_token():
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token.strip()
    try:
        out = subprocess.check_output(
            ["gh", "auth", "token"], stderr=subprocess.DEVNULL, text=True, timeout=5
        ).strip()
        return out or None
    except Exception:
        return None


def github_get(url, token=None):
    headers = {
        "User-Agent": "rtl9617c-release-notes",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def git_rev(repo_dir):
    if not repo_dir or not os.path.isdir(repo_dir):
        return ""
    try:
        return subprocess.check_output(
            ["git", "-C", repo_dir, "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        ).strip()
    except Exception:
        return ""


def read_manifest_packages(assets_dir):
    pkgs = {}
    if not assets_dir or not os.path.isdir(assets_dir):
        return pkgs
    for path in sorted(pathlib.Path(assets_dir).glob("*.manifest")):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if " - " in line:
                name, ver = line.split(" - ", 1)
                pkgs[name.strip()] = ver.strip()
        break
    return pkgs


def clean_kernel_version(ver):
    if not ver:
        return ""
    # e.g. "6.18.64~411727...-r1" or "6.18.64-r1" -> "6.18.64"
    m = re.match(r"^([0-9]+\.[0-9]+\.[0-9]+)", ver)
    return m.group(1) if m else ver


def detect_kernel_info(immortalwrt_dir, manifest_pkgs):
    """Return (detailed_kernel_ver, full_kernel_pkg_ver), e.g. ('6.18.64', '6.18.64~hash-r1')."""
    kernel_pkg = manifest_pkgs.get("kernel", "")
    kernel_ver = clean_kernel_version(kernel_pkg) or clean_kernel_version(
        manifest_pkgs.get("kmod-tcp-bbr", "")
    )
    if not kernel_ver and immortalwrt_dir and os.path.isdir(immortalwrt_dir):
        generic_dir = pathlib.Path(immortalwrt_dir) / "target/linux/generic"
        for kfile in sorted(generic_dir.glob("kernel-*"), reverse=True):
            txt = kfile.read_text(encoding="utf-8", errors="replace")
            m = re.search(r"^LINUX_VERSION-([0-9]+\.[0-9]+)\s*=\s*(\.[0-9]+)", txt, re.M)
            if m:
                kernel_ver = f"{m.group(1)}{m.group(2)}"
                break
    return kernel_ver, kernel_pkg


def extract_build_meta(body):
    if not body:
        return None
    m = re.search(r"<!--\s*BUILD_META\s+(\{.*?\})\s*-->", body, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1))
        except Exception:
            pass
    return None


def parse_legacy_release(rel):
    """Best-effort metadata extraction for older releases lacking BUILD_META."""
    body = rel.get("body") or ""
    tag = rel.get("tag_name") or ""
    meta = {"repos": {}, "packages": {}, "versions": {}}

    # Upstream SHA from tag suffix or body
    m_sha = re.search(r"rtl9617c-immortalwrt\)\s*\(`([0-9a-f]{7,40})`\)", body)
    if not m_sha:
        m_sha = re.search(r"-([0-9a-f]{7,8})$", tag)
    if m_sha:
        meta["repos"]["rtl9617c_immortalwrt"] = m_sha.group(1)

    m_sb = re.search(r"sing-box 版本\*\*：`v?([^`\s]+)`", body)
    if m_sb:
        meta["versions"]["sing_box"] = m_sb.group(1)

    m_kv = re.search(r"Linux 内核(?:版本)?\*\*：`([0-9]+\.[0-9]+\.[0-9]+)`", body)
    if m_kv:
        meta["versions"]["kernel"] = m_kv.group(1)

    # Approximate build start timestamp from tag YYYYMMDD-HHMM (Asia/Shanghai -> UTC)
    m_ts = re.search(r"-(\d{8}-\d{4})-", tag)
    if m_ts:
        try:
            dt_cst = datetime.datetime.strptime(m_ts.group(1), "%Y%m%d-%H%M").replace(
                tzinfo=datetime.timezone(datetime.timedelta(hours=8))
            )
            dt_utc = dt_cst.astimezone(datetime.timezone.utc)
            meta["approx_since_utc"] = dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception:
            pass
    if "approx_since_utc" not in meta and rel.get("published_at"):
        meta["approx_since_utc"] = rel["published_at"]

    return meta


def find_previous_release(target_repo, board_cfg, current_tag, token):
    releases = github_get(
        f"https://api.github.com/repos/{target_repo}/releases?per_page=30", token
    )
    prefixes = board_cfg["tag_prefixes"]
    for rel in releases:
        if rel.get("draft"):
            continue
        tag = rel.get("tag_name") or ""
        if current_tag and tag == current_tag:
            continue
        if any(tag.startswith(p) for p in prefixes):
            return rel
    return None


def fetch_commits_between(repo, prev_sha, curr_sha, since_utc, token, max_commits=25):
    """Fetch commits in repo between prev_sha..curr_sha, or since_utc..curr_sha."""
    if not curr_sha:
        return [], ""

    if prev_sha:
        if prev_sha == curr_sha or curr_sha.startswith(prev_sha) or prev_sha.startswith(curr_sha):
            return [], ""
        url = f"https://api.github.com/repos/{repo}/compare/{prev_sha}...{curr_sha}"
        data = github_get(url, token)
        commits = data.get("commits", [])
        compare_url = data.get("html_url") or f"https://github.com/{repo}/compare/{prev_sha[:8]}...{curr_sha[:8]}"
        return commits[-max_commits:], compare_url

    if since_utc:
        q = urllib.parse.urlencode({"sha": curr_sha, "since": since_utc, "per_page": max_commits})
        commits = github_get(f"https://api.github.com/repos/{repo}/commits?{q}", token)
        # GitHub returns newest first; reverse to chronological order
        commits = list(reversed(commits))
        return commits, f"https://github.com/{repo}/commits/{curr_sha[:8]}"

    return [], ""


def extract_highlights_from_body(msg):
    """Extract concise verified metrics or fix hints from commit body."""
    lines = [ln.strip() for ln in msg.splitlines()[1:]]
    highlights = []
    in_verified = False
    for ln in lines:
        if not ln:
            if in_verified and highlights:
                break
            continue
        low = ln.lower()
        if low.startswith("verified on") or low.startswith("verified with"):
            in_verified = True
            continue
        if in_verified and ln.startswith("- "):
            highlights.append(ln[2:].strip())
            if len(highlights) >= 2:
                break
        elif low.startswith("fixes:") or low.startswith("fixes #"):
            highlights.append(ln)
    return highlights


def classify_commit(repo_key, subject, body, board_cfg):
    """Classify commit into (category_key, affects_this_board, benefit_hint)."""
    text = f"{subject}\n{body}".lower()
    sub_low = subject.lower()

    # Own repo workflow/watcher commits are maintenance unless config/script changes firmware packages
    if repo_key == "self":
        if any(k in sub_low for k in ("watch", "cron", "readme", "release note", "changelog", "rust/host", "ct variant")):
            return "ci_maint", False, "仓库自动化/构建脚本维护（不影响固件运行体验）"
        return "ci_maint", True, "本仓库固件配置或定制脚本调整"

    # Pure CI / docs / toolchain / build-only packaging commits
    if sub_low.startswith(("ci:", "docs:", "test:")):
        return "ci_maint", False, "上游 CI / 文档维护（对已刷机运行无影响）"
    if any(k in sub_low for k in ("ci-llvm", "rust/host", "cargo_home")):
        return "ci_maint", False, "上游编译工具链/打包依赖维护（不影响固件运行体验）"
    if sub_low.startswith("feeds: bump") and not any(k in sub_low for k in ("kernel", "security", "cve", "fix")):
        return "ci_maint", False, "上游软件源引用同步（常规维护）"
    if "openwrt" in sub_low and "compat" in sub_low and "vendor rtp2httpd" in sub_low:
        return "ci_maint", True, "同步套件小版本（IPTV v2 / Multi-WAN / QoS v2 / PON Control）及兼容修复"

    # pon-bridge is not selected in our configs (we use multiwan)
    if "pon-bridge" in sub_low:
        return "multiwan_bridge", False, "新增独立纯桥接插件（当前固件使用全功能 Multi-WAN，未内置此项）"

    # Unrelated device-only commits
    if any(dev in sub_low for dev in ("tyfza1", "tyfca1", "pt1500-h10", "h10_ct", "pt1570_h10_ct")) and not any(
        k in sub_low for k in ("ni:", "wfo", "rtw89", "pon", "qos", "multiwan", "iptv", "pe:")
    ):
        return "ci_maint", False, "仅针对其他机型（不影响当前设备）"

    # Critical stability fixes (freeze / crash / lockup / panic / WDT)
    is_critical = any(
        k in text
        for k in (
            "hard freeze",
            "hard lockup",
            "kernel panic",
            "wdt reset",
            "crash",
            "deadlock",
            "oom",
            "use-after-free",
            "null pointer",
        )
    )

    # Determine domain
    if any(k in sub_low for k in ("wfo", "rtw89", "mac80211", "wi-fi", "wifi", "wds")):
        cat = "critical_fix" if is_critical else "wifi_wfo"
        affects = board_cfg["has_wifi"]
        if is_critical:
            hint = "修复无线高负载/上传场景关键稳定性问题" if affects else "无线/WFO 稳定性修复（纯有线机型无影响）"
        else:
            hint = "优化双频 Wi-Fi 6 / WFO 硬件加速稳定性或吞吐" if affects else "针对 Wi-Fi / WFO 机型（纯有线机型无影响）"
        return cat, affects, hint

    if any(k in sub_low for k in ("ni:", "tso", "deepq", "ace_rx", "ace_tx", "ace_coherent", "checksum", "csum", "gphy", "2.5g", "l3qm", "xge")):
        if is_critical:
            # e.g. ace_coherent Wi-Fi upload hard freeze affects Wi-Fi boards critically and keeps 2.5G fast
            affects = True
            hint = (
                "修复 Wi-Fi 上传硬死机并保持 2.5G 满速吞吐"
                if board_cfg["has_wifi"] and "wi-fi" in text
                else "修复底层网卡关键稳定性问题并优化 2.5G 转发"
            )
            return "critical_fix", affects, hint
        return "network_perf", True, "优化 2.5G / 网卡硬件卸载与转发吞吐、降低 CPU 占用"

    if any(k in sub_low for k in ("fxs", "le964")):
        return "fxs", board_cfg["has_fxs"], (
            "优化原生 ARM64 FXS 电话口驱动与界面" if board_cfg["has_fxs"] else "针对带 FXS 电话口机型（纯有线无语音口机型无影响）"
        )

    if any(k in sub_low for k in ("multiwan", "mwan")):
        return "multiwan_bridge", True, "优化 Multi-WAN 多业务、纯桥接硬件卸载与界面体验"

    if any(k in sub_low for k in ("qos", "dpi", "audit")):
        return "qos_dpi", True, "增强硬件 QoS v2、DPI 识别与流量审计能力"

    if any(k in sub_low for k in ("iptv", "mcast", "rtp2httpd", "msd_lite")):
        return "iptv", True, "优化 IPTV 硬件组播转单播与兼容配置"

    if any(k in sub_low for k in ("pon-control", "pon:", "omci", "epon", "gpon")):
        return "pon_omci", True, "增强 10G-EPON / XG-PON 认证兼容与光猫控制"

    if any(k in sub_low for k in ("pe-offload", "rtl9617c-pe", "taroko")):
        return "network_perf", True, "优化双核 Taroko PE 硬件卸载"

    if any(k in sub_low for k in ("client-stats", "status-temp")):
        return "theme_ui", True, "优化首页温度 / 客户端硬件加速统计挂件"

    if repo_key == "openwrt_momo":
        return "proxy", True, "更新 Momo 透明代理前端与路由规则修复"

    if any(k in sub_low for k in ("unishare", "webdav2", "samba")):
        return "storage", board_cfg["has_storage"], (
            "更新 UniShare / WebDAV 文件共享体验" if board_cfg["has_storage"] else "针对带 USB 共享机型（本机型未内置）"
        )

    if is_critical:
        return "critical_fix", True, "关键稳定性与故障修复"

    return "network_perf", True, "上游常规功能更新或问题修复"


def format_version_changes(prev_pkgs, curr_pkgs, board_cfg):
    rows = []
    for label, pkg_name in board_cfg["key_packages"]:
        curr_v = curr_pkgs.get(pkg_name)
        prev_v = prev_pkgs.get(pkg_name)
        if pkg_name in ("kernel", "kmod-tcp-bbr"):
            curr_v = clean_kernel_version(curr_v)
            prev_v = clean_kernel_version(prev_v)
        if not curr_v:
            continue
        if prev_v and prev_v != curr_v:
            rows.append((label, pkg_name, prev_v, curr_v, "升级"))
        elif not prev_v and prev_pkgs:
            rows.append((label, pkg_name, "—", curr_v, "新增"))
    return rows


def generate_changelog_section(
    board_key,
    board_cfg,
    target_repo,
    current_tag,
    curr_meta,
    token,
):
    prev_rel = find_previous_release(target_repo, board_cfg, current_tag, token)
    if not prev_rel:
        return (
            "### 🚀 本次更新收益\n\n"
            "- 首次发布该机型固件，已集成当前最新上游代码与完整功能套件。\n"
        )

    prev_tag = prev_rel.get("tag_name") or "上一版"
    prev_url = prev_rel.get("html_url") or ""
    prev_meta = extract_build_meta(prev_rel.get("body"))
    is_legacy_prev = False
    if not prev_meta:
        prev_meta = parse_legacy_release(prev_rel)
        is_legacy_prev = True

    prev_repos = prev_meta.get("repos", {})
    prev_vers = prev_meta.get("versions", {})
    prev_pkgs = prev_meta.get("packages", {})
    since_utc = prev_meta.get("approx_since_utc") if is_legacy_prev else None

    watched_repos = [
        ("rtl9617c_immortalwrt", "crysister/rtl9617c-immortalwrt", "上游主线"),
        ("rtl9617c_packages", "crysister/rtl9617c-packages", "RTL9617C 套件"),
        ("rtl9617c_toys", "crysister/rtl9617c-toys", "首页挂件源"),
        ("openwrt_momo", "nikkinikki-org/OpenWrt-momo", "Momo 代理"),
        ("self", target_repo, "本编译仓库"),
    ]

    repo_diffs = []
    classified_items = []

    for rkey, rslug, rname in watched_repos:
        curr_sha = curr_meta["repos"].get(rkey, "")
        prev_sha = prev_repos.get(rkey, "")
        if not curr_sha:
            continue
        try:
            commits, cmp_url = fetch_commits_between(
                rslug, prev_sha, curr_sha, since_utc, token
            )
        except Exception as exc:
            print(f"::warning::Failed to fetch commits for {rslug}: {exc}", file=sys.stderr)
            continue

        if commits:
            repo_diffs.append((rkey, rslug, rname, prev_sha, curr_sha, cmp_url, commits))
            for c in commits:
                msg = c.get("commit", {}).get("message", "")
                subject = msg.splitlines()[0].strip() if msg else ""
                sha8 = c.get("sha", "")[:8]
                html_url = c.get("html_url") or f"https://github.com/{rslug}/commit/{sha8}"
                cat, affects, hint = classify_commit(rkey, subject, msg, board_cfg)
                highlights = extract_highlights_from_body(msg)
                classified_items.append(
                    {
                        "repo_key": rkey,
                        "repo_name": rname,
                        "repo_slug": rslug,
                        "sha": sha8,
                        "url": html_url,
                        "subject": subject,
                        "category": cat,
                        "affects": affects,
                        "hint": hint,
                        "highlights": highlights,
                    }
                )

    # Check Linux kernel / sing-box version bumps
    curr_kv = curr_meta["versions"].get("kernel", "")
    prev_kv = prev_vers.get("kernel", "")
    if curr_kv and prev_kv and curr_kv != prev_kv:
        classified_items.append(
            {
                "repo_key": "kernel",
                "repo_name": "Linux 内核",
                "repo_slug": "crysister/rtl9617c-immortalwrt",
                "sha": f"v{curr_kv}",
                "url": f"https://github.com/crysister/rtl9617c-immortalwrt/commit/{curr_meta['repos'].get('rtl9617c_immortalwrt', '')[:8]}",
                "subject": f"Linux 内核升级：`{prev_kv}` → `{curr_kv}`",
                "category": "network_perf",
                "affects": True,
                "hint": "同步上游最新稳定版 Linux 内核安全修复与驱动改进",
                "highlights": [],
            }
        )

    curr_sb = curr_meta["versions"].get("sing_box", "")
    prev_sb = prev_vers.get("sing_box", "")
    if curr_sb and prev_sb and curr_sb != prev_sb:
        classified_items.append(
            {
                "repo_key": "sing_box",
                "repo_name": "SagerNet/sing-box",
                "repo_slug": "SagerNet/sing-box",
                "sha": f"v{curr_sb}",
                "url": f"https://github.com/SagerNet/sing-box/releases/tag/v{curr_sb}",
                "subject": f"sing-box 核心升级：`v{prev_sb}` → `v{curr_sb}`",
                "category": "proxy",
                "affects": True,
                "hint": "透明代理核心升级至原作者最新正式版（完整 full 协议支持）",
                "highlights": [],
            }
        )

    # Package manifest diff
    pkg_changes = format_version_changes(prev_pkgs, curr_meta["packages"], board_cfg)

    affecting = [it for it in classified_items if it["affects"]]
    non_affecting = [it for it in classified_items if not it["affects"]]

    # Determine upgrade recommendation banner
    if any(it["category"] == "critical_fix" for it in affecting):
        rec = "**🔥 强烈建议升级** — 本版包含影响本机型的关键稳定性/故障修复。"
    elif any(it["category"] != "ci_maint" for it in affecting) or pkg_changes:
        rec = "**✨ 推荐升级** — 本版包含面向本机型的性能、功能或核心组件升级。"
    elif affecting or non_affecting:
        rec = "**ℹ️ 可选升级** — 本轮变更主要面向其他机型或构建维护，若现版运行稳定可暂不刷机。"
    else:
        rec = "**🔄 同源码重编** — 相比上一版上游提交无新增变化（配置微调或手动重编）。"

    prev_ref_md = f"[{prev_tag}]({prev_url})" if prev_url else f"`{prev_tag}`"
    lines = [
        f"### 🚀 本次更新收益（对比上一版 {prev_ref_md}）",
        "",
        f"> **升级建议**：{rec}",
        "",
    ]

    if affecting:
        # Group affecting items by category priority
        grouped = {}
        for it in affecting:
            grouped.setdefault(it["category"], []).append(it)

        sorted_cats = sorted(grouped.keys(), key=lambda c: CATEGORY_META.get(c, ("", 99))[1])
        lines.append("#### 对本机型生效的核心更新")
        for cat in sorted_cats:
            cat_title = CATEGORY_META.get(cat, (cat, 99))[0]
            lines.append(f"- **{cat_title}**")
            for it in grouped[cat]:
                lines.append(
                    f"  - [{it['sha']}]({it['url']})（{it['repo_name']}）：{it['subject']}  \n"
                    f"    *收益*：{it['hint']}"
                )
                for hl in it["highlights"]:
                    lines.append(f"    - 实测/说明：{hl}")
        lines.append("")

    if pkg_changes:
        lines.extend(
            [
                "#### 关键组件版本变化",
                "| 组件 | 包名 | 上一版 | 本次版本 | 变更 |",
                "| :--- | :--- | :--- | :--- | :--- |",
            ]
        )
        for label, pkg_name, old_v, new_v, kind in pkg_changes:
            lines.append(f"| {label} | `{pkg_name}` | `{old_v}` | `{new_v}` | {kind} |")
        lines.append("")

    if non_affecting:
        lines.append("#### 其他变动（对本机型运行无直接影响）")
        for it in non_affecting:
            lines.append(
                f"- [{it['sha']}]({it['url']})（{it['repo_name']}）：{it['subject']} — *{it['hint']}*"
            )
        lines.append("")

    if repo_diffs:
        lines.append("<details>")
        lines.append("<summary>📋 查看各上游仓库完整对比链接与提交记录</summary>")
        lines.append("")
        for _rkey, rslug, rname, prev_sha, curr_sha, cmp_url, commits in repo_diffs:
            range_lbl = f"`{prev_sha[:8]}...{curr_sha[:8]}`" if prev_sha else f"`{curr_sha[:8]}`"
            lines.append(f"- **{rname}** (`{rslug}`)：[{range_lbl}]({cmp_url})（共 {len(commits)} 条提交）")
            for c in commits:
                sha8 = c.get("sha", "")[:8]
                sub = (c.get("commit", {}).get("message") or "").splitlines()[0].strip()
                curl = c.get("html_url") or f"https://github.com/{rslug}/commit/{sha8}"
                lines.append(f"  - [`{sha8}`]({curl}) {sub}")
        lines.append("")
        lines.append("</details>")
        lines.append("")

    return "\n".join(lines)


def build_static_sections(board_key):
    if board_key == "pt1570-h10-cu":
        return """### 内置核心功能
- **双频 Wi-Fi 6 + 开源 WFO 硬件卸载**：`kmod-rtw89-8852ce`（5 GHz）+ `kmod-rtw89-8192xbe`（2.4 GHz）+ `wpad-mbedtls`（WPA2/WPA3）+ `kmod-rtl9617c-wfo` + 全源码构建 `pe-radio.bin`（PE0 上行 RX / PE1 下行 TX 双核无线硬件加速）
- **RTL9617C 光猫 & 语音口 & 硬件加速**：`rtl9617c-pon-control` + `luci-app-rtl9617c-pon`（10G-EPON / XG-PON、DDMI 光功率、CPU 调频）、`rtl9617c-pe-offload` + `luci-app-rtl9617c-pe`（PE/WFO 模式切换与监控看板）、`luci-app-rtl9617c-fxs`（原生 ARM64 电话口，零 PE 占用）、`luci-app-rtl9617c-qos-v2`（硬件流控 + 首包 DPI）、`luci-app-rtl9617c-multiwan`（多业务/桥接与拨号混合绑定）、首页温度与客户端硬件统计挂件
- **透明代理**：`momo` + `luci-app-momo` + `sing-box`（fw4 nftables TPROXY / TUN 全内核模块）
- **异地组网**：`zerotier` + `luci-app-zerotier`
- **拥塞控制**：`kmod-tcp-bbr`（开机自动启用 BBR）
- **USB 硬盘自动挂载与统一文件共享**：`automount` + `block-mount` + `ntfs3-mount`（NTFS3/exFAT/ext4/vfat + 中文编码）、`luci-app-unishare`（图形化用户管理 + Samba4 + WebDAV2）、`luci-app-hd-idle` 硬盘休眠
- **界面与工具**：`luci-theme-argon`（内置设置，默认关在线壁纸）、`default-settings-chn`、`luci-app-watchcat`、`luci-app-autoreboot`、`luci-app-ttyd`（含 1.7.7/lws 5.1 修复补丁）、`luci-app-upnp`、`ethtool-full`、`iperf3`、`openssh-sftp-server`

### 产物文件说明（⚠️ 仅限联通版 CU！）
- `*-youhua_pt1570_h10_cu_2p5g-squashfs-sysupgrade.itb`：**联通版（CU）** 正式固件（**切勿刷入电信版 CT 硬件，否则会因空焊侧边按键 GPIO 低电平导致每次开机掉进 Failsafe 模式！**）
- `*-youhua_pt1570_h10_cu_2p5g-initramfs-recovery.itb`：联通版 RAM 启动救援镜像（U-Boot TFTP `bootm` 救砖用）
- `SHA256SUMS.txt` / `diffconfig.seed` / `config.buildinfo`：校验值与本次编译配置快照

### 刷机与升级前校验提醒
1. 首次从原厂迁移务必用 `rtl9617c-migration-tools` 完整备份原厂分区并固化 `factory` 校准卷（包含 5G/2.4G Wi-Fi 射频校准数据 `wifi_cal_5g`/`wifi_cal_2g` 与 BOSA 光学校准，**丢失校准会导致无线信号严重异常！**）。
2. 进 U-Boot 恢复页时网线需插在 **普通千兆 LAN 口**。
3. 已刷入开源固件后在线升级，先核对当前板型应为 `youhua,pt1570-h10-cu-2p5g` 再做预检：
   ```sh
   cat /tmp/sysinfo/board_name
   sysupgrade -T /tmp/*youhua_pt1570_h10_cu_2p5g*sysupgrade.itb
   ```"""

    return """### 内置核心功能
- **RTL9617C 光猫 & 硬件加速**：`rtl9617c-pon-control` + `luci-app-rtl9617c-pon`（10G-EPON / XG-PON、DDMI 光功率、CPU 调频）、`rtl9617c-pe-offload` + `luci-app-rtl9617c-pe`（双核 MIPS PE 硬件卸载）、`luci-app-rtl9617c-qos-v2`（硬件流控 + 首包 DPI）、`luci-app-rtl9617c-multiwan`（多业务/桥接与拨号混合绑定）、首页温度与客户端硬件统计挂件
- **透明代理**：`momo` + `luci-app-momo` + `sing-box`（fw4 nftables TPROXY / TUN 全内核模块）
- **异地组网**：`zerotier` + `luci-app-zerotier`
- **拥塞控制**：`kmod-tcp-bbr`（开机自动启用 BBR）
- **界面与工具**：`luci-theme-argon`（内置设置，默认关在线壁纸）、`default-settings-chn`、`luci-app-watchcat`、`luci-app-autoreboot`、`luci-app-ttyd`（含 1.7.7/lws 5.1 修复补丁）、`luci-app-upnp`、`ethtool-full`、`iperf3`、`openssh-sftp-server`

### 产物文件说明
- `*-squashfs-sysupgrade.itb`：生产系统固件（U-Boot 刷机或 OpenWrt 后台 `sysupgrade` 升级使用）
- `*-initramfs-recovery.itb`：RAM 启动救援镜像（U-Boot TFTP `bootm` 救砖用）
- `SHA256SUMS.txt`：固件 SHA256 校验值
- `diffconfig.seed` / `config.buildinfo`：本次编译完整配置快照

### 刷机与升级前校验提醒
1. 仅限 **友华 PT1500-H01 2.5G**（`youhua,pt1500-h01-2p5g`），请勿与 H10 混刷。
2. 首次从原厂迁移前务必用 `rtl9617c-migration-tools` 完整备份原厂分区并固化 `factory` 校准卷；进 U-Boot 恢复页时网线需插在 **普通千兆 LAN 口**。
3. 已刷入开源固件后在线升级，建议先在 SSH 执行校验：
   ```sh
   cat /tmp/sysinfo/board_name
   sysupgrade -T /tmp/*youhua_pt1500_h01_2p5g*sysupgrade.itb
   ```"""


def main():
    parser = argparse.ArgumentParser(description="Generate Release notes with update benefits.")
    parser.add_argument("--board", required=True, choices=tuple(BOARD_CONFIG.keys()))
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", DEFAULT_REPO))
    parser.add_argument("--immortalwrt-dir", default="immortalwrt")
    parser.add_argument("--assets-dir", default="release_assets")
    parser.add_argument("--current-tag", default="")
    parser.add_argument("--output", required=True)
    # Optional overrides for local dry-run testing
    parser.add_argument("--immortalwrt-sha", default=os.environ.get("UPSTREAM_FULL_SHA", ""))
    parser.add_argument("--packages-sha", default=os.environ.get("FEED_RTL9617C_SHA", ""))
    parser.add_argument("--toys-sha", default=os.environ.get("FEED_RTL9617C_TOYS_SHA", ""))
    parser.add_argument("--momo-sha", default=os.environ.get("FEED_MOMO_SHA", ""))
    parser.add_argument("--self-sha", default=os.environ.get("GITHUB_SHA", ""))
    args = parser.parse_args()

    board_cfg = BOARD_CONFIG[args.board]
    token = resolve_token()

    imm_sha = args.immortalwrt_sha or git_rev(args.immortalwrt_dir)
    pkg_sha = args.packages_sha or git_rev(os.path.join(args.immortalwrt_dir, "feeds/rtl9617c"))
    toys_sha = args.toys_sha or git_rev(os.path.join(args.immortalwrt_dir, "feeds/rtl9617c_toys"))
    momo_sha = args.momo_sha or git_rev(os.path.join(args.immortalwrt_dir, "feeds/momo"))
    self_sha = args.self_sha or git_rev(".")

    manifest_pkgs = read_manifest_packages(args.assets_dir)
    tracked_pkgs = {}
    for _, pname in board_cfg["key_packages"]:
        if pname in manifest_pkgs:
            tracked_pkgs[pname] = manifest_pkgs[pname]

    build_date = os.environ.get("BUILD_DATE", datetime.datetime.now().strftime("%Y%m%d-%H%M"))
    upstream_short = os.environ.get("UPSTREAM_SHA") or imm_sha[:8]
    upstream_msg = os.environ.get("UPSTREAM_COMMIT_MSG", "")
    upstream_date = os.environ.get("UPSTREAM_COMMIT_DATE", "")
    lan_ip = os.environ.get("LAN_IP", "192.168.1.1")
    hostname = os.environ.get(
        "HOSTNAME", "PT1570-H10" if args.board == "pt1570-h10-cu" else "PT1500-H01"
    )
    singbox_ver = os.environ.get("SINGBOX_RESOLVED_VERSION") or (
        manifest_pkgs.get("sing-box", "").split("-", 1)[0] or "unknown"
    )
    singbox_naive = os.environ.get("SINGBOX_WITH_NAIVE", "false")
    enable_iptv = os.environ.get("ENABLE_IPTV", "false")
    kernel_ver, kernel_pkg = detect_kernel_info(args.immortalwrt_dir, manifest_pkgs)
    kernel_display = kernel_ver or "6.18"

    if kernel_ver and os.environ.get("GITHUB_ENV"):
        with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as fh:
            fh.write(f"KERNEL_VERSION={kernel_ver}\n")

    curr_meta = {
        "board": args.board,
        "build_date": build_date,
        "repos": {
            "rtl9617c_immortalwrt": imm_sha,
            "rtl9617c_packages": pkg_sha,
            "rtl9617c_toys": toys_sha,
            "openwrt_momo": momo_sha,
            "self": self_sha,
        },
        "versions": {
            "kernel": kernel_ver,
            "kernel_pkg": kernel_pkg,
            "sing_box": singbox_ver,
        },
        "packages": tracked_pkgs,
    }

    try:
        changelog_md = generate_changelog_section(
            args.board, board_cfg, args.repo, args.current_tag, curr_meta, token
        )
    except Exception as exc:
        print(f"::warning::Release changelog generation failed (continuing safely): {exc}", file=sys.stderr)
        changelog_md = (
            "### 🚀 本次更新收益\n\n"
            "- （本次生成更新对比时 GitHub API 暂不可用，请直接查看上方上游提交记录。）\n"
        )

    sha_file = pathlib.Path(args.assets_dir) / "SHA256SUMS.txt"
    sha_text = (
        sha_file.read_text(encoding="utf-8", errors="replace").strip()
        if sha_file.is_file()
        else "(SHA256SUMS.txt unavailable)"
    )

    if kernel_pkg:
        kernel_line = f"- **Linux 内核版本**：`{kernel_display}`（`kernel {kernel_pkg}`）\n"
    else:
        kernel_line = f"- **Linux 内核版本**：`{kernel_display}`\n"

    title_line = board_cfg["title_tpl"].format(kernel_ver=kernel_display)
    header = (
        f"## {title_line}\n\n"
        f"- **构建时间**：`{build_date}` (Asia/Shanghai)\n"
        f"- **目标机型**：{board_cfg['board_desc']}\n"
        f"{kernel_line}"
        f"- **上游源码**：[crysister/rtl9617c-immortalwrt](https://github.com/crysister/rtl9617c-immortalwrt) (`{upstream_short}`)\n"
        f"- **上游最新提交**：{upstream_msg} (`{upstream_date}`)\n"
        f"- **默认管理地址**：`http://{lan_ip}`（用户名 `root`，初始无密码，默认中文界面）\n"
        f"- **默认主机名**：`{hostname}`\n"
        f"- **sing-box 版本**：`v{singbox_ver}` (`full`, NaiveProxy/libcronet=`{singbox_naive}`)\n"
        f"- **IPTV v2 套件**：`{enable_iptv}`\n\n"
    )

    static_body = build_static_sections(args.board)
    meta_json = json.dumps(curr_meta, ensure_ascii=False, separators=(",", ":"))

    full_md = (
        f"{header}"
        f"{changelog_md}\n"
        f"{static_body}\n\n"
        f"### SHA256 校验值\n"
        f"```text\n"
        f"{sha_text}\n"
        f"```\n\n"
        f"<!-- BUILD_META {meta_json} -->\n"
    )

    out_path = pathlib.Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(full_md, encoding="utf-8")
    print(f">>> Generated Release notes at {out_path} ({len(full_md)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
