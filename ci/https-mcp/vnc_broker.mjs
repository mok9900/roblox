// Ephemeral owner-only VNC WebSocket session broker for direct human Roblox auth.
// Runs in a dedicated Durable Object instance ("vnc-v1") isolated from MCP relays.
// Never sends viewer_token to the GitHub runner (prevents public CI log leakage).

const MIN_TTL_MS = 60 * 1000;
const DEFAULT_TTL_MS = 10 * 60 * 1000;
const MAX_TTL_MS = 15 * 60 * 1000;
const RECEIPT_TTL_MS = 180 * 1000;
const MAX_WS_FRAME = 1024 * 1024;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const RUN_RE = /^\d+:\d+$/;
const REASON_RE = /^[a-z0-9_]{0,48}$/;
const TOKEN_RE = /^[A-Za-z0-9_-]{32,128}$/;

const STATES = new Set([
  "idle", "awaiting_user_auth", "user_connected", "verifying_resume",
  "completed", "closed", "expired", "error",
]);
const CLASSES = new Set([
  "", "NONE", "EMAIL_OTP_FORM", "EMAIL_METHOD_AVAILABLE",
  "CAPTCHA_CHALLENGE_CONFIRMED", "RATE_LIMIT_OR_LOCKOUT",
  "DEVICE_APPROVAL_REQUIRED", "PASSKEY_OR_SECURITY_KEY_REQUIRED",
  "QUICK_LOGIN_AVAILABLE", "AUTHENTICATOR_APP_REQUIRED",
  "BACKUP_CODE_OR_SMS_REQUIRED", "EMBEDDED_CHALLENGE_IFRAME_UNCLASSIFIED",
  "CREDENTIAL_OR_LOGIN_ERROR", "UI_UNRECOGNIZED_OR_ACCESSIBILITY_GAP",
  "USER_INTERACTIVE_AUTH_REQUIRED",
]);
const ACTIONS = new Set(["resume_check", "close"]);
const OPEN_KEYS = new Set(["ttl_seconds", "classification", "reason", "smoke"]);
const UPDATE_KEYS = new Set([
  "session_id", "state", "classification", "auth_completed",
  "automation_resumed", "error_code",
]);
const CLOSE_KEYS = new Set([
  "session_id", "reason", "auth_completed", "automation_resumed",
]);

const isObject = v => v && typeof v === "object" && !Array.isArray(v);
const reply = (value, status = 200) => ({ status, value });
const error = (message, status = 409) => reply({ error: message }, status);

export function randomToken() {
  const bytes = new Uint8Array(32);
  crypto.getRandomValues(bytes);
  let s = "";
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function safeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string") return false;
  const enc = new TextEncoder();
  const x = enc.encode(a);
  const y = enc.encode(b);
  if (x.length !== y.length || x.length === 0) return false;
  let diff = 0;
  for (let i = 0; i < x.length; i++) diff |= x[i] ^ y[i];
  return diff === 0;
}

export async function sha256Hex(s) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(String(s)));
  return [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, "0")).join("");
}

function safeCloseWs(ws, code, reason) {
  if (!ws) return;
  try { ws.close(code, reason); } catch {}
}

function sendJson(ws, obj) {
  if (!ws || ws.readyState !== 1) return false;
  try { ws.send(JSON.stringify(obj)); return true; } catch { return false; }
}

export class VncSessionBroker {
  constructor({ now = () => Date.now(), makeId = () => crypto.randomUUID(), makeToken = randomToken } = {}) {
    this.now = now;
    this.makeId = makeId;
    this.makeToken = makeToken;
    this.session = null;
    this.receipt = null;
    this.runnerWs = null;
    this.viewerWs = null;
  }

  clean() {
    const now = this.now();
    if (this.receipt && now >= this.receipt.until) {
      this.receipt = null;
    }
    if (this.session && now >= this.session.expires_at) {
      this._terminateSession("expired", {
        state: "expired",
        auth_completed: false,
        automation_resumed: false,
        wsCode: 4002,
        wsReason: "Auth session expired",
      });
      return true;
    }
    return false;
  }

