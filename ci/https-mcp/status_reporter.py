"""Privacy-safe GitHub-OIDC runner status beacon to Cloudflare Workers relay.

Publishes only strictly allowlisted enum stages, challenge classifications,
exit codes, wait budgets, and short alphanumeric signal tags. Never transmits
credentials, URLs, emails, OTPs, screenshots, or raw UI text. Failures are
strictly non-fatal so telemetry never interrupts Studio setup.
"""
from __future__ import annotations

import argparse
import os
import re

STAGES = frozenset((
    "preflight", "installing_studio", "submitting_login", "awaiting_email_2fa",
    "awaiting_device_approval", "awaiting_user_auth", "verifying_baseplate",
    "priming_official_mcp", "verifying_studio_mcp", "opening_place",
    "registered", "blocked", "deadline_reached", "completed",
))
CLASSES = frozenset((
    "", "NONE", "EMAIL_OTP_FORM", "EMAIL_METHOD_AVAILABLE",
    "CAPTCHA_CHALLENGE_CONFIRMED", "RATE_LIMIT_OR_LOCKOUT",
    "DEVICE_APPROVAL_REQUIRED", "PASSKEY_OR_SECURITY_KEY_REQUIRED",
    "QUICK_LOGIN_AVAILABLE", "AUTHENTICATOR_APP_REQUIRED",
    "BACKUP_CODE_OR_SMS_REQUIRED", "EMBEDDED_CHALLENGE_IFRAME_UNCLASSIFIED",
    "CREDENTIAL_OR_LOGIN_ERROR", "UI_UNRECOGNIZED_OR_ACCESSIBILITY_GAP",
    "AUTH_GUARD_OVERLAPPING_RUN_DETECTED", "AUTH_GUARD_COOLDOWN_ACTIVE",
    "OPAQUE_STUDIO_UI_EDITFILE_VERIFYING", "USER_INTERACTIVE_AUTH_REQUIRED",
))
ACTIONS = frozenset((
    "", "none", "approve_on_trusted_roblox_app",
    "complete_interactive_auth_via_viewer",
    "wait_cooldown_or_official_user_verification", "wait_rate_limit_cooldown",
    "inspect_credentials_or_roblox_status",
    "passkey_not_supported_on_ephemeral_runner",
    "quick_login_requires_private_channel_and_ip_compat",
    "enable_or_select_email_2fa",
    "unconfirmed_embedded_challenge_wait_before_retry",
    "inspect_safe_ui_diagnostics",
))
SIGNAL_RE = re.compile(r"^[a-z0-9_]{1,40}$")


def build_status_payload(
    stage,
    *,
    classification="",
    user_action="",
    exit_code=0,
    wait_seconds=0,
    signals=None,
):
    if stage not in STAGES:
        raise ValueError("invalid stage")
    cls = str(classification or "")
    if cls not in CLASSES:
        raise ValueError("invalid classification")
    act = str(user_action or "")
    if act not in ACTIONS:
        raise ValueError("invalid user_action")
    if type(exit_code) is not int or not 0 <= exit_code <= 255:
        raise ValueError("invalid exit_code")
    if type(wait_seconds) is not int or not 0 <= wait_seconds <= 600:
        raise ValueError("invalid wait_seconds")
    clean_signals = []
    for s in list(signals or [])[:12]:
        s = str(s)
        if not SIGNAL_RE.fullmatch(s):
            raise ValueError("invalid signal tag")
        clean_signals.append(s)
    return {
        "stage": stage,
        "classification": cls or "NONE",
        "user_action": act or "none",
        "exit_code": exit_code,
        "wait_seconds": wait_seconds,
        "signals": clean_signals,
    }


def report_status(
    stage,
    *,
    classification="",
    user_action="",
    exit_code=0,
    wait_seconds=0,
    signals=None,
    client=None,
):
    """Best-effort OIDC-authenticated status push; never raises on network error."""
    payload = build_status_payload(
        stage,
        classification=classification,
        user_action=user_action,
        exit_code=exit_code,
        wait_seconds=wait_seconds,
        signals=signals,
    )
    if client is None:
        if not os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL") or not os.environ.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN"):
            return False
        from runner import Runner
        client = Runner()
    try:
        resp = client.post("/development/status", payload)
        return isinstance(resp, dict) and resp.get("recorded") is True
    except Exception:
        print(f"STATUS_BEACON_SKIPPED: stage={stage}", flush=True)
        return False


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--stage", required=True)
    p.add_argument("--classification", default="")
    p.add_argument("--user-action", default="")
    p.add_argument("--exit-code", type=int, default=0)
    p.add_argument("--wait-seconds", type=int, default=0)
    p.add_argument("--signals", default="")
    args = p.parse_args()
    sigs = [x.strip() for x in args.signals.split(",") if x.strip()]
    ok = report_status(
        args.stage,
        classification=args.classification,
        user_action=args.user_action,
        exit_code=args.exit_code,
        wait_seconds=args.wait_seconds,
        signals=sigs,
    )
    if ok:
        print(f"STATUS_BEACON_RECORDED: stage={args.stage}", flush=True)


if __name__ == "__main__":
    main()
