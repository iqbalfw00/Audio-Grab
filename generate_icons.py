"""
Generates extension/icons/icon{16,48,128}.png using only Pillow.
Run once during install.
"""

from pathlib import Path
from PIL import Image, ImageDraw

ICONS_DIR = Path(__file__).parent / "extension" / "icons"
ICONS_DIR.mkdir(parents=True, exist_ok=True)

ACCENT = (0, 212, 170)   # #00d4aa
WHITE  = (255, 255, 255)


def draw_icon(size: int) -> Image.Image:
    img  = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    p = size / 64  # scale factor

    # Background rounded rect
    r = int(14 * p)
    draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=r, fill=ACCENT)

    # Musical note — scaled from a 64px base
    lw = max(1, int(4 * p))

    # Stem
    sx = int(36 * p); sy = int(14 * p)
    ex = int(36 * p); ey = int(42 * p)
    draw.line([(sx, sy), (ex, ey)], fill=WHITE, width=lw)

    # Flag
    draw.line(
        [(sx, sy), (sx + int(14 * p), sy + int(9 * p))],
        fill=WHITE, width=lw
    )

    # Note head
    nx = int(20 * p); ny = int(36 * p)
    nw = int(16 * p); nh = int(11 * p)
    draw.ellipse([nx, ny, nx + nw, ny + nh], fill=WHITE)

    return img


for sz in (16, 48, 128):
    icon = draw_icon(sz)
    path = ICONS_DIR / f"icon{sz}.png"
    icon.save(path, "PNG")
    print(f"  Created {path}")

print("Icons generated successfully.")
