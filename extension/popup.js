// AudioGrab Popup — popup.js

const $ = id => document.getElementById(id);

let currentUrl   = "";
let serverOnline = false;
let lastFailedAction = null; // () => void — set whenever something failed, cleared on success

// ─── URL type detection ───────────────────────────────────────────────────────
function detectType(url) {
  if (!url || !url.startsWith("http")) return { type: "unknown", label: "Not a web URL" };
  const u = url.toLowerCase();

  const isPlaylist =
    (u.includes("playlist?list=") || u.includes("/playlist/") ||
     u.includes("/sets/") || u.includes("/albums/")) &&
    !(u.includes("watch?v=") && u.includes("list="));

  const platforms = [
    ["youtube.com", "YouTube"], ["youtu.be", "YouTube"],
    ["soundcloud.com", "SoundCloud"], ["spotify.com", "Spotify"],
    ["bandcamp.com", "Bandcamp"], ["vimeo.com", "Vimeo"],
    ["twitch.tv", "Twitch"], ["dailymotion.com", "Dailymotion"],
    ["music.youtube.com", "YT Music"],
  ];
  const platform = platforms.find(([d]) => u.includes(d));
  const pName = platform ? platform[1] : "Audio";

  if (isPlaylist) return { type: "playlist", label: `♫ ${pName} Playlist` };
  return { type: "video", label: `♪ ${pName}` };
}

function truncateUrl(url, max = 55) {
  if (!url) return "";
  try {
    const u = new URL(url);
    const display = u.hostname + u.pathname + (u.search.length > 20 ? u.search.slice(0, 20) + "…" : u.search);
    return display.length > max ? display.slice(0, max) + "…" : display;
  } catch { return url.length > max ? url.slice(0, max) + "…" : url; }
}

// ─── UI helpers ───────────────────────────────────────────────────────────────
function setStatus(online, port) {
  serverOnline = online;
  const dot  = $("statusDot");
  const text = $("statusText");
  if (online) {
    dot.className  = "dot online";
    text.textContent = `Ready :${port}`;
    text.style.color = "var(--success)";
  } else {
    dot.className  = "dot offline";
    text.textContent = "App not running";
    text.style.color = "var(--error)";
  }
  updateDownloadButton();
}

function updateDownloadButton() {
  const btn  = $("dlBtn");
  const info = detectType(currentUrl);
  const canDownload = serverOnline && info.type !== "unknown";
  btn.disabled = !canDownload;
  $("dlBtnText").textContent = canDownload
    ? (info.type === "playlist" ? "Download Playlist" : "Download Audio")
    : "Download Audio";
}

function showFeedback(type, icon, text) {
  const el = $("feedback");
  el.className = `feedback show ${type}`;
  $("feedbackIcon").textContent = icon;
  $("feedbackText").textContent = text;
  if (type === "success") setTimeout(() => el.classList.remove("show"), 3500);
}

function showRetryButton(label, action) {
  lastFailedAction = action;
  const btn = $("retryBtn");
  $("retryBtnText").textContent = label || "Retry";
  btn.classList.add("show");
}

function hideRetryButton() {
  lastFailedAction = null;
  $("retryBtn").classList.remove("show");
}

function updateStats(data) {
  $("statActive").textContent = data.active  ?? "—";
  $("statQueued").textContent = data.queued  ?? "—";
  $("statDone").textContent   = data.completed ?? "—";
}

// ─── Messaging with automatic retry + backoff ─────────────────────────────────
// Wraps chrome.runtime.sendMessage with N automatic retries (exponential
// backoff) before surfacing failure to the caller. This covers transient
// issues like the native server still starting up, or a dropped connection.
function sendWithRetry(message, { retries = 2, delay = 500, onAttempt } = {}) {
  return new Promise(resolve => {
    let attempt = 0;
    const tryOnce = () => {
      attempt++;
      if (onAttempt) onAttempt(attempt);
      chrome.runtime.sendMessage(message, res => {
        const failed = chrome.runtime.lastError || !res || res.success === false;
        if (!failed) {
          resolve(res);
          return;
        }
        if (attempt <= retries) {
          setTimeout(tryOnce, delay * attempt); // linear-ish backoff: 500ms, 1000ms, ...
        } else {
          resolve(res || { success: false, error: chrome.runtime.lastError?.message || "No response" });
        }
      });
    };
    tryOnce();
  });
}

