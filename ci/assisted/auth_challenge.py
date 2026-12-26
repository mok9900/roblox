"""Privacy-safe classifier for official Roblox authentication challenges.

Distinguishes confirmed CAPTCHA, second-device approval, Quick Login,
authenticator app, passkey/security key, rate limiting, credential errors,
opaque nested challenge iframes, and UI accessibility gaps.

Security & compliance invariants:
- Never solves, clicks, or bypasses CAPTCHA or any security challenge.
- Never prints raw UI labels, OCR text, URLs, emails, usernames, or OTPs.
- Emits only fixed enum categories, boolean flags, and integer counts.
"""
from __future__ import annotations

import os
import re

EXIT_CAPTCHA_CONFIRMED = 31
EXIT_RATE_LIMIT = 32
EXIT_DEVICE_APPROVAL_TIMEOUT = 33
EXIT_UNSUPPORTED_METHOD = 34
EXIT_EMBEDDED_IFRAME_UNCLASSIFIED = 35
EXIT_LOGIN_ERROR = 36
EXIT_UI_UNRECOGNIZED = 37

CAPTCHA_RE = re.compile(
    r"captcha|arkose|funcaptcha|"
    r"verify you are human|prove you(?:'re| are) human|human verification|"
    r"solve (?:the |this )?puzzle|complete (?:the |this )?puzzle|start puzzle|"
    r"pick the (?:image|matching|correct)|rotate the (?:animal|object|image)|"
    r"press and hold|audio challenge|visual challenge|"
    r"보안 문자|퍼즐(?:을)?\s*(?:풀|완성|시작)|사람인지 확인|로봇이 아닙니다",
    re.I,
)
RATE_LIMIT_RE = re.compile(
    r"too many (?:attempts|requests|tries|logins|failed)|"
    r"try again later|rate limit|temporarily locked|account (?:is )?locked|"
    r"suspicious activity.*try again|"
    r"너무 많은 (?:시도|요청)|잠시 후 다시 시도|나중에 다시 시도|일시적으로 잠",
    re.I,
)
LOGIN_ERROR_RE = re.compile(
    r"incorrect username or password|invalid username|invalid password|"
    r"wrong password|unable to log ?in|something went wrong|"
    r"an unknown error occurred|login failed|"
    r"잘못된 사용자|잘못된 비밀번호|로그인할 수 없|문제가 발생했습니다",
    re.I,
)
PASSKEY_RE = re.compile(
    r"passkey|security key|hardware key|windows hello|webauthn|"
    r"insert your security key|touch your security key|"
    r"패스키|보안 키|하드웨어 키",
    re.I,
)
DEVICE_APPROVAL_RE = re.compile(
    r"approve (?:this )?(?:sign[- ]?in|log[- ]?in)|"
    r"approve on another device|confirm on another device|"
    r"check your roblox app|another logged[- ]?in device|"
    r"verify on another device|tap yes on|sent a notification|"
    r"로그인 시도(?:를)? 승인|다른 기기에서 승인|앱에서 승인|알림을 확인",
    re.I,
)
QUICK_LOGIN_RE = re.compile(
    r"quick log ?in|log ?in with another device|"
    r"enter this code on|scan (?:the )?qr code|grant full account access|"
    r"빠른 로그인|다른 기기로 로그인|qr 코드(?:를)? 스캔",
    re.I,
)
AUTHENTICATOR_RE = re.compile(
    r"authenticator app|google authenticator|microsoft authenticator|"
    r"code from your authenticator|enter authenticator code|"
    r"인증 앱|구글 otp",
    re.I,
)
BACKUP_SMS_RE = re.compile(
    r"backup code|recovery code|sms code|text message verification|"
    r"phone verification|send code via sms|"
    r"백업 코드|복구 코드|문자 메시지 인증|휴대전화 인증",
    re.I,
)
VERIFY_HINT_RE = re.compile(
    r"\b(?:verify|verification|security check|challenge)\b|인증|보안 확인",
    re.I,
)
CANCEL_RE = re.compile(r"^(?:cancel|close|back|취소|닫기|뒤로)$", re.I)


def _control_type(control):
    try:
        return str(control.element_info.control_type or "")
    except Exception:
        return ""


def _control_texts(control):
    """Collect bounded in-memory accessibility strings; never logged directly."""
    out = []
    info = getattr(control, "element_info", None)
    for attr in ("name", "automation_id", "help_text"):
        try:
            val = str(getattr(info, attr, "") or "").strip()
            if val and len(val) <= 200:
                out.append(val)
        except Exception:
            continue
    return out


def has_external_webauthn_dialog(process_iter=None):
    """Check whether Windows CredentialUIBroker (WebAuthn/Passkey modal) is active."""
    if process_iter is None:
        try:
            import psutil
            process_iter = lambda: psutil.process_iter(attrs=("name",))
        except Exception:
            return False
    try:
        for proc in process_iter():
            name = (proc.info.get("name") or "").lower()
            if name == "credentialuibroker.exe":
                return True
    except Exception:
        return False
    return False


