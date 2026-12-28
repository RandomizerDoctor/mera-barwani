"""Draws 1080x1350 Hindi post images from a post dict. No AI involved."""
import os
from PIL import Image, ImageDraw, ImageFont

FONT_DIRS = ["/usr/share/fonts/truetype/freefont", os.path.join(os.path.dirname(__file__), "fonts")]
W, H = 1080, 1350
THEMES = {  # header colour, accent colour
    "mandi": ((22, 101, 52), (250, 204, 21)),
    "mausam": ((30, 64, 175), (147, 197, 253)),
    "itihas": ((124, 45, 18), (251, 191, 36)),
    "sehat": ((14, 94, 140), (94, 234, 212)),
    "jagah": ((21, 94, 117), (253, 186, 116)),
    "tyohar": ((157, 23, 77), (253, 224, 71)),
    "quiz": ((76, 29, 149), (196, 181, 253)),
    "jankari": ((15, 118, 110), (254, 215, 170)),
    "sach": ((185, 28, 28), (254, 202, 202)),
    "yojana": ((180, 83, 9), (253, 230, 138)),
    "aankde": ((30, 58, 138), (165, 180, 252)),
    "poll": ((190, 24, 93), (251, 207, 232)),
    "video": ((21, 94, 117), (253, 186, 116)),
}


def _font(bold, size):
    name = "FreeSansBold.ttf" if bold else "FreeSans.ttf"
    for d in FONT_DIRS:
        path = os.path.join(d, name)
        if os.path.exists(path):
            return ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.RAQM)
    raise FileNotFoundError(f"{name} not found; install fonts-freefont-ttf")


def _wrap(d, text, font, maxw):
    lines, cur = [], ""
    for w in text.split(" "):
        t = (cur + " " + w).strip()
        if d.textlength(t, font=font) <= maxw:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def render(post, cfg, out_path):
    main, acc = THEMES[post["category"]]
    im = Image.new("RGB", (W, H), (250, 247, 240))
    d = ImageDraw.Draw(im)
    # header and footer bands
    d.rectangle([0, 0, W, 170], fill=main)
    d.text((60, 42), cfg["page_name"], font=_font(True, 64), fill="white")
    f = _font(False, 34)
    d.text((W - 60 - d.textlength(post["date_label"], font=f), 66), post["date_label"], font=f, fill="white")
    d.rectangle([0, H - 110, W, H], fill=main)
    d.text((60, H - 80), cfg["handle"], font=_font(True, 40), fill="white")
    # tag pill
    tf = _font(True, 38)
    d.rounded_rectangle([60, 210, 60 + d.textlength(post["tag"], font=tf) + 48, 270], radius=30, fill=acc)
    d.text((84, 218), post["tag"], font=tf, fill=main)
    # title (shrinks to fit)
    size = 72
    while size > 44 and d.textlength(post["title"], font=_font(True, size)) > W - 120:
        size -= 4
    if d.textlength(post["title"], font=_font(True, size)) > W - 120:
        raise ValueError("Title too long for one line")
    d.text((60, 300), post["title"], font=_font(True, size), fill=main if post["layout"] != "table" else (20, 20, 20))
    y = 300 + size + 20
    if post.get("subtitle"):
        d.text((60, y), post["subtitle"], font=_font(post["layout"] != "table", 38 if post["layout"] != "table" else 34),
               fill=(60, 60, 60))
        y += 70
    y += 10
    bottom = H - 180
    if post["layout"] == "table":
        rows = post["rows"][:9]
        step = min(86, (bottom - y) // max(len(rows), 1))
        bf = _font(True, 44 if step >= 80 else 38)
        for i, (a, b) in enumerate(rows):
            if i % 2 == 0:
                d.rectangle([60, y - 8, W - 60, y + step - 14], fill=(236, 240, 236))
            d.text((90, y + 8), a, font=bf, fill=(20, 20, 20))
            d.text((W - 90 - d.textlength(b, font=bf), y + 8), b, font=bf, fill=main)
            y += step
    elif post["layout"] == "quiz":
        qf = _font(True, 50)
        for line in _wrap(d, post["question"], qf, W - 120):
            d.text((60, y), line, font=qf, fill=(25, 25, 25))
            y += 66
        y += 30
        of = _font(False, 44)
        for letter, opt in zip("ABCD", post["items"]):
            d.rounded_rectangle([60, y, W - 60, y + 92], radius=22, fill=(240, 236, 250), outline=acc, width=3)
            d.ellipse([84, y + 18, 140, y + 74], fill=main)
            d.text((112 - d.textlength(letter, font=_font(True, 34)) / 2, y + 26), letter, font=_font(True, 34), fill="white")
            d.text((166, y + 20), opt, font=of, fill=(25, 25, 25))
            y += 116
        if y > bottom:
            raise ValueError("Quiz too long for one card")
    else:
        bf = _font(False, 42)
        for i, item in enumerate(post["items"], 1):
            if post["layout"] == "numbered":
                d.ellipse([60, y, 116, y + 56], fill=main)
                n = str(i)
                d.text((88 - d.textlength(n, font=_font(True, 36)) / 2, y + 8), n, font=_font(True, 36), fill="white")
                x = 140
            else:
                d.ellipse([66, y + 18, 84, y + 36], fill=acc)
                x = 110
            for line in _wrap(d, item, bf, W - x - 60):
                d.text((x, y + 4), line, font=bf, fill=(25, 25, 25))
                y += 56
            y += 28
            if y > bottom:
                raise ValueError("Text too long for one card; shorten the items")
    if post.get("closing"):
        cf = _font(True, 46)
        if y + 70 > H - 205 or d.textlength(post["closing"], font=cf) > W - 120:
            raise ValueError("Closing line does not fit; shorten the items or the closing")
        d.text((60, y + 10), post["closing"], font=cf, fill=main)
    small = _font(False, 28)
    if post.get("note"):
        d.text((60, H - 195), post["note"], font=small, fill=(90, 90, 90))
    if post.get("signature"):
        d.text((60, H - 165), post["signature"], font=_font(True, 38), fill=(60, 60, 60))
    elif post.get("source"):
        d.text((60, H - 160), "स्रोत: " + post["source"], font=small, fill=(90, 90, 90))
    im.save(out_path, "JPEG", quality=92)
    return out_path
