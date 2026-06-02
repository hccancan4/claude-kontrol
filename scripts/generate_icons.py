"""Generate PWA / web icons into ../static/."""
from PIL import Image, ImageDraw
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "static"
OUT.mkdir(exist_ok=True)

COLOR1 = (201, 100, 66)
COLOR2 = (217, 119, 87)


def make_gradient(size):
    grad = Image.new("RGB", (1, size))
    pixels = []
    for y in range(size):
        r = y / max(size - 1, 1)
        pixels.append((
            int(COLOR1[0] + (COLOR2[0] - COLOR1[0]) * r),
            int(COLOR1[1] + (COLOR2[1] - COLOR1[1]) * r),
            int(COLOR1[2] + (COLOR2[2] - COLOR1[2]) * r),
        ))
    grad.putdata(pixels)
    return grad.resize((size, size))


def draw_glyph(img, size, maskable=False):
    """Bold arrow + motion trails — fast remote dispatch."""
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    cx = size / 2
    cy = size / 2
    s = size / 2 * (0.55 if maskable else 0.80)

    bar_h = max(int(s * 0.16), 3)
    radius = bar_h // 2

    # Motion trails on left — three progressively shorter bars at slightly different y's
    draw.rounded_rectangle(
        [cx - s * 0.95, cy - s * 0.40, cx - s * 0.40, cy - s * 0.40 + bar_h * 1.4],
        radius=radius, fill=(255, 255, 255, 110)
    )
    draw.rounded_rectangle(
        [cx - s * 0.85, cy - s * 0.08, cx - s * 0.20, cy - s * 0.08 + bar_h * 1.4],
        radius=radius, fill=(255, 255, 255, 180)
    )
    draw.rounded_rectangle(
        [cx - s * 0.95, cy + s * 0.25, cx - s * 0.55, cy + s * 0.25 + bar_h * 1.4],
        radius=radius, fill=(255, 255, 255, 130)
    )

    # Bold arrow pointing right — clean stem + triangular head
    arrow = [
        (cx - s * 0.10, cy - s * 0.28),         # top-left of stem
        (cx + s * 0.20, cy - s * 0.28),         # top-right of stem (head base top)
        (cx + s * 0.20, cy - s * 0.65),         # top of head
        (cx + s * 0.85, cy),                    # tip
        (cx + s * 0.20, cy + s * 0.65),         # bottom of head
        (cx + s * 0.20, cy + s * 0.28),         # bottom-right of stem
        (cx - s * 0.10, cy + s * 0.28),         # bottom-left of stem
    ]
    draw.polygon(arrow, fill=(255, 255, 255, 255))

    img.alpha_composite(overlay)


def make_icon(size, path, maskable=False):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    grad = make_gradient(size).convert("RGBA")

    if maskable:
        img.paste(grad, (0, 0))
    else:
        radius = size // 5
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, size, size), radius=radius, fill=255)
        img.paste(grad, (0, 0), mask)

    draw_glyph(img, size, maskable=maskable)
    img.save(path, "PNG")
    print(f"  - {path.name}")


if __name__ == "__main__":
    print(f"Writing icons to {OUT}")
    make_icon(192, OUT / "icon-192.png")
    make_icon(512, OUT / "icon-512.png")
    make_icon(192, OUT / "icon-192-maskable.png", maskable=True)
    make_icon(512, OUT / "icon-512-maskable.png", maskable=True)
    make_icon(180, OUT / "apple-touch-icon.png")
    make_icon(64, OUT / "favicon.png")
    print("Done.")
