"""
AudioGrab — main entry point.
Single-instance via PID file + socket lock with zombie detection.
"""

import os
import socket
import sys
import time
from pathlib import Path

# ─── Paths ────────────────────────────────────────────────────────────────────
_CONFIG_DIR = Path.home() / ".audiograb"
_PID_FILE   = _CONFIG_DIR / "audiograb.pid"
_LOCK_PORT  = 7490   # well away from server range 7478-7482


# ─── Instance management ──────────────────────────────────────────────────────

def _pid_alive(pid: int) -> bool:
    """Check if a PID is actually alive (Windows + Unix)."""
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def _kill_pid(pid: int):
    """Hard-kill a process by PID."""
    try:
        import signal
        os.kill(pid, signal.SIGTERM)
        time.sleep(0.5)
        if _pid_alive(pid):
            os.kill(pid, signal.SIGKILL)
    except Exception:
        # Windows fallback
        try:
            import subprocess
            subprocess.run(
                ["taskkill", "/F", "/PID", str(pid)],
                capture_output=True
            )
        except Exception:
            pass


def _write_pid():
    _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    _PID_FILE.write_text(str(os.getpid()), encoding="utf-8")


def _read_pid() -> int | None:
    try:
        return int(_PID_FILE.read_text(encoding="utf-8").strip())
    except Exception:
        return None


def _clear_pid():
    try:
        _PID_FILE.unlink(missing_ok=True)
    except Exception:
        pass


def _try_lock() -> socket.socket | None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
    try:
        sock.bind(("127.0.0.1", _LOCK_PORT))
        return sock
    except OSError:
        return None


def acquire_or_kill_zombie() -> socket.socket:
    """
    Try to acquire the lock. If another process holds it:
      - Check PID file: is that process actually alive?
      - If alive: try to focus its window via API, then exit normally.
      - If dead (zombie): kill it, remove PID file, re-acquire lock.
    Returns a bound lock socket.
    """
    lock = _try_lock()
    if lock:
        _write_pid()
        return lock

    # Lock held — check if holder is alive
    old_pid = _read_pid()
    if old_pid and _pid_alive(old_pid):
        # Real instance running — try to bring it to focus
        try:
            from config import config
            import urllib.request, json
            data = json.dumps({}).encode()
            req  = urllib.request.Request(
                f"http://127.0.0.1:{config.port}/health",
                method="GET"
            )
            urllib.request.urlopen(req, timeout=1)
            print("[AudioGrab] Already running — bringing window to focus.")
        except Exception:
            pass
        sys.exit(0)
    else:
        # Zombie: port held but process is dead
        print(f"[AudioGrab] Zombie process detected (PID {old_pid}). Cleaning up…")
        if old_pid:
            _kill_pid(old_pid)
        _clear_pid()
        time.sleep(0.3)

        # Retry lock
        lock = _try_lock()
        if lock:
            _write_pid()
            return lock

        # Still can't acquire — wait briefly and try once more
        time.sleep(1.0)
        lock = _try_lock()
        if lock:
            _write_pid()
            return lock

        print("[AudioGrab] ERROR: Could not acquire instance lock after cleanup.")
        print("  Try: open Task Manager → end any 'python' or 'pythonw' processes.")
        input("Press Enter to exit…")
        sys.exit(1)


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    # Must happen before any imports that might fail loudly
    print("[AudioGrab] Starting…")

    lock = acquire_or_kill_zombie()

    try:
        _run(lock)
    finally:
        _clear_pid()
        try:
            lock.close()
        except Exception:
            pass


def _run(lock):
    from config     import config
    from downloader import DownloadManager
    import server   as srv
    from tray       import TrayManager

    print(f"[AudioGrab] Output folder: {config.output_dir}")

    # ── Download manager ──────────────────────────────────────────────────────
    manager = DownloadManager(config)

    # ── FastAPI server ────────────────────────────────────────────────────────
    actual_port = srv.start(preferred_port=config.port)
    srv.set_manager(manager)
    time.sleep(0.5)   # let uvicorn bind
    print(f"[AudioGrab] Server on port {actual_port}")

    # ── GUI ───────────────────────────────────────────────────────────────────
    from gui import AudioGrabApp

    # ── Tray (lazy — app variable filled below) ───────────────────────────────
    _app_ref = [None]

    def _on_show(): _app_ref[0] and _app_ref[0].show_window()
    def _on_quit(): _app_ref[0] and _app_ref[0].hard_quit()

    tray = TrayManager(on_show=_on_show, on_quit=_on_quit, accent=config.theme_accent)
    tray.start()

    app = AudioGrabApp(manager=manager, config=config, tray=tray, port=actual_port)
    _app_ref[0] = app

    if config.start_minimized:
        app.withdraw()
    else:
        app.show_window()

    print("[AudioGrab] GUI running.")
    app.mainloop()

    # ── Cleanup ───────────────────────────────────────────────────────────────
    print("[AudioGrab] Shutting down…")
    manager.stop()
    tray.stop()


if __name__ == "__main__":
    main()
