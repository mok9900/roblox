"""Temporary loopback-only Windows TightVNC + Cloudflare OIDC WebSocket bridge.

Runs ONLY on GitHub-hosted Windows runners during direct owner authentication.
Security invariants:
- TightVNC binds strictly to 127.0.0.1 (LoopbackOnly=1, AcceptHttpConnections=0,
  EnableFileTransfers=0) with a per-session random VNC password kept in memory.
- Outbound WebSocket connects exclusively to Cloudflare Worker /runner-vnc/ws
  authenticated with GitHub OIDC (no inbound firewall ports, no third-party tunnel).
- Never receives or prints viewer_token or viewer_url in GitHub Actions logs.
- Always terminates tvnserver.exe, wipes HKCU TightVNC keys, and calls
  /runner-vnc/close on exit, completion, timeout, or exception.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import socket
import string
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

from rfb_des import tightvnc_registry_password, vnc_challenge_response

WORKER_HOST = "roblox-mcp.parcel-mcp-seojun.workers.dev"
WORKER_WS_BASE = f"wss://{WORKER_HOST}"
REG_SUBKEY = r"Software\TightVNC\Server"
PWD_ALPHABET = string.ascii_letters + string.digits
MAX_CHUNK = 65536


def _hosted_windows() -> bool:
    return (
        os.name == "nt"
        and os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
        and os.environ.get("RUNNER_OS") == "Windows"
    )


def pick_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def generate_ephemeral_vnc_password() -> str:
    return "".join(secrets.choice(PWD_ALPHABET) for _ in range(8))


def configure_tightvnc_registry(port: int, password: str) -> None:
    """Write hardened loopback-only HKCU TightVNC server config."""
    import winreg

    enc_pwd = tightvnc_registry_password(password)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, REG_SUBKEY, 0, winreg.KEY_SET_VALUE) as key:
        dwords = {
            "AcceptRfbConnections": 1,
            "RfbPort": int(port),
            "LoopbackOnly": 1,
            "AllowLoopback": 1,
            "AcceptHttpConnections": 0,
            "EnableFileTransfers": 0,
            "UseVncAuthentication": 1,
            "UseControlAuthentication": 0,
            "DisconnectAction": 0,
            "BlockRemoteInput": 0,
            "LocalInputsPriority": 0,
            "PollingCycle": 30,
            "GrabTransparentWindows": 1,
            "RunControlInterface": 0,
            "RemoveWallpaper": 0,
        }
        for name, val in dwords.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, val)
        winreg.SetValueEx(key, "Password", 0, winreg.REG_BINARY, enc_pwd)


def cleanup_tightvnc_registry() -> None:
    if os.name != "nt":
        return
    import winreg

    for sub in (r"Software\TightVNC\Server", r"Software\TightVNC"):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub)
        except OSError:
            pass


def terminate_tightvnc_processes(proc: subprocess.Popen | None = None) -> None:
    if proc is not None:
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    try:
        import psutil
        for p in psutil.process_iter(["name", "exe"]):
            name = (p.info.get("name") or "").casefold()
            if name == "tvnserver.exe":
                try:
                    p.terminate()
                    p.wait(timeout=4)
                except Exception:
                    try:
                        p.kill()
                    except Exception:
                        pass
    except Exception:
        pass


def wait_for_rfb_banner(port: int, timeout: float = 20.0) -> bytes:
    deadline = time.monotonic() + timeout
    last_err = None
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=2.0) as sock:
                sock.settimeout(3.0)
                banner = sock.recv(12)
                if banner.startswith(b"RFB 003."):
                    return banner
        except OSError as exc:
            last_err = exc
        time.sleep(0.35)
    raise RuntimeError(f"LOCAL_VNC_BANNER_TIMEOUT: port={port} err={type(last_err).__name__}")


def verify_local_rfb_handshake(port: int, password: str, timeout: float = 10.0) -> dict:
    """Connect locally to 127.0.0.1:<port>, complete RFC 6143 VncAuth, and read ServerInit."""
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
        sock.settimeout(timeout)

        def read_exact(n: int) -> bytes:
            buf = bytearray()
            while len(buf) < n:
                chunk = sock.recv(n - len(buf))
                if not chunk:
                    raise RuntimeError("RFB_EOF")
                buf.extend(chunk)
            return bytes(buf)

        ver = read_exact(12)
        if not ver.startswith(b"RFB 003."):
            raise RuntimeError("RFB_INVALID_BANNER")
        sock.sendall(b"RFB 003.008\n")
        n_types = read_exact(1)[0]
        if n_types == 0:
            raise RuntimeError("RFB_SERVER_REJECTED")
        sec_types = read_exact(n_types)
        if 2 not in sec_types:
            raise RuntimeError("RFB_VNCAUTH_NOT_OFFERED")
        sock.sendall(b"\x02")
        challenge = read_exact(16)
        sock.sendall(vnc_challenge_response(challenge, password))
        sec_res = struct.unpack(">I", read_exact(4))[0]
        if sec_res != 0:
            raise RuntimeError(f"RFB_VNCAUTH_FAILED:{sec_res}")
        # ClientInit: shared-flag = 1
        sock.sendall(b"\x01")
        hdr = read_exact(24)
        width, height = struct.unpack(">HH", hdr[:4])
        name_len = struct.unpack(">I", hdr[20:24])[0]
        if name_len <= 1024:
            _ = read_exact(name_len)
        return {"width": width, "height": height, "protocol": ver.decode("ascii", "ignore").strip()}


async def _read_exact_async(reader: asyncio.StreamReader, n: int) -> bytes:
    return await reader.readexactly(n)


async def bridge_rfb_stream(
    ws,
    port: int,
    password: str,
    incoming_binary: asyncio.Queue,
    stop_viewer: asyncio.Event,
) -> None:
    """Connect to local TightVNC, satisfy VncAuth transparently, and pump binary RFB."""
    # Allow browser 101 Switching Protocols + WebSocket.onopen to finish before first RFB bytes.
    await asyncio.sleep(0.15)
    if stop_viewer.is_set():
        return
    print("VNC_RFB_HANDSHAKE_STARTED", flush=True)
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    end_reason = "eof"
    try:
        # 1. Server -> Client: RFB version banner
        srv_ver = await asyncio.wait_for(_read_exact_async(reader, 12), timeout=10.0)
        await ws.send(srv_ver)

        # 2. Client -> Server: RFB version banner (may arrive fragmented across WS frames)
        client_buf = bytearray()
        async def recv_client_bytes(n: int) -> bytes:
            while len(client_buf) < n:
                if stop_viewer.is_set():
                    raise asyncio.CancelledError()
                chunk = await asyncio.wait_for(incoming_binary.get(), timeout=30.0)
                if chunk is None:
                    raise asyncio.CancelledError()
                client_buf.extend(chunk)
            out = bytes(client_buf[:n])
            del client_buf[:n]
            return out

        cli_ver = await recv_client_bytes(12)
        writer.write(cli_ver)
        await writer.drain()

        # 3. Server -> Bridge: security types (expect 2 = VncAuth); present [1, 1] (None) to browser
        #    over the already Cloudflare-Access + 256-bit-token authenticated TLS WebSocket.
        n_types = (await asyncio.wait_for(_read_exact_async(reader, 1), timeout=10.0))[0]
        if n_types == 0:
            raise RuntimeError("RFB_NO_SECURITY_TYPES")
        sec_types = await asyncio.wait_for(_read_exact_async(reader, n_types), timeout=10.0)
        if 2 not in sec_types:
            raise RuntimeError("RFB_VNCAUTH_REQUIRED")
        await ws.send(b"\x01\x01")

        # 4. Client -> Bridge: selects SecurityType 1 (None); Bridge -> Server: selects 2 (VncAuth)
        chosen = (await recv_client_bytes(1))[0]
        if chosen != 1:
            raise RuntimeError(f"RFB_UNEXPECTED_CLIENT_SECURITY:{chosen}")
        writer.write(b"\x02")
        await writer.drain()

        # 5. Server <-> Bridge: 16-byte VncAuth challenge-response using in-memory password
        challenge = await asyncio.wait_for(_read_exact_async(reader, 16), timeout=10.0)
        writer.write(vnc_challenge_response(challenge, password))
        await writer.drain()

        # 6. Server -> Client: 4-byte SecurityResult
        sec_result = await asyncio.wait_for(_read_exact_async(reader, 4), timeout=10.0)
        await ws.send(sec_result)
        if struct.unpack(">I", sec_result)[0] != 0:
            raise RuntimeError("RFB_LOCAL_AUTH_REJECTED")
        print("VNC_RFB_HANDSHAKE_VERIFIED", flush=True)

        # Flush any buffered client bytes (e.g. ClientInit sent eagerly)
        if client_buf:
            writer.write(bytes(client_buf))
            client_buf.clear()
            await writer.drain()

        # 7. Full-duplex binary RFB frame pump
        async def tcp_to_ws():
            while not stop_viewer.is_set():
                data = await reader.read(MAX_CHUNK)
                if not data:
                    break
                await ws.send(data)

        async def ws_to_tcp():
            while not stop_viewer.is_set():
                data = await incoming_binary.get()
                if data is None:
                    break
                writer.write(data)
                await writer.drain()

        t1 = asyncio.create_task(tcp_to_ws())
        t2 = asyncio.create_task(ws_to_tcp())
        done, pending = await asyncio.wait({t1, t2}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        for task in done:
            try:
                task.result()
            except asyncio.CancelledError:
                end_reason = "cancelled"
            except Exception as exc:
                end_reason = type(exc).__name__
    except asyncio.CancelledError:
        end_reason = "cancelled"
        raise
    except Exception as exc:
        end_reason = type(exc).__name__
        print(f"VNC_RFB_HANDSHAKE_ERROR: err={end_reason}", flush=True)
    finally:
        print(f"VNC_RFB_STREAM_ENDED: reason={end_reason}", flush=True)
        if not stop_viewer.is_set():
            try:
                await ws.send(json.dumps({"type": "rfb_ended"}))
            except Exception:
                pass
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


def _load_runner_client():
    relay_dir = Path(__file__).resolve().parents[1] / "https-mcp"
    if relay_dir.is_dir() and str(relay_dir) not in sys.path:
        sys.path.insert(0, str(relay_dir))
    from runner import Runner
    return Runner()


class VncAuthSession:
    """Manages local TightVNC + Cloudflare Worker OIDC WebSocket lifecycle safely."""

    def __init__(
        self,
        *,
        classification: str = "USER_INTERACTIVE_AUTH_REQUIRED",
        ttl_seconds: int = 600,
        reason: str = "interactive_auth",
        smoke: bool = False,
        server_exe: str | None = None,
        runner_client=None,
    ):
        self.classification = classification
        self.ttl_seconds = max(60, min(900, int(ttl_seconds)))
        self.reason = reason
        self.smoke = bool(smoke)
        self.server_exe = server_exe or os.environ.get("VNC_SERVER_EXE", "")
        self.client = runner_client
        self.port: int = 0
        self.password: str = ""
        self.proc: subprocess.Popen | None = None
        self.session_id: str = ""
        self.expires_at_ms: int = 0
        self.resume_event = threading.Event()
        self.owner_closed_event = threading.Event()
        self.viewer_ever_connected = threading.Event()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._closed = False

    def start(self) -> dict:
        if not self.server_exe or not os.path.isfile(self.server_exe):
            raise RuntimeError("VNC_SERVER_EXE_NOT_FOUND")
        if self.client is None:
            self.client = _load_runner_client()

        self.port = pick_loopback_port()
        self.password = generate_ephemeral_vnc_password()
        configure_tightvnc_registry(self.port, self.password)

        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen(
            [self.server_exe, "-run"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creation_flags,
        )
        wait_for_rfb_banner(self.port, timeout=20.0)
        info = verify_local_rfb_handshake(self.port, self.password, timeout=10.0)
        print(
            f"VNC_LOCAL_SERVER_VERIFIED: width={info['width']} height={info['height']} loopback_only=true vnc_auth=true",
            flush=True,
        )

        opened = self.client.post(
            "/runner-vnc/open",
            {
                "ttl_seconds": self.ttl_seconds,
                "classification": self.classification,
                "reason": self.reason,
                "smoke": self.smoke,
            },
        )
        if not isinstance(opened, dict) or opened.get("opened") is not True or not opened.get("session_id"):
            raise RuntimeError("VNC_RELAY_OPEN_FAILED")
        self.session_id = str(opened["session_id"])
        self.expires_at_ms = int(opened.get("expires_at") or 0)
        print(
            f"VNC_RELAY_SESSION_OPENED: ttl_seconds={self.ttl_seconds} classification={self.classification} smoke={str(self.smoke).lower()}",
            flush=True,
        )

        self._thread = threading.Thread(target=self._run_ws_loop, name="vnc-ws-bridge", daemon=True)
        self._thread.start()
        return info

    def update(self, **kwargs) -> str:
        if not self.session_id or self._closed:
            return ""
        payload = {"session_id": self.session_id}
        payload.update(kwargs)
        try:
            res = self.client.post("/runner-vnc/update", payload)
            action = str(res.get("requested_action") or "")
            if action == "resume_check":
                self.resume_event.set()
            elif action == "close":
                self.owner_closed_event.set()
            return action
        except Exception:
            return ""

    def _run_ws_loop(self) -> None:
        asyncio.run(self._ws_main())

    async def _ws_main(self) -> None:
        import websockets

        ws_url = f"{WORKER_WS_BASE}/runner-vnc/ws?sid={self.session_id}"
        backoff = 1.0
        while not self._stop_event.is_set() and not self.owner_closed_event.is_set():
            try:
                token = self.client.get_token()
                headers = {"Authorization": f"Bearer {token}", "User-Agent": "roblox-mcp-relay/0.1"}
                async with websockets.connect(
                    ws_url,
                    additional_headers=headers,
                    max_size=1024 * 1024,
                    ping_interval=None,
                    open_timeout=20,
                    close_timeout=5,
                ) as ws:
                    backoff = 1.0
                    print("VNC_RELAY_WS_CONNECTED", flush=True)
                    await self._handle_ws_connection(ws)
            except Exception as exc:
                if self._stop_event.is_set() or self.owner_closed_event.is_set():
                    break
                code = getattr(exc, "code", None)
                if code in (4000, 4002, 4003, 4004):
                    if code == 4004:
                        self.owner_closed_event.set()
                    break
                print(f"VNC_RELAY_WS_RETRY: err={type(exc).__name__}", flush=True)
                await asyncio.sleep(min(backoff, 8.0))
                backoff = min(backoff * 2.0, 8.0)

    async def _handle_ws_connection(self, ws) -> None:
        viewer_queue: asyncio.Queue | None = None
        viewer_stop: asyncio.Event | None = None
        viewer_task: asyncio.Task | None = None

        async def stop_current_viewer():
            nonlocal viewer_queue, viewer_stop, viewer_task
            if viewer_stop is not None:
                viewer_stop.set()
            if viewer_queue is not None:
                try:
                    viewer_queue.put_nowait(None)
                except Exception:
                    pass
            if viewer_task is not None:
                viewer_task.cancel()
                try:
                    await viewer_task
                except (asyncio.CancelledError, Exception):
                    pass
            viewer_queue = None
            viewer_stop = None
            viewer_task = None

        async def ping_loop():
            while not self._stop_event.is_set():
                await asyncio.sleep(25)
                if self._stop_event.is_set():
                    break
                await ws.send(json.dumps({"type": "ping"}))

        async def stop_watcher():
            while not self._stop_event.is_set() and not self.owner_closed_event.is_set():
                await asyncio.sleep(0.5)
            try:
                await ws.close(1000, "Runner stopping")
            except Exception:
                pass

        ping_task = asyncio.create_task(ping_loop())
        watch_task = asyncio.create_task(stop_watcher())
        try:
            async for msg in ws:
                if self._stop_event.is_set():
                    break
                if isinstance(msg, str):
                    try:
                        evt = json.loads(msg)
                    except Exception:
                        continue
                    etype = evt.get("type")
                    if etype == "viewer_connected":
                        self.viewer_ever_connected.set()
                        await stop_current_viewer()
                        viewer_queue = asyncio.Queue()
                        viewer_stop = asyncio.Event()
                        viewer_task = asyncio.create_task(
                            bridge_rfb_stream(ws, self.port, self.password, viewer_queue, viewer_stop)
                        )
                        print("VNC_VIEWER_ATTACHED", flush=True)
                    elif etype == "viewer_disconnected":
                        await stop_current_viewer()
                        print("VNC_VIEWER_DETACHED", flush=True)
                    elif etype == "action":
                        act = evt.get("action")
                        if act == "resume_check":
                            print("VNC_OWNER_REQUESTED_RESUME_CHECK", flush=True)
                            self.resume_event.set()
                        elif act == "close":
                            print("VNC_OWNER_REQUESTED_CLOSE", flush=True)
                            self.owner_closed_event.set()
                            break
                elif isinstance(msg, (bytes, bytearray)) and viewer_queue is not None:
                    await viewer_queue.put(bytes(msg))
        finally:
            await stop_current_viewer()
            for t in (ping_task, watch_task):
                t.cancel()
                try:
                    await t
                except (asyncio.CancelledError, Exception):
                    pass

    def close(self, *, auth_completed: bool = False, automation_resumed: bool = False, reason: str = "closed") -> None:
        if self._closed:
            return
        self._closed = True
        self._stop_event.set()
        if self.session_id and self.client is not None:
            try:
                self.client.post(
                    "/runner-vnc/close",
                    {
                        "session_id": self.session_id,
                        "auth_completed": bool(auth_completed),
                        "automation_resumed": bool(automation_resumed),
                        "reason": reason,
                    },
                )
            except Exception:
                pass
        if self._thread is not None:
            self._thread.join(timeout=5.0)
        terminate_tightvnc_processes(self.proc)
        self.proc = None
        cleanup_tightvnc_registry()
        self.password = ""
        print(
            f"VNC_SESSION_CLEANED_UP: auth_completed={str(auth_completed).lower()} automation_resumed={str(automation_resumed).lower()} reason={reason}",
            flush=True,
        )

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close(auth_completed=False, automation_resumed=False, reason="exception" if exc else "closed")
        return False


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--cleanup", action="store_true", help="Kill TightVNC, wipe HKCU keys, and close any open relay session")
    p.add_argument("--local-loopback-test", action="store_true", help="Verify local TightVNC loopback RFB 3.8 + VncAuth without network")
    p.add_argument("--smoke", action="store_true", help="Credential-free live Cloudflare noVNC relay smoke test")
    p.add_argument("--duration", type=int, default=90, help="Smoke duration seconds (10..300)")
    args = p.parse_args()

    if args.cleanup:
        terminate_tightvnc_processes()
        cleanup_tightvnc_registry()
        if os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL"):
            try:
                _load_runner_client().post("/runner-vnc/close", {"reason": "workflow_cleanup"})
            except Exception:
                pass
        print("VNC_FORCE_CLEANUP_COMPLETE", flush=True)
        return 0

    if args.local_loopback_test:
        if not _hosted_windows():
            raise SystemExit("VNC_LOOPBACK_TEST_REQUIRES_HOSTED_WINDOWS")
        exe = os.environ.get("VNC_SERVER_EXE", "")
        if not exe or not os.path.isfile(exe):
            raise SystemExit("VNC_SERVER_EXE_NOT_FOUND")
        port = pick_loopback_port()
        pwd = generate_ephemeral_vnc_password()
        proc = None
        try:
            configure_tightvnc_registry(port, pwd)
            proc = subprocess.Popen([exe, "-run"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            wait_for_rfb_banner(port, timeout=20.0)
            info = verify_local_rfb_handshake(port, pwd, timeout=10.0)
            if info["width"] < 640 or info["height"] < 480:
                raise SystemExit(f"VNC_UNEXPECTED_FRAMEBUFFER:{info['width']}x{info['height']}")
            print(f"VNC_LOOPBACK_RFB_VERIFIED: width={info['width']} height={info['height']} proto={info['protocol']}", flush=True)
            return 0
        finally:
            terminate_tightvnc_processes(proc)
            cleanup_tightvnc_registry()

    if args.smoke:
        if not _hosted_windows():
            raise SystemExit("VNC_SMOKE_REQUIRES_HOSTED_WINDOWS")
        dur = max(10, min(300, int(args.duration)))
        with VncAuthSession(
            classification="USER_INTERACTIVE_AUTH_REQUIRED",
            ttl_seconds=max(120, dur + 60),
            reason="vnc_smoke",
            smoke=True,
        ) as vnc:
            try:
                relay_dir = Path(__file__).resolve().parents[1] / "https-mcp"
                if relay_dir.is_dir() and str(relay_dir) not in sys.path:
                    sys.path.insert(0, str(relay_dir))
                from status_reporter import report_status
                report_status(
                    "awaiting_user_auth",
                    classification="USER_INTERACTIVE_AUTH_REQUIRED",
                    user_action="complete_interactive_auth_via_viewer",
                    wait_seconds=dur,
                    signals=["vnc_smoke"],
                )
            except Exception:
                pass
            end = time.monotonic() + dur
            while time.monotonic() < end:
                if vnc.owner_closed_event.is_set() or vnc.resume_event.is_set():
                    break
                time.sleep(1.0)
            resumed = vnc.resume_event.is_set()
            vnc.close(
                auth_completed=resumed,
                automation_resumed=resumed,
                reason="smoke_resume" if resumed else "smoke_complete",
            )
            try:
                from status_reporter import report_status
                report_status("completed", signals=["vnc_smoke"])
            except Exception:
                pass
        return 0

    p.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
