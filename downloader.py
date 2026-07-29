import queue
import re
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable, Optional


class Status(Enum):
    QUEUED      = "queued"
    DOWNLOADING = "downloading"
    PROCESSING  = "processing"
    RETRYING    = "retrying"
    COMPLETED   = "completed"
    FAILED      = "failed"
    CANCELLED   = "cancelled"


# Max number of *automatic* retry attempts before giving up and
# waiting for the user to press the manual Retry button.
MAX_AUTO_RETRIES = 3
# Backoff schedule (seconds) between automatic retry attempts.
RETRY_BACKOFF = [2, 5, 15]


@dataclass
class DownloadItem:
    id:               str
    url:              str
    status:           Status  = Status.QUEUED
    title:            str     = "Fetching…"
    progress:         float   = 0.0
    speed:            str     = ""
    eta:              str     = ""
    size:             str     = ""
    error:            str     = ""
    is_playlist:      bool    = False
    playlist_current: int     = 0
    playlist_count:   int     = 0
    output_path:      str     = ""
    file_size_kb:     float   = 0.0
    retry_count:      int     = 0
    max_retries_hit:  bool    = False
    can_retry:        bool    = False


# ---------------------------------------------------------------------------
# Regexes (compiled once)
# ---------------------------------------------------------------------------
_RE_PROGRESS = re.compile(
    r"\[download\]\s+([\d.]+)%\s+of\s+~?\s*([\d.]+\s*\S+)\s+at\s+([\d.]+\s*\S+/s)\s+ETA\s+(\S+)"
)
_RE_DEST = re.compile(r"\[download\]\s+Destination:\s+(.+)")
_RE_MERGING = re.compile(r"\[Merger\]|\[ExtractAudio\]|\[ffmpeg\]")
# yt-dlp 2023+ uses "Downloading item X of Y", older uses "Downloading X of Y videos"
_RE_PLAYLIST_IDX = re.compile(
    r"(?:\[download\]\s+)?Downloading item\s+(\d+)\s+of\s+(\d+)"
    r"|Downloading\s+(\d+)\s+of\s+(\d+)\s+(?:items?|videos?)"
)
_RE_ALREADY = re.compile(r"\[download\]\s+(.+)\s+has already been downloaded")
_RE_FILESIZE = re.compile(r"([\d.]+)\s*(KiB|MiB|GiB|KB|MB|GB)")


def _parse_filesize_kb(text: str) -> float:
    m = _RE_FILESIZE.search(text)
    if not m:
        return 0.0
    val = float(m.group(1))
    unit = m.group(2).upper()
    multipliers = {"KIB": 1, "KB": 1, "MIB": 1024, "MB": 1024, "GIB": 1024**2, "GB": 1024**2}
    return val * multipliers.get(unit, 1)


def _is_playlist_url(url: str) -> bool:
    u = url.lower()
    # Single video that happens to be in a playlist context — treat as single
    if ("watch?v=" in u or "youtu.be/" in u) and "list=" in u:
        return False
    # Explicit playlist patterns only — no channel URLs (those are ambiguous and huge)
    playlist_patterns = [
        "playlist?list=",
        "music.youtube.com/playlist",
        "soundcloud.com/sets/",
        "/albums/",
        "bandcamp.com/album/",
        "spotify.com/playlist/",
        "spotify.com/album/",
        "deezer.com/playlist/",
        "deezer.com/album/",
    ]
    return any(p in u for p in playlist_patterns)


def _build_cmd(item: "DownloadItem", output_dir: Path) -> list[str]:
    if item.is_playlist:
        # Use forward slashes — yt-dlp handles cross-platform internally
        out_tpl = (output_dir / "%(playlist)s" / "%(playlist_index)02d - %(title)s.%(ext)s").as_posix()
        extra   = ["--yes-playlist", "--no-mtime"]
    else:
        out_tpl = (output_dir / "%(title)s.%(ext)s").as_posix()
        extra   = ["--no-playlist"]

    return [
        "yt-dlp",
        "-f", "bestaudio/best",
        # NO -x, NO --audio-format, NO --audio-quality
        # yt-dlp downloads the raw audio stream exactly as served by the platform.
        # YouTube  → .webm (Opus 160kbps)  — true original, zero re-encoding
        # YT Music → .m4a  (AAC 256kbps)   — true original
        # SoundCloud → .mp3                 — true original
        # Bandcamp   → .mp3 / .flac         — true original
        "--windows-filenames",  # sanitize : ? | * < > etc. — required on Windows
        "--no-warnings",
        "--progress",
        "--newline",
        "--encoding", "utf-8",
        "-o", out_tpl,
        *extra,
        item.url,
    ]


