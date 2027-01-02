"""Same-job recovery. No Roblox/Edge profile data is read or serialized."""
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

from bridge import ROOT, safe_env

RECHECK = 23


def hosted_job():
    return (os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.environ.get("RUNNER_OS") == "Windows")


def checkpoint(path, plan, target, job, resume=False):
    """Store only the non-authenticating broker ID and exact job parameters."""
    allow_all = plan.get("allow_all_tools") is True
    if plan["hours"] != 0 or (plan["allow_edits"] and not allow_all) or plan["hop"] != 0:
        raise ValueError("not a single-machine read-only plan")
    bound = dict(job=job, deadline=plan["deadline"], target=target)
    if allow_all:
        bound["allow_all_tools"] = True
    if resume:
        saved = json.loads(path.read_text(encoding="utf-8"))
        sid = saved.pop("session_id")
        if saved != bound or str(uuid.UUID(sid)) != sid:
            raise ValueError("different job, budget or selected place")
        plan["session_id"] = sid
    else:
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open("x", encoding="utf-8") as out:
            json.dump(dict(bound, session_id=plan["session_id"]), out)


def bind_job(plan, target, resume):
    if not hosted_job():
        raise RuntimeError("hosted Windows only")
    root = Path(os.environ["RUNNER_TEMP"]) / "RobloxMCP" / "Checkpoint"
    job = ":".join(os.environ[k] for k in ("GITHUB_RUN_ID","GITHUB_RUN_ATTEMPT","GITHUB_JOB"))
    checkpoint(root / "relay.json", plan, target, job, resume)


def inspect_studio():
    """Read status only. No browser calls and no secrets in the probe."""
    try:
        import psutil
        for proc in psutil.process_iter(["name"]):
            if (proc.info["name"] or "").casefold() == "robloxstudiobeta.exe":
                break
        else:
            return "closed"
        env = safe_env()
        env["STUDIO_EXE"] = os.environ["STUDIO_EXE"]
        probe = ROOT / "ci" / "assisted" / "session_health.py"
        result = subprocess.run([sys.executable, str(probe)], env=env, timeout=55,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, check=True)
        value = result.stdout.strip()
        if value in ("signed","login","challenge"):
            return value
    except Exception:
        pass
    return "unknown"


def healthy(studio):
    try:
        return studio.verify_development().get("verified") is True
    except Exception:
        return False


def reconnect(studio):
    # Restart just the stdio client. No new login or duplicate Place launch.
    try:
        studio.close()
        studio.__enter__()
        return healthy(studio)
    except Exception:
        return False


class Monitor:
    def __init__(self, resume=False, clock=time.monotonic):
        self.clock = clock
        self.next = clock() + 45
        self.misses = 0
        self.resume = resume

    def poll(self, studio, *, inspect=inspect_studio, reset=reconnect):
        now = self.clock()
        if now < self.next:
            return "idle"
        self.next = now + 45
        if healthy(studio):
            self.misses = 0
            return "healthy"
        self.misses += 1
        if self.misses < 3:
            return "transient"
        self.misses = 0
        if reset(studio):
            return "reconnected"
        state = inspect()
        if state == "challenge":
            return "blocked"
        if state in ("login", "closed"):
            return "exhausted" if self.resume else state
        # Unknown UI, backend errors, or missing discovery are not proof of expiry.
        return "unconfirmed"