  _terminateSession(reason, { state, auth_completed, automation_resumed, wsCode, wsReason }) {
    const prev = this.session;
    const now = this.now();
    safeCloseWs(this.viewerWs, wsCode, wsReason);
    safeCloseWs(this.runnerWs, wsCode, wsReason);
    this.viewerWs = null;
    this.runnerWs = null;
    if (prev) {
      this.receipt = {
        session_id: prev.session_id,
        runner_id: prev.runner_id,
        run_id: prev.run_id,
        token_hash: prev.token_hash,
        state,
        classification: prev.classification,
        smoke: prev.smoke,
        auth_completed: !!auth_completed,
        automation_resumed: !!automation_resumed,
        close_reason: REASON_RE.test(reason || "") ? (reason || "closed") : "closed",
        closed_at: now,
        until: now + RECEIPT_TTL_MS,
      };
    }
    this.session = null;
  }

  async open(runnerId, body) {
    this.clean();
    if (!RUN_RE.test(runnerId || "") || !isObject(body)) return error("Invalid open request", 400);
    if (Object.keys(body).some(k => !OPEN_KEYS.has(k))) return error("Unexpected fields", 400);
    const cls = body.classification ?? "USER_INTERACTIVE_AUTH_REQUIRED";
    if (typeof cls !== "string" || !CLASSES.has(cls)) return error("Invalid classification", 400);
    const reason = body.reason ?? "";
    if (typeof reason !== "string" || !REASON_RE.test(reason)) return error("Invalid reason", 400);
    const smoke = body.smoke === true;
    if (body.smoke !== undefined && typeof body.smoke !== "boolean") return error("Invalid smoke flag", 400);
    let ttlMs = DEFAULT_TTL_MS;
    if (body.ttl_seconds !== undefined) {
      if (!Number.isSafeInteger(body.ttl_seconds) || body.ttl_seconds < 60 || body.ttl_seconds > 900) {
        return error("Invalid ttl_seconds", 400);
      }
      ttlMs = Math.min(MAX_TTL_MS, Math.max(MIN_TTL_MS, body.ttl_seconds * 1000));
    }
    if (this.session && this.session.runner_id !== runnerId) {
      return error("Another auth viewer session is active", 409);
    }
    if (this.session) {
      this._terminateSession("replaced", {
        state: "closed",
        auth_completed: false,
        automation_resumed: false,
        wsCode: 4001,
        wsReason: "Replaced by same runner",
      });
    }
    const now = this.now();
    const sid = this.makeId();
    const token = this.makeToken();
    const tokenHash = await sha256Hex(token);
    this.session = {
      session_id: sid,
      runner_id: runnerId,
      run_id: runnerId.split(":")[0],
      viewer_token: token,
      token_hash: tokenHash,
      created_at: now,
      updated_at: now,
      expires_at: now + ttlMs,
      state: "awaiting_user_auth",
      classification: cls || "USER_INTERACTIVE_AUTH_REQUIRED",
      reason,
      smoke,
      auth_completed: false,
      automation_resumed: false,
      error_code: "",
      requested_action: "",
    };
    // NEVER return viewer_token to the GitHub runner.
    return reply({
      opened: true,
      session_id: sid,
      expires_at: this.session.expires_at,
      ttl_seconds: Math.floor(ttlMs / 1000),
    });
  }

  update(runnerId, body) {
    this.clean();
    if (!RUN_RE.test(runnerId || "") || !isObject(body)) return error("Invalid update", 400);
    if (Object.keys(body).some(k => !UPDATE_KEYS.has(k))) return error("Unexpected fields", 400);
    const s = this.session;
    if (!s || s.runner_id !== runnerId || !safeEqual(s.session_id, body.session_id)) {
      return error("No matching active session", 409);
    }
    if (body.state !== undefined) {
      if (typeof body.state !== "string" || !STATES.has(body.state) || ["closed", "expired"].includes(body.state)) {
        return error("Invalid state", 400);
      }
      s.state = body.state;
    }
    if (body.classification !== undefined) {
      if (typeof body.classification !== "string" || !CLASSES.has(body.classification)) {
        return error("Invalid classification", 400);
      }
      s.classification = body.classification;
    }
    if (body.auth_completed !== undefined) {
      if (typeof body.auth_completed !== "boolean") return error("Invalid auth_completed", 400);
      s.auth_completed = body.auth_completed;
    }
    if (body.automation_resumed !== undefined) {
      if (typeof body.automation_resumed !== "boolean") return error("Invalid automation_resumed", 400);
      s.automation_resumed = body.automation_resumed;
    }
    if (body.error_code !== undefined) {
      if (typeof body.error_code !== "string" || !REASON_RE.test(body.error_code)) {
        return error("Invalid error_code", 400);
      }
      s.error_code = body.error_code;
    }
    s.updated_at = this.now();
    const action = s.requested_action;
    if (action === "resume_check") s.requested_action = "";
    return reply({ updated: true, requested_action: action });
  }