# ---------------------------------------------------------------------------
# Error classification — decides whether an automatic retry makes sense.
# Permanent errors (private video, region-locked, invalid URL, missing
# dependency) should NOT be retried automatically; transient errors
# (network hiccups, timeouts, rate limits, server hiccups) should be.
# ---------------------------------------------------------------------------
_NON_RETRYABLE_MARKERS = (
    "sign in", "private", "not available", "unavailable in your country",
    "region", "copyright", "removed by the uploader", "unsupported url",
    "no video formats found", "this video is not available",
    "yt-dlp not found", "yt-dlp executable not found",
    "ffmpeg not found",
)
_RETRYABLE_MARKERS = (
    "unable to download", "network", "timed out", "timeout",
    "connection reset", "connection refused", "temporary failure",
    "http error 5", "http error 429", "too many requests",
    "read timed out", "certificate", "ssl", "urlopen error",
    "remote end closed", "unable to fetch", "fragment",
)


def _is_retryable_error(message: str) -> bool:
    msg = (message or "").lower()
    if any(marker in msg for marker in _NON_RETRYABLE_MARKERS):
        return False
    if any(marker in msg for marker in _RETRYABLE_MARKERS):
        return True
    # Unknown/unclassified errors: default to retryable, since most
    # yt-dlp/network failures are transient. The manual retry button
    # is always available regardless.
    return True


def _win_popen_kwargs() -> dict:
    """Hide console window on Windows."""
    kwargs: dict = {}
    try:
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = subprocess.SW_HIDE
        kwargs["startupinfo"] = si
    except AttributeError:
        pass  # Not on Windows
    return kwargs