// ─── Health check (auto-retries, exposes manual retry on final failure) ──────
async function checkHealth({ silent = false } = {}) {
  if (!silent) {
    $("statusText").textContent = "Checking…";
    $("statusDot").className = "dot";
  }
  const res = await sendWithRetry({ type: "HEALTH" }, {
    retries: 2,
    delay: 700,
    onAttempt: n => { if (n > 1) $("statusText").textContent = `Retrying… (${n})`; }
  });

  if (res?.online) {
    setStatus(true, res.port);
    hideRetryButton();
    const sRes = await sendWithRetry({ type: "STATUS" }, { retries: 1, delay: 500 });
    if (sRes?.success) updateStats(sRes.data);
    return true;
  } else {
    setStatus(false, null);
    showFeedback("warn", "⚠", "AudioGrab app not reachable");
    showRetryButton("Retry Connection", () => checkHealth());
    return false;
  }
}

// ─── Init ─────────────────────────────────────────────────────────────────────
async function init() {
  // Get active tab URL
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  currentUrl = tab?.url || "";

  const urlEl  = $("urlDisplay");
  const badge  = $("urlBadge");

  if (currentUrl && currentUrl.startsWith("http")) {
    const info = detectType(currentUrl);
    urlEl.textContent = truncateUrl(currentUrl);
    urlEl.href = currentUrl;               // clickable — opens the actual page
    urlEl.title = currentUrl;
    urlEl.classList.remove("no-url");
    badge.textContent = info.label;
    badge.className   = `url-type-badge ${info.type}`;
  } else {
    urlEl.textContent = "Open a music or video page";
    urlEl.removeAttribute("href");
    urlEl.title = "";
    urlEl.classList.add("no-url");
    badge.textContent = "—";
    badge.className   = "url-type-badge unknown";
  }

  await checkHealth({ silent: true });
}

// Prevent the anchor's default navigation from closing the popup weirdly —
// let Chrome handle it via target="_blank" (opens a real new tab).
$("urlDisplay").addEventListener("click", e => {
  if (!currentUrl || !currentUrl.startsWith("http")) e.preventDefault();
  // else: allow default anchor behavior (opens currentUrl in a new tab)
});

// ─── Download (with automatic retry + manual retry fallback) ─────────────────
function triggerDownload() {
  if (!currentUrl || !serverOnline) return;

  const btn  = $("dlBtn");
  const orig = "Download Audio";

  btn.disabled = true;
  hideRetryButton();
  $("dlBtnText").innerHTML = '<span class="spin">↻</span> Sending…';

  sendWithRetry(
    { type: "DOWNLOAD", url: currentUrl },
    {
      retries: 2,
      delay: 800,
      onAttempt: n => {
        if (n > 1) $("dlBtnText").innerHTML = `<span class="spin">↻</span> Retrying… (${n})`;
      }
    }
  ).then(res => {
    if (res?.success && res.data?.status === "queued") {
      showFeedback("success", "✓", "Added to queue — downloading now!");
      hideRetryButton();
      setTimeout(async () => {
        const sRes = await sendWithRetry({ type: "STATUS" }, { retries: 1, delay: 500 });
        if (sRes?.success) updateStats(sRes.data);
      }, 600);
    } else {
      const msg = res?.error || res?.data?.error || "Unknown error — could not reach AudioGrab";
      showFeedback("error", "✗", msg);
      showRetryButton("Retry Download", triggerDownload);
    }
    btn.disabled = false;
    $("dlBtnText").textContent = orig;
  });
}

$("dlBtn").addEventListener("click", triggerDownload);

// ─── Manual retry button (context-sensitive: reconnect or re-download) ───────
$("retryBtn").addEventListener("click", () => {
  const action = lastFailedAction;
  hideRetryButton();
  if (action) action();
});

// ─── Footer actions ───────────────────────────────────────────────────────────
$("retryHealth").addEventListener("click", () => checkHealth());

// "Open App" — does nothing useful from extension but shows intent
$("openApp").addEventListener("click", e => {
  e.preventDefault();
  // Can't directly focus a desktop app from Chrome, just inform user
  showFeedback("warn", "♪", "Click the AudioGrab icon in your system tray");
});

// ─── Boot ─────────────────────────────────────────────────────────────────────
init();
