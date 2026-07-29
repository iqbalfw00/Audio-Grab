"""
System tray icon — keeps AudioGrab alive in the background.
"""

import threading
from typing import Callable, Optional

try:
    import pystray
    from PIL import Image, ImageDraw, ImageFont
    _HAS_TRAY = True
except ImportError:
    _HAS_TRAY = False


def _create_icon_image(size: int = 64, accent: str = "#00d4aa") -> "Image.Image":
    """Draw a music-note icon programmatically."""
    img  = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Background circle
    pad = size // 10
    draw.ellipse([pad, pad, size - pad, size - pad], fill=accent)

    # Musical note (♪) — white
    w = size
    # Stem
    sx, sy = int(w * 0.56), int(w * 0.22)
    ex, ey = int(w * 0.56), int(w * 0.60)
    lw = max(2, size // 12)
    draw.line([(sx, sy), (ex, ey)], fill="white", width=lw)
    # Flag
    draw.line([(sx, sy), (sx + int(w * 0.22), sy + int(w * 0.14))], fill="white", width=lw)
    # Note head (filled ellipse)
    nx, ny = int(w * 0.34), int(w * 0.54)
    nw, nh = int(w * 0.22), int(w * 0.16)
    draw.ellipse([nx, ny, nx + nw, ny + nh], fill="white")

    return img


class TrayManager:
    def __init__(
        self,
        on_show: Callable,
        on_quit: Callable,
        accent: str = "#00d4aa",
    ):
        self._on_show = on_show
        self._on_quit = on_quit
        self._accent  = accent
        self._icon: Optional["pystray.Icon"] = None
        self._thread: Optional[threading.Thread] = None

    def start(self):
        if not _HAS_TRAY:
            return  # graceful degradation — no tray, just show window

        icon_img = _create_icon_image(accent=self._accent)

        menu = pystray.Menu(
            pystray.MenuItem("Show AudioGrab", self._show, default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit",           self._quit),
        )

        self._icon = pystray.Icon(
            name  = "AudioGrab",
            icon  = icon_img,
            title = "AudioGrab",
            menu  = menu,
        )

        self._thread = threading.Thread(
            target=self._icon.run,
            daemon=True,
            name="audiograb-tray",
        )
        self._thread.start()

    def notify(self, title: str, message: str):
        if self._icon:
            try:
                self._icon.notify(message, title)
            except Exception:
                pass

    def update_title(self, title: str):
        if self._icon:
            try:
                self._icon.title = title
            except Exception:
                pass

    def stop(self):
        if self._icon:
            try:
                self._icon.stop()
            except Exception:
                pass

    # -----------------------------------------------------------------------
    def _show(self, icon=None, item=None):
        self._on_show()

    def _quit(self, icon=None, item=None):
        self.stop()
        self._on_quit()
