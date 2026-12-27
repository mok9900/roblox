import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { VncSessionBroker, DurableVncRelay } from "./vnc_broker.mjs";
import { loadVerifiedNoVnc, _resetNoVncCacheForTest } from "./novnc_loader.mjs";
import { statusResult } from "./worker.mjs";

class MockSocket {
  constructor() {
    this.readyState = 1;
    this.sent = [];
    this.closed = null;
    this.listeners = { message: [], close: [], error: [] };
  }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  send(data) {
    if (this.readyState !== 1) throw new Error("closed");
    this.sent.push(data);
  }
  close(code = 1000, reason = "") {
    if (this.readyState === 3) return;
    this.readyState = 3;
    this.closed = { code, reason };
    for (const fn of this.listeners.close) fn({ code, reason });
  }
  emitMessage(data) {
    for (const fn of this.listeners.message) fn({ data });
  }
}

class MemoryStorage {
  constructor() { this.map = new Map(); this.alarmAt = null; }
  async get(k) { return this.map.get(k); }
  async put(k, v) { this.map.set(k, structuredClone(v)); }
  async setAlarm(t) { this.alarmAt = t; }
  async deleteAlarm() { this.alarmAt = null; }
}

test("runner open never leaks viewer_token and blocks conflicting runner with 409", async () => {
  let now = 1_000_000;
  const broker = new VncSessionBroker({ now: () => now });
  const opened = await broker.open("100:1", { ttl_seconds: 300, classification: "CAPTCHA_CHALLENGE_CONFIRMED" });
  assert.equal(opened.status, 200);
  assert.equal(opened.value.opened, true);
  assert.equal("viewer_token" in opened.value, false);
  assert.equal("viewer_url" in opened.value, false);

  const conflict = await broker.open("200:1", { ttl_seconds: 300 });
  assert.equal(conflict.status, 409);

  const owner = broker.ownerSummary("https://roblox-mcp.parcel-mcp-seojun.workers.dev");
  assert.equal(owner.status, 200);
  assert.equal(owner.value.active, true);
  assert.match(owner.value.viewer_url, /^https:\/\/roblox-mcp\.parcel-mcp-seojun\.workers\.dev\/auth\/viewer\?sid=[0-9a-f-]+&t=[A-Za-z0-9_-]{32,}$/);

  const u = new URL(owner.value.viewer_url);
  const sid = u.searchParams.get("sid");
  const tok = u.searchParams.get("t");
  assert.equal(broker.isAuthorizedViewer(sid, tok), true);
  assert.equal(broker.isAuthorizedViewer(sid, "wrong-token-12345678901234567890123456789012"), false);
});

test("binary RFB frames bridge 1:1 while text control frames stay runner-only and reconnects re-signal", async () => {
  let now = 2_000_000;
  const broker = new VncSessionBroker({ now: () => now });
  const opened = await broker.open("101:1", { ttl_seconds: 300 });
  const owner = broker.ownerSummary("https://roblox-mcp.parcel-mcp-seojun.workers.dev");
  const u = new URL(owner.value.viewer_url);
  const sid = u.searchParams.get("sid");
  const tok = u.searchParams.get("t");

  const rWs = new MockSocket();
  const vWs1 = new MockSocket();
  assert.equal(broker.attachRunnerSocket("101:1", sid, rWs), true);
  assert.equal(broker.attachViewerSocket(sid, tok, vWs1), true);

  // Runner receives viewer_connected control signal.
  assert.deepEqual(JSON.parse(rWs.sent[0]), { type: "viewer_connected" });

  // Binary RFB banner from runner forwards to viewer; text ping stays runner-only.
  const rfbBanner = new Uint8Array([82, 70, 66, 32, 48, 48, 51, 46, 48, 48, 56, 10]);
  rWs.emitMessage(rfbBanner);
  rWs.emitMessage(JSON.stringify({ type: "ping" }));
  assert.equal(vWs1.sent.length, 1);
  assert.deepEqual(vWs1.sent[0], rfbBanner);
  assert.deepEqual(JSON.parse(rWs.sent[1]), { type: "pong" });

  // Binary input from viewer forwards to runner; text frames from viewer are dropped.
  const keyEvt = new Uint8Array([4, 1, 0, 0, 0, 0, 0, 65]);
  vWs1.emitMessage("ignored text");
  vWs1.emitMessage(keyEvt);
  assert.deepEqual(rWs.sent[2], keyEvt);

  // Opening a second browser tab cleanly replaces the first and notifies runner.
  const vWs2 = new MockSocket();
  assert.equal(broker.attachViewerSocket(sid, tok, vWs2), true);
  assert.equal(vWs1.closed.code, 4001);
  assert.deepEqual(JSON.parse(rWs.sent[3]), { type: "viewer_disconnected" });
  assert.deepEqual(JSON.parse(rWs.sent[4]), { type: "viewer_connected" });
});

