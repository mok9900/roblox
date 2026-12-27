"""Enable official Roblox Studio MCP via the signed-in local Place editor.

Roblox 2026: Assistant (right mezzanine) > … > Manage MCP Servers
or Assistant > … > Settings > MCP Servers > Enable Studio as MCP server.
Never click an unnamed object unless a unique, official Assistant tooltip
has identified that exact control. Never use screen captures or inspect URLs.
"""
import os
import re
import time
import psutil
from pywinauto import Desktop, mouse
from editor_watch import observe

ASSISTANT = re.compile(r"(?:ai\s+)?assistant|어시스턴트", re.I)
MCP_MENU = re.compile(r"^(?:manage mcp servers|mcp 서버 관리|mcp 서버 관리하기)$", re.I)
MCP_SETTINGS = re.compile(r"^(?:mcp servers|mcp 서버)$", re.I)
ENABLE = re.compile(
    r"(?:enable studio as (?:an? )?mcp server|studio를 mcp 서버로 활성화)",
    re.I
)
OVERFLOW = re.compile(r"^(?:\.\.\.|…|⋯|more|more options|더보기|추가 옵션)$", re.I)
SETTINGS = re.compile(r"^(?:settings|설정)$", re.I)
ALLOWED = ("button", "menuitem", "hyperlink", "tabitem", "checkbox", "listitem", "custom")


def studio_pids():
    return {
        p.info["pid"] for p in psutil.process_iter(attrs=("pid", "name"))
        if (p.info.get("name") or "").lower() == "robloxstudiobeta.exe"
    }


def studio_related_pids():
    """Include only Studio-owned WebView2 descendants, never unrelated Edge.

    Recent Studio Assistant UI may be hosted in an isolated WebView2 process
    and thus absent from RobloxStudioBeta.exe's own UIA subtree.
    """
    roots = studio_pids()
    descendants = set(roots)
    for pid in roots:
        try:
            descendants.update(c.pid for c in psutil.Process(pid).children(recursive=True))
        except Exception:
            continue
    return descendants


def studio_windows():
    pids = studio_related_pids()
    out = []
    for window in Desktop(backend="uia").windows():
        try:
            if window.is_visible() and window.element_info.process_id in pids:
                out.append(window)
        except Exception:
            continue
    return out


def controls():
    out = []
    for win in studio_windows():
        try:
            out.extend(c for c in win.descendants() if c.is_visible())
        except Exception:
            continue
    return out


def attr(c, field):
    try:
        return str(getattr(c.element_info, field, "") or "").strip().lower()
    except Exception:
        return ""


def kind(c):
    return attr(c, "control_type")


def safe_name(c):
    return attr(c, "name")


def assistant_metadata(c):
    return any(ASSISTANT.search(attr(c, field))
               for field in ("name", "automation_id", "help_text"))


def click_unique(pattern, timeout=10, *, types=ALLOWED):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        cs = [c for c in controls()
              if kind(c) in tuple(t.lower() for t in types) and pattern.fullmatch(safe_name(c))]
        # Never pick the first of several identically named buttons.
        if len(cs) == 1:
            try:
                cs[0].click_input()
                return True
            except Exception:
                pass
        time.sleep(1)
    return False


def top_right(win, c):
    try:
        wr, cr = win.rectangle(), c.rectangle()
        cx, cy = (cr.left + cr.right)/2, (cr.top + cr.bottom)/2
        return (wr.width() >= 580 and wr.height() >= 400
                and wr.left + .55*wr.width() <= cx < wr.right
                and wr.top <= cy < wr.top + 170
                and 8 <= cr.width() <= 170 and 8 <= cr.height() <= 100)
    except Exception:
        return False


def tooltip_assistant():
    names = set()
    for w in Desktop(backend="uia").windows():
        try:
            if (w.is_visible() and w.element_info.control_type == "ToolTip"
                    and w.element_info.process_id in studio_related_pids()):
                name = (w.element_info.name or "").strip().lower()
                if name in ("assistant", "ai assistant", "어시스턴트"):
                    names.add(name)
        except Exception:
            continue
    return bool(names)