# ---------------------------------------------------------------------------
# DownloadManager
# ---------------------------------------------------------------------------
class DownloadManager:
    def __init__(self, config):
        self.config   = config
        self.items: dict[str, DownloadItem] = {}
        self._queue   = queue.Queue()
        self._lock    = threading.Lock()
        self._procs:  dict[str, subprocess.Popen] = {}
        self.on_update: Optional[Callable[[], None]] = None
        self._running = True
        self._history: list[DownloadItem] = []  # completed / failed / cancelled

        n_workers = max(1, int(config.concurrent_downloads))
        for _ in range(n_workers):
            t = threading.Thread(target=self._worker, daemon=True)
            t.start()

    # -----------------------------------------------------------------------
    # Public API
    # -----------------------------------------------------------------------
    def add(self, url: str) -> Optional[str]:
        url = url.strip()
        if not url or not url.startswith(("http://", "https://")):
            return None

        # Deduplicate active downloads
        with self._lock:
            for item in self.items.values():
                if item.url == url and item.status in (
                    Status.QUEUED, Status.DOWNLOADING, Status.PROCESSING, Status.RETRYING
                ):
                    return item.id

        item_id = uuid.uuid4().hex[:8]
        item = DownloadItem(id=item_id, url=url, is_playlist=_is_playlist_url(url))

        with self._lock:
            self.items[item_id] = item
        self._queue.put(item_id)
        self._notify()
        return item_id

    def retry(self, item_id: str) -> bool:
        """Manually re-queue a failed/cancelled item (resets its state).
        Works whether the item is still active or has been moved into
        history via clear_finished()."""
        with self._lock:
            item = self.items.get(item_id)
            if item is None:
                # Look in history — revive it back into the active items dict.
                for idx, hist_item in enumerate(self._history):
                    if hist_item.id == item_id:
                        item = self._history.pop(idx)
                        self.items[item_id] = item
                        break
            if item is None:
                return False
            if item.status not in (Status.FAILED, Status.CANCELLED):
                return False
            item.status           = Status.QUEUED
            item.error             = ""
            item.progress           = 0.0
            item.speed              = ""
            item.eta                = ""
            item.retry_count        = 0
            item.max_retries_hit    = False
            item.can_retry          = False
            item.title              = item.title if item.title and item.title != "Fetching…" else "Fetching…"
        self._queue.put(item_id)
        self._notify()
        return True

    def cancel(self, item_id: str):
        with self._lock:
            item = self.items.get(item_id)
            if not item:
                return
            if item.status in (Status.DOWNLOADING, Status.PROCESSING):
                proc = self._procs.get(item_id)
                if proc:
                    proc.kill()  # hard kill — terminate() can leave process running on Windows
            if item.status not in (Status.COMPLETED, Status.FAILED, Status.CANCELLED):
                # Also covers Status.RETRYING (mid-backoff) and Status.QUEUED —
                # the retry loop's sleep/queue.get poll checks for CANCELLED.
                item.status = Status.CANCELLED
                # Clean up partial .part files yt-dlp leaves behind
                if item.output_path:
                    for suffix in ("", ".part", ".ytdl"):
                        try:
                            p = Path(item.output_path + suffix)
                            if p.exists():
                                p.unlink()
                        except Exception:
                            pass
        self._notify()

    def clear_finished(self):
        with self._lock:
            finished = [
                iid for iid, item in self.items.items()
                if item.status in (Status.COMPLETED, Status.FAILED, Status.CANCELLED)
            ]
            for iid in finished:
                self._history.append(self.items.pop(iid))
        self._notify()

    def get_active_items(self) -> list[DownloadItem]:
        with self._lock:
            return [
                i for i in self.items.values()
                if i.status in (Status.QUEUED, Status.DOWNLOADING, Status.PROCESSING, Status.RETRYING)
            ]

    def get_finished_items(self) -> list[DownloadItem]:
        with self._lock:
            finished = [
                i for i in self.items.values()
                if i.status in (Status.COMPLETED, Status.FAILED, Status.CANCELLED)
            ]
            return list(self._history) + finished

    def status_dict(self) -> dict:
        with self._lock:
            all_items = list(self.items.values())
        return {
            "active": sum(
                1 for i in all_items
                if i.status in (Status.DOWNLOADING, Status.PROCESSING, Status.RETRYING)
            ),
            "queued": sum(1 for i in all_items if i.status == Status.QUEUED),
            "completed": sum(1 for i in self._history if i.status == Status.COMPLETED)
                       + sum(1 for i in all_items if i.status == Status.COMPLETED),
            "items": [
                {
                    "id":               i.id,
                    "url":              i.url,
                    "title":            i.title,
                    "status":           i.status.value,
                    "progress":         i.progress,
                    "speed":            i.speed,
                    "eta":              i.eta,
                    "error":            i.error,
                    "is_playlist":      i.is_playlist,
                    "playlist_current": i.playlist_current,
                    "playlist_count":   i.playlist_count,
                    "retry_count":      i.retry_count,
                    "can_retry":        i.can_retry,
                }
                for i in all_items[-30:]
            ],
        }

    def stop(self):
        self._running = False
        with self._lock:
            for proc in self._procs.values():
                try:
                    proc.terminate()
                except Exception:
                    pass

    # -----------------------------------------------------------------------
    # Internal
    # -----------------------------------------------------------------------
    def _worker(self):
        while self._running:
            try:
                item_id = self._queue.get(timeout=1.0)
            except queue.Empty:
                continue
            try:
                self._download(item_id)
            finally:
                self._queue.task_done()

    def _download(self, item_id: str):
        item = self.items.get(item_id)
        if not item or item.status == Status.CANCELLED:
            return

        # Guard: yt-dlp must be available
        if not shutil.which("yt-dlp"):
            item.status    = Status.FAILED
            item.error     = "yt-dlp not found in PATH. Please install it."
            item.can_retry = True
            self._notify()
            return

        output_dir = Path(self.config.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        while True:
            if item.status == Status.CANCELLED:
                return

            item.status = Status.DOWNLOADING
            self._notify()

            cmd = _build_cmd(item, output_dir)
            success, retryable = self._run_once(item_id, item, cmd)

            if item.status == Status.CANCELLED:
                return

            if success:
                item.status    = Status.COMPLETED
                item.progress  = 100.0
                item.speed     = ""
                item.eta       = ""
                item.can_retry = False
                self._notify()
                return

            # Failed this attempt — decide whether to auto-retry.
            if retryable and item.retry_count < MAX_AUTO_RETRIES:
                item.retry_count += 1
                item.status        = Status.RETRYING
                item.speed          = ""
                delay = RETRY_BACKOFF[min(item.retry_count - 1, len(RETRY_BACKOFF) - 1)]
                item.eta = f"Retrying in {delay}s (attempt {item.retry_count}/{MAX_AUTO_RETRIES})…"
                self._notify()

                # Sleep in small increments so cancel() takes effect quickly.
                waited = 0.0
                while waited < delay:
                    if item.status == Status.CANCELLED:
                        return
                    time.sleep(0.25)
                    waited += 0.25
                continue

            # Out of automatic retries (or non-retryable) — surface to user.
            item.status         = Status.FAILED
            item.max_retries_hit = retryable and item.retry_count >= MAX_AUTO_RETRIES
            item.can_retry        = True
            if not item.error:
                item.error = "Download failed"
            self._notify()
            return

    def _run_once(self, item_id: str, item: DownloadItem, cmd: list[str]) -> tuple[bool, bool]:
        """
        Runs yt-dlp once. Returns (success, retryable).
        `retryable` is only meaningful when success is False.
        """
        item.error = ""
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                **_win_popen_kwargs(),
            )
            with self._lock:
                self._procs[item_id] = proc

            self._stream_output(proc, item)
            proc.wait()

            with self._lock:
                self._procs.pop(item_id, None)

            if item.status == Status.CANCELLED:
                return False, False

            if proc.returncode == 0:
                return True, False

            if not item.error:
                item.error = f"yt-dlp exited with code {proc.returncode}"
            return False, _is_retryable_error(item.error)

        except FileNotFoundError:
            item.error = "yt-dlp executable not found."
            return False, False
        except Exception as exc:
            item.error = str(exc)
            return False, _is_retryable_error(item.error)

    def _stream_output(self, proc: subprocess.Popen, item: DownloadItem):
        for raw_line in proc.stdout:
            if item.status == Status.CANCELLED:
                proc.terminate()
                return

            line = raw_line.rstrip()
            if not line:
                continue

            # Progress
            m = _RE_PROGRESS.search(line)
            if m:
                item.progress = float(m.group(1))
                item.size     = m.group(2)
                item.speed    = m.group(3)
                item.eta      = m.group(4)
                item.file_size_kb = _parse_filesize_kb(m.group(2))
                item.status   = Status.DOWNLOADING
                self._notify()
                continue

            # Destination → extract title
            m = _RE_DEST.search(line)
            if m:
                path = Path(m.group(1).strip())
                item.output_path = str(path)
                stem = path.stem
                stem = re.sub(r"^\d+\s+-\s+", "", stem)  # remove playlist index
                item.title = stem or item.title
                self._notify()
                continue

            # Playlist index — handle both yt-dlp output formats
            m = _RE_PLAYLIST_IDX.search(line)
            if m:
                # Group 1,2 = new format; Group 3,4 = old format
                cur = int(m.group(1) or m.group(3))
                tot = int(m.group(2) or m.group(4))
                item.playlist_current = cur
                item.playlist_count   = tot
                item.is_playlist      = True
                item.progress = 0.0
                item.title = f"Playlist [{cur}/{tot}]"
                self._notify()
                continue

            # Already downloaded
            m = _RE_ALREADY.search(line)
            if m:
                path = Path(m.group(1).strip())
                item.title    = path.stem
                item.progress = 100.0
                continue

            # Post-processing
            if _RE_MERGING.search(line):
                item.status = Status.PROCESSING
                item.speed  = ""
                item.eta    = "Converting…"
                self._notify()
                continue

            # Errors
            if "ERROR:" in line:
                msg = line.replace("ERROR:", "").strip()
                if "sign in" in msg.lower() or "private" in msg.lower():
                    item.error = "Video is private or requires login"
                elif "not available" in msg.lower():
                    item.error = "Video not available in your region"
                elif "ffmpeg" in msg.lower():
                    item.error = "ffmpeg not found — required for audio conversion"
                elif "unable to download" in msg.lower():
                    item.error = "Network error — check your connection"
                else:
                    item.error = msg[:120]
                # Don't force a terminal status here — the retry loop in
                # _download() decides whether this error is retryable and
                # sets Status.RETRYING or Status.FAILED accordingly.
                proc.terminate()
                self._notify()
                return

    def _notify(self):
        if self.on_update:
            try:
                self.on_update()
            except Exception:
                pass
