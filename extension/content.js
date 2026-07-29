/**
 * AudioGrab Content Script
 * Injects a floating download button directly into supported music/video pages.
 * Uses Shadow DOM — zero style leakage, immune to page CSS.
 */

(function () {
  'use strict';

  // ── Guard: run once per page ──────────────────────────────────────────────
  if (window.__audiograbInjected) return;
  window.__audiograbInjected = true;

  // ── Constants ─────────────────────────────────────────────────────────────
  const ACCENT   = '#00d4aa';
  const ACCENT2  = '#00b894';
  const BASE_PORTS = [7478, 7479, 7480, 7481, 7482];
  const TIMEOUT  = 3000;

  // ── State ─────────────────────────────────────────────────────────────────
  let activePort  = null;
  let lastUrl     = '';
  let toastTimer  = null;
  let btnVisible  = false;

  // ── Platform detection ────────────────────────────────────────────────────
  function getPlatformInfo() {
    const h = location.hostname;
    const p = location.pathname;
    const s = location.search;

    if (h.includes('youtube.com')) {
      const isPlaylist = s.includes('list=') && !s.includes('v=');
      const isWatch    = s.includes('v=');
      const isMusicYT  = h.includes('music.youtube.com');
      if (isPlaylist) return { label: '♫  Download Playlist', type: 'playlist' };
      if (isWatch || isMusicYT) return { label: '♪  Download Audio', type: 'video' };
      return null; // homepage, etc — don't show
    }
    if (h.includes('soundcloud.com')) {
      const parts = p.split('/').filter(Boolean);
      if (parts.length >= 2) {
        const isSet = parts.includes('sets');
        return { label: isSet ? '♫  Download Set' : '♪  Download Track', type: isSet ? 'playlist' : 'video' };
      }
      return null;
    }
    if (h.includes('bandcamp.com')) {
      if (p.includes('/album/')) return { label: '♫  Download Album',  type: 'playlist' };
      if (p.includes('/track/')) return { label: '♪  Download Track',  type: 'video' };
      return null;
    }
    if (h.includes('open.spotify.com')) {
      if (p.includes('/playlist/') || p.includes('/album/')) return { label: '♫  Download Playlist', type: 'playlist' };
      if (p.includes('/track/')) return { label: '♪  Download Track', type: 'video' };
      return null;
    }
    if (h.includes('vimeo.com') || h.includes('twitch.tv') || h.includes('dailymotion.com')) {
      return { label: '♪  Download Audio', type: 'video' };
    }
    return null;
  }

  // ── Server comms ──────────────────────────────────────────────────────────
  async function findPort() {
    if (activePort) {
      try {
        const r = await fetchTimeout(`http://127.0.0.1:${activePort}/health`, TIMEOUT);
        if (r.ok) return activePort;
      } catch {}
      activePort = null;
    }
    for (const port of BASE_PORTS) {
      try {
        const r = await fetchTimeout(`http://127.0.0.1:${port}/health`, TIMEOUT);
        if (r.ok) { activePort = port; return port; }
      } catch {}
    }
    return null;
  }

  async function fetchTimeout(url, ms) {
    const ctrl = new AbortController();
    const id = setTimeout(() => ctrl.abort(), ms);
    try { return await fetch(url, { signal: ctrl.signal }); }
    finally { clearTimeout(id); }
  }

  async function fetchTimeout(url, ms) {
    const ctrl = new AbortController();
    const id = setTimeout(() => ctrl.abort(), ms);
    try { return await fetch(url, { signal: ctrl.signal }); }
    finally { clearTimeout(id); }
  }

  function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

  const MAX_RETRIES = 2;
  const RETRY_DELAYS = [500, 1200];

  async function sendDownloadOnce(url) {
    const port = await findPort();
    if (!port) throw new Error('AudioGrab is not running');
    const ctrl = new AbortController();
    const tid  = setTimeout(() => ctrl.abort(), TIMEOUT);
    try {
      const r = await fetch(`http://127.0.0.1:${port}/download`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url }),
        signal: ctrl.signal,
      });
      if (!r.ok && r.status >= 500) {
        throw new Error(`Server error (HTTP ${r.status})`);
      }
      return await r.json();
    } finally {
      clearTimeout(tid);
    }
  }

  // Automatically retries transient failures (offline server, timeout,
  // 5xx) with backoff before giving up and letting the caller offer a
  // manual retry.
  async function sendDownload(url, onAttempt) {
    let lastErr;
    for (let attempt = 0; attempt <= MAX_RETRIES; attempt++) {
      try {
        if (attempt > 0) activePort = null; // force re-scan on retry
        if (onAttempt) onAttempt(attempt);
        return await sendDownloadOnce(url);
      } catch (err) {
        lastErr = err;
        if (attempt < MAX_RETRIES) {
          await sleep(RETRY_DELAYS[Math.min(attempt, RETRY_DELAYS.length - 1)]);
        }
      }
    }
    throw lastErr;
  }

  // ── Build UI in Shadow DOM ─────────────────────────────────────────────────
  function buildWidget() {
    const host = document.createElement('div');
    host.id    = 'audiograb-host';
    Object.assign(host.style, {
      position:  'fixed',
      bottom:    '24px',
      right:     '24px',
      zIndex:    '2147483647',
      fontFamily: 'inherit',
    });

    const shadow = host.attachShadow({ mode: 'closed' });

    shadow.innerHTML = `
<style>
  :host { all: initial; }

  * { box-sizing: border-box; margin: 0; padding: 0; }

  /* ── Floating button ───────────────────────────────── */
  #fab {
    width: 48px; height: 48px;
    background: ${ACCENT};
    border: none; border-radius: 14px;
    cursor: pointer;
    display: flex; align-items: center; justify-content: center;
    font-size: 22px;
    box-shadow: 0 4px 20px rgba(0,212,170,.45), 0 2px 6px rgba(0,0,0,.4);
    transition: transform .18s cubic-bezier(.34,1.56,.64,1), box-shadow .2s, background .15s;
    position: relative;
    outline: none;
    -webkit-tap-highlight-color: transparent;
  }
  #fab:hover  { transform: scale(1.10); box-shadow: 0 6px 28px rgba(0,212,170,.6), 0 2px 8px rgba(0,0,0,.4); background: ${ACCENT2}; }
  #fab:active { transform: scale(0.95); }
  #fab.loading { cursor: default; }
  #fab.loading .icon { animation: spin .7s linear infinite; }
  #fab.done    { background: #00cec9; }
  #fab.error   { background: #ff6b6b; }

  .icon { line-height: 1; user-select: none; }

  /* ── Tooltip on hover ──────────────────────────────── */
  #tooltip {
    position: absolute;
    bottom: 56px; right: 0;
    background: #1a1a2e;
    color: #f0f0f8;
    font-size: 12px;
    font-family: 'Segoe UI', system-ui, sans-serif;
    font-weight: 600;
    white-space: nowrap;
    padding: 6px 12px;
    border-radius: 8px;
    border: 1px solid #252540;
    box-shadow: 0 4px 16px rgba(0,0,0,.5);
    pointer-events: none;
    opacity: 0;
    transform: translateY(6px);
    transition: opacity .15s, transform .15s;
  }
  #fab:hover #tooltip { opacity: 1; transform: translateY(0); }

  /* ── Toast notification ─────────────────────────────── */
  #toast {
    position: absolute;
    bottom: 58px; right: 0;
    min-width: 180px; max-width: 280px;
    background: #161625;
    border: 1px solid #252540;
    border-radius: 10px;
    padding: 10px 14px;
    font-family: 'Segoe UI', system-ui, sans-serif;
    font-size: 12px;
    box-shadow: 0 8px 32px rgba(0,0,0,.6);
    display: flex; align-items: flex-start; gap: 10px;
    opacity: 0; pointer-events: none;
    transform: translateY(8px) scale(.96);
    transition: opacity .2s, transform .2s;
  }
  #toast.show { opacity: 1; pointer-events: auto; transform: translateY(0) scale(1); }
  #toast .t-icon { font-size: 16px; flex-shrink: 0; margin-top: 1px; }
  #toast .t-body {}
  #toast .t-title { font-weight: 700; color: #f0f0f8; margin-bottom: 2px; }
  #toast .t-msg   { color: #8888aa; line-height: 1.4; }
  #toast.success .t-icon { color: #00cec9; }
  #toast.error   .t-icon { color: #ff6b6b; }
  #toast.warn    .t-icon { color: #fdcb6e; }

  @keyframes spin { to { transform: rotate(360deg); } }
</style>

<div id="fab" title="">
  <span class="icon">♬</span>
  <div id="tooltip">Download Audio</div>
</div>

<div id="toast">
  <span class="t-icon" id="toastIcon"></span>
  <div class="t-body">
    <div class="t-title" id="toastTitle"></div>
    <div class="t-msg"   id="toastMsg"></div>
  </div>
</div>
    `;

    const fab     = shadow.getElementById('fab');
    const tooltip = shadow.getElementById('tooltip');
    const toast   = shadow.getElementById('toast');

    // ── Click handler ──────────────────────────────────────────────────────
    async function attemptDownload(url) {
      fab.classList.add('loading');
      fab.querySelector('.icon').textContent = '↻';
      hideToast();

      try {
        const data = await sendDownload(url, attempt => {
          if (attempt > 0) tooltip.textContent = `Retrying… (${attempt})`;
        });
        if (data?.status === 'queued' || data?.id) {
          fab.classList.remove('loading');
          fab.classList.add('done');
          fab.querySelector('.icon').textContent = '✓';
          showToast('success', '✓', 'Added to queue', 'AudioGrab is downloading…');
          setTimeout(() => {
            fab.classList.remove('done');
            fab.querySelector('.icon').textContent = '♬';
          }, 2500);
        } else {
          throw new Error(data?.error || 'Unknown error');
        }
      } catch (err) {
        fab.classList.remove('loading');
        fab.classList.add('error');
        fab.querySelector('.icon').textContent = '✕';
        const isOffline = err.message.includes('not running') || err.name === 'AbortError';
        showToast('error', '✕',
          isOffline ? 'AudioGrab offline — click to retry' : 'Download failed — click to retry',
          isOffline ? 'Start AudioGrab, then click the toast' : err.message.slice(0, 60),
          () => attemptDownload(url) // manual retry: clicking the toast retries
        );
        setTimeout(() => {
          fab.classList.remove('error');
          fab.querySelector('.icon').textContent = '♬';
        }, 4000);
      }
    }

    fab.addEventListener('click', () => {
      if (fab.classList.contains('loading')) return;
      const info = getPlatformInfo();
      if (!info) return;
      attemptDownload(location.href);
    });

    // ── Update tooltip on hover ────────────────────────────────────────────
    fab.addEventListener('mouseenter', () => {
      const info = getPlatformInfo();
      tooltip.textContent = info ? info.label : 'Not a supported page';
    });

    let toastRetryAction = null;

    function showToast(type, icon, title, msg, retryAction = null) {
      clearTimeout(toastTimer);
      toast.className = `show ${type}`;
      shadow.getElementById('toastIcon').textContent  = icon;
      shadow.getElementById('toastTitle').textContent = title;
      shadow.getElementById('toastMsg').textContent   = msg;
      toast.style.cursor = retryAction ? 'pointer' : 'default';
      toastRetryAction = retryAction;
      toastTimer = setTimeout(hideToast, retryAction ? 6000 : 4000);
    }

    function hideToast() {
      toast.classList.remove('show');
    }

    toast.addEventListener('click', () => {
      const action = toastRetryAction;
      hideToast();
      if (action) { toastRetryAction = null; action(); }
    });

    return { host, shadow };
  }

  // ── Mount / unmount logic based on platform detection ─────────────────────
  function shouldShowFab() {
    return getPlatformInfo() !== null;
  }

  function mountFab() {
    if (document.getElementById('audiograb-host')) return;
    if (!shouldShowFab()) return;
    const { host } = buildWidget();
    document.body.appendChild(host);
    btnVisible = true;
  }

  function unmountFab() {
    const el = document.getElementById('audiograb-host');
    if (el) { el.remove(); btnVisible = false; }
  }

  // ── SPA navigation support (YouTube, SoundCloud are SPAs) ─────────────────
  function checkUrl() {
    if (location.href === lastUrl) return;
    lastUrl = location.href;
    // Small delay — let page DOM settle after navigation
    setTimeout(() => {
      if (shouldShowFab()) mountFab();
      else unmountFab();
    }, 800);
  }

  // Observe URL changes via history API patching
  const origPush    = history.pushState.bind(history);
  const origReplace = history.replaceState.bind(history);
  history.pushState    = (...a) => { origPush(...a);    checkUrl(); };
  history.replaceState = (...a) => { origReplace(...a); checkUrl(); };
  window.addEventListener('popstate', checkUrl);

  // Also observe DOM mutations for title changes (YouTube loads async)
  new MutationObserver(checkUrl).observe(document.documentElement, {
    subtree: true, childList: true,
  });

  // ── Initial mount ─────────────────────────────────────────────────────────
  lastUrl = location.href;
  if (document.body) mountFab();
  else document.addEventListener('DOMContentLoaded', mountFab);

})();
