// Cryptographically SHA-256-pinned loader for the official @novnc/novnc@1.7.0 RFB ES module.
// Fails closed unless the fetched bytes match the exact audited SHA-256 digest.

export const NOVNC_RFB_VERSION = "1.7.0";
export const NOVNC_RFB_SHA256 = "682acb49f2afa9e699b61b879a3e71485ba01a93f199e4ffda5424d3a656e757";
const SOURCES = [
  "https://raw.githubusercontent.com/mok9900/roblox/main/ci/https-mcp/novnc-rfb.min.js",
  "https://mok9900.github.io/roblox/ci/https-mcp/novnc-rfb.min.js",
];

let cachedBytes = null;

async function digestHex(buf) {
  const hash = await crypto.subtle.digest("SHA-256", buf);
  return [...new Uint8Array(hash)].map(b => b.toString(16).padStart(2, "0")).join("");
}

export async function loadVerifiedNoVnc(fetcher = fetch, sources = SOURCES) {
  if (cachedBytes) return cachedBytes;
  for (const url of sources) {
    try {
      const r = await fetcher(url, {
        redirect: "follow",
        headers: { Accept: "application/javascript, text/plain", "User-Agent": "roblox-mcp-relay/0.1" },
        signal: AbortSignal.timeout(10000),
      });
      if (!r.ok) continue;
      const buf = new Uint8Array(await r.arrayBuffer());
      if (buf.byteLength > 512 * 1024) continue;
      if ((await digestHex(buf)) === NOVNC_RFB_SHA256) {
        cachedBytes = buf;
        return buf;
      }
    } catch {}
  }
  throw new Error("noVNC bundle integrity check failed");
}

export function _resetNoVncCacheForTest() {
  cachedBytes = null;
}
