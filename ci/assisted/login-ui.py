"""
User-authorized Roblox Studio GUI login: app approval first, email-code fallback.

Uses Roblox's own login form and permitted verification methods. Never bypasses
CAPTCHA / authenticator challenges, captures screenshots, prints tokens, or
stores passwords. Email OTP is only received through ephemeral RSA-encrypted
one-time relay scoped to THIS Actions run.
"""
import os
import re
import sys
import time
import subprocess
import psutil
from pywinauto import Desktop

from otp_relay import wait_for_code
from auth_challenge import (
    EXIT_CAPTCHA_CONFIRMED,
    EXIT_DEVICE_APPROVAL_TIMEOUT,
    EXIT_EMBEDDED_IFRAME_UNCLASSIFIED,
    EXIT_LOGIN_ERROR,
    EXIT_RATE_LIMIT,
    EXIT_UI_UNRECOGNIZED,
    EXIT_UNSUPPORTED_METHOD,
    classify_challenge,
    device_approval_wait_seconds,
    format_classification_log,
    has_external_webauthn_dialog,
    inspect_challenge_ocr_in_memory,
)


def _beacon(stage, *, classification="", user_action="", exit_code=0, wait_seconds=0, signals=None):
    """Best-effort enum-only status push when running under HTTPS relay workflow."""
    try:
        relay_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "https-mcp")
        if os.path.isdir(relay_dir) and relay_dir not in sys.path:
            sys.path.insert(0, relay_dir)
        from status_reporter import report_status
        report_status(
            stage,
            classification=classification,
            user_action=user_action,
            exit_code=exit_code,
            wait_seconds=wait_seconds,
            signals=signals,
        )
    except Exception:
        pass

USER = os.environ.get("ROBLOX_USERNAME", "")
PASSWORD = os.environ.get("ROBLOX_PASSWORD", "")
if not USER or not PASSWORD:
    raise SystemExit("MISSING_LOGIN_SECRETS")
del os.environ["ROBLOX_PASSWORD"]
del os.environ["ROBLOX_USERNAME"]

EMAIL_CONTROL = re.compile(
    r"(?:email.*(?:code|verif)|(?:code|verif).*email|"
    r"send.*email|^(?:use |choose |send to )?(?:e-?mail|이메일)$|"
    r"이메일.*(?:코드|인증)|(?:코드|인증).*이메일)",
    re.I,
)
OTHER_CONTROL = re.compile(
    r"(?:try|use|choose|select|verify).*?(?:other|another|different).*?(?:method|way|option)"
    r"|more (?:options|ways)|different method|"
    r"다른 (?:방법|수단)|다른 방법으로|다른 인증 수단",
    re.I,
)
CHALLENGE = re.compile(
    r"2-step|two-step|verification|authenticator|"
    r"인증 코드|2단계|captcha|보안 확인|verify your identity|"
    r"approve sign|승인|로그인 시도|다른 방법|another way",
    re.I,
)
EXPIRED = re.compile(r"(?:expired|만료|try again|다시 시도)", re.I)
CODE = re.compile(r"(?:verification code|email code|enter code|security code|"
                  r"6.digit|one.time code|인증 코드|이메일 코드|코드 입력)", re.I)
VERIFY = re.compile(r"^(?:verify|confirm|continue|submit|next|인증|확인|계속|다음)$", re.I)
LOGIN = re.compile(r"^(?:log in|login|sign in|로그인)$", re.I)
NAV = frozenset(("file", "view", "test", "model", "파일", "보기", "테스트", "모델"))
START_PAGE_NAV = frozenset((
    "my experiences", "my games", "shared with me", "recent", "templates",
    "archive", "create new experience", "new experience", "baseplate",
    "classic baseplate", "flat terrain", "open from file", "open from roblox",
    "plugins", "내 체험", "내 게임", "나와 공유됨", "최근", "템플릿",
    "보관함", "새 체험 만들기", "파일에서 열기", "플러그인",
))
UNAUTH_PROMPT = re.compile(
    r"^(?:log in|login|sign in|sign up|create account|forgot password|"
    r"로그인|회원가입|비밀번호 찾기)$",
    re.I,
)
SAFE_POLL_TYPES = frozenset((
    "Button", "Edit", "Text", "MenuItem", "TabItem", "ListItem", "TreeItem",
    "Hyperlink", "Pane", "Custom", "Window", "Document", "Group", "Image",
    "CheckBox", "RadioButton", "ComboBox",
))
SAFE_POLL_UI_HINTS = (
    ("log_in", re.compile(r"\b(?:log ?in|sign ?in)\b|로그인", re.I)),
    ("sign_up", re.compile(r"\b(?:sign ?up|create account)\b|회원가입", re.I)),
    ("verify", re.compile(r"\b(?:verify|confirm|submit)\b|인증|확인", re.I)),
    ("continue", re.compile(r"\b(?:continue|next|start|done)\b|계속|다음", re.I)),
    ("error", re.compile(r"\b(?:error|invalid|incorrect|failed|something went wrong|unable to)\b|오류|잘못|실패", re.I)),
    ("expired", re.compile(r"\b(?:expired|try again|retry|resend|too many)\b|만료|다시 시도|재전송", re.I)),
    ("modal", re.compile(r"\b(?:ok|close|skip|dismiss|accept|agree|got it|welcome|update)\b|닫기|건너뛰기|동의", re.I)),
    ("home", re.compile(r"^(?:home|new|settings|avatar|search|create|홈|설정|아바타|검색)$", re.I)),
)


def windows():
    # Follow both Roblox Studio and the authorized official Edge browser.
    # UI names are never used as sources of credential values or arbitrary
    # secrets. Edge may change its title after a 2FA method menu opens.
    result = []
    process_names = {
        p.info["pid"]: (p.info.get("name") or "").lower()
        for p in psutil.process_iter(attrs=("pid", "name"))
    }
    for win in Desktop(backend="uia").windows():
        try:
            if not win.is_visible():
                continue
            exe = process_names.get(win.element_info.process_id, "")
            if exe in ("robloxstudiobeta.exe", "msedge.exe"):
                result.append(win)
        except Exception:
            pass
    return result



def studio_only_controls():
    """Read only genuine Studio-process controls for signed-in state.

    The external Roblox Edge challenge may stay visible after its 2FA has
    succeeded; its residual username/password/challenge UI must not make the
    already-authenticated Studio appear unauthenticated. Never trust browser
    navigation tabs alone as evidence of Studio success.
    """
    pids = {
        p.info["pid"] for p in psutil.process_iter(attrs=("pid", "name"))
        if (p.info.get("name") or "").lower() == "robloxstudiobeta.exe"
    }
    out = []
    for win in Desktop(backend="uia").windows():
        try:
            if win.is_visible() and win.element_info.process_id in pids:
                out.extend(c for c in win.descendants() if c.is_visible())
        except Exception:
            continue
    return out


def controls():
    out = []
    for win in windows():
        try:
            out.extend(c for c in win.descendants() if c.is_visible())
        except Exception:
            continue
    return out


def label(control):
    try:
        return (control.element_info.name or "").strip().lower()
    except Exception:
        return ""


def ctype(control):
    try:
        return control.element_info.control_type
    except Exception:
        return None


def in_browser_content(control_rect, window_rect):
    """Exclude browser chrome, address bar and toolbar from Roblox challenge."""
    try:
        cx = (control_rect.left + control_rect.right) / 2
        cy = (control_rect.top + control_rect.bottom) / 2
        return (
            window_rect.left + 25 < cx < window_rect.right - 25
            and window_rect.top + 125 < cy < window_rect.bottom - 25
            and control_rect.right > control_rect.left
            and control_rect.bottom > control_rect.top
        )
    except Exception:
        return False


