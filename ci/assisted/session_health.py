"""Observe the installed Studio window without accessing browser account data."""
import os
import re
import time

LOGIN = {"login", "log in", "sign in", "로그인", "로그인하기"}
HOME = {"new", "recent", "my games", "my experiences", "templates", "open from file",
        "새로 만들기", "최근", "내 체험", "템플릿", "파일에서 열기"}
EDITOR = {"model", "plugins", "test", "view", "모델", "플러그인", "보기", "테스트"}
PROTECTED = re.compile(r"captcha|arkose|two.step|2.step|verification code|verify your|approve.*login|locked|too many attempts|인증 코드|2단계|보안 문자|계정 잠금", re.I)
TRANSIENT = re.compile(r"offline|network error|connection failed|timed out|네트워크 오류|오프라인", re.I)


def classify(controls):
    labels = {n for _, n in controls}
    if any(PROTECTED.search(n) for n in labels):
        return "challenge"
    if any(TRANSIENT.search(n) for n in labels):
        return "unknown"
    buttons = [n for kind,n in controls if kind in ("Button","Hyperlink") and n in LOGIN]
    signed = len(labels & HOME) >= 2 or len(labels & EDITOR) >= 3
    if signed and not buttons and not (labels & LOGIN):
        return "signed"
    if len(buttons) == 1 and not signed:
        return "login"
    return "unknown"


def sample():
    import psutil
    from pywinauto import Desktop
    exe = os.path.normcase(os.environ["STUDIO_EXE"])
    pids = {p.info["pid"] for p in psutil.process_iter(["pid","exe"])
            if p.info["exe"] and os.path.normcase(p.info["exe"]) == exe}
    windows = [w for w in Desktop(backend="uia").windows()
               if w.element_info.process_id in pids and w.is_visible()]
    if len(windows) != 1:
        return "unknown"
    # Never query a text input's value, URL, token or password.
    labels = [(c.element_info.control_type, (c.element_info.name or "").strip().casefold())
              for c in windows[0].descendants()
              if c.element_info.control_type in ("Button","Hyperlink","MenuItem","Text","TabItem","ListItem")
              and c.is_visible()]
    return classify(labels)


def probe(read=sample, sleep=time.sleep):
    prior = None
    for i in range(3):
        if i:
            sleep(2)
        try:
            state = read()
        except Exception:
            return "unknown"
        if state == "challenge":
            return state
        if state in ("signed", "login") and state == prior:
            return state
        prior = state
    return "unknown"


if __name__ == "__main__":
    print(probe(), flush=True)