  close(runnerId, body = {}) {
    this.clean();
    if (!RUN_RE.test(runnerId || "") || !isObject(body)) return error("Invalid close", 400);
    if (Object.keys(body).some(k => !CLOSE_KEYS.has(k))) return error("Unexpected fields", 400);
    const s = this.session;
    if (!s) {
      // Idempotent cleanup if already closed/expired.
      return reply({ closed: true, already_closed: true });
    }
    if (s.runner_id !== runnerId) return error("Runner mismatch", 403);
    if (body.session_id && !safeEqual(s.session_id, body.session_id)) {
      return error("Session mismatch", 409);
    }
    const authDone = body.auth_completed === true;
    const resumed = body.automation_resumed === true;
    const reason = typeof body.reason === "string" && REASON_RE.test(body.reason)
      ? (body.reason || (authDone ? "auth_completed" : "runner_closed"))
      : (authDone ? "auth_completed" : "runner_closed");
    this._terminateSession(reason, {
      state: authDone ? "completed" : "closed",
      auth_completed: authDone,
      automation_resumed: resumed,
      wsCode: authDone ? 4000 : 4003,
      wsReason: authDone ? "Authentication completed" : "Remote session closed",
    });
    return reply({ closed: true, already_closed: false });
  }

  isAuthorizedViewer(sid, token) {
    this.clean();
    const s = this.session;
    if (!s || !s.viewer_token || !UUID_RE.test(sid || "") || !TOKEN_RE.test(token || "")) return false;
    return safeEqual(s.session_id, sid) && safeEqual(s.viewer_token, token);
  }

  async viewerStatus(sid, token) {
    this.clean();
    if (!UUID_RE.test(sid || "") || !TOKEN_RE.test(token || "")) return error("Unauthorized", 403);
    const s = this.session;
    if (s && s.viewer_token && safeEqual(s.session_id, sid) && safeEqual(s.viewer_token, token)) {
      const now = this.now();
      return reply({
        active: true,
        session_id: s.session_id,
        run_id: s.run_id,
        runner_id: s.runner_id,
        state: s.state,
        classification: s.classification,
        smoke: s.smoke,
        needs_user_auth: !s.auth_completed,
        runner_connected: !!this.runnerWs && this.runnerWs.readyState === 1,
        viewer_connected: !!this.viewerWs && this.viewerWs.readyState === 1,
        auth_completed: s.auth_completed,
        automation_resumed: s.automation_resumed,
        error_code: s.error_code,
        expires_in_seconds: Math.max(0, Math.floor((s.expires_at - now) / 1000)),
      });
    }
    const r = this.receipt;
    if (r && safeEqual(r.session_id, sid)) {
      const h = await sha256Hex(token);
      if (safeEqual(r.token_hash, h)) {
        return reply({
          active: false,
          session_id: r.session_id,
          run_id: r.run_id,
          runner_id: r.runner_id,
          state: r.state,
          classification: r.classification,
          smoke: r.smoke,
          needs_user_auth: false,
          runner_connected: false,
          viewer_connected: false,
          auth_completed: r.auth_completed,
          automation_resumed: r.automation_resumed,
          close_reason: r.close_reason,
          expires_in_seconds: 0,
        });
      }
    }
    return error("Session invalid or expired", 403);
  }

  viewerAction(sid, token, body) {
    if (!this.isAuthorizedViewer(sid, token)) return error("Session invalid or expired", 403);
    if (!isObject(body) || typeof body.action !== "string" || !ACTIONS.has(body.action) || Object.keys(body).length !== 1) {
      return error("Invalid action", 400);
    }
    const s = this.session;
    s.updated_at = this.now();
    if (body.action === "close") {
      sendJson(this.runnerWs, { type: "action", action: "close" });
      this._terminateSession("owner_closed", {
        state: "closed",
        auth_completed: false,
        automation_resumed: false,
        wsCode: 4004,
        wsReason: "Closed by owner",
      });
      return reply({ accepted: true, state: "closed" });
    }
    s.state = "verifying_resume";
    s.requested_action = "resume_check";
    sendJson(this.runnerWs, { type: "action", action: "resume_check" });
    return reply({ accepted: true, state: s.state });
  }

