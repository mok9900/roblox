"""Volatile DXGI/WGC visual fallback for the *official* Roblox 2FA selector.

Use only after the verified primary Roblox sign-in and UI Automation failed
to find a unique Email method. RapidOCR runs locally on an in-memory crop.
No screenshots, OCR text, emails, URLs, codes or usernames are persisted/logged.
Only a uniquely OCR-labelled, UIA-bounded choice may receive Win32 SendInput.
"""
from __future__ import annotations
import os
import re
import time

EMAIL = re.compile(r"(?<![a-z])e-?mail(?![a-z])|이메일", re.I)
MASKED = re.compile(r"(?:\*|•|·){2,}.{0,32}@[a-z0-9.-]+\.[a-z]{2,}", re.I)
BAD = re.compile(r"settings?|change|remove|disable|recovery|account|설정|변경|삭제|복구", re.I)
TARGET_TYPES = frozenset(("MenuItem", "RadioButton", "ListItem", "Button", "Hyperlink"))


def explicit_email_label(text):
    """Recognize an offered email method, not generic login or account text."""
    name = text.strip().lower()
    if len(name) > 100 or BAD.search(name):
        return False
    return bool(re.fullmatch(
        r"e-?mail|email code|email verification|verify (?:with|via|through|by) email|"
        r"use email|choose email|email me a code|"
        r"(?:send|receive|get)(?: a| the)?(?: verification| security)? code (?:by|via|to) email|"
        r"이메일|이메일 인증|이메일로 (?:인증|코드 (?:받기|보내기))", name, re.I)
        or re.fullmatch(r"(?:send(?: verification)? code to |to )?[a-z0-9._+-]{0,6}(?:\*|•|·){2,}[a-z0-9._+-]{0,6}@[a-z0-9.-]+\.[a-z]{2,}", name, re.I))


def inspect_ocr_targets(lines, candidates):
    """Return only a uniquely identified email menu row and safe counts."""
    matched = set()
    counts = {"explicit": 0, "outside": 0, "ambiguous": 0, "low_confidence": 0}
    for text, score, left, top, right, bottom in lines:
        if not explicit_email_label(text):
            continue
        if score < .81:
            counts["low_confidence"] += 1
            continue
        counts["explicit"] += 1
        cx, cy = (left+right)/2, (top+bottom)/2
        enclosing = [
            idx for idx, (typ, x0, y0, x1, y1) in enumerate(candidates)
            if typ in TARGET_TYPES
            and 40 <= x1-x0 <= 1200 and 15 <= y1-y0 <= 160
            and x0+2 <= cx <= x1-2 and y0+2 <= cy <= y1-2
        ]
        if not enclosing:
            counts["outside"] += 1
            continue
        if len(enclosing) != 1:
            counts["ambiguous"] += 1
            continue
        # An actual method row must be a menu/radio/list item. Buttons
        # remain in the geometry set so overlapping controls fail closed.
        if candidates[enclosing[0]][0] not in ("MenuItem", "RadioButton", "ListItem"):
            continue
        matched.add(enclosing[0])
    index = next(iter(matched)) if len(matched) == 1 and not counts["ambiguous"] else None
    return index, counts


def unique_ocr_target(lines, candidates):
    return inspect_ocr_targets(lines, candidates)[0]


def _snapshot(window, backend):
    import dxcam
    import numpy as np
    cam = None
    try:
        cam = dxcam.create(backend=backend, output_color="RGB",
                           processor_backend="numpy")
        frame = cam.grab(new_frame_only=False)
        if frame is None:
            return None
        image = np.asarray(frame)
        h, w = image.shape[:2]
        rect = window.rectangle()
        mode = os.environ.get("ROBLOX_LOGIN_MODE", "")
        # Browser address bar and browser chrome are outside our crop.
        top_pad = 130 if mode == "browser" else 48
        l = max(0, int(rect.left + 20))
        t = max(0, int(rect.top + top_pad))
        r = min(w, int(rect.right - 20))
        b = min(h, int(rect.bottom - 25))
        if r-l < 260 or b-t < 190:
            return None
        return image[t:b, l:r, :].copy(), (l, t, r, b)
    finally:
        if cam is not None:
            cam.release()