test("close after auth completion immediately revokes WS/actions while preserving brief status receipt", async () => {
  let now = 3_000_000;
  const broker = new VncSessionBroker({ now: () => now });
  const opened = await broker.open("102:1", { ttl_seconds: 300 });
  const owner = broker.ownerSummary("https://roblox-mcp.parcel-mcp-seojun.workers.dev");
  const u = new URL(owner.value.viewer_url);
  const sid = u.searchParams.get("sid");
  const tok = u.searchParams.get("t");

  const rWs = new MockSocket();
  const vWs = new MockSocket();
  broker.attachRunnerSocket("102:1", sid, rWs);
  broker.attachViewerSocket(sid, tok, vWs);

  // Resume check action signals runner and updates state.
  const act = broker.viewerAction(sid, tok, { action: "resume_check" });
  assert.equal(act.status, 200);
  assert.equal(act.value.state, "verifying_resume");
  assert.deepEqual(JSON.parse(rWs.sent.at(-1)), { type: "action", action: "resume_check" });

  // Runner closes with auth_completed=true -> revokes token and closes sockets with 4000.
  const closed = broker.close("102:1", { session_id: sid, auth_completed: true, automation_resumed: true, reason: "studio_verified" });
  assert.equal(closed.status, 200);
  assert.equal(vWs.closed.code, 4000);
  assert.equal(rWs.closed.code, 4000);
  assert.equal(broker.isAuthorizedViewer(sid, tok), false);
  assert.equal(broker.viewerAction(sid, tok, { action: "resume_check" }).status, 403);

  // Status receipt remains readable briefly for UI completion banner, then expires.
  const st = await broker.viewerStatus(sid, tok);
  assert.equal(st.status, 200);
  assert.equal(st.value.active, false);
  assert.equal(st.value.auth_completed, true);
  assert.equal(st.value.automation_resumed, true);

  now += 200_000;
  const stAfter = await broker.viewerStatus(sid, tok);
  assert.equal(stAfter.status, 403);
});

test("DO alarm auto-revokes expired session and statusResult surfaces interactive_auth cleanly", async () => {
  let now = 4_000_000;
  const storage = new MemoryStorage();
  const relay = new DurableVncRelay(storage, { now: () => now });
  const openResp = await relay.fetch(new Request("https://relay.internal/vnc/open", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Verified-Runner": "103:1" },
    body: JSON.stringify({ ttl_seconds: 120, classification: "CAPTCHA_CHALLENGE_CONFIRMED" }),
  }));
  assert.equal(openResp.status, 200);
  assert.equal(storage.alarmAt, now + 120_000);

  // statusResult with active VNC session reports monitor=interactive_auth & viewer_url.
  const devStub = {
    async fetch() {
      return new Response(JSON.stringify({
        runner_active: false,
        catalog_size: 0,
        session_active: false,
        status: { runner_id: "103:1", run_id: "103", stage: "awaiting_user_auth", classification: "CAPTCHA_CHALLENGE_CONFIRMED", user_action: "complete_interactive_auth_via_viewer", exit_code: 0, wait_seconds: 120, signals: [], updated_at: now },
        age_seconds: 5,
      }));
    },
  };
  const mcpStatus = await statusResult(devStub, true, relay);
  const parsed = JSON.parse(mcpStatus.content[0].text);
  assert.equal(parsed.verified, false);
  assert.equal(parsed.source, "ci_status");
  assert.equal(parsed.monitor, "interactive_auth");
  assert.equal(parsed.auth_viewer.active, true);
  assert.match(parsed.auth_viewer.viewer_url, /\/auth\/viewer\?sid=/);

  // Advance clock past expiry and fire DO alarm -> token revoked & alarm cleared.
  now += 130_000;
  await relay.alarm();
  assert.equal(storage.alarmAt, null);
  const summaryResp = await relay.fetch(new Request("https://relay.internal/vnc/owner_summary", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url_base: "https://roblox-mcp.parcel-mcp-seojun.workers.dev" }),
  }));
  const summary = await summaryResp.json();
  assert.equal(summary.active, false);
  assert.equal(summary.last_state, "expired");
});

test("loadVerifiedNoVnc rejects tampered bundle and accepts exact audited SHA-256 bytes", async () => {
  _resetNoVncCacheForTest();
  await assert.rejects(
    loadVerifiedNoVnc(async () => new Response("console.log('tampered')", { status: 200 }), ["https://example.test/bad.js"]),
    /integrity check failed/
  );
  const realBytes = fs.readFileSync(path.join(import.meta.dirname, "novnc-rfb.min.js"));
  const loaded = await loadVerifiedNoVnc(async () => new Response(realBytes, { status: 200 }), ["https://example.test/good.js"]);
  assert.equal(loaded.byteLength, realBytes.byteLength);
  _resetNoVncCacheForTest();
});
