"""The Numpad Deck mark: a tiny numpad with a tall amber "+" key. One geometry for SVG, tray image and .ico."""
from PIL import Image, ImageDraw

BG, CAP, CAP_EDGE, ACCENT, ACCENT_EDGE = "#23303d", "#dfe4ea", "#a8b2bd", "#f2b544", "#c98f1f"
# (x, y, w, h, accent) on a 64 x 64 canvas: 2x2 small keys, tall key right, wide key bottom left, small key bottom right.
KEYS = [(10, 10, 13, 13, False), (26, 10, 13, 13, False), (10, 26, 13, 13, False), (26, 26, 13, 13, False),
        (42, 10, 12, 29, True), (10, 42, 29, 12, False), (42, 42, 12, 12, False)]


def svg():
    keys = "".join(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="3" fill="{ACCENT_EDGE if a else CAP_EDGE}"/>'
        f'<rect x="{x}" y="{y}" width="{w}" height="{h - 2}" rx="3" fill="{ACCENT if a else CAP}"/>'
        for x, y, w, h, a in KEYS)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="{BG}"/>{keys}</svg>'


def image(size=256):
    s = size / 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, size - 1, size - 1), 14 * s, fill=BG)
    for x, y, w, h, a in KEYS:
        box = (x * s, y * s, (x + w) * s, (y + h) * s)
        d.rounded_rectangle(box, 3 * s, fill=ACCENT_EDGE if a else CAP_EDGE)
        d.rounded_rectangle((box[0], box[1], box[2], box[3] - 2 * s), 3 * s, fill=ACCENT if a else CAP)
    return img


if __name__ == "__main__":
    # Regenerates the bundled assets: python -m numpad_deck.logo
    from pathlib import Path
    web = Path(__file__).parent / "web"
    (web / "logo.svg").write_text(svg(), encoding="utf-8")
    image(256).save(web / "numpad.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    image(256).save(web / "logo.png")