def select_challenge_host(edge, studio, mode):
    """Pure selection: only the host which submitted primary credentials.

    Reject ambiguous multi-window and stale-browser states. The calling
    function separately verifies process, visibility and Roblox title.
    """
    if mode == "native" and len(studio) == 1:
        return "studio", studio[0]
    if len(edge) == 1 and (mode == "browser" or not studio):
        return "edge", edge[0]
    return None, None


def verified_edge_origin(window):
    """Verify the official HTTPS origin even when the challenge changes tab title."""
    from urllib.parse import urlsplit
    found = set()
    for c in window.descendants(control_type="Edit"):
        try:
            n = label(c)
            if not c.is_visible() or not any(t in n for t in ("address and search", "address bar", "주소 및 검색", "주소 표시줄")):
                continue
            u = urlsplit(str(c.get_value()).strip())
            if u.scheme == "https" and u.hostname in {"roblox.com", "www.roblox.com", "auth.roblox.com"} and not u.username and not u.password and u.port in (None, 443):
                found.add(u.hostname)
        except Exception:
            continue
    return len(found) == 1


def distinct_visible_edits(cs):
    """Collapse accessibility wrappers for the same physical input only."""
    by_rect = {}
    for c in cs:
        if ctype(c) != "Edit":
            continue
        try:
            if not c.is_visible():
                continue
            r = c.rectangle()
            if r.width() <= 0 or r.height() <= 0:
                continue
            key = (r.left, r.top, r.right, r.bottom)
            previous = by_rect.get(key)
            if previous is None or (CODE.search(label(c)) and not CODE.search(label(previous))):
                by_rect[key] = c
        except Exception:
            continue
    return list(by_rect.values())


def challenge_host_window():
    """Return the matched official challenge window (msedge or Studio) or None."""
    pmap = {p.info["pid"]: (p.info.get("name") or "").lower()
            for p in psutil.process_iter(attrs=("pid", "name"))}
    edge = []
    studio = []
    for window in Desktop(backend="uia").windows():
        try:
            if not window.is_visible():
                continue
            exe = pmap.get(window.element_info.process_id, "")
            if exe == "msedge.exe" and verified_edge_origin(window):
                edge.append(window)
            if exe == "robloxstudiobeta.exe":
                studio.append(window)
        except Exception:
            pass
    mode = os.environ.get("ROBLOX_LOGIN_MODE", "native")
    return select_challenge_host(edge, studio, mode)


def challenge_controls():
    """Inspect only the official UI that initiated this login session.

    The previous implementation prioritized ANY Roblox-titled Edge window,
    even after an official native Studio form had submitted the credentials.
    That stale browser page could hide the real email verification controls.
    The shell now tells us which *verified* primary login was submitted, so
    we prefer its corresponding challenge host rather than an unrelated page.
    """
    source, window = challenge_host_window()
    if window is None:
        return []
    try:
        if source == "studio":
            return [c for c in window.descendants() if c.is_visible()]
        bounds = window.rectangle()
        return [c for c in window.descendants()
                if c.is_visible() and in_browser_content(c.rectangle(), bounds)]
    except Exception:
        return []


def success(cs):
    names = [label(c) for c in cs]
    nav = any(n in NAV for n in names)
    start_hits = {n for n in names if n in START_PAGE_NAV}
    auth_fields = any(ctype(c) == "Edit" and
                      re.search(r"password|비밀번호|username|user name|email|이메일|인증 코드|verification code", label(c))
                      for c in cs)
    unauth_buttons = any(
        ctype(c) in ("Button", "Hyperlink", "MenuItem") and UNAUTH_PROMPT.fullmatch(label(c))
        for c in cs
    )
    still_challenged = any(CHALLENGE.search(n) for n in names)
    return (nav or len(start_hits) >= 2) and not auth_fields and not unauth_buttons and not still_challenged


