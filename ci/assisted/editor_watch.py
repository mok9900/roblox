"""Post-login UI progress and bounded recovery for the local CI editor only."""
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = re.compile(r"^\*?ci_only_baseplate_test(?:\.rbxlx)?(?:\s+[-–—]\s+roblox studio)?$", re.I)
EVENTS = frozenset("""
editor_confirmed editor_minimized editor_background editor_small editor_ready
editor_refocused editor_unchanged editor_uncertain editor_modal editor_changed
assistant_scan assistant_opened assistant_not_found overflow_missing settings_missing
mcp_settings_missing mcp_settings_open mcp_badge_open toggle_missing toggle_unknown
toggle_already_on toggle_clicked toggle_unverified launcher_pending launcher_ready
assistant_ui_failed editor_not_verified
""".split())


def observe(event, *, blocked=False, flags=()):
    if event not in EVENTS:
        return
    signals = [event] + [k for k in ("assistant", "mcp_menu", "settings", "more", "mcp_toggle") if k in flags]
    print("STUDIO_VIEW " + " ".join(signals), flush=True)
    if not os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL"):
        return
    try:
        sys.path.insert(0, str(ROOT / "https-mcp"))
        from status_reporter import report_status
        if blocked:
            report_status("blocked", classification="UI_UNRECOGNIZED_OR_ACCESSIBILITY_GAP",
                          user_action="inspect_safe_ui_diagnostics", signals=signals)
        else:
            report_status("priming_official_mcp", signals=signals)
    except Exception:
        print("STUDIO_VIEW_STATUS_UNAVAILABLE", flush=True)


def locate(windows, installed, user32):
    """Reject other Studio windows, modal dialogs, changed paths and ambiguous titles."""
    matching = [(w, pid) for w, pid, exe in windows
                if exe and installed and os.path.normcase(exe) == os.path.normcase(installed)]
    if len(matching) != 1:
        return None, "editor_uncertain"
    win, pid = matching[0]
    if not FIXTURE.fullmatch(win.window_text().strip()):
        return None, "editor_uncertain"
    hwnd = int(win.handle)
    if not user32.IsWindow(hwnd) or not user32.IsWindowEnabled(hwnd) or user32.GetLastActivePopup(hwnd) != hwnd:
        return None, "editor_modal"
    ident = (pid, hwnd)
    if user32.IsIconic(hwnd):
        return ident, "editor_minimized"
    if user32.GetForegroundWindow() != hwnd:
        return ident, "editor_background"
    rect = win.rectangle()
    if not user32.IsZoomed(hwnd) and (rect.width() < 1200 or rect.height() < 720):
        return ident, "editor_small"
    return ident, "editor_ready"


def recover(scan, restore, emit=observe, pause=time.sleep):
    """Require two matching samples and verify one correction, with no click replay."""
    ident, state = scan()
    emit(state)
    if not ident or state == "editor_ready":
        return state
    pause(0.35)
    if scan() != (ident, state):
        emit("editor_changed")
        return "editor_changed"
    restore(ident)
    pause(0.8)
    after, current = scan()
    result = "editor_refocused" if after == ident and current == "editor_ready" else "editor_unchanged"
    emit(result)
    return result


def check_local_editor():
    import ctypes
    import psutil
    from pywinauto import Desktop
    from assistant_visual import focus_verified_editor
    installed = os.environ.get("STUDIO_EXE", "")
    if not installed or Path(installed).name.lower() != "robloxstudiobeta.exe":
        return "editor_uncertain"
    user32 = ctypes.windll.user32
    user32.GetLastActivePopup.restype = ctypes.c_void_p
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    wins = {}

    def scan():
        wins.clear()
        rows = []
        for window in Desktop(backend="win32").windows(visible_only=True):
            pid = window.process_id()
            try:
                proc = psutil.Process(pid)
                if proc.name().lower() != "robloxstudiobeta.exe":
                    continue
                exe = proc.exe()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            rows.append((window, pid, exe))
            wins[(pid, int(window.handle))] = window
        return locate(rows, installed, user32)

    def restore(ident):
        focus_verified_editor(wins[ident], user32)

    return recover(scan, restore)


if __name__ == "__main__":
    # Called only after the separate pinned Baseplate verifier succeeds.
    try:
        check_local_editor()
    except Exception:
        observe("editor_uncertain")
