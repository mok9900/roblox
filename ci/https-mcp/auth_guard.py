"""Pre-login overlap lock, consecutive-failure cooldown guard, and resume validation.

Runs BEFORE Gmail preflight, Studio installation, or any Roblox credential input
on GitHub-hosted Windows runners. Prevents duplicate logins across all
authenticated Studio workflows and blocks rapid retry loops that can trigger
Roblox security challenges.

Never logs secrets, tokens, emails, or raw workflow payloads.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

REPO = "mok9900/roblox"
AUTH_WORKFLOWS = (
    "roblox-workers-relay-dev.yml",
    "roblox-workers-relay-live.yml",
    "roblox-studio-hosted-mcp.yml",
)
ACTIVE_STATUSES = frozenset(("in_progress", "queued", "waiting", "requested", "pending"))
RUN_ID_RE = re.compile(r"^[1-9][0-9]{0,19}$")
DEFAULT_WINDOW_MINUTES = 60
DEFAULT_MAX_CONSECUTIVE_FAILURES = 2


def parse_iso_utc(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def validate_resume_run_id(value):
    raw = str(value or "").strip()
    if not raw:
        return ""
    if not RUN_ID_RE.fullmatch(raw):
        raise ValueError("invalid resume_from_run_id")
    return raw


def evaluate_overlap(runs, *, current_run_id, current_workflow="roblox-workers-relay-dev.yml", hop=0, session_id=""):
    """Block overlapping runs across all authenticated Studio workflows.

    Exception: a legitimate bounded rolling handoff (hop > 0 with non-empty
    session_id) may overlap with at most ONE active predecessor run of
    roblox-workers-relay-dev.yml.
    """
    current_id = str(current_run_id or "")
    active = []
    for run in runs:
        if not isinstance(run, dict):
            continue
        rid = str(run.get("id", ""))
        if rid and rid == current_id:
            continue
        if str(run.get("status", "")).lower() in ACTIVE_STATUSES:
            active.append({
                "id": rid,
                "workflow": str(run.get("workflow", "")),
                "status": str(run.get("status", "")).lower(),
            })

    if not active:
        return {"blocked": False, "active_count": 0, "active": []}

    is_valid_handoff = (
        hop > 0
        and bool(str(session_id or "").strip())
        and current_workflow == "roblox-workers-relay-dev.yml"
        and len(active) == 1
        and active[0]["workflow"] == "roblox-workers-relay-dev.yml"
    )
    if is_valid_handoff:
        return {"blocked": False, "active_count": 1, "active": active, "handoff_overlap_allowed": True}

    return {"blocked": True, "active_count": len(active), "active": active}


def evaluate_cooldown(
    runs,
    *,
    now_utc,
    current_run_id,
    window_minutes=DEFAULT_WINDOW_MINUTES,
    max_consecutive_failures=DEFAULT_MAX_CONSECUTIVE_FAILURES,
    override_cooldown=False,
):
    """Block rapid consecutive failed auth runs within window_minutes."""
    current_id = str(current_run_id or "")
    completed = []
    for run in runs:
        if not isinstance(run, dict):
            continue
        rid = str(run.get("id", ""))
        if rid and rid == current_id:
            continue
        if str(run.get("status", "")).lower() != "completed":
            continue
        ts = parse_iso_utc(run.get("created_at"))
        if ts is None:
            continue
        completed.append((ts, str(run.get("conclusion", "")).lower(), rid))

    completed.sort(key=lambda item: item[0], reverse=True)
    window_seconds = max(1, int(window_minutes)) * 60

    consecutive_failures = 0
    oldest_in_streak = None
    for ts, conclusion, _rid in completed:
        age_seconds = (now_utc - ts).total_seconds()
        if age_seconds < 0:
            age_seconds = 0
        if age_seconds > window_seconds:
            break
        if conclusion == "success":
            break
        if conclusion == "failure":
            consecutive_failures += 1
            oldest_in_streak = ts
        # Neutral/cancelled/skipped runs do not increment failure count and do not reset a failure streak.

    retry_after_minutes = 0
    if consecutive_failures >= max_consecutive_failures and oldest_in_streak is not None:
        remaining = window_seconds - max(0.0, (now_utc - oldest_in_streak).total_seconds())
        retry_after_minutes = max(1, int((remaining + 59) // 60))

    would_block = consecutive_failures >= max_consecutive_failures
    return {
        "blocked": bool(would_block and not override_cooldown),
        "would_block": bool(would_block),
        "override_used": bool(would_block and override_cooldown),
        "consecutive_failures": consecutive_failures,
        "window_minutes": int(window_minutes),
        "max_consecutive_failures": int(max_consecutive_failures),
        "retry_after_minutes": retry_after_minutes,
    }


def build_resume_summary(
    *,
    reason,
    current_run_id,
    windows_runner="windows-2022",
    dev_hours="0",
    smoke_universe="",
    smoke_place="",
    retry_after_minutes=0,
):
    """Build privacy-safe Markdown summary showing exact parameters to resume later."""
    lines = [
        "### Pre-Login Auth Guard Triggered (No Roblox Login Attempted)",
        f"- **Reason:** `{reason}`",
        f"- **Blocked Run ID:** `{current_run_id}`",
    ]
    if retry_after_minutes > 0:
        lines.append(f"- **Recommended Wait:** ~{retry_after_minutes} minute(s) before next attempt")
    lines.extend([
        "- **Safe Resume Inputs (`roblox-workers-relay-dev.yml`):**",
        f"  - `windows_runner`: `{windows_runner}`",
        f"  - `dev_hours`: `{dev_hours}`",
        f"  - `dev_allow_local_edits`: `false`",
        f"  - `dev_smoke_universe`: `{smoke_universe}`",
        f"  - `dev_smoke_place`: `{smoke_place}`",
        f"  - `resume_from_run_id`: `{current_run_id}`",
    ])
    return "\n".join(lines) + "\n"


def fetch_workflow_runs(repo, token, workflows=AUTH_WORKFLOWS, per_page=15, opener=urllib.request.urlopen):
    """Fetch minimal run metadata across all authenticated Studio workflows."""
    collected = []
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "roblox-ci-auth-guard/1.0",
    }
    for wf in workflows:
        url = f"https://api.github.com/repos/{repo}/actions/workflows/{wf}/runs?per_page={int(per_page)}"
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with opener(req, timeout=15) as resp:
                data = json.load(resp)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                continue
            raise RuntimeError(f"AUTH_GUARD_GITHUB_API_HTTP_{exc.code}") from None
        except (urllib.error.URLError, TimeoutError, ValueError):
            raise RuntimeError("AUTH_GUARD_GITHUB_API_UNAVAILABLE") from None

        for r in data.get("workflow_runs") or []:
            if not isinstance(r, dict):
                continue
            # Diagnostic success never clears a recent login failure.
            if (wf == "roblox-workers-relay-dev.yml" and r.get("status") == "completed"
                    and r.get("display_title") in (
                        "RS status check (no Roblox login)",
                        "RS noVNC smoke (no Roblox login)",
                    )):
                continue
            collected.append({
                "id": r.get("id"),
                "workflow": wf,
                "status": r.get("status"),
                "conclusion": r.get("conclusion"),
                "created_at": r.get("created_at"),
            })
    return collected


def _write_step_summary(text):
    path = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text)
    except OSError:
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--window-minutes", type=int, default=DEFAULT_WINDOW_MINUTES)
    parser.add_argument("--max-failures", type=int, default=DEFAULT_MAX_CONSECUTIVE_FAILURES)
    args = parser.parse_args()

    resume_id = validate_resume_run_id(os.environ.get("RS_RESUME_FROM_RUN_ID", ""))
    if resume_id:
        print(f"AUTH_GUARD_RESUME_FROM_RUN={resume_id}", flush=True)

    if not args.check:
        return

    token = os.environ.get("GH_TOKEN", "").strip()
    if not token:
        raise SystemExit("AUTH_GUARD_GH_TOKEN_MISSING")

    repo = os.environ.get("GITHUB_REPOSITORY", REPO).strip() or REPO
    current_run_id = os.environ.get("GITHUB_RUN_ID", "").strip()
    hop = int(os.environ.get("RS_DEV_HOP", "0") or "0")
    session_id = os.environ.get("RS_DEV_SESSION_ID", "").strip()
    override = os.environ.get("RS_OVERRIDE_AUTH_COOLDOWN", "false").strip().lower() == "true"

    runs = fetch_workflow_runs(repo, token)
    overlap = evaluate_overlap(
        runs,
        current_run_id=current_run_id,
        current_workflow="roblox-workers-relay-dev.yml",
        hop=hop,
        session_id=session_id,
    )
    if overlap["blocked"]:
        print(f"AUTH_GUARD_OVERLAPPING_RUN_DETECTED: active_count={overlap['active_count']}", flush=True)
        try:
            from status_reporter import report_status
            report_status("blocked", classification="AUTH_GUARD_OVERLAPPING_RUN_DETECTED", exit_code=41)
        except Exception:
            pass
        _write_step_summary(build_resume_summary(
            reason="AUTH_GUARD_OVERLAPPING_RUN_DETECTED",
            current_run_id=current_run_id,
            windows_runner=os.environ.get("RS_WINDOWS_RUNNER", "windows-2022"),
            dev_hours=os.environ.get("RS_DEV_HOURS", "0"),
            smoke_universe=os.environ.get("RS_DEV_SMOKE_UNIVERSE", ""),
            smoke_place=os.environ.get("RS_DEV_SMOKE_PLACE", ""),
        ))
        raise SystemExit(41)

    cooldown = evaluate_cooldown(
        runs,
        now_utc=datetime.now(timezone.utc),
        current_run_id=current_run_id,
        window_minutes=args.window_minutes,
        max_consecutive_failures=args.max_failures,
        override_cooldown=override,
    )
    if cooldown["blocked"]:
        print(
            "AUTH_GUARD_COOLDOWN_ACTIVE: consecutive_failures=%d window_minutes=%d retry_after_minutes=%d"
            % (cooldown["consecutive_failures"], cooldown["window_minutes"], cooldown["retry_after_minutes"]),
            flush=True,
        )
        try:
            from status_reporter import report_status
            report_status("blocked", classification="AUTH_GUARD_COOLDOWN_ACTIVE", user_action="wait_rate_limit_cooldown", exit_code=42)
        except Exception:
            pass
        _write_step_summary(build_resume_summary(
            reason="AUTH_GUARD_COOLDOWN_ACTIVE",
            current_run_id=current_run_id,
            windows_runner=os.environ.get("RS_WINDOWS_RUNNER", "windows-2022"),
            dev_hours=os.environ.get("RS_DEV_HOURS", "0"),
            smoke_universe=os.environ.get("RS_DEV_SMOKE_UNIVERSE", ""),
            smoke_place=os.environ.get("RS_DEV_SMOKE_PLACE", ""),
            retry_after_minutes=cooldown["retry_after_minutes"],
        ))
        raise SystemExit(42)

    print(
        "AUTH_GUARD_PASSED: active_overlap=%d consecutive_recent_failures=%d override_used=%s"
        % (overlap["active_count"], cooldown["consecutive_failures"], str(cooldown["override_used"]).lower()),
        flush=True,
    )


if __name__ == "__main__":
    main()
