// AudioGrab — background service worker
// Discovers active server port and forwards download requests.
// Includes automatic retry with backoff for transient network failures,
// since the local companion app or network can briefly hiccup.

const BASE_PORTS  = [7478, 7479, 7480, 7481, 7482];
const TIMEOUT_MS  = 2500;
const MAX_RETRIES = 2;              // automatic retries per request
const RETRY_DELAYS_MS = [400, 1000]; // backoff schedule

function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

async function fetchWithTimeout(url, ms, options = {}) {
  const ctrl = new AbortController();
  const id = setTimeout(() => ctrl.abort(), ms);
  try {
    return await fetch(url, { ...options, signal: ctrl.signal });
  } finally {
    clearTimeout(id);
  }
}

async function findActivePort({ forceRescan = false } = {}) {
  if (!forceRescan) {
    const cached = await chrome.storage.local.get("agPort");
    if (cached.agPort) {
      try {
        const res = await fetchWithTimeout(`http://127.0.0.1:${cached.agPort}/health`, TIMEOUT_MS);
        if (res.ok) return cached.agPort;
      } catch {}
    }
  }
  // Scan ports
  for (const port of BASE_PORTS) {
    try {
      const res = await fetchWithTimeout(`http://127.0.0.1:${port}/health`, TIMEOUT_MS);
      if (res.ok) {
        await chrome.storage.local.set({ agPort: port });
        return port;
      }
    } catch {}
  }
  await chrome.storage.local.remove("agPort");
  return null;
}

// Generic "call the server, retry automatically on transient failure" helper.
// - Retries on network errors, timeouts, and 5xx responses.
// - Does NOT retry on 4xx (client/request errors — retrying won't help).
// - Re-scans for the port if the cached one goes stale mid-retry.
async function callServer(path, { method = "GET", body = null } = {}) {
  let lastError = "Unknown error";

  for (let attempt = 0; attempt <= MAX_RETRIES; attempt++) {
    const forceRescan = attempt > 0; // after first failure, don't trust the cached port
    const port = await findActivePort({ forceRescan });

    if (!port) {
      lastError = "AudioGrab app is not running";
    } else {
      try {
        const opts = { method };
        if (body !== null) {
          opts.headers = { "Content-Type": "application/json" };
          opts.body = JSON.stringify(body);
        }
        const res = await fetchWithTimeout(`http://127.0.0.1:${port}${path}`, TIMEOUT_MS, opts);

        if (res.ok) {
          const data = await res.json();
          return { success: true, data, port };
        }

        if (res.status >= 400 && res.status < 500) {
          // Non-retryable: bad request, not found, etc.
          let data = null;
          try { data = await res.json(); } catch {}
          return { success: false, error: data?.error || `Request error (HTTP ${res.status})`, data };
        }

        lastError = `Server error (HTTP ${res.status})`;
      } catch (e) {
        lastError = e.name === "AbortError" ? "Request timed out" : e.message;
      }
    }

    if (attempt < MAX_RETRIES) {
      await sleep(RETRY_DELAYS_MS[Math.min(attempt, RETRY_DELAYS_MS.length - 1)]);
    }
  }

  return { success: false, error: lastError };
}

// ─── Message handler from popup ────────────────────────────────────────────
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg.type === "DOWNLOAD") {
    (async () => {
      const result = await callServer("/download", { method: "POST", body: { url: msg.url } });
      sendResponse(result);
    })();
    return true; // keep channel open for async
  }

  if (msg.type === "RETRY") {
    (async () => {
      const result = await callServer("/retry", { method: "POST", body: { id: msg.id } });
      sendResponse(result);
    })();
    return true;
  }

  if (msg.type === "STATUS") {
    (async () => {
      const result = await callServer("/status", { method: "GET" });
      sendResponse(result);
    })();
    return true;
  }

  if (msg.type === "HEALTH") {
    (async () => {
      const port = await findActivePort();
      sendResponse(port ? { online: true, port } : { online: false });
    })();
    return true;
  }
});