  ownerSummary(urlBase) {
    this.clean();
    const s = this.session;
    if (s && s.viewer_token) {
      const now = this.now();
      return reply({
        active: true,
        session_id: s.session_id,
        runner_id: s.runner_id,
        run_id: s.run_id,
        state: s.state,
        classification: s.classification,
        smoke: s.smoke,
        runner_connected: !!this.runnerWs && this.runnerWs.readyState === 1,
        viewer_connected: !!this.viewerWs && this.viewerWs.readyState === 1,
        expires_in_seconds: Math.max(0, Math.floor((s.expires_at - now) / 1000)),
        viewer_url: `${urlBase}/auth/viewer?sid=${encodeURIComponent(s.session_id)}&t=${encodeURIComponent(s.viewer_token)}`,
      });
    }
    const r = this.receipt;
    return reply({
      active: false,
      last_state: r ? r.state : "idle",
      run_id: r ? r.run_id : null,
      auth_completed: r ? r.auth_completed : false,
      automation_resumed: r ? r.automation_resumed : false,
      close_reason: r ? r.close_reason : null,
    });
  }

  attachRunnerSocket(runnerId, sid, ws) {
    this.clean();
    const s = this.session;
    if (!s || !RUN_RE.test(runnerId || "") || s.runner_id !== runnerId || !safeEqual(s.session_id, sid)) {
      return false;
    }
    if (this.runnerWs && this.runnerWs !== ws) {
      safeCloseWs(this.runnerWs, 4001, "Runner reconnected");
    }
    this.runnerWs = ws;
    ws.addEventListener("message", ev => {
      if (this.runnerWs !== ws) return;
      if (typeof ev.data === "string") {
        try {
          const msg = JSON.parse(ev.data);
          if (msg && msg.type === "ping") sendJson(ws, { type: "pong" });
          else if (msg && msg.type === "rfb_ended" && this.viewerWs && this.viewerWs.readyState === 1) {
            safeCloseWs(this.viewerWs, 4010, "RFB stream ended");
          }
        } catch {}
        return;
      }
      const bytes = ev.data?.byteLength ?? 0;
      if (bytes > 0 && bytes <= MAX_WS_FRAME && this.viewerWs && this.viewerWs.readyState === 1) {
        try { this.viewerWs.send(ev.data); } catch {}
      }
    });
    const detach = () => {
      if (this.runnerWs === ws) this.runnerWs = null;
    };
    ws.addEventListener("close", detach);
    ws.addEventListener("error", detach);
    if (this.viewerWs && this.viewerWs.readyState === 1) {
      sendJson(ws, { type: "viewer_connected" });
    }
    return true;
  }

  attachViewerSocket(sid, token, ws) {
    if (!this.isAuthorizedViewer(sid, token)) return false;
    if (this.viewerWs && this.viewerWs !== ws) {
      safeCloseWs(this.viewerWs, 4001, "Replaced by newer viewer tab");
    }
    this.viewerWs = ws;
    if (this.session && this.session.state === "awaiting_user_auth") {
      this.session.state = "user_connected";
      this.session.updated_at = this.now();
    }
    sendJson(this.runnerWs, { type: "viewer_connected" });
    ws.addEventListener("message", ev => {
      if (this.viewerWs !== ws) return;
      if (typeof ev.data === "string") return; // Only binary RFB frames allowed from browser.
      const bytes = ev.data?.byteLength ?? 0;
      if (bytes > 0 && bytes <= MAX_WS_FRAME && this.runnerWs && this.runnerWs.readyState === 1) {
        try { this.runnerWs.send(ev.data); } catch {}
      }
    });
    const detach = () => {
      if (this.viewerWs === ws) {
        this.viewerWs = null;
        sendJson(this.runnerWs, { type: "viewer_disconnected" });
      }
    };
    ws.addEventListener("close", detach);
    ws.addEventListener("error", detach);
    return true;
  }

  snapshot() {
    return { version: 1, session: this.session, receipt: this.receipt };
  }

  restore(v) {
    if (!isObject(v) || v.version !== 1) return;
    if (isObject(v.session) && UUID_RE.test(v.session.session_id || "") && RUN_RE.test(v.session.runner_id || "")) {
      this.session = v.session;
    }
    if (isObject(v.receipt) && UUID_RE.test(v.receipt.session_id || "")) {
      this.receipt = v.receipt;
    }
    this.clean();
  }
}

export class DurableVncRelay {
  constructor(storage, options = {}) {
    this.storage = storage;
    this.broker = new VncSessionBroker(options);
    this.loaded = false;
  }