def _lines(image, origin, engine):
    result = engine(image)
    if result is None or result.boxes is None or not result.txts:
        return []
    l, t = origin
    out = []
    for box, raw_text, conf in zip(result.boxes, result.txts, result.scores):
        if conf is None:
            continue
        pts = list(box)
        if len(pts) < 4:
            continue
        xs, ys = [float(p[0]) for p in pts], [float(p[1]) for p in pts]
        out.append((str(raw_text).lower().strip(), float(conf),
                    min(xs)+l, min(ys)+t, max(xs)+l, max(ys)+t))
    return out


def _target_rects(controls, bounds):
    targets = []
    wrappers = []
    for c in controls:
        try:
            typ = c.element_info.control_type
            if typ not in TARGET_TYPES or not c.is_visible() or not c.is_enabled():
                continue
            rect = c.rectangle()
            cx, cy = (rect.left+rect.right)/2, (rect.top+rect.bottom)/2
            if not (bounds[0]+6 < cx < bounds[2]-6
                    and bounds[1]+6 < cy < bounds[3]-6):
                continue
            targets.append((typ, rect.left, rect.top, rect.right, rect.bottom))
            wrappers.append(c)
        except Exception:
            continue
    return targets, wrappers


def try_visual_email(official_window, get_controls):
    """Inspect the already-focused official menu; abort on any changed UI."""
    try:
        from rapidocr import RapidOCR
        from wgc_sendinput_probe import click_abs, user32
    except ImportError:
        print("VISUAL_2FA_DIAG: vision_runtime_unavailable", flush=True)
        return False
    if official_window is None or not callable(get_controls):
        return False
    # Re-focusing an already-open popup can dismiss it. Never focus or
    # click a generic window to recover a lost verification menu.
    def fresh_menu():
        if user32.GetForegroundWindow() != official_window.handle:
            return []
        cs = get_controls()
        if not any(getattr(c.element_info, "control_type", "") == "MenuItem"
                   and c.is_visible() and c.is_enabled() for c in cs):
            return []
        return cs

    if not fresh_menu():
        print("VISUAL_2FA_DIAG: verified_menu_not_foreground", flush=True)
        return False
    try:
        engine = RapidOCR()
    except Exception:
        print("VISUAL_2FA_DIAG: vision_model_not_available", flush=True)
        return False
    confirmed = None
    for attempt in range(2):
        controls = fresh_menu()
        if not controls:
            print("VISUAL_2FA_DIAG: menu_changed_before_capture", flush=True)
            return False
        snapshot = None
        for backend in ("dxgi", "winrt"):
            try:
                snapshot = _snapshot(official_window, backend)
                if snapshot is not None:
                    print("VISUAL_2FA_DIAG: backend=%s frame_ready=True" % backend, flush=True)
                    break
            except Exception:
                continue
        if snapshot is None:
            print("VISUAL_2FA_DIAG: WGC_DXGI_capture_unavailable", flush=True)
            return False
        image, region = snapshot
        candidates, _ = _target_rects(controls, region)
        if not candidates:
            return False
        try:
            words = _lines(image, region[:2], engine)
        except Exception:
            print("VISUAL_2FA_DIAG: OCR_failed", flush=True)
            return False
        index, counts = inspect_ocr_targets(words, candidates)
        print("VISUAL_2FA_DIAG: detected_lines=%d explicit=%d outside=%d ambiguous=%d low_confidence=%d unique_email_target=%s pass=%d" %
              (len(words), counts["explicit"], counts["outside"], counts["ambiguous"],
               counts["low_confidence"], index is not None, attempt+1), flush=True)
        if index is None:
            return False
        current = candidates[index]
        if confirmed is not None and current != confirmed:
            return False
        confirmed = current
        time.sleep(.5)
    try:
        # Recheck official origin, menu state, exact physical bounds and
        # visibility immediately before the single permitted input action.
        candidates, wrappers = _target_rects(fresh_menu(), region)
        indices = [i for i, candidate in enumerate(candidates) if candidate == confirmed]
        if len(indices) != 1 or user32.GetForegroundWindow() != official_window.handle:
            return False
        typ, x0, y0, x1, y1 = confirmed
        click_abs((x0+x1)//2, (y0+y1)//2)
        print("VISUAL_2FA_EMAIL_CLICKED: unique OCR label + stable live menu + two fresh frames", flush=True)
        return True
    except Exception:
        return False
