#!/usr/bin/env python3
"""Monitor upstream repositories and trigger PT1570-H10 CU & PT1500-H01 builds.

Features:
- Watches core RTL9617C repos, Momo, sing-box, Argon, and UniShare paths.
- Skips dispatch if either build workflow is currently queued or in progress.
- Applies a configurable quiet window (debounce) so paired commits across
  rtl9617c-immortalwrt and rtl9617c-packages coalesce into a single build.
- Only updates state after both workflow_dispatch API calls succeed.
- Uses Python 3 standard library only (runs both in GitHub Actions and locally).
"""

import argparse
import datetime
import json
import os
import pathlib
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_TARGET_REPO = "wlyy666/pt1500-h01-immortalwrt"
DEFAULT_TARGET_REF = "main"

WORKFLOWS = [
    ("PT1570-H10 CU", "build-pt1570-h10.yml"),
    ("PT1500-H01", "build-pt1500-h01.yml"),
]

UPSTREAMS = [
    {
        "key": "rtl9617c_immortalwrt",
        "label": "crysister/rtl9617c-immortalwrt (master)",
        "type": "branch",
        "repo": "crysister/rtl9617c-immortalwrt",
        "ref": "master",
    },
    {
        "key": "rtl9617c_packages",
        "label": "crysister/rtl9617c-packages (main)",
        "type": "branch",
        "repo": "crysister/rtl9617c-packages",
        "ref": "main",
    },
    {
        "key": "rtl9617c_toys",
        "label": "crysister/rtl9617c-toys (main)",
        "type": "branch",
        "repo": "crysister/rtl9617c-toys",
        "ref": "main",
    },
    {
        "key": "openwrt_momo",
        "label": "nikkinikki-org/OpenWrt-momo (main)",
        "type": "branch",
        "repo": "nikkinikki-org/OpenWrt-momo",
        "ref": "main",
    },
    {
        "key": "sing_box",
        "label": "SagerNet/sing-box (latest/beta release)",
        "type": "release",
        "repo": "SagerNet/sing-box",
        "include_prerelease": True,
    },
    {
        "key": "luci_theme_argon",
        "label": "jerrykuku/luci-theme-argon (latest release)",
        "type": "release",
        "repo": "jerrykuku/luci-theme-argon",
    },
    {
        "key": "unishare",
        "label": "linkease/nas-packages (unishare)",
        "type": "path_commit",
        "repo": "linkease/nas-packages",
        "ref": "master",
        "path": "network/services/unishare",
    },
    {
        "key": "webdav2",
        "label": "linkease/nas-packages (webdav2)",
        "type": "path_commit",
        "repo": "linkease/nas-packages",
        "ref": "master",
        "path": "network/services/webdav2",
    },
    {
        "key": "luci_app_unishare",
        "label": "linkease/nas-packages-luci (luci-app-unishare)",
        "type": "path_commit",
        "repo": "linkease/nas-packages-luci",
        "ref": "main",
        "path": "luci/luci-app-unishare",
    },
]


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