  async ensureLoaded() {
    if (this.loaded) return;
    const saved = await this.storage.get("vnc-state-v1");
    if (saved !== undefined) this.broker.restore(saved);
    this.loaded = true;
  }

  async persist() {
    await this.storage.put("vnc-state-v1", this.broker.snapshot());
    if (this.broker.session && typeof this.storage.setAlarm === "function") {
      await this.storage.setAlarm(this.broker.session.expires_at);
    } else if (!this.broker.session && typeof this.storage.deleteAlarm === "function") {
      await this.storage.deleteAlarm();
    }
  }

  async alarm() {
    await this.ensureLoaded();
    this.broker.clean();
    await this.persist();
  }

  async fetch(input, init) {
    const req = input instanceof Request ? input : new Request(input, init);
    await this.ensureLoaded();
    const u = new URL(req.url);
    const path = u.pathname;
    const jsonResp = (value, status = 200) => new Response(JSON.stringify(value), {
      status,
      headers: { "Content-Type": "application/json", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" },
    });

    if (path === "/vnc/runner_ws") {
      if ((req.headers.get("Upgrade") || "").toLowerCase() !== "websocket") {
        return jsonResp({ error: "Expected WebSocket upgrade" }, 426);
      }
      const runnerId = req.headers.get("X-Verified-Runner") || "";
      const sid = u.searchParams.get("sid") || "";
      const pair = new WebSocketPair();
      const [client, server] = Object.values(pair);
      server.accept();
      if (!this.broker.attachRunnerSocket(runnerId, sid, server)) {
        safeCloseWs(server, 4003, "Unauthorized runner session");
        return jsonResp({ error: "Unauthorized runner session" }, 403);
      }
      return new Response(null, { status: 101, webSocket: client });
    }

    if (path === "/vnc/client_ws") {
      if ((req.headers.get("Upgrade") || "").toLowerCase() !== "websocket") {
        return jsonResp({ error: "Expected WebSocket upgrade" }, 426);
      }
      const sid = u.searchParams.get("sid") || "";
      const token = u.searchParams.get("t") || "";
      if (!this.broker.isAuthorizedViewer(sid, token)) {
        return jsonResp({ error: "Session invalid or expired" }, 403);
      }
      if (this.broker.session && this.broker.session.state === "awaiting_user_auth") {
        this.broker.session.state = "user_connected";
        this.broker.session.updated_at = this.broker.now();
        await this.persist();
      }
      const pair = new WebSocketPair();
      const [client, server] = Object.values(pair);
      server.accept();
      if (!this.broker.attachViewerSocket(sid, token, server)) {
        safeCloseWs(server, 4003, "Session invalid or expired");
        return jsonResp({ error: "Session invalid or expired" }, 403);
      }
      const proto = req.headers.get("Sec-WebSocket-Protocol") || "";
      const headers = proto.split(",").map(s => s.trim()).includes("binary")
        ? { "Sec-WebSocket-Protocol": "binary" }
        : undefined;
      return new Response(null, { status: 101, webSocket: client, ...(headers ? { headers } : {}) });
    }

    if (req.method !== "POST") return jsonResp({ error: "Method not allowed" }, 405);
    let body = {};
    try { body = await req.json(); } catch {}

    if (path === "/vnc/owner_summary") {
      const res = this.broker.ownerSummary(body.url_base || "");
      await this.persist();
      return jsonResp(res.value, res.status);
    }
    if (path === "/vnc/viewer_status") {
      const res = await this.broker.viewerStatus(body.sid || "", body.t || "");
      await this.persist();
      return jsonResp(res.value, res.status);
    }
    if (path === "/vnc/viewer_action") {
      const res = this.broker.viewerAction(body.sid || "", body.t || "", body.payload);
      await this.persist();
      return jsonResp(res.value, res.status);
    }

    const runnerId = req.headers.get("X-Verified-Runner") || "";
    if (!runnerId) return jsonResp({ error: "Unauthorized" }, 401);
    if (path === "/vnc/open") {
      const res = await this.broker.open(runnerId, body);
      await this.persist();
      return jsonResp(res.value, res.status);
    }
    if (path === "/vnc/update") {
      const res = this.broker.update(runnerId, body);
      await this.persist();
      return jsonResp(res.value, res.status);
    }
    if (path === "/vnc/close") {
      const res = this.broker.close(runnerId, body);
      await this.persist();
      return jsonResp(res.value, res.status);
    }
    return jsonResp({ error: "Not found" }, 404);
  }
}
