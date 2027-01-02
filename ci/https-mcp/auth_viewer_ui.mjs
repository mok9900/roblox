// Owner-only browser UI for temporary noVNC direct authentication on GitHub-hosted Windows.
// Served strictly behind Cloudflare Access (/auth/*) + per-session ephemeral capability token.
// Zero inline scripts (strict script-src 'self' CSP).

export const AUTH_VIEWER_HTML = `<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>Roblox Studio MCP · 소유자 직접 인증</title>
<style>
  :root {
    --bg: #0b1020; --panel: #131a2e; --border: #253052; --text: #edf2ff;
    --muted: #9aa7c7; --ok: #22c55e; --warn: #f59e0b; --err: #ef4444; --accent: #3b82f6;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: system-ui, -apple-system, Segoe UI, sans-serif; background: var(--bg); color: var(--text); height: 100vh; display: flex; flex-direction: column; overflow: hidden; }
  header { background: var(--panel); border-bottom: 1px solid var(--border); padding: 10px 14px; display: flex; flex-direction: column; gap: 8px; }
  .top-row { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
  .title { font-weight: 700; font-size: 15px; display: flex; align-items: center; gap: 8px; }
  .badge { font-size: 12px; padding: 3px 9px; border-radius: 999px; font-weight: 600; background: #1e293b; color: var(--muted); border: 1px solid var(--border); }
  .badge.ok { background: rgba(34,197,94,.16); color: #86efac; border-color: rgba(34,197,94,.4); }
  .badge.warn { background: rgba(245,158,11,.16); color: #fcd34d; border-color: rgba(245,158,11,.4); }
  .badge.err { background: rgba(239,68,68,.16); color: #fca5a5; border-color: rgba(239,68,68,.4); }
  .badge.info { background: rgba(59,130,246,.16); color: #93c5fd; border-color: rgba(59,130,246,.4); }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 8px; }
  .card { background: #0f1629; border: 1px solid var(--border); border-radius: 8px; padding: 7px 10px; }
  .card .k { font-size: 11px; color: var(--muted); }
  .card .v { font-size: 13px; font-weight: 600; margin-top: 2px; word-break: break-word; }
  .actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  button { cursor: pointer; border-radius: 7px; border: 1px solid var(--border); background: #1c2744; color: var(--text); padding: 7px 12px; font-size: 13px; font-weight: 600; }
  button:hover:not(:disabled) { filter: brightness(1.12); }
  button:disabled { opacity: .45; cursor: not-allowed; }
  button.primary { background: #2563eb; border-color: #3b82f6; }
  button.danger { background: #7f1d1d; border-color: #ef4444; }
  .banner { padding: 8px 12px; border-radius: 7px; font-size: 13px; line-height: 1.45; background: rgba(59,130,246,.14); border: 1px solid rgba(59,130,246,.35); }
  .banner.ok { background: rgba(34,197,94,.14); border-color: rgba(34,197,94,.4); }
  .banner.warn { background: rgba(245,158,11,.14); border-color: rgba(245,158,11,.4); }
  .banner.err { background: rgba(239,68,68,.14); border-color: rgba(239,68,68,.4); }
  main { flex: 1; position: relative; background: #050811; display: flex; align-items: center; justify-content: center; overflow: hidden; }
  #screen { width: 100%; height: 100%; display: flex; align-items: center; justify-content: center; }
  #overlay { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; background: rgba(5,8,17,.86); text-align: center; padding: 24px; }
  #overlay.hidden { display: none; }
  #overlay h2 { margin: 0; font-size: 18px; }
  #overlay p { margin: 0; max-width: 560px; color: var(--muted); font-size: 14px; line-height: 1.5; }
</style>
</head>
<body>
<header>
  <div class="top-row">
    <div class="title">
      <span>Roblox Studio MCP · 소유자 직접 인증 (noVNC)</span>
      <span id="badge-overall" class="badge info">연결 준비 중</span>
    </div>
    <div class="actions">
      <button id="btn-resume" class="primary" disabled>인증 완료 · 자동화 재개 확인</button>
      <button id="btn-reconnect" disabled>화면 재연결</button>
      <button id="btn-close" class="danger" disabled>원격 세션 즉시 종료</button>
    </div>
  </div>
  <div class="grid">
    <div class="card"><div class="k">현재 인증 상태</div><div id="st-auth" class="v">확인 중…</div></div>
    <div class="card"><div class="k">사용자 직접 인증 필요</div><div id="st-need" class="v">-</div></div>
    <div class="card"><div class="k">원격 세션 연결 (Runner ↔ 브라우저)</div><div id="st-conn" class="v">대기 중</div></div>
    <div class="card"><div class="k">인증 완료 여부</div><div id="st-done" class="v">미완료</div></div>
    <div class="card"><div class="k">자동화 재개 / MCP 상태</div><div id="st-resume" class="v">대기 중</div></div>
    <div class="card"><div class="k">남은 세션 시간</div><div id="st-ttl" class="v">-</div></div>
  </div>
  <div id="banner" class="banner">Cloudflare Access 소유자 인증이 확인되었습니다. 임시 원격 화면을 연결하는 중입니다…</div>
</header>
<main>
  <div id="screen"></div>
  <div id="overlay">
    <h2 id="ov-title">원격 데스크톱 연결 중…</h2>
    <p id="ov-desc">GitHub-hosted Windows 러너의 로컬 VNC 서버와 암호화된 WebSocket 연결을 설정하고 있습니다.</p>
  </div>
</main>
<script type="module" src="/auth/viewer.js"></script>
</body>
</html>
`;