def github_request(url, token=None, method="GET", payload=None):
    headers = {
        "User-Agent": "rtl9617c-upstream-watcher",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return resp.status, (json.loads(body) if body.strip() else None)
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub API {method} {url} failed ({e.code}): {err_body}") from e


def parse_iso_utc(ts):
    if not ts:
        return None
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    return datetime.datetime.fromisoformat(ts).astimezone(datetime.timezone.utc)


def get_cst_now(now_utc):
    """Return current time in Asia/Shanghai (UTC+8)."""
    try:
        from zoneinfo import ZoneInfo

        return now_utc.astimezone(ZoneInfo("Asia/Shanghai"))
    except Exception:
        return now_utc.astimezone(datetime.timezone(datetime.timedelta(hours=8)))


def is_in_quiet_hours(now_local, window):
    """Check whether now_local falls inside an HH:MM-HH:MM window (e.g. 02:00-09:00)."""
    if not window or "-" not in window:
        return False
    start_s, end_s = window.split("-", 1)
    sh, sm = (int(x) for x in start_s.strip().split(":", 1))
    eh, em = (int(x) for x in end_s.strip().split(":", 1))
    cur_min = now_local.hour * 60 + now_local.minute
    start_min = sh * 60 + sm
    end_min = eh * 60 + em
    if start_min == end_min:
        return False
    if start_min < end_min:
        return start_min <= cur_min < end_min
    return cur_min >= start_min or cur_min < end_min


def fetch_upstream_item(item, token):
    kind = item["type"]
    repo = item["repo"]

    if kind == "branch":
        ref = urllib.parse.quote(item["ref"], safe="")
        _, data = github_request(f"https://api.github.com/repos/{repo}/commits/{ref}", token)
        sha = data["sha"]
        msg = (data["commit"].get("message") or "").splitlines()[0].strip()
        ts = data["commit"]["committer"]["date"]
        return {"id": sha, "short": sha[:8], "timestamp": ts, "summary": msg}

    if kind == "path_commit":
        q = urllib.parse.urlencode({"sha": item["ref"], "path": item["path"], "per_page": 1})
        _, data = github_request(f"https://api.github.com/repos/{repo}/commits?{q}", token)
        if not data:
            raise RuntimeError(f"No commits found for {repo}:{item['path']}")
        c = data[0]
        sha = c["sha"]
        msg = (c["commit"].get("message") or "").splitlines()[0].strip()
        ts = c["commit"]["committer"]["date"]
        return {"id": sha, "short": sha[:8], "timestamp": ts, "summary": msg}

    if kind == "release":
        if item.get("include_prerelease"):
            _, rels = github_request(
                f"https://api.github.com/repos/{repo}/releases?per_page=1", token
            )
            if not rels:
                raise RuntimeError(f"No releases found for {repo}")
            data = rels[0]
        else:
            _, data = github_request(f"https://api.github.com/repos/{repo}/releases/latest", token)
        tag = data["tag_name"]
        ts = data.get("published_at") or data.get("created_at") or ""
        name = (data.get("name") or tag).strip()
        return {"id": tag, "short": tag, "timestamp": ts, "summary": name}

    raise ValueError(f"Unsupported upstream type: {kind}")


def find_active_runs(target_repo, token):
    active = []
    for label, wf_file in WORKFLOWS:
        for status in ("in_progress", "queued"):
            q = urllib.parse.urlencode({"status": status, "per_page": 5})
            url = (
                f"https://api.github.com/repos/{target_repo}/actions/workflows/"
                f"{wf_file}/runs?{q}"
            )
            _, data = github_request(url, token)
            for run in data.get("workflow_runs", []):
                active.append(
                    {
                        "workflow": label,
                        "file": wf_file,
                        "id": run["id"],
                        "status": run["status"],
                        "url": run["html_url"],
                    }
                )
    return active


def dispatch_workflow(target_repo, target_ref, wf_file, inputs, token):
    if not token:
        raise RuntimeError("Missing GITHUB_TOKEN / GH_TOKEN; cannot dispatch workflows.")
    url = (
        f"https://api.github.com/repos/{target_repo}/actions/workflows/"
        f"{wf_file}/dispatches"
    )
    status, _ = github_request(
        url,
        token=token,
        method="POST",
        payload={"ref": target_ref, "inputs": inputs},
    )
    if status != 204:
        raise RuntimeError(f"Unexpected HTTP {status} dispatching {wf_file}")


def set_github_output(name, value):
    out_path = os.environ.get("GITHUB_OUTPUT")
    if out_path:
        with open(out_path, "a", encoding="utf-8") as fh:
            fh.write(f"{name}={value}\n")


def write_step_summary(markdown_text):
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write(markdown_text + "\n")


def build_summary_md(decision, current_items, prev_items, changes):
    lines = [
        "## Upstream Watch Summary",
        "",
        f"- **Decision**: {decision}",
        "",
        "| Upstream | Previous | Latest | Status | Summary |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    changed_keys = {c["key"] for c in changes}
    for spec in UPSTREAMS:
        key = spec["key"]
        cur = current_items[key]
        prev = prev_items.get(key)
        prev_short = f"`{prev['short']}`" if prev else "`(none)`"
        cur_short = f"`{cur['short']}`"
        badge = "UPDATED" if key in changed_keys else "unchanged"
        safe_summary = cur["summary"].replace("|", "\\|")[:80]
        lines.append(f"| {spec['label']} | {prev_short} | {cur_short} | {badge} | {safe_summary} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Watch upstream repos and dispatch firmware builds.")
    parser.add_argument(
        "--state-file",
        required=True,
        help="Path to JSON state file storing the last built upstream SHAs/tags.",
    )
    parser.add_argument(
        "--target-repo",
        default=os.environ.get("GITHUB_REPOSITORY", DEFAULT_TARGET_REPO),
        help="Target GitHub repo (owner/name) containing the build workflows.",
    )
    parser.add_argument(
        "--target-ref",
        default=DEFAULT_TARGET_REF,
        help="Branch/ref to dispatch build workflows against (default: main).",
    )
    parser.add_argument(
        "--enable-iptv",
        default="true",
        choices=("true", "false"),
        help="Value of enable_iptv input passed to build workflows.",
    )
    parser.add_argument(
        "--quiet-minutes",
        type=float,
        default=10.0,
        help="Debounce quiet window in minutes after the newest upstream commit.",
    )
    parser.add_argument(
        "--quiet-hours",
        default="",
        help="Optional Asia/Shanghai HH:MM-HH:MM window to defer auto-builds (e.g. 02:00-09:00).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Check upstreams and print decision without dispatching or writing state.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Dispatch both builds even if upstreams are unchanged or inside quiet window.",
    )
    parser.add_argument(
        "--init-state",
        action="store_true",
        help="Initialize/sync state file to current upstream heads without dispatching builds.",
    )
    args = parser.parse_args()

    token = resolve_token()
    state_path = pathlib.Path(args.state_file)
    prev_state = {}
    if state_path.is_file():
        prev_state = json.loads(state_path.read_text(encoding="utf-8"))
    prev_items = prev_state.get("upstreams", {})

    print(f">>> Checking {len(UPSTREAMS)} upstream sources for {args.target_repo}...")
    current_items = {}
    for spec in UPSTREAMS:
        info = fetch_upstream_item(spec, token)
        current_items[spec["key"]] = info
        print(f"  - {spec['label']}: {info['short']} ({info['timestamp']}) {info['summary']}")

    changes = []
    for spec in UPSTREAMS:
        key = spec["key"]
        prev = prev_items.get(key)
        cur = current_items[key]
        if not prev or prev.get("id") != cur["id"]:
            changes.append(
                {
                    "key": key,
                    "label": spec["label"],
                    "from": prev.get("short") if prev else None,
                    "to": cur["short"],
                    "timestamp": cur["timestamp"],
                    "summary": cur["summary"],
                }
            )

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    new_state_payload = {
        "updated_at": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "upstreams": current_items,
    }

    def save_state(extra=None):
        payload = dict(new_state_payload)
        if extra:
            payload.update(extra)
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    # Case 1: Explicit state initialization only
    if args.init_state:
        if not args.dry_run:
            save_state({"note": "baseline initialized without dispatching builds"})
            set_github_output("state_changed", "true")
        else:
            set_github_output("state_changed", "false")
        set_github_output("dispatched", "false")
        decision = "Initialized upstream baseline (no builds dispatched)."
        print(f">>> {decision}")
        write_step_summary(build_summary_md(decision, current_items, prev_items, changes))
        return 0

    # Case 2: First run with no existing state file (and not --force)
    if not prev_items and not args.force:
        if not args.dry_run:
            save_state({"note": "auto-initialized baseline on first run"})
            set_github_output("state_changed", "true")
        else:
            set_github_output("state_changed", "false")
        set_github_output("dispatched", "false")
        decision = "No prior state found; saved initial upstream baseline without triggering builds."
        print(f">>> {decision}")
        write_step_summary(build_summary_md(decision, current_items, prev_items, changes))
        return 0

    # Case 3: No changes detected
    if not changes and not args.force:
        set_github_output("state_changed", "false")
        set_github_output("dispatched", "false")
        decision = "All monitored upstreams are unchanged; no builds triggered."
        print(f">>> {decision}")
        write_step_summary(build_summary_md(decision, current_items, prev_items, changes))
        return 0

    print(f">>> Detected {len(changes)} upstream update(s):")
    for c in changes:
        print(f"  * {c['label']}: {c['from']} -> {c['to']} ({c['summary']})")

    # Case 4: Defer auto-builds during configured quiet hours (e.g. 02:00-09:00 Asia/Shanghai)
    if not args.force and args.quiet_hours:
        now_local = get_cst_now(now_utc)
        if is_in_quiet_hours(now_local, args.quiet_hours):
            set_github_output("state_changed", "false")
            set_github_output("dispatched", "false")
            decision = (
                f"Deferred: current time {now_local.strftime('%H:%M')} CST is inside quiet hours "
                f"({args.quiet_hours}); pending updates will build after quiet hours end."
            )
            print(f">>> {decision}")
            write_step_summary(build_summary_md(decision, current_items, prev_items, changes))
            return 0

    # Case 5: Check whether any build workflow is already running/queued
    if not args.force:
        active = find_active_runs(args.target_repo, token)
        if active:
            set_github_output("state_changed", "false")
            set_github_output("dispatched", "false")
            details = ", ".join(f"{a['workflow']} #{a['id']} ({a['status']})" for a in active)
            decision = f"Deferred: build already active ({details}); state kept pending for next check."
            print(f">>> {decision}")
            write_step_summary(build_summary_md(decision, current_items, prev_items, changes))
            return 0

    # Case 5: Quiet-window debounce check
    if changes and not args.force and args.quiet_minutes > 0:
        parsed_times = [parse_iso_utc(c["timestamp"]) for c in changes if c.get("timestamp")]
        parsed_times = [t for t in parsed_times if t is not None]
        if parsed_times:
            newest = max(parsed_times)
            age_min = (now_utc - newest).total_seconds() / 60.0
            if 0.0 <= age_min < args.quiet_minutes:
                set_github_output("state_changed", "false")
                set_github_output("dispatched", "false")
                decision = (
                    f"Deferred: newest upstream change is {age_min:.1f} min old "
                    f"(< {args.quiet_minutes:g} min quiet window); waiting for paired commits."
                )
                print(f">>> {decision}")
                write_step_summary(build_summary_md(decision, current_items, prev_items, changes))
                return 0

    dispatch_inputs = {
        "enable_iptv": args.enable_iptv,
        "singbox_version": "prerelease",
        "singbox_with_naive": "false",
        "publish_release": "true",
    }

    # Case 6: Dry run
    if args.dry_run:
        set_github_output("state_changed", "false")
        set_github_output("dispatched", "false")
        decision = (
            "Dry run: would dispatch PT1570-H10 CU & PT1500-H01 builds "
            f"with inputs={json.dumps(dispatch_inputs)}."
        )
        print(f">>> {decision}")
        write_step_summary(build_summary_md(decision, current_items, prev_items, changes))
        return 0

    # Case 7: Dispatch both workflows
    dispatched_names = []
    for label, wf_file in WORKFLOWS:
        print(f">>> Dispatching {label} ({wf_file}) on ref={args.target_ref}...")
        dispatch_workflow(args.target_repo, args.target_ref, wf_file, dispatch_inputs, token)
        dispatched_names.append(label)
        print(f"    OK: {wf_file} dispatched.")

    save_state(
        {
            "last_dispatched_at": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "last_dispatched_workflows": [wf for _, wf in WORKFLOWS],
            "last_changes": changes,
        }
    )
    set_github_output("state_changed", "true")
    set_github_output("dispatched", "true")
    decision = (
        f"Dispatched builds ({', '.join(dispatched_names)}) with enable_iptv={args.enable_iptv} "
        f"for {len(changes)} upstream update(s)."
    )
    print(f">>> {decision}")
    write_step_summary(build_summary_md(decision, current_items, prev_items, changes))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"::error::{exc}", file=sys.stderr)
        sys.exit(1)