def inspect_challenge_ocr_in_memory(window):
    """One-shot read-only in-memory OCR on verified challenge window.

    Never saves screenshots, never prints raw OCR text, never clicks.
    """
    if window is None:
        return []
    try:
        from rapidocr import RapidOCR
        from visual_twofactor import _lines, _snapshot
    except Exception:
        return []
    try:
        engine = RapidOCR()
    except Exception:
        return []
    snapshot = None
    for backend in ("dxgi", "winrt"):
        try:
            snapshot = _snapshot(window, backend)
            if snapshot is not None:
                break
        except Exception:
            continue
    if snapshot is None:
        return []
    image, region = snapshot
    try:
        rows = _lines(image, region[:2], engine)
    except Exception:
        return []
    return [text for text, conf, *_ in rows if text and conf >= 0.72][:80]


def classify_challenge(
    controls,
    *,
    ocr_lines=None,
    external_webauthn=False,
    has_code_edit=False,
    has_email_method=False,
    has_more_options=False,
):
    """Classify the active Roblox authentication screen into a strict enum."""
    controls = list(controls or [])
    ocr_texts = [str(x).strip() for x in (ocr_lines or []) if str(x).strip()]
    used_ocr = bool(ocr_texts)

    counts = {
        "documents": 0,
        "edits": 0,
        "buttons": 0,
        "texts": 0,
        "menuitems": 0,
    }
    has_cancel = False
    uia_strings = []

    for c in controls:
        typ = _control_type(c)
        if typ == "Document":
            counts["documents"] += 1
        elif typ == "Edit":
            counts["edits"] += 1
        elif typ == "Button":
            counts["buttons"] += 1
        elif typ == "Text":
            counts["texts"] += 1
        elif typ in ("MenuItem", "RadioButton", "ListItem"):
            counts["menuitems"] += 1

        texts = _control_texts(c)
        if typ in ("Button", "Hyperlink") and texts and CANCEL_RE.fullmatch(texts[0]):
            has_cancel = True
        uia_strings.extend(texts)

    def match_sources(pattern):
        in_uia = any(pattern.search(s) for s in uia_strings)
        in_ocr = any(pattern.search(s) for s in ocr_texts)
        return in_uia, in_ocr

    signals = []
    c_uia, c_ocr = match_sources(CAPTCHA_RE)
    r_uia, r_ocr = match_sources(RATE_LIMIT_RE)
    e_uia, e_ocr = match_sources(LOGIN_ERROR_RE)
    p_uia, p_ocr = match_sources(PASSKEY_RE)
    d_uia, d_ocr = match_sources(DEVICE_APPROVAL_RE)
    q_uia, q_ocr = match_sources(QUICK_LOGIN_RE)
    a_uia, a_ocr = match_sources(AUTHENTICATOR_RE)
    b_uia, b_ocr = match_sources(BACKUP_SMS_RE)
    v_uia, v_ocr = match_sources(VERIFY_HINT_RE)

    for tag, u, o in (
        ("captcha", c_uia, c_ocr),
        ("rate_limit", r_uia, r_ocr),
        ("login_error", e_uia, e_ocr),
        ("passkey", p_uia, p_ocr),
        ("device_approval", d_uia, d_ocr),
        ("quick_login", q_uia, q_ocr),
        ("authenticator", a_uia, a_ocr),
        ("backup_or_sms", b_uia, b_ocr),
        ("verify_hint", v_uia, v_ocr),
    ):
        if u:
            signals.append("uia_" + tag)
        if o:
            signals.append("ocr_" + tag)
    if counts["documents"] >= 2:
        signals.append("nested_document")
    if has_cancel:
        signals.append("cancel_button")
    if has_more_options:
        signals.append("more_options")
    if external_webauthn:
        signals.append("external_webauthn_process")

    def result(kind, confidence, exit_code, retryable, user_action):
        return {
            "kind": kind,
            "confidence": confidence,
            "exit_code": exit_code,
            "retryable": retryable,
            "user_action": user_action,
            **counts,
            "has_more_options": bool(has_more_options),
            "has_cancel": bool(has_cancel),
            "external_webauthn": bool(external_webauthn),
            "used_ocr": used_ocr,
            "signals": signals,
        }

    # Precedence 1: Explicit CAPTCHA / anti-bot puzzle (hard stop, never bypass).
    if c_uia or c_ocr:
        return result(
            "CAPTCHA_CHALLENGE_CONFIRMED",
            "explicit_uia" if c_uia else "explicit_ocr",
            EXIT_CAPTCHA_CONFIRMED,
            False,
            "wait_cooldown_or_official_user_verification",
        )

    # Precedence 2: Rate limiting / temporary lockout (hard stop, cooldown).
    if r_uia or r_ocr:
        return result(
            "RATE_LIMIT_OR_LOCKOUT",
            "explicit_uia" if r_uia else "explicit_ocr",
            EXIT_RATE_LIMIT,
            False,
            "wait_rate_limit_cooldown",
        )

    # Precedence 3: Explicit credential or login error.
    if e_uia or e_ocr:
        return result(
            "CREDENTIAL_OR_LOGIN_ERROR",
            "explicit_uia" if e_uia else "explicit_ocr",
            EXIT_LOGIN_ERROR,
            False,
            "inspect_credentials_or_roblox_status",
        )

    # Precedence 4: Automated official Email OTP path available.
    if has_code_edit and not (a_uia or a_ocr):
        return result("EMAIL_OTP_FORM", "explicit_uia", 0, True, "none")
    if has_email_method:
        return result("EMAIL_METHOD_AVAILABLE", "explicit_uia", 0, True, "none")

    # Precedence 5: Explicit passkey / hardware security key / Windows Hello.
    if external_webauthn or p_uia or p_ocr:
        return result(
            "PASSKEY_OR_SECURITY_KEY_REQUIRED",
            "explicit_uia" if (external_webauthn or p_uia) else "explicit_ocr",
            EXIT_UNSUPPORTED_METHOD,
            False,
            "passkey_not_supported_on_ephemeral_runner",
        )

    # Precedence 6: Explicit second-device approval (user can approve in mobile app!).
    if d_uia or d_ocr:
        return result(
            "DEVICE_APPROVAL_REQUIRED",
            "explicit_uia" if d_uia else "explicit_ocr",
            EXIT_DEVICE_APPROVAL_TIMEOUT,
            True,
            "approve_on_trusted_roblox_app",
        )

    # Precedence 7: Official Quick Login (code/QR; never log code in public CI).
    if q_uia or q_ocr:
        return result(
            "QUICK_LOGIN_AVAILABLE",
            "explicit_uia" if q_uia else "explicit_ocr",
            EXIT_UNSUPPORTED_METHOD,
            False,
            "quick_login_requires_private_channel_and_ip_compat",
        )

    # Precedence 8: Authenticator app only or backup/SMS only.
    if a_uia or a_ocr:
        return result(
            "AUTHENTICATOR_APP_REQUIRED",
            "explicit_uia" if a_uia else "explicit_ocr",
            EXIT_UNSUPPORTED_METHOD,
            False,
            "enable_or_select_email_2fa",
        )
    if b_uia or b_ocr:
        return result(
            "BACKUP_CODE_OR_SMS_REQUIRED",
            "explicit_uia" if b_uia else "explicit_ocr",
            EXIT_UNSUPPORTED_METHOD,
            False,
            "enable_or_select_email_2fa",
        )

    # Precedence 9: Nested iframe with Cancel + zero edits (matches Run #51930024681
    # when OCR/UIA cannot confirm whether it is Arkose CAPTCHA or another modal).
    if counts["documents"] >= 2 and counts["edits"] == 0 and (has_cancel or v_uia or v_ocr):
        return result(
            "EMBEDDED_CHALLENGE_IFRAME_UNCLASSIFIED",
            "structural",
            EXIT_EMBEDDED_IFRAME_UNCLASSIFIED,
            False,
            "unconfirmed_embedded_challenge_wait_before_retry",
        )

    return result(
        "UI_UNRECOGNIZED_OR_ACCESSIBILITY_GAP",
        "none",
        EXIT_UI_UNRECOGNIZED,
        False,
        "inspect_safe_ui_diagnostics",
    )


def format_classification_log(info):
    """Format strictly privacy-safe classification marker for CI logs."""
    return (
        "AUTH_CHALLENGE_CLASSIFIED: kind=%s confidence=%s exit_code=%d "
        "documents=%d edits=%d buttons=%d texts=%d menuitems=%d "
        "has_more_options=%s has_cancel=%s external_webauthn=%s used_ocr=%s "
        "user_action=%s signals=%s"
        % (
            info["kind"],
            info["confidence"],
            info["exit_code"],
            info["documents"],
            info["edits"],
            info["buttons"],
            info["texts"],
            info["menuitems"],
            str(info["has_more_options"]).lower(),
            str(info["has_cancel"]).lower(),
            str(info["external_webauthn"]).lower(),
            str(info["used_ocr"]).lower(),
            info["user_action"],
            ",".join(info["signals"]) or "none",
        )
    )


def device_approval_wait_seconds():
    """Bounded wait duration (30..300s, default 180s) for official app approval."""
    raw = os.environ.get("ROBLOX_DEVICE_APPROVAL_WAIT_SECONDS", "180").strip()
    try:
        val = int(raw)
    except ValueError:
        return 180
    return max(30, min(300, val))