export const AUTH_VIEWER_JS = `import RFB from "/auth/novnc.js";

const params = new URLSearchParams(window.location.search);
const SID = params.get("sid") || "";
const TOKEN = params.get("t") || "";
// Scrub ephemeral capability token from browser address bar immediately.
if (SID || TOKEN) {
  try { window.history.replaceState(null, "", "/auth/viewer"); } catch {}
}

const el = id => document.getElementById(id);
const screenEl = el("screen");
const overlayEl = el("overlay");
const ovTitle = el("ov-title");
const ovDesc = el("ov-desc");
const bannerEl = el("banner");
const badgeEl = el("badge-overall");
const btnResume = el("btn-resume");
const btnReconnect = el("btn-reconnect");
const btnClose = el("btn-close");

let rfb = null;
let vncState = "idle";
let sessionActive = false;
let pollTimer = null;
let reconnectTimer = null;
let reconnectAttempts = 0;

const STAGE_LABEL = {
  preflight: "사전 검증(preflight)",
  installing_studio: "Roblox Studio 설치 중",
  submitting_login: "공식 로그인 제출 중",
  awaiting_email_2fa: "Gmail 2FA 코드 자동 처리 중",
  awaiting_device_approval: "신뢰 기기 승인 대기 중",
  awaiting_user_auth: "사용자 직접 인증 대기 중",
  verifying_baseplate: "로컬 Baseplate 검증 중",
  priming_official_mcp: "공식 Studio MCP 준비 중",
  verifying_studio_mcp: "공식 Studio MCP 연결 검증 중",
  opening_place: "지정 Place 열기 검증 중",
  registered: "Studio MCP 등록 완료 (활성)",
  blocked: "인증 중단됨",
  deadline_reached: "세션 시간 종료",
  completed: "완료",
};

const CLASS_LABEL = {
  CAPTCHA_CHALLENGE_CONFIRMED: "공식 CAPTCHA / 퍼즐 확인 필요",
  EMBEDDED_CHALLENGE_IFRAME_UNCLASSIFIED: "추가 보안 확인 프레임 감지",
  DEVICE_APPROVAL_REQUIRED: "신뢰 기기 승인 필요",
  PASSKEY_OR_SECURITY_KEY_REQUIRED: "패스키/보안키 확인 필요",
  QUICK_LOGIN_AVAILABLE: "Quick Login 화면 감지",
  AUTHENTICATOR_APP_REQUIRED: "인증 앱(OTP) 확인 필요",
  BACKUP_CODE_OR_SMS_REQUIRED: "백업 코드/SMS 확인 필요",
  CREDENTIAL_OR_LOGIN_ERROR: "로그인 오류 확인 필요",
  UI_UNRECOGNIZED_OR_ACCESSIBILITY_GAP: "UI 확인 필요",
  USER_INTERACTIVE_AUTH_REQUIRED: "사용자 직접 인증 대기",
  NONE: "정상",
};

function setBanner(text, cls = "") {
  bannerEl.textContent = text;
  bannerEl.className = "banner" + (cls ? " " + cls : "");
}

function setBadge(text, cls = "info") {
  badgeEl.textContent = text;
  badgeEl.className = "badge " + cls;
}

function showOverlay(title, desc) {
  ovTitle.textContent = title;
  ovDesc.textContent = desc;
  overlayEl.classList.remove("hidden");
}

function hideOverlay() {
  overlayEl.classList.add("hidden");
}

function disconnectRfb() {
  if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
  if (rfb) {
    try { rfb.disconnect(); } catch {}
    rfb = null;
  }
}

function connectRfb() {
  if (!sessionActive || !SID || !TOKEN) return;
  if (rfb) return;
  vncState = "connecting";
  el("st-conn").textContent = "WebSocket 연결 중…";
  showOverlay("원격 화면 연결 중…", "암호화된 Cloudflare Access WebSocket을 통해 Windows 러너 화면을 불러오고 있습니다.");

  const wsUrl = "wss://" + window.location.host + "/auth/ws?sid=" + encodeURIComponent(SID) + "&t=" + encodeURIComponent(TOKEN);
  try {
    const client = new RFB(screenEl, wsUrl);
    client.scaleViewport = true;
    client.resizeSession = false;
    client.clipViewport = false;
    client.qualityLevel = 7;
    client.compressionLevel = 2;
    client.focusOnClick = true;
    rfb = client;

    client.addEventListener("connect", () => {
      if (rfb !== client) return;
      vncState = "connected";
      reconnectAttempts = 0;
      hideOverlay();
      el("st-conn").textContent = "연결됨 (실시간 입력 가능)";
      setBadge("원격 화면 연결됨", "ok");
      setBanner("화면을 클릭해 Roblox 공식 인증(CAPTCHA/로그인)을 직접 완료하세요. 완료되면 원격 접속이 자동 종료되고 MCP 자동화가 이어집니다.", "info");
    });

    client.addEventListener("disconnect", ev => {
      if (rfb !== client) return;
      const wasConnected = vncState === "connected";
      rfb = null;
      const clean = !!(ev && ev.detail && ev.detail.clean);
      vncState = "disconnected";
      if (!sessionActive) {
        el("st-conn").textContent = "종료 및 권한 폐기됨";
        return;
      }
      el("st-conn").textContent = clean ? "연결 종료됨" : "연결 끊김 (재연결 대기)";
      showOverlay(
        wasConnected ? "원격 연결이 끊겼습니다" : "원격 화면 핸드셰이크 재시도 중…",
        "네트워크 일시 장애이거나 러너가 인증을 마무리하는 중일 수 있습니다. 잠시 후 자동 재연결을 시도합니다."
      );
      if (reconnectAttempts < 6) {
        reconnectAttempts++;
        const delay = Math.min(8000, 1500 * reconnectAttempts);
        reconnectTimer = setTimeout(() => { reconnectTimer = null; if (sessionActive) connectRfb(); }, delay);
      }
    });

    client.addEventListener("securityfailure", ev => {
      if (rfb !== client) return;
      rfb = null;
      vncState = "error";
      const reason = ev && ev.detail && ev.detail.reason ? " (" + ev.detail.reason + ")" : "";
      setBanner("원격 VNC 보안 핸드셰이크 오류가 발생했습니다" + reason + ". 화면 재연결을 누르거나 세션을 종료 후 다시 시작해 주세요.", "err");
      showOverlay("VNC 보안 오류", "로컬 VNC 핸드셰이크가 실패했습니다. 재연결 버튼을 누르거나 GitHub Actions 상태를 확인하세요.");
    });
  } catch {
    rfb = null;
    vncState = "error";
    setBanner("브라우저 noVNC 초기화 오류가 발생했습니다.", "err");
  }
}

async function sendAction(action) {
  btnResume.disabled = true;
  if (action === "close") btnClose.disabled = true;
  try {
    const r = await fetch("/auth/action?sid=" + encodeURIComponent(SID) + "&t=" + encodeURIComponent(TOKEN), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ action }),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) {
      setBanner("요청이 거부되었습니다: " + (d.error || r.status), "err");
      return;
    }
    if (action === "resume_check") {
      setBanner("러너에 인증 완료 확인을 요청했습니다. Studio 로그인 또는 이메일 2FA가 확인되면 원격 접속이 자동 종료됩니다.", "info");
    } else if (action === "close") {
      sessionActive = false;
      disconnectRfb();
      setBadge("소유자 종료", "warn");
      setBanner("원격 접속을 즉시 종료하고 임시 토큰을 폐기했습니다.", "warn");
      showOverlay("원격 세션이 종료되었습니다", "소유자 요청으로 VNC 연결과 임시 접속 권한이 즉시 폐기되었습니다.");
    }
    await pollStatus();
  } catch {
    setBanner("서버 요청 중 네트워크 오류가 발생했습니다.", "err");
  }
}

async function pollStatus() {
  if (!SID || !TOKEN) {
    setBadge("접속 정보 없음", "err");
    setBanner("유효한 세션 파라미터가 없습니다. Antigravity 또는 ChatGPT에서 최신 임시 접속 URL을 발급받아 열어 주세요.", "err");
    showOverlay("유효한 세션이 없습니다", "MCP 도구(get_auth_viewer / get_ci_status)로 발급된 최신 임시 링크로 접속해야 합니다.");
    return;
  }
  try {
    const r = await fetch("/auth/status?sid=" + encodeURIComponent(SID) + "&t=" + encodeURIComponent(TOKEN), {
      credentials: "same-origin",
      cache: "no-store",
    });
    if (r.status === 401 || r.status === 403) {
      sessionActive = false;
      disconnectRfb();
      setBadge("세션 만료/폐기", "err");
      el("st-conn").textContent = "접근 권한 폐기됨";
      el("st-need").textContent = "종료됨";
      setBanner("이 임시 인증 세션은 만료되었거나 폐기되었습니다. 필요 시 새 실행에서 발급된 링크를 사용해 주세요.", "err");
      showOverlay("임시 접속 권한이 폐기되었습니다", "인증 완료, 수동 종료 또는 시간 만료로 세션이 닫혔습니다.");
      if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
      return;
    }
    const d = await r.json();
    const vnc = d.vnc || {};
    const ci = d.ci || {};
    const ciStage = ci.status && ci.status.stage ? ci.status.stage : "";
    const clsLabel = CLASS_LABEL[vnc.classification] || vnc.classification || "-";
    el("st-auth").textContent = (STAGE_LABEL[ciStage] || vnc.state || "-") + (vnc.smoke ? " [무로그인 스모크]" : " · " + clsLabel);
    el("st-need").textContent = vnc.active && vnc.needs_user_auth ? "예 (직접 인증 진행)" : "아니오";
    el("st-done").textContent = vnc.auth_completed ? "완료됨" : (vnc.active ? "진행 중" : "미완료");
    const resumedText = ci.runner_active
      ? "재개 완료 · Studio MCP 활성 (" + (ci.catalog_size || 0) + "개 도구)"
      : (vnc.automation_resumed || ["verifying_baseplate", "priming_official_mcp", "verifying_studio_mcp", "opening_place", "registered"].includes(ciStage)
          ? "재개됨 · " + (STAGE_LABEL[ciStage] || "자동 검증 중")
          : (vnc.state === "verifying_resume" ? "인증 결과 확인 중…" : "인증 완료 대기"));
    el("st-resume").textContent = resumedText;
    el("st-ttl").textContent = vnc.active ? (vnc.expires_in_seconds + "초") : "0초 (종료)";

    sessionActive = !!vnc.active;
    btnResume.disabled = !sessionActive;
    btnReconnect.disabled = !sessionActive;
    btnClose.disabled = !sessionActive;

    if (sessionActive) {
      const connText = vnc.runner_connected
        ? (vncState === "connected" ? "Runner 연결됨 · 브라우저 연결됨" : "Runner 대기 중 · 브라우저 연결 시도")
        : "Runner VNC 브리지 연결 대기 중…";
      el("st-conn").textContent = connText;
      if (vnc.runner_connected && !rfb && !reconnectTimer) {
        connectRfb();
      } else if (!vnc.runner_connected && !rfb) {
        setBadge("Runner 대기 중", "warn");
        showOverlay("Runner VNC 연결 대기 중…", "GitHub-hosted Windows 러너가 로컬 VNC 서버를 준비하고 있습니다. 잠시만 기다려 주세요.");
      }
      if (vnc.error_code) {
        setBanner("주의: 러너 보고 오류(" + vnc.error_code + "). 화면을 확인하거나 재연결을 시도해 주세요.", "warn");
      }
    } else {
      disconnectRfb();
      el("st-conn").textContent = "자동 종료 및 권한 폐기됨";
      if (vnc.auth_completed) {
        setBadge("인증 완료 · 자동화 재개", "ok");
        setBanner("사용자 직접 인증이 완료되어 원격 noVNC 접속과 임시 토큰이 즉시 폐기되었습니다. 이제 이 창을 닫아도 되며, Studio MCP 자동화가 계속 진행됩니다.", "ok");
        showOverlay("인증 완료 · 원격 접속 종료됨", "자동화가 재개되었습니다 (" + resumedText + "). 이 탭은 안전하게 닫으셔도 됩니다.");
      } else if (vnc.state === "expired") {
        setBadge("시간 만료", "err");
        setBanner("임시 인증 세션 제한 시간이 만료되어 원격 접속이 자동 종료되었습니다. 필요 시 새 세션을 시작해 주세요.", "err");
        showOverlay("임시 인증 시간 만료", "보안을 위해 원격 VNC 세션과 임시 권한이 자동 폐기되었습니다.");
      } else {
        setBadge("세션 종료됨", "warn");
        setBanner("원격 인증 세션이 종료되었습니다 (" + (vnc.close_reason || "closed") + ").", "warn");
        showOverlay("원격 세션이 종료되었습니다", "사유: " + (vnc.close_reason || "closed") + ". 원격 접속 권한이 폐기되었습니다.");
      }
    }
  } catch {
    setBanner("상태 조회 중 일시적 네트워크 오류가 발생했습니다. 자동으로 다시 시도합니다…", "warn");
  }
}

btnResume.addEventListener("click", () => sendAction("resume_check"));
btnReconnect.addEventListener("click", () => { disconnectRfb(); reconnectAttempts = 0; connectRfb(); });
btnClose.addEventListener("click", () => sendAction("close"));

pollStatus();
pollTimer = setInterval(pollStatus, 2500);
`;
