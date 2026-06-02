"""Generate Android launcher icons + splash and write them into the
Capacitor android project (../capacitor-app/android/...).
"""
from PIL import Image, ImageDraw
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ANDROID_RES = ROOT / "capacitor-app" / "android" / "app" / "src" / "main" / "res"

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


def draw_glyph(img, size, foreground_only=False):
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    cx = size / 2
    cy = size / 2
    s = size / 2 * (0.55 if foreground_only else 0.80)
    bar_h = max(int(s * 0.16), 3)
    radius = bar_h // 2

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

    arrow = [
        (cx - s * 0.10, cy - s * 0.28),
        (cx + s * 0.20, cy - s * 0.28),
        (cx + s * 0.20, cy - s * 0.65),
        (cx + s * 0.85, cy),
        (cx + s * 0.20, cy + s * 0.65),
        (cx + s * 0.20, cy + s * 0.28),
        (cx - s * 0.10, cy + s * 0.28),
    ]
    draw.polygon(arrow, fill=(255, 255, 255, 255))
    img.alpha_composite(overlay)


def make_launcher_icon(size, rounded=False):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    grad = make_gradient(size).convert("RGBA")
    if rounded:
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size, size), fill=255)
    else:
        radius = size // 5
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, size, size), radius=radius, fill=255)
    img.paste(grad, (0, 0), mask)
    draw_glyph(img, size)
    return img


def make_foreground_icon(size):
    """Adaptive icon foreground — drawing only, transparent background."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw_glyph(img, size, foreground_only=True)
    return img


def make_background_icon(size):
    """Adaptive icon background — full gradient fill."""
    return make_gradient(size).convert("RGBA")


def make_splash(width, height):
    """Splash: dark background with centered logo."""
    img = Image.new("RGBA", (width, height), (10, 10, 10, 255))
    logo_size = min(width, height) // 3
    logo = make_launcher_icon(logo_size, rounded=False)
    img.paste(logo, ((width - logo_size) // 2, (height - logo_size) // 2), logo)
    return img.convert("RGB")


DENSITIES = {
    "mdpi": 48,
    "hdpi": 72,
    "xhdpi": 96,
    "xxhdpi": 144,
    "xxxhdpi": 192,
}

SPLASH_SIZES = [
    ("drawable-port-mdpi", 320, 480),
    ("drawable-port-hdpi", 480, 800),
    ("drawable-port-xhdpi", 720, 1280),
    ("drawable-port-xxhdpi", 960, 1600),
    ("drawable-port-xxxhdpi", 1280, 1920),
    ("drawable", 1920, 1920),  # generic fallback
]


if __name__ == "__main__":
    if not ANDROID_RES.exists():
        raise SystemExit(
            f"Android res dir not found: {ANDROID_RES}\n"
            "Run `npx cap add android` inside capacitor-app/ first."
        )
    print("Generating Android launcher icons...")
    for density, size in DENSITIES.items():
        folder = ANDROID_RES / f"mipmap-{density}"
        folder.mkdir(parents=True, exist_ok=True)
        make_launcher_icon(size).save(folder / "ic_launcher.png", "PNG")
        make_launcher_icon(size, rounded=True).save(folder / "ic_launcher_round.png", "PNG")
        fg_size = int(size * 1.5)
        make_foreground_icon(fg_size).save(folder / "ic_launcher_foreground.png", "PNG")
        print(f"  - mipmap-{density}: ic_launcher / round / foreground")

    drawable = ANDROID_RES / "drawable"
    drawable.mkdir(parents=True, exist_ok=True)
    xml_bg = drawable / "ic_launcher_background.xml"
    if xml_bg.exists():
        xml_bg.unlink()
    make_background_icon(108).save(drawable / "ic_launcher_background.png", "PNG")

    print("\nGenerating splash images...")
    for folder_name, w, h in SPLASH_SIZES:
        folder = ANDROID_RES / folder_name
        folder.mkdir(parents=True, exist_ok=True)
        make_splash(w, h).save(folder / "splash.png", "PNG")
        print(f"  - {folder_name}: {w}x{h}")
    print("\nDone.")