def assistant_topbar():
    """Use only unique labeled controls or a fresh official tooltip.

    On some Studio builds the mezzanine Assistant icon is unlabeled in UIA.
    In that case, hover over the top-right Studio buttons and require a
    unique Assistant tooltip before clicking. Never blindly click coordinates.
    """
    candidates = []
    for w in studio_windows():
        try:
            for c in w.descendants():
                if not c.is_visible() or kind(c) not in ("button", "hyperlink", "custom"):
                    continue
                if top_right(w, c):
                    candidates.append(c)
        except Exception:
            continue
    labeled = [c for c in candidates if assistant_metadata(c)]
    print("MCP_TOPBAR_SAFE_DIAG: buttons=%d labeled_assistant=%d" %
          (len(candidates), len(labeled)), flush=True)
    if len(labeled) == 1:
        try:
            labeled[0].click_input()
            print("MCP_ASSISTANT_OPEN_REQUESTED: uniquely labeled Studio control.", flush=True)
            return True
        except Exception:
            return False
    if labeled:
        return False
    hovered = 0
    # Candidates must be actual UIA buttons in the *right mezzanine*, not
    # a series of guessed pixels. Tooltips provide the missing identity.
    for c in candidates[:22]:
        try:
            r = c.rectangle()
            mouse.move(coords=((r.left+r.right)//2,(r.top+r.bottom)//2))
            time.sleep(.7)
            hovered += 1
            if tooltip_assistant():
                c.click_input()
                print("MCP_ASSISTANT_OPEN_REQUESTED: identified by exact hover tooltip.", flush=True)
                return True
        except Exception:
            continue
    print("MCP_TOPBAR_TOOLTIP_DIAG: hovered_candidates=%d recognized=False" %
          hovered, flush=True)
    return False



def visible_assistant_tooltip():
    """Recognize only an exact Assistant tooltip owned by Studio.

    The icon can be rendered by Studio's custom UI and have no corresponding
    UIA Button. Windows tooltip controls are queried through both Win32 and
    UIA. User names, editor contents, and arbitrary tooltip text are never
    logged or returned.
    """
    pids = studio_related_pids()
    for backend in ("win32", "uia"):
        try:
            for win in Desktop(backend=backend).windows():
                try:
                    if not win.is_visible() or win.process_id() not in pids:
                        continue
                    name = (win.window_text() or "").strip().lower()
                    klass = (win.class_name() or "").lower()
                    if name in ("assistant", "ai assistant", "어시스턴트") and (
                        "tooltip" in klass or klass.startswith("tooltips")
                    ):
                        return True
                except Exception:
                    continue
        except Exception:
            continue
    # Do not enumerate thousands of Studio UIA descendants on EACH hover:
    # that made the previous 50-point scan take more than 40 minutes.
    # Custom-drawn Studio tooltips are handled by bounded, in-memory DXGI
    # OCR in assistant_visual.py, with no screenshots persisted.
    return False


def hover_discover_assistant():
    """Hover-only scan of editor mezzanine; click ONLY after exact tooltip.

    Browser/Studio input fields and the viewport are never clicked. This is
    a bounded one-time fallback when Roblox's custom-rendered top bar has
    no accessible button identifiers. Never save screenshot pixels or OCR.
    """
    editors = [w for w in studio_windows() if
               "ci_only_baseplate_test" in (w.window_text() or "").lower()]
    if len(editors) != 1:
        print("MCP_HOVER_NOT_SAFE: matching_local_editor_windows=%d" %
              len(editors), flush=True)
        return False
    win = editors[0]
    # Native UIA cannot see the custom-drawn right mezzanine on this build.
    # First try a bounded local DXGI-only visual tooltip check. The helper
    # never clicks unless exact text appears twice after moving the pointer.
    try:
        from assistant_visual import try_visual_assistant
        if try_visual_assistant(win):
            return True
    except Exception:
        print("MCP_VISUAL_DIAG: optional_fast_path_unavailable", flush=True)
    try:
        # Resize ONLY the uniquely verified local CI editor before probing.
        from assistant_visual import focus_verified_editor
        from wgc_sendinput_probe import user32
        if not focus_verified_editor(win, user32):
            print("MCP_HOVER_SAFE_DIAG: verified_editor_not_foreground", flush=True)
            return False
        wr = win.rectangle()
        if wr.width() < 700 or wr.height() < 500:
            return False
        # Clear any previously visible tooltip before probing.
        mouse.move(coords=(wr.left + wr.width()//2, wr.top + 240))
        time.sleep(1.1)
        if visible_assistant_tooltip():
            print("MCP_HOVER_PREEXISTING_TOOLTIP: refusing ambiguous click.", flush=True)
            return False
        scanned = 0
        max_until = time.monotonic() + 55
        # Known documented region: right side of the top mezzanine.
        # Only non-mutating mouse hover occurs until a unique tooltip
        # proves the target is Roblox Assistant.
        for yoff in (43, 77, 111):
            for fraction in (.60, .67, .74, .81, .88, .95):
                if time.monotonic() > max_until:
                    break
                x = int(wr.left + wr.width()*fraction)
                y = int(wr.top + yoff)
                if not (wr.left < x < wr.right-14 and wr.top < y < wr.bottom):
                    continue
                mouse.move(coords=(x, y))
                time.sleep(.75)
                scanned += 1
                if visible_assistant_tooltip():
                    mouse.click(button="left", coords=(x, y))
                    print("MCP_ASSISTANT_OPEN_REQUESTED: exact Studio hover tooltip verified.",flush=True)
                    return True
        print("MCP_HOVER_SAFE_DIAG: points=%d tooltip_found=False" %
              scanned,flush=True)
    except Exception:
        print("MCP_HOVER_SAFE_DIAG: non-sensitive hover probing failed.",flush=True)
    return False


def launcher_ready():
    return os.path.isfile(os.path.expandvars(r"%LOCALAPPDATA%\Roblox\mcp.bat"))


def safe_diagnostics(stage):
    cs = controls()
    keys = [
        (r"(?:ai\s+)?assistant|어시스턴트", "assistant"),
        (r"(?:manage )?mcp servers?|mcp 서버(?: 관리)?", "mcp_menu"),
        (r"settings|설정", "settings"),
        (r"more|more options|더보기|\.\.\.|…|⋯", "more"),
        (r"enable studio as (?:an? )?mcp server|studio를 mcp 서버로 활성화", "mcp_toggle"),
    ]
    details = {}
    for pattern, key in keys:
        details[key] = sum(1 for c in cs if
                           re.fullmatch(pattern, safe_name(c), re.I))
    observe(stage, blocked=stage != "assistant_opened", flags=[k for k, v in details.items() if v])
    print("MCP_SAFE_DIAG: stage=%s studio_windows=%d controls=%d counts=%s" %
          (stage, len(studio_windows()), len(cs),
           ",".join("%s:%d" % (k, v) for k, v in details.items())), flush=True)


def find_toggle():
    cs = controls()
    labeled = [c for c in cs if ENABLE.search(safe_name(c))]
    toggles = [c for c in labeled if kind(c) in ("checkbox", "button", "switch")]
    if len(toggles) == 1:
        return toggles[0]
    if len(toggles) > 1 or len(labeled) != 1:
        return None
    # Some builds render the caption as Text adjacent to an unlabeled
    # CheckBox. Require a unique nearby control on the same side.
    try:
        rect = labeled[0].rectangle()
        mid_y = (rect.top+rect.bottom)/2
        near = []
        for c in cs:
            if kind(c) not in ("checkbox", "switch"):
                continue
            cr = c.rectangle()
            cy = (cr.top+cr.bottom)/2
            if abs(cy-mid_y) < 32 and 0 <= cr.left-rect.right <= 220:
                near.append(c)
        return near[0] if len(near)==1 else None
    except Exception:
        return None


def toggle_state(c):
    try:
        return int(c.get_toggle_state())
    except Exception:
        try:
            return int(c.get_check_state())
        except Exception:
            return None


def enable_toggle():
    c = find_toggle()
    if c is None:
        safe_diagnostics("toggle_missing")
        raise SystemExit("STUDIO_MCP_TOGGLE_NOT_ACCESSIBLE")
    state = toggle_state(c)
    if state == 1:
        observe("toggle_already_on")
        print("MCP_UI_TOGGLE_ALREADY_ENABLED", flush=True)
        return
    if state != 0:
        observe("toggle_unknown", blocked=True)
        raise SystemExit("STUDIO_MCP_TOGGLE_STATE_UNKNOWN")
    try:
        c.click_input()
    except Exception:
        observe("toggle_unverified", blocked=True)
        raise SystemExit("STUDIO_MCP_TOGGLE_CLICK_FAILED")
    observe("toggle_clicked")
    time.sleep(3)
    new = toggle_state(c)
    print("MCP_UI_TOGGLE_ACTIVATED: observable=%s launcher=%s" %
          (new == 1, launcher_ready()), flush=True)
    if new != 1 and not launcher_ready():
        observe("toggle_unverified", blocked=True)
        raise SystemExit("STUDIO_MCP_TOGGLE_NOT_VERIFIED")


def wait_for_launcher():
    # A slow launcher write is not a reason to press the switch twice.
    if not launcher_ready():
        observe("launcher_pending")
        for _ in range(12):
            time.sleep(1)
            if launcher_ready():
                break
    if not launcher_ready():
        observe("launcher_pending", blocked=True)
        raise SystemExit("STUDIO_MCP_LAUNCHER_NOT_GENERATED")
    observe("launcher_ready")


observe("assistant_scan")
print("MCP_SETUP: local editor required; locating official Assistant.", flush=True)
# The default GitHub Windows desktop is 1024x768. A wider display alone
# does not expand Studio's existing editor window, so maximize the unique
# local CI Baseplate BEFORE inspecting its top-right custom-drawn buttons.
editors = [w for w in studio_windows()
           if "ci_only_baseplate_test" in (w.window_text() or "").lower()]
if len(editors) != 1:
    observe("editor_uncertain", blocked=True)
    raise SystemExit("MCP_EDITOR_NOT_UNIQUE_FOR_FOREGROUND")
from assistant_visual import focus_verified_editor
from wgc_sendinput_probe import user32
if not focus_verified_editor(editors[0], user32):
    observe("editor_unchanged", blocked=True)
    raise SystemExit("MCP_EDITOR_FOREGROUND_NOT_READY")
editor_rect = editors[0].rectangle()
print("MCP_EDITOR_MAXIMIZED: width=%d height=%d" %
      (editor_rect.width(), editor_rect.height()), flush=True)
if launcher_ready():
    observe("launcher_ready")
    print("MCP_OFFICIAL_LAUNCHER_ALREADY_PRESENT", flush=True)
    raise SystemExit(0)

# If the authenticated editor already shows its MCP settings, do not
# toggle the panel closed. Re-discover the switch before any action.
if find_toggle() is not None:
    observe("mcp_settings_open")
    enable_toggle()
    wait_for_launcher()
    raise SystemExit(0)

# Official November 2026 Roblox Studio now exposes an MCP status button
# at the bottom-right of an open Place. That status button opens settings
# directly (MCP Servers tab), so it avoids the custom-drawn top Assistant
# icon which remained inaccessible on repeated GitHub-hosted runs.
# Click only after TWO fresh, exact high-confidence OCR label observations.
from assistant_visual import try_mcp_status_settings
status_settings_open = try_mcp_status_settings(editors[0])
if status_settings_open:
    observe("mcp_badge_open")
    print("MCP_DISCOVERY_MODE: verified_bottom_right_status_settings", flush=True)
    time.sleep(2)
    # A recent Studio build may open directly in MCP Servers or in another
    # settings tab; click only the uniquely named official tab if present.
    switched = click_unique(MCP_SETTINGS, 0.2,
                            types=("TabItem", "Button", "ListItem", "MenuItem"))
    print("MCP_SETTINGS_TAB_REQUESTED: uniquely_labeled=%s" % switched, flush=True)
else:
    print("MCP_DISCOVERY_MODE: verified_status_absent_try_guarded_visual", flush=True)
# On official GitHub-hosted Studio, UIA enumeration repeatedly takes
# several minutes and returned zero Assistant nodes in 1024px and 1920px
# runs. Keep only one guarded visual scan, then single UIA fallback.
# No click is ever allowed from approximate coordinates alone.
opened = status_settings_open
if not opened:
    opened = hover_discover_assistant()
if not opened:
    opened = click_unique(ASSISTANT, 0.2, types=("Button", "Hyperlink", "Custom"))
if not opened:
    opened = assistant_topbar()
if not opened:
    safe_diagnostics("assistant_not_found")
    raise SystemExit("ASSISTANT_UI_NOT_ACCESSIBLE")

time.sleep(2)
if not status_settings_open:
    safe_diagnostics("assistant_opened")
    # Prefer official direct menu, then Assistant overflow -> Manage MCP.
    if not click_unique(MCP_MENU, 6):
        if not click_unique(OVERFLOW, 8, types=("Button", "MenuItem", "Custom")):
            safe_diagnostics("overflow_missing")
            raise SystemExit("ASSISTANT_OVERFLOW_NOT_ACCESSIBLE")
        if not click_unique(MCP_MENU, 10):
            if not click_unique(SETTINGS, 8):
                safe_diagnostics("settings_missing")
                raise SystemExit("ASSISTANT_SETTINGS_NOT_ACCESSIBLE")
            if not click_unique(MCP_SETTINGS, 10):
                safe_diagnostics("mcp_settings_missing")
                raise SystemExit("MCP_SERVER_SETTINGS_NOT_ACCESSIBLE")

observe("mcp_settings_open")
print("MCP_SERVER_SETTINGS_OPENED: via_status=%s" % status_settings_open, flush=True)
enable_toggle()
wait_for_launcher()
print("MCP_OFFICIAL_LAUNCHER_VERIFIED", flush=True)
