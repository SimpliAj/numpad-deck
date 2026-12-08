"""Draws the pad overview as an image. Rendered at 3x and scaled down, so edges and text are smooth."""
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SS = 3  # supersampling
FONTS = Path(r"C:\Windows\Fonts")
PANEL, BORDER, TITLE, MUTED = "#0f151b", "#26313c", "#e8edf2", "#8b98a5"
CAP, CAP_EDGE, CAP_INK = "#2a3642", "#141b22", "#e8edf2"
FREE_LINE, FREE_INK = "#26313c", "#5d6a77"
ACCENT, ACCENT_EDGE, ACCENT_INK = "#f2b544", "#c98f1f", "#2a2110"


@lru_cache(maxsize=None)
def _font(size, weight="semibold"):
    name = {"regular": "segoeui.ttf", "semibold": "seguisb.ttf", "bold": "segoeuib.ttf"}[weight]
    try:
        return ImageFont.truetype(str(FONTS / name), size)
    except OSError:
        return ImageFont.load_default()


def _darker(hex_color, factor=0.72):
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % (int(r * factor), int(g * factor), int(b * factor))


def _fit(draw, text, max_width, size, min_size, weight="semibold"):
    """Largest font size (down to min_size) at which the text fits; ellipsis if even that is too wide."""
    while size > min_size and draw.textlength(text, font=_font(size, weight)) > max_width:
        size -= 1
    font = _font(size, weight)
    if draw.textlength(text, font=font) <= max_width:
        return text, font
    while text and draw.textlength(text + "…", font=font) > max_width:
        text = text[:-1]
    return text + "…", font


def _wrap(draw, text, max_width, size, min_size):
    """One or two lines, as large as possible."""
    for s in range(size, min_size - 1, -1):
        font = _font(s, "bold")
        if draw.textlength(text, font=font) <= max_width:
            return [text], font
        words = text.split()
        for i in range(len(words) - 1, 0, -1):
            a, b = " ".join(words[:i]), " ".join(words[i:])
            if draw.textlength(a, font=font) <= max_width and draw.textlength(b, font=font) <= max_width:
                return [a, b], font
    line, font = _fit(draw, text, max_width, min_size, min_size, "bold")
    return [line], font


def _icon(path, size):
    try:
        img = Image.open(path).convert("RGBA")
    except OSError:
        return None
    img.thumbnail((size, size), Image.LANCZOS)
    return img


def render(data, scale=1.0):
    z = min(max(float(scale or 1), 0.5), 2) * SS
    K, G, P, HEAD = round(80 * z), round(9 * z), round(18 * z), round(40 * z)
    cols, rows = data["cols"], max(data["rows"], 1)
    W = P * 2 + cols * K + (cols - 1) * G
    H = P * 2 + HEAD + rows * K + (rows - 1) * G
    img = Image.new("RGB", (W, H), PANEL)
    d = ImageDraw.Draw(img)

    title_font = _font(round(15 * z), "bold")
    d.text((P, P + HEAD * 0.32), data["title"], fill=TITLE, font=title_font, anchor="lm")
    if data.get("subtitle"):
        tx = P + d.textlength(data["title"], font=title_font) + 10 * z
        chip_font = _font(round(11 * z))
        cw = d.textlength(data["subtitle"], font=chip_font) + 16 * z
        cy = P + HEAD * 0.32
        d.rounded_rectangle((tx, cy - 11 * z, tx + cw, cy + 11 * z), radius=11 * z, fill=ACCENT)
        d.text((tx + cw / 2, cy), data["subtitle"], fill=ACCENT_INK, font=chip_font, anchor="mm")

    for k in data["keys"]:
        x = P + k["x"] * (K + G)
        y = P + HEAD + k["y"] * (K + G)
        w = k["w"] * K + (k["w"] - 1) * G
        h = k["h"] * K + (k["h"] - 1) * G
        r, edge = round(12 * z), round(4 * z)
        pad = round(9 * z)
        if not k["bound"]:
            d.rounded_rectangle((x, y, x + w, y + h), radius=r, outline=FREE_LINE, width=max(round(1.5 * z), 1))
            d.text((x + pad, y + pad * 0.8), k["legend"], fill=FREE_INK, font=_font(round(17 * z)), anchor="lt")
            continue
        if k["on"]:
            face, side, ink = ACCENT, ACCENT_EDGE, ACCENT_INK
        elif k["color"]:
            face, side, ink = k["color"], _darker(k["color"]), "#ffffff"
        else:
            face, side, ink = CAP, CAP_EDGE, CAP_INK
        d.rounded_rectangle((x, y, x + w, y + h), radius=r, fill=side)
        d.rounded_rectangle((x, y, x + w, y + h - edge), radius=r, fill=face)
        d.text((x + pad, y + pad * 0.8), k["legend"], fill=ink, font=_font(round(11 * z), "bold"), anchor="lt")
        inner = w - pad * 2
        icon = _icon(k["icon"], round(min(40 * z, h * 0.45))) if k["icon"] else None
        if icon:
            cy = y + (h - edge) * 0.47
            img.paste(icon, (round(x + w / 2 - icon.width / 2), round(cy - icon.height / 2)), icon)
            label, font = _fit(d, k["label"], inner, round(11 * z), round(8 * z))
            d.text((x + pad, y + h - edge - pad * 0.8), label, fill=ink, font=font, anchor="ls")
        else:
            # No picture: the action name itself is the key's face, like a Stream Deck title.
            lines, font = _wrap(d, k["label"], inner, round(14 * z), round(9 * z))
            line_h = font.size * 1.15
            top = y + (h - edge) / 2 + 4 * z - line_h * (len(lines) - 1) / 2
            for i, line in enumerate(lines):
                d.text((x + w / 2, top + i * line_h), line, fill=ink, font=font, anchor="mm")
    d.rectangle((0, 0, W - 1, H - 1), outline=BORDER, width=max(round(z), 1))
    return img.resize((round(W / SS), round(H / SS)), Image.LANCZOS)