def safe_poll_detail(cs):
    """Privacy-safe structural and allowlisted UI hints; never prints raw text."""
    type_counts = {}
    for c in cs:
        t = str(ctype(c) or "Other")
        if t not in SAFE_POLL_TYPES:
            t = "Other"
        type_counts[t] = type_counts.get(t, 0) + 1
    top_types = ",".join(
        "%s:%d" % (k, v)
        for k, v in sorted(type_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
    )
    names = [label(c) for c in cs if label(c)]
    start_hits = sorted({n for n in names if n in START_PAGE_NAV})[:8]
    ui_hints = sorted({tag for tag, pat in SAFE_POLL_UI_HINTS if any(pat.search(n) for n in names)})[:8]
    return (
        "STUDIO_AUTH_SAFE_DETAIL: types=%s start_hits=%s ui_hints=%s"
        % (top_types or "none", ",".join(start_hits) or "none", ",".join(ui_hints) or "none")
    )


def find_button(cs, pattern):
    allowed = ("Button", "Hyperlink", "MenuItem", "RadioButton", "TabItem", "ListItem", "Text", "Custom")
    for typ in allowed:
        matches = [c for c in cs if ctype(c) == typ and pattern.search(label(c))]
        if len(matches) == 1:
            return matches[0]
    return None


def click_button(cs, pattern):
    b = find_button(cs, pattern)
    if b is None:
        return False
    try:
        b.click_input()
        return True
    except Exception:
        return False


def find_browser_handoff(cs):
    """Select only a unique, explicitly Studio-named browser handoff action.

    A generic Open/Continue/Allow button is NOT acceptable; this protects
    against unrelated browser prompts and unsafe protocol-handler clicks.
    """
    target = re.compile(
        r"^(?:open|launch|return to|back to|continue to|continue in|"
        r"switch to|go to) (?:the )?(?:roblox )?studio(?: app)?$"
        r"|^(?:roblox )?studio(?:를|로|에서|으로)? (?:열기|실행|돌아가기|계속하기)$",
        re.I
    )
    candidates = [c for c in cs
                  if ctype(c) in ("Button", "Hyperlink", "MenuItem")
                  and target.fullmatch(label(c))]
    return candidates[0] if len(candidates) == 1 else None


def find_protocol_consent(cs, title):
    """Match only Edge's explicit Roblox Studio protocol consent dialog.

    A generic Open or Allow button is unsafe by itself. It can be used only
    inside a uniquely identified Edge modal containing Roblox Studio *and*
    an explicit external-app/protocol launch context. No OAuth URL is read.
    """
    names = [label(c) for c in cs if ctype(c) in
             ("Text", "Window", "Pane", "Custom")]
    # Button text such as a generic "Open" is NOT evidence of an external
    # protocol dialog; it must be corroborated by non-action context.
    context = " ".join(n for n in names if len(n) <= 140)
    title = (title or "").strip().lower()
    is_studio = "roblox studio" in context or "roblox studio" in title
    is_external = bool(re.search(
        r"(?:open|launch|external (?:app|application)|associated (?:app|application)|"
        r"protocol|link|앱에서 열기|외부 앱|애플리케이션 실행|열겠습니까)",
        context + " " + title, re.I
    ))
    if not (is_studio and is_external):
        return None
    buttons = [c for c in cs if ctype(c) == "Button"]
    cancel = [c for c in buttons if re.fullmatch(
        r"(?:cancel|취소|not now|don't open)", label(c), re.I)]
    accept = [c for c in buttons if re.fullmatch(
        r"(?:open|open roblox studio|launch roblox studio|"
        r"roblox studio 열기|열기)", label(c), re.I)]
    if len(accept) != 1 or len(cancel) < 1:
        return None
    return accept[0]


def try_browser_studio_handoff():
    """Click at most one explicitly authenticated Studio handoff target.

    Scope to the Edge process and either an official Roblox page or a known
    external protocol dialog. Never read, print, or replay the OAuth callback
    URI (which can contain an authorization code and state token).
    """
    pids = {
        p.info["pid"] for p in psutil.process_iter(attrs=("pid", "name"))
        if (p.info.get("name") or "").lower() == "msedge.exe"
    }
    candidates = []
    roots_seen = 0
    for win in Desktop(backend="uia").windows():
        try:
            if not win.is_visible() or win.element_info.process_id not in pids:
                continue
            title = win.window_text() or ""
            if "roblox" not in title.lower():
                continue
            roots_seen += 1
            cs = [c for c in win.descendants() if c.is_visible()]
            explicit = find_browser_handoff(cs)
            modal = find_protocol_consent(cs, title)
            if explicit is not None and modal is not None and explicit is not modal:
                continue
            button = modal or explicit
            if button is not None:
                candidates.append((button, bool(modal)))
        except Exception:
            continue
    print("STUDIO_HANDOFF_SAFE_DIAG: roblox_edge_windows=%d verified_targets=%d protocol_prompt=%s" %
          (roots_seen, len(candidates), any(m for _, m in candidates)), flush=True)
    if len(candidates) != 1:
        return False
    try:
        button, protocol = candidates[0]
        button.click_input()
        print("STUDIO_BROWSER_HANDOFF_CLICKED: uniquely verified Studio %s action." %
              ("protocol consent" if protocol else "return"), flush=True)
        return True
    except Exception:
        return False

def opaque_studio_ready(studio_cs, edge_cs):
    """True only when Studio renders an opaque modern UIA tree (no Edit/Button/
    MenuItem/challenge) and no active 2FA, CAPTCHA, or error remains in the
    challenge host. Caller still verifies actual sign-in via EditFile editor."""
    if len(studio_cs) < 20:
        return False
    for c in studio_cs:
        t = str(ctype(c) or "")
        n = label(c)
        if t in ("Edit", "Button", "MenuItem", "Hyperlink", "TabItem"):
            return False
        if CHALLENGE.search(n) or UNAUTH_PROMPT.fullmatch(n):
            return False
    if edge_cs:
        if find_code_edit(edge_cs):
            return False
        for c in edge_cs:
            n = label(c)
            if not n:
                continue
            if CHALLENGE.search(n) or EXPIRED.search(n):
                return False
            if re.search(r"captcha|arkose|보안 문자|\b(?:invalid|incorrect|wrong|something went wrong|too many|unable to|failed)\b|잘못|오류|실패", n, re.I):
                return False
    return True


def await_studio(deadline):
    started = time.monotonic()
    last_diag = 0
    handoff_next_try = started + 4
    handoff_clicked = False
    opaque_streak = 0
    while time.monotonic() < deadline:
        cs = studio_only_controls()
        if success(cs):
            print("STUDIO_LOGIN_UI_VERIFIED: signed-in Studio-process menu detected.", flush=True)
            return "verified"
        now = time.monotonic()
        if not opaque_streak and not handoff_clicked and now >= handoff_next_try and now + 8 < deadline:
            # The official browser may render its handoff asynchronously.
            # Recheck a handful of times; never click a generic or ambiguous
            # target, and never repeat a successful handoff click.
            handoff_clicked = try_browser_studio_handoff()
            handoff_next_try = now + 9
        # On slow hosted desktops an individual UIA scan can take 15 s.
        # Reuse it for diagnostics only within this pass. The next editor
        # check must still observe a fresh Studio and challenge tree.
        edge_cs = None
        if now - started >= 35:
            edge_cs = challenge_controls()
            eligible = opaque_studio_ready(cs, edge_cs)
            print("STUDIO_EDITOR_PROBE_CANDIDATE: eligible=%s elapsed_s=%d" %
                  (eligible, int(time.monotonic() - started)), flush=True)
            if eligible:
                opaque_streak += 1
                if opaque_streak >= 2:
                    print("STUDIO_LOGIN_OPAQUE_UI_SETTLED: verifying authenticated editor via EditFile.", flush=True)
                    return "opaque"
            else:
                opaque_streak = 0
        if now - last_diag >= 15:
            nav = {label(c) for c in cs if label(c) in NAV}
            auth = sum(1 for c in cs if ctype(c) == "Edit" and
                       re.search(r"password|비밀번호|username|user name|email|이메일|인증 코드|verification code", label(c)))
            challenge = any(CHALLENGE.search(label(c)) for c in cs)
            print("STUDIO_AUTH_SAFE_POLL: studio_controls=%d nav_count=%d auth_edits=%d challenge_ui=%s handoff_clicked=%s" %
                  (len(cs), len(nav), auth, challenge, handoff_clicked), flush=True)
            print(safe_poll_detail(cs), flush=True)
            edge_diag = edge_cs if edge_cs is not None else challenge_controls()
            if edge_diag:
                print(safe_poll_detail(edge_diag).replace("STUDIO_AUTH_SAFE_DETAIL:", "STUDIO_AUTH_CHALLENGE_SAFE_DETAIL:", 1), flush=True)
            last_diag = now
        time.sleep(2)
    return ""


def find_code_edit(cs):
    # Do not confuse any independent CAPTCHA or security challenge with email OTP.
    if any(re.search(r"captcha|arkose|보안 문자", label(c), re.I) for c in cs):
        return []
    edits = distinct_visible_edits(cs)
    candidates = [c for c in edits if CODE.search(label(c))]
    if len(candidates) == 1:
        return [candidates[0]]
    # A verification-only dialog can have a single unnamed code entry field.
    if len(edits) == 1 and not any(
        re.search(r"username|password|email|비밀번호|이메일|사용자", label(c))
        for c in edits
    ):
        return edits
    if len(candidates) in (6, 8):
        return candidates
    # Roblox's Edge challenge sometimes leaves its prior username/password
    # Edit controls in the accessibility tree alongside one UNNAMED OTP
    # input. Only accept that third field if the two credential controls are
    # explicitly identified, an official Verify button is visible, and no
    # other ambiguous edits exist. Never guess coordinates or input order.
    if len(edits) == 3 and any(
        ctype(c) == "Button" and VERIFY.fullmatch(label(c)) for c in cs
    ):
        users = [c for c in edits if re.fullmatch(
            r"(?:username|user name|username, email, or phone|email|사용자 이름|이메일)", label(c), re.I)]
        passwords = [c for c in edits if re.fullmatch(r"(?:password|비밀번호)", label(c), re.I)]
        if len(users) == len(passwords) == 1 and users[0] is not passwords[0]:
            others = [c for c in edits if c is not users[0] and c is not passwords[0]]
            if len(others) == 1 and not label(others[0]):
                print("EMAIL_CODE_FORM_STRUCTURAL_MATCH: one unlabeled code edit plus two recognized credential edits.",flush=True)
                return others
    return []


def enter_code(code):
    deadline = time.monotonic() + 35
    while time.monotonic() < deadline:
        # Use only the isolated official Roblox challenge window, never
        # the union of unrelated Studio/Edge windows.
        cs = challenge_controls()
        edits = find_code_edit(cs)
        if len(edits) == 1:
            edits[0].set_edit_text(code)
            if not click_button(challenge_controls(), VERIFY):
                # Certain official Roblox forms submit automatically on all digits.
                print("EMAIL_CODE_ENTERED: awaiting auto-submit or form validation.", flush=True)
            else:
                print("EMAIL_CODE_ENTERED: official Verify button clicked.", flush=True)
            return
        if len(edits) == len(code):
            for field, digit in zip(edits, code):
                field.set_edit_text(digit)
            click_button(challenge_controls(), VERIFY)
            print("EMAIL_CODE_ENTERED: code digits entered into official verification form.", flush=True)
            return
        time.sleep(2)
    raise SystemExit("EMAIL_CODE_INPUT_NOT_ACCESSIBLE: no unique verification code field")


def safe_choice_diagnostics():
    # Only exact, non-identifying Roblox 2FA control names and aggregate
    # counts. Never print browser URLs, window captions, account data,
    # email addresses, one-time codes or free-form page text.
    phrases = re.compile(
        r"^(?:more options|other options|other methods|other verification methods|"
        r"try another method|try another way|use another method|"
        r"choose another way to verify|choose another verification method|"
        r"email|email code|email me a code|send code to email|"
        r"send code via email|send email|email verification|"
        r"verify with email|verify through email|use email|"
        r"authenticator app|approve on another device|"
        r"backup code|recovery code|two.step verification|"
        r"verify|confirm|continue|submit|next|send code|send code by email|send code via email|send code to email|cancel|back|other|"
        r"다른 방법|다른 인증 수단|다른 방법으로 인증|이메일|"
        r"이메일로 코드 보내기|이메일 인증|인증 앱|백업 코드|"
        r"계속|확인|취소)$", re.I
    )
    safe = set()
    kinds = {}
    e = 0
    for c in challenge_controls():
        typ = ctype(c)
        if typ in ("Button","Hyperlink","MenuItem","RadioButton","TabItem","ListItem","Text","Custom"):
            kinds[typ] = kinds.get(typ, 0) + 1
            n = label(c)
            if phrases.fullmatch(n):
                safe.add(f"{typ}:{n}")
        elif typ == "Edit":
            e += 1
    credential_edit_labels = [
        label(c) for c in challenge_controls() if ctype(c) == "Edit"
    ]
    prior_login_fields = (
        any(re.search(r"username|user name|사용자 이름", n) for n in credential_edit_labels)
        and any(re.search(r"password|비밀번호", n) for n in credential_edit_labels)
    )
    official_captcha_hint = any(
        re.search(r"captcha|arkose|challenge verification|보안 문자|보안 확인", label(c), re.I)
        for c in challenge_controls()
    )
    print("SAFE_2FA_CONTEXT: primary_form_still_exposed=%s captcha_hint=%s" %
          (prior_login_fields, official_captcha_hint), flush=True)
    print("SAFE_2FA_UI: " + ", ".join(sorted(safe)[:32]), flush=True)
    print("SAFE_2FA_UI_COUNTS: edits=%d menuitems=%d radios=%d listitems=%d buttons=%d texts=%d" % (
        e,kinds.get("MenuItem",0),kinds.get("RadioButton",0),
        kinds.get("ListItem",0),kinds.get("Button",0),kinds.get("Text",0)
    ),flush=True)
    # Diagnostic metadata, deliberately boolean-only. Do not expose free-form
    # text, AutomationIds, window titles, account names or masked emails.
    for i, item in enumerate(
        [x for x in challenge_controls() if ctype(x) in ("MenuItem", "RadioButton", "ListItem")][:8]
    ):
        raw = label(item)
        meta = getattr(item, "element_info", None)
        aid = str(getattr(meta, "automation_id", "") or "").lower()
        hint = str(getattr(meta, "help_text", "") or "").lower()
        try:
            nested = [label(y) for y in item.descendants() if ctype(y) in ("Text", "Button", "Hyperlink")]
        except Exception:
            nested = []
        categories = {
            "passkey": r"passkey|패스키|security key|보안 키",
            "device": r"another device|other device|다른 기기|quick login|빠른 로그인",
            "authenticator": r"authenticator|인증 앱",
            "backup": r"backup|recovery|백업|복구",
            "sms": r"phone|sms|text message|휴대전화|문자",
            "email": r"e-?mail|이메일|(?:\*|•|·){2,}.{0,30}@",
            "captcha": r"captcha|arkose|보안 확인",
            "one_time_code": r"one.time code|일회용 코드",
        }
        tags = [key for key, phrase in categories.items()
                if re.search(phrase, raw + " " + aid + " " + hint, re.I)]
        print("SAFE_2FA_CHOICE_SHAPE_%d: kind=%s, named=%s, name_email=%s, id_email=%s, help_email=%s, children=%d, child_email=%s, categories=%s" % (
            i,ctype(item),bool(raw),bool(re.search(r"e-?mail|이메일",raw)),
            bool(re.search(r"e-?mail|이메일",aid)),bool(re.search(r"e-?mail|이메일",hint)),
            len(nested),any(bool(re.search(r"e-?mail|이메일",n)) for n in nested),
            ",".join(tags) or "unclassified"),flush=True)


def find_email_method(cs):
    """Find a single visible email method in Roblox's opened 2FA selector.

    Some Windows accessibility trees expose the method name on a nested
    Text control instead of the clickable MenuItem. Never select a generic
    menu item based on its position or an unverified bounding box.
    """
    eligible = ("MenuItem", "RadioButton", "ListItem", "Button", "Hyperlink")
    # Roblox may show a masked destination without spelling out "email".
    # Only a MASKED address inside a Roblox verified challenge may match.
    email = re.compile(
        r"e-?mail|이메일|[a-z0-9._+-]{0,6}(?:\*|•|·){2,}[a-z0-9._+-]{0,6}"
        r"@[a-z0-9.-]+\.[a-z]{2,}",
        re.I,
    )
    excluded = re.compile(
        r"settings|change|remove|disable|account recovery|"
        r"설정|변경|삭제|복구", re.I
    )
    matches = []
    for control in cs:
        if ctype(control) not in eligible:
            continue
        name = label(control)
        # Do not let email-related metadata on the underlying login form
        # impersonate an authentication-method button.
        if not control.is_visible() or not control.is_enabled():
            continue
        if re.fullmatch(r"(?:confirm|verify|continue|submit|next|log in|login|sign in|cancel|back|more options|username(?:, email, or phone)?|email or phone|username or email|forgot (?:password|username)|확인|계속|다음|로그인|취소|뒤로|다른 방법)", name, re.I):
            continue
        if ctype(control) in ("Button", "Hyperlink") and not (
            re.fullmatch(r"(?:e-?mail|이메일|email code|email verification|(?:use|choose|verify with|verify through) e-?mail|(?:send|receive|get)(?: a| the)?(?: verification)? code (?:by|via|to) e-?mail|email me a code|send email|이메일로 (?:코드 (?:보내기|받기)|인증)|이메일 인증)", name, re.I)
            or re.fullmatch(r"(?:send(?: verification)? code to |to )?[a-z0-9._+-]{0,6}(?:\*|•|·){2,}[a-z0-9._+-]{0,6}@[a-z0-9.-]+\.[a-z]{2,}", name, re.I)
        ):
            continue
        # UIA sometimes exposes a verification method through AutomationId
        # or HelpText rather than Name. Accept these only for an existing
        # in-page Roblox method control, with the same exclusion rules.
        info = getattr(control, "element_info", None)
        alt = [
            str(getattr(info, "automation_id", "") or "").strip().lower(),
            str(getattr(info, "help_text", "") or "").strip().lower(),
        ]
        # Some official Roblox menus expose a name only through the UIA
        # ValuePattern. Inspect it exclusively as an in-memory category,
        # never print or serialize the value (it could contain masked email).
        try:
            value = str(control.get_value() or "").strip().lower()
            if len(value) <= 120:
                alt.append(value)
        except Exception:
            pass
        if not email.search(name) and any(
            email.search(x) and not excluded.search(x) and len(x) <= 120
            for x in alt
        ):
            name = next(x for x in alt
                        if email.search(x) and not excluded.search(x) and len(x) <= 120)
        if not email.search(name) or excluded.search(name):
            try:
                # Even a generic nonempty MenuItem name ("Choose method")
                # may contain a child Text that uniquely identifies Email.
                # The old code checked descendants ONLY for empty names.
                names = [
                    label(child) for child in control.descendants()
                    if ctype(child) in ("Text", "Button", "Hyperlink")
                ]
                hits = [n for n in names
                        if n and len(n) <= 120 and email.search(n)
                        and not excluded.search(n)]
                if len(hits) == 1 and not excluded.search(name):
                    name = hits[0]
            except Exception:
                pass
        if not name or len(name) > 120:
            continue
        if email.search(name) and not excluded.search(name):
            matches.append(control)
    if len(matches) == 1:
        return matches[0]
    # Roblox's native selector represents the SAME Email choice as a
    # clickable Button nested within a ListItem. Treat exactly this pair
    # as one choice; unrelated/ambiguous email options still fail closed.
    if len(matches) == 2:
        types = {ctype(c) for c in matches}
        names = {label(c) for c in matches}
        if types == {"Button", "ListItem"} and names == {"email"}:
            return next(c for c in matches if ctype(c) == "Button")
    return None



def visual_email_choice():
    """Guarded WGC/DXGI + SendInput fallback for the matched official host.

    Runs only after the official Roblox 2FA UIA method search failed. A
    screenshot is processed only in memory, and OCR words are never logged.
    """
    if os.environ.get("ROBLOX_PRIMARY_SUBMITTED") != "1":
        return False
    mode = os.environ.get("ROBLOX_LOGIN_MODE", "")
    if mode not in ("native", "browser"):
        return False
    try:
        from visual_twofactor import try_visual_email
        pmap = {p.info["pid"]: (p.info.get("name") or "").lower()
                for p in psutil.process_iter(attrs=("pid", "name"))}
        edge, studio = [], []
        for window in Desktop(backend="uia").windows():
            if not window.is_visible():
                continue
            exe = pmap.get(window.element_info.process_id, "")
            if exe == "msedge.exe" and verified_edge_origin(window):
                edge.append(window)
            if exe == "robloxstudiobeta.exe":
                studio.append(window)
        _, win = select_challenge_host(edge, studio, mode)
        if win is None:
            return False
        # Keep the same verified host pinned throughout the two-frame probe.
        def fresh_controls():
            if not win.is_visible():
                return []
            if mode == "browser" and not verified_edge_origin(win):
                return []
            if mode == "native":
                if psutil.Process(win.element_info.process_id).name().lower() != "robloxstudiobeta.exe":
                    return []
                return [c for c in win.descendants() if c.is_visible()]
            bounds = win.rectangle()
            return [c for c in win.descendants()
                    if c.is_visible() and in_browser_content(c.rectangle(), bounds)]
        return try_visual_email(win, fresh_controls)
    except Exception:
        print("VISUAL_2FA_DIAG: safe_visual_discovery_unavailable", flush=True)
        return False


def find_email_send_confirmation(cs):
    """Unique official email delivery action; never fill or change a destination."""
    if any(re.search(r"captcha|arkose|authenticator|backup code|security key|보안 문자|인증 앱|백업 코드|보안 키", label(c), re.I) for c in cs):
        return None
    explicit = re.compile(
        r"^(?:send (?:a |the )?(?:verification |security )?code (?:to (?:my |your )?email|via email|by email)|"
        r"email (?:me )?(?:a |the )?(?:verification )?code|send (?:me )?an email code|"
        r"이메일로 (?:인증 )?코드 (?:보내기|전송)|이메일 (?:인증 )?코드 (?:보내기|전송))$", re.I)
    edits = distinct_visible_edits(cs)
    if len(edits)>1:
        return None
    # Browser variant observed: one destination input and a literal Send code.
    # Require independent email evidence and an existing address. Never enter
    # a new address, read a password field, or treat an OTP as a destination.
    destination_ok = False
    if edits:
        field = edits[0]
        name = label(field)
        if re.search(r"password|username|user name|phone|sms|code|비밀번호|사용자|전화|코드",name,re.I):
            return None
        email_context = bool(re.search(r"e-?mail|이메일",name,re.I)) or any(
            ctype(c) == "Text" and re.search(r"(?:send|sent|delivery|receive).{0,80}(?:e-?mail)|(?:e-?mail).{0,80}(?:code|address)|이메일",label(c),re.I)
            for c in cs)
        if not email_context:
            return None
        try:
            # Validate only shape in memory; never emit a destination value.
            v = str(field.get_value() or "").strip()
            destination_ok = bool(re.fullmatch(r"[^\s@]{1,100}@[a-z0-9*•·.-]{1,100}\.[a-z*•·]{2,24}",v,re.I))
        except Exception:
            return None
        if not destination_ok:
            return None
    matches = []
    for c in cs:
        try:
            name = label(c)
            accepted = bool(explicit.fullmatch(name)) or (destination_ok and bool(re.fullmatch(r"send code|코드 보내기|코드 전송",name,re.I)))
            if ctype(c) in ("Button","Hyperlink") and accepted and c.is_visible() and c.is_enabled():
                matches.append(c)
        except Exception:
            continue
    return matches[0] if len(matches)==1 else None


def find_auth_alternatives(cs):
    """Select a unique enabled, explicitly named in-page method menu."""
    pattern = re.compile(r"^(?:more options|more ways|other methods|other options|other verification methods|try another method|try another way|use another method|choose another way to verify|choose another verification method|different method|다른 방법|다른 인증 수단|다른 방법으로 인증)$", re.I)
    hits = [c for c in cs if ctype(c) in ("Button", "Hyperlink", "MenuItem")
            and pattern.fullmatch(label(c)) and c.is_visible() and c.is_enabled()]
    return hits[0] if len(hits) == 1 else None


def prefer_auth_alternatives(cs):
    """An exposed login form plus a method menu is not an email method."""
    edits = distinct_visible_edits(cs)
    has_user = any(re.search(r"username|user name|사용자 이름", label(c), re.I) for c in edits)
    has_password = any(re.search(r"password|비밀번호", label(c), re.I) for c in edits)
    return has_user and has_password and find_auth_alternatives(cs) is not None


def native_visible_method_menu(cs):
    """Permit a single visual inspection, not a click, of an already-open native method menu."""
    if distinct_visible_edits(cs):
        return False
    if any(re.search(r"captcha|arkose|security key|passkey|보안 문자|보안 키|패스키", label(c), re.I)
           for c in cs if ctype(c) != "MenuItem"):
        return False
    menu = [c for c in cs if ctype(c) == "MenuItem" and c.is_visible() and c.is_enabled()]
    confirm = [c for c in cs if ctype(c) == "Button" and label(c) in ("confirm", "verify", "확인", "인증")
               and c.is_visible() and c.is_enabled()]
    return 2 <= len(menu) <= 8 and len(confirm) == 1


def choose_email():
    """Use official Roblox email 2FA choice, never Edge's toolbar menu."""
    alternatives_opened = False
    visual_attempted = False
    for stage in range(16):
        if success(studio_only_controls()):
            print("STUDIO_LOGIN_UI_VERIFIED_DURING_EMAIL_DISCOVERY", flush=True)
            return True
        cs = challenge_controls()
        if cs and find_code_edit(cs):
            print("EMAIL_DEFAULT_CODE_FORM_FOUND_DURING_DISCOVERY", flush=True)
            return True
        if not cs:
            if stage % 4 == 0:
                print("ROBLOX_2FA_PAGE_NOT_ACCESSIBLE: browser content not ready.", flush=True)
            time.sleep(2)
            continue

        method = None if not alternatives_opened and prefer_auth_alternatives(cs) else find_email_method(cs)
        if method is not None:
            try:
                method.click_input()
                print("EMAIL_METHOD_SELECTED: uniquely labeled Roblox challenge item.", flush=True)
                time.sleep(3)
                return True
            except Exception:
                pass

        # Only use an explicitly labeled, in-page Roblox verification control.
        # Generic Microsoft Edge 'More options' is outside challenge_controls().
        if not alternatives_opened:
            other = find_auth_alternatives(cs)
            if other is not None:
                try:
                    other.click_input()
                    alternatives_opened = True
                    print("ROBLOX_2FA_PAGE_ALTERNATIVES_OPENED.", flush=True)
                    time.sleep(3)
                    safe_choice_diagnostics()
                except Exception:
                    pass
        # Accessibility labels may be missing in the official challenge.
        # Only when its alternative-method menu is already open, run a
        # bounded, one-shot in-memory visual probe. It may click ONE UIA
        # target if OCR strongly verifies an Email choice across two frames.
        already_open_native = (os.environ.get("ROBLOX_LOGIN_MODE") == "native"
                               and native_visible_method_menu(cs))
        if (alternatives_opened or already_open_native) and not visual_attempted:
            visual_attempted = True
            if already_open_native:
                print("NATIVE_2FA_EXISTING_MENU_VISUAL_INSPECTION", flush=True)
            if visual_email_choice():
                print("EMAIL_METHOD_SELECTED: visually verified official email choice.", flush=True)
                time.sleep(3)
                return True
        time.sleep(2)
    safe_choice_diagnostics()
    return False


def submit_primary_login():
    began = time.monotonic()
    deadline = began + 120
    relaunched = False
    last_diag = began
    while time.monotonic() < deadline:
        cs = controls()
        if time.monotonic() - last_diag > 18:
            print("LOGIN_UI_DIAG: visible_windows=%d edit_fields=%d login_buttons=%d" % (
                len(windows()),
                sum(1 for c in cs if ctype(c) == "Edit"),
                sum(1 for c in cs if ctype(c) == "Button" and LOGIN.fullmatch(label(c))),
            ), flush=True)
            last_diag = time.monotonic()
        if not relaunched and time.monotonic() - began > 25:
            exe = os.environ.get("STUDIO_EXE")
            if exe:
                subprocess.Popen([exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                print("LOGIN_GUI_RELAUNCH: explicit Studio launch attempted.", flush=True)
            relaunched = True
        # Use one official login window at a time. A second Studio window may
        # have an independent WebView2 form and must not make the field count ambiguous.
        for win in windows():
            try:
                panel = [x for x in win.descendants() if x.is_visible()]
            except Exception:
                continue
            edits = [x for x in panel if ctype(x) == "Edit"]
            user_fields = [x for x in edits if re.search(r"username|email|phone|사용자 이름|이메일", label(x))]
            pw_fields = [x for x in edits if re.search(r"password|비밀번호", label(x))]
            btn = find_button(panel, LOGIN)
            if len(user_fields) == len(pw_fields) == 1 and btn is not None:
                user_fields[0].set_edit_text(USER)
                pw_fields[0].set_edit_text(PASSWORD)
                btn.click_input()
                print("ROBLOX_LOGIN_SUBMITTED: official GUI form submitted.", flush=True)
                return True
        time.sleep(2)
    return False


print("Studio GUI: beginning official Roblox sign-in.", flush=True)
def interactive_auth_enabled():
    if os.environ.get("ROBLOX_INTERACTIVE_AUTH_ENABLED") != "1":
        return False
    if not os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL"):
        return False
    exe = os.environ.get("VNC_SERVER_EXE", "")
    return bool(exe and os.path.isfile(exe))


def interactive_auth_timeout_seconds():
    raw = os.environ.get("ROBLOX_INTERACTIVE_AUTH_TIMEOUT_SECONDS", "600")
    try:
        val = int(raw)
    except ValueError:
        val = 600
    return max(120, min(900, val))


def _focus_challenge_once():
    try:
        _, host_win = challenge_host_window()
        if host_win is not None:
            host_win.set_focus()
    except Exception:
        pass


def wait_for_interactive_auth(info):
    """Open temporary Cloudflare-Access-gated noVNC for direct owner auth, then auto-revoke and resume."""
    from vnc_session import VncAuthSession

    timeout_sec = interactive_auth_timeout_seconds()
    kind = info.get("kind", "USER_INTERACTIVE_AUTH_REQUIRED")
    signals = list(info.get("signals") or [])
    _focus_challenge_once()
    initial_studio_count = len(studio_only_controls())

    with VncAuthSession(
        classification=kind,
        ttl_seconds=timeout_sec,
        reason="interactive_auth",
        smoke=False,
    ) as vnc:
        _beacon(
            "awaiting_user_auth",
            classification=kind,
            user_action="complete_interactive_auth_via_viewer",
            wait_seconds=timeout_sec,
            signals=signals,
        )
        print(
            "INTERACTIVE_AUTH_VIEWER_OPEN: classification=%s ttl_seconds=%d" % (kind, timeout_sec),
            flush=True,
        )
        deadline = time.monotonic() + timeout_sec
        started = time.monotonic()
        last_update = 0.0
        opaque_streak = 0
        handoff_clicked = False

        while time.monotonic() < deadline:
            if vnc.owner_closed_event.is_set():
                vnc.close(auth_completed=False, automation_resumed=False, reason="owner_closed")
                print("INTERACTIVE_AUTH_OWNER_CLOSED", flush=True)
                return "owner_closed"

            manual_resume = vnc.resume_event.is_set()
            if manual_resume:
                vnc.resume_event.clear()

            studio_cs = studio_only_controls()
            if success(studio_cs):
                vnc.close(auth_completed=True, automation_resumed=True, reason="studio_verified")
                print("INTERACTIVE_AUTH_SUCCEEDED_STUDIO_VERIFIED", flush=True)
                return "verified"

            page = challenge_controls()
            code_edits = find_code_edit(page)
            if code_edits:
                recheck = classify_challenge(
                    page,
                    has_code_edit=True,
                    has_email_method=find_email_method(page) is not None,
                    has_more_options=find_auth_alternatives(page) is not None,
                )
                if recheck["kind"] == "EMAIL_OTP_FORM":
                    vnc.close(auth_completed=True, automation_resumed=True, reason="email_2fa_ready")
                    print("INTERACTIVE_AUTH_ADVANCED_TO_EMAIL_2FA", flush=True)
                    return "email_code_ready"

            if not handoff_clicked and (manual_resume or vnc.viewer_ever_connected.is_set()):
                handoff_clicked = try_browser_studio_handoff()

            if opaque_studio_ready(studio_cs, page):
                if manual_resume or (
                    (vnc.viewer_ever_connected.is_set() or len(studio_cs) > initial_studio_count)
                    and time.monotonic() - started >= 15
                ):
                    opaque_streak += 1
                    if manual_resume or opaque_streak >= 2:
                        vnc.close(auth_completed=True, automation_resumed=True, reason="opaque_studio_resume")
                        print("INTERACTIVE_AUTH_OPAQUE_STUDIO_RESUMING_VIA_EDITFILE", flush=True)
                        return "opaque"
            else:
                opaque_streak = 0

            now = time.monotonic()
            if now - last_update >= 15:
                vnc.update(
                    state="user_connected" if vnc.viewer_ever_connected.is_set() else "awaiting_user_auth",
                    classification=kind,
                )
                print(
                    "INTERACTIVE_AUTH_WAITING: classification=%s remaining_seconds=%d viewer_connected=%s"
                    % (kind, max(0, int(deadline - now)), str(vnc.viewer_ever_connected.is_set()).lower()),
                    flush=True,
                )
                last_update = now

            vnc.resume_event.wait(timeout=4.0)

        vnc.close(auth_completed=False, automation_resumed=False, reason="timeout")
        print("INTERACTIVE_AUTH_TIMED_OUT: classification=%s" % kind, flush=True)
        return "timeout"


if success(studio_only_controls()):
    print("STUDIO_LOGIN_PREEXISTING: edit window already authenticated.", flush=True)
    sys.exit(0)
if os.environ.get("ROBLOX_INTERACTIVE_AUTH_ONLY") == "1" and interactive_auth_enabled():
    USER = ""
    PASSWORD = ""
    outcome = wait_for_interactive_auth({"kind": "USER_INTERACTIVE_AUTH_REQUIRED", "signals": ["login_ui_fallback"]})
    if outcome == "verified":
        sys.exit(0)
    if outcome == "opaque":
        sys.exit(12)
    if outcome != "email_code_ready":
        _beacon("blocked", classification="USER_INTERACTIVE_AUTH_REQUIRED", user_action="inspect_safe_ui_diagnostics", exit_code=EXIT_UI_UNRECOGNIZED)
        sys.exit(EXIT_UI_UNRECOGNIZED)
    os.environ["ROBLOX_PRIMARY_SUBMITTED"] = "1"
submitted = os.environ.get("ROBLOX_PRIMARY_SUBMITTED") == "1"
if submitted:
    print("ROBLOX_PRIMARY_LOGIN_ALREADY_SUBMITTED: verified %s login GUI stage completed." % os.environ.get("ROBLOX_LOGIN_MODE","unknown"),flush=True)
else:
    submitted = submit_primary_login()
USER = ""
PASSWORD = ""
if not submitted:
    raise SystemExit("LOGIN_CONTROLS_NOT_ACCESSIBLE")

# If email verification is configured as the default 2FA method, Roblox may
# present the code form immediately, without a mobile-app approval challenge.
# Use only a Roblox-titled Edge document (not browser chrome or a generic Edit).
page = challenge_controls()
if page and find_code_edit(page):
    print("EMAIL_CODE_FORM_READY: default official Roblox code form detected.", flush=True)
    print("OTP_RELAY_READY: encrypted run-bound email code is required.", flush=True)
    code = wait_for_code(timeout=540)
    enter_code(code)
    code = ""
    outcome = await_studio(time.monotonic() + 180)
    if outcome == "opaque":
        print("EMAIL_DEFAULT_METHOD_OPAQUE_STUDIO_UI: deferring proof to isolated EditFile.", flush=True)
        sys.exit(12)
    if not outcome:
        raise SystemExit("EMAIL_CODE_SUBMITTED_BUT_LOGIN_NOT_VERIFIED")
    print("EMAIL_DEFAULT_METHOD_SUCCEEDED.", flush=True)
    sys.exit(0)

# The account owner has enabled email 2FA. Prefer verified email challenge
# controls *before* treating the second-device approval prompt as primary.
# Roblox can independently require a second-device login confirmation on a
# new/ephemeral Windows runner even with Email 2SV enabled. Do not bypass it.
print("EMAIL_2FA_PRIORITY: checking official email code and method before device approval.", flush=True)
email_selected = choose_email()
if success(studio_only_controls()):
    print("STUDIO_LOGIN_UI_VERIFIED_AFTER_EMAIL_DISCOVERY", flush=True)
    sys.exit(0)

# Classify the active Roblox security screen precisely before deciding
# whether to fail closed immediately (CAPTCHA, rate limit, unsupported method,
# login error) or wait for genuine user Second-Device Approval + auto-resume.
if not email_selected:
    page = challenge_controls()
    info = classify_challenge(
        page,
        external_webauthn=has_external_webauthn_dialog(),
        has_code_edit=bool(find_code_edit(page)),
        has_email_method=find_email_method(page) is not None,
        has_more_options=find_auth_alternatives(page) is not None,
    )
    if info["kind"] in ("EMBEDDED_CHALLENGE_IFRAME_UNCLASSIFIED", "UI_UNRECOGNIZED_OR_ACCESSIBILITY_GAP"):
        _, host_win = challenge_host_window()
        ocr_lines = inspect_challenge_ocr_in_memory(host_win)
        if ocr_lines:
            info = classify_challenge(
                page,
                ocr_lines=ocr_lines,
                external_webauthn=has_external_webauthn_dialog(),
                has_code_edit=bool(find_code_edit(page)),
                has_email_method=find_email_method(page) is not None,
                has_more_options=find_auth_alternatives(page) is not None,
            )
    print(format_classification_log(info), flush=True)

    # Rate limit / lockout always fails closed without retrying.
    if info["kind"] == "RATE_LIMIT_OR_LOCKOUT":
        _beacon("blocked", classification=info["kind"], user_action=info["user_action"], exit_code=EXIT_RATE_LIMIT, signals=info["signals"])
        print("AUTH_BLOCKED_RATE_LIMIT_OR_LOCKOUT: Roblox rate limit or lockout active; cooldown required.", flush=True)
        sys.exit(EXIT_RATE_LIMIT)

    # When owner-authenticated temporary noVNC is enabled, hand off any
    # human-solvable challenge (CAPTCHA, iframe, device/passkey/OTP, login UI)
    # directly to the owner without solving/bypassing anything automatically.
    if interactive_auth_enabled() and info["kind"] in (
        "CAPTCHA_CHALLENGE_CONFIRMED",
        "EMBEDDED_CHALLENGE_IFRAME_UNCLASSIFIED",
        "DEVICE_APPROVAL_REQUIRED",
        "PASSKEY_OR_SECURITY_KEY_REQUIRED",
        "AUTHENTICATOR_APP_REQUIRED",
        "BACKUP_CODE_OR_SMS_REQUIRED",
        "QUICK_LOGIN_AVAILABLE",
        "CREDENTIAL_OR_LOGIN_ERROR",
        "UI_UNRECOGNIZED_OR_ACCESSIBILITY_GAP",
    ):
        outcome = wait_for_interactive_auth(info)
        if outcome == "verified":
            sys.exit(0)
        if outcome == "opaque":
            sys.exit(12)
        if outcome == "email_code_ready":
            email_selected = True
        else:
            exit_code = info["exit_code"] if info["exit_code"] else EXIT_UI_UNRECOGNIZED
            _beacon("blocked", classification=info["kind"], user_action=info["user_action"], exit_code=exit_code, signals=info["signals"])
            print("AUTH_BLOCKED_AFTER_INTERACTIVE_AUTH: kind=%s outcome=%s exit_code=%d" % (info["kind"], outcome, exit_code), flush=True)
            sys.exit(exit_code)

    # Fallback when interactive viewer is disabled: fail closed on CAPTCHA,
    # login error, or unsupported methods, and wait only on device approval.
    if not email_selected and info["kind"] == "CAPTCHA_CHALLENGE_CONFIRMED":
        _beacon("blocked", classification=info["kind"], user_action=info["user_action"], exit_code=EXIT_CAPTCHA_CONFIRMED, signals=info["signals"])
        print("AUTH_BLOCKED_CAPTCHA_CONFIRMED: official anti-bot challenge detected; stopping without bypass.", flush=True)
        sys.exit(EXIT_CAPTCHA_CONFIRMED)
    if not email_selected and info["kind"] == "CREDENTIAL_OR_LOGIN_ERROR":
        _beacon("blocked", classification=info["kind"], user_action=info["user_action"], exit_code=EXIT_LOGIN_ERROR, signals=info["signals"])
        print("AUTH_BLOCKED_LOGIN_ERROR: Roblox rejected login or reported an error.", flush=True)
        sys.exit(EXIT_LOGIN_ERROR)
    if not email_selected and info["kind"] in (
        "PASSKEY_OR_SECURITY_KEY_REQUIRED",
        "AUTHENTICATOR_APP_REQUIRED",
        "BACKUP_CODE_OR_SMS_REQUIRED",
        "QUICK_LOGIN_AVAILABLE",
    ):
        _beacon("blocked", classification=info["kind"], user_action=info["user_action"], exit_code=EXIT_UNSUPPORTED_METHOD, signals=info["signals"])
        print("AUTH_BLOCKED_UNSUPPORTED_METHOD: kind=%s requires owner configuration or alternate official flow." % info["kind"], flush=True)
        sys.exit(EXIT_UNSUPPORTED_METHOD)

    wait_sec = 0 if email_selected else (device_approval_wait_seconds() if info["kind"] == "DEVICE_APPROVAL_REQUIRED" else 35)
    if not email_selected and info["kind"] == "DEVICE_APPROVAL_REQUIRED":
        _beacon("awaiting_device_approval", classification=info["kind"], user_action=info["user_action"], wait_seconds=wait_sec, signals=info["signals"])
        print("AUTH_USER_ACTION_REQUIRED: kind=DEVICE_APPROVAL_REQUIRED wait_seconds=%d" % wait_sec, flush=True)
    elif not email_selected:
        print("EMAIL_2FA_NOT_OFFERED_BY_CURRENT_CHALLENGE: bounded observation for delayed email method or approval (%ds)." % wait_sec, flush=True)

    initial_studio_count = len(studio_only_controls())
    deadline = time.monotonic() + wait_sec
    last_notice = 0
    opaque_streak = 0
    handoff_clicked = False
    while not email_selected and time.monotonic() < deadline:
        studio_cs = studio_only_controls()
        if success(studio_cs):
            print("APP_APPROVAL_SUCCEEDED_RESUMING_SESSION.", flush=True)
            sys.exit(0)
        page = challenge_controls()
        if find_code_edit(page):
            print("EMAIL_CODE_FORM_READY_AFTER_DEVICE_CHALLENGE", flush=True)
            email_selected = True
            break
        method = find_email_method(page)
        if method is not None:
            try:
                method.click_input()
                print("EMAIL_METHOD_SELECTED_AFTER_DEVICE_CHALLENGE", flush=True)
                email_selected = True
                break
            except Exception:
                pass
        if not handoff_clicked:
            handoff_clicked = try_browser_studio_handoff()
        # If user approved on another device and Studio transitioned from the
        # pre-login opaque screen to a settled post-login opaque Start Page
        # while the Edge challenge cleared, defer final proof to EditFile.
        if info["kind"] == "DEVICE_APPROVAL_REQUIRED" and len(studio_cs) > initial_studio_count and opaque_studio_ready(studio_cs, page):
            opaque_streak += 1
            if opaque_streak >= 2:
                print("APP_APPROVAL_OPAQUE_STUDIO_UI_RESUMING_VIA_EDITFILE.", flush=True)
                sys.exit(12)
        else:
            opaque_streak = 0
        if time.monotonic() - last_notice >= 20:
            print("AUTH_WAIT_PENDING: kind=%s remaining_seconds=%d" % (info["kind"], max(0, int(deadline - time.monotonic()))), flush=True)
            last_notice = time.monotonic()
        time.sleep(3)

if not email_selected:
    if await_studio(time.monotonic() + 8) == "verified":
        sys.exit(0)
    exit_code = info["exit_code"] if info["exit_code"] else EXIT_UI_UNRECOGNIZED
    _beacon("blocked", classification=info["kind"], user_action=info["user_action"], exit_code=exit_code, signals=info["signals"])
    print("AUTH_BLOCKED_FINAL: kind=%s exit_code=%d" % (info["kind"], exit_code), flush=True)
    sys.exit(exit_code)

# Email method selected or code form already present. Never assume a click
# succeeded in delivering mail; the official code input must actually exist.
code_deadline = time.monotonic() + 75
next_diag = 0
email_confirmation_attempted = False
while time.monotonic() < code_deadline:
    if success(studio_only_controls()):
        print("STUDIO_LOGIN_COMPLETED_WHILE_WAITING_FOR_CODE_FORM", flush=True)
        sys.exit(0)
    page = challenge_controls()
    if find_code_edit(page):
        break
    if not email_confirmation_attempted:
        confirmation = find_email_send_confirmation(page)
        if confirmation is not None:
            # At most one distinct delivery confirmation; never retry or
            # select a generic button, alternate method or separate challenge.
            email_confirmation_attempted = True
            try:
                confirmation.click_input()
                print("EMAIL_EXPLICIT_DELIVERY_CONFIRMATION_CLICKED", flush=True)
            except Exception:
                print("EMAIL_EXPLICIT_DELIVERY_CONFIRMATION_UNAVAILABLE", flush=True)
            time.sleep(2)
            continue
    if time.monotonic() >= next_diag:
        # Boolean/count-only diagnostics, never any code, email or raw page text.
        edits = distinct_visible_edits(page)
        print("EMAIL_FORM_WAIT: controls=%d distinct_edits=%d code_labels=%d verify_buttons=%d" % (
            len(page), len(edits), sum(bool(CODE.search(label(c))) for c in edits),
            sum(ctype(c) == "Button" and bool(VERIFY.fullmatch(label(c))) for c in page)
        ), flush=True)
        safe_choice_diagnostics()
        next_diag = time.monotonic() + 20
    time.sleep(2)
else:
    raise SystemExit("EMAIL_CODE_FORM_NOT_PRESENT_AFTER_OFFICIAL_CHALLENGE")

print("EMAIL_CODE_FORM_READY: uniquely accessible official Roblox verification input.", flush=True)
_beacon("awaiting_email_2fa", classification="EMAIL_OTP_FORM")
print("OTP_RELAY_READY: awaiting per-run RSA-encrypted Gmail verification code.", flush=True)
code = wait_for_code(timeout=540)
enter_code(code)
code = ""
outcome = await_studio(time.monotonic() + 180)
if outcome == "opaque":
    print("EMAIL_2FA_OPAQUE_STUDIO_UI: deferring signed-in proof to isolated EditFile.", flush=True)
    sys.exit(12)
if not outcome:
    raise SystemExit("EMAIL_CODE_SUBMITTED_BUT_STUDIO_LOGIN_NOT_VERIFIED")
print("EMAIL_2FA_STUDIO_LOGIN_SUCCEEDED.", flush=True)
