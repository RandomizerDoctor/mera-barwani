"""Phone clips -> bank cards. Dr Vishal (or friends) upload short videos to clips/inbox/.
On the Sunday plan, each new clip becomes a card in bank/video.json, and the week it lands in
waits for his approved label like any new card. The reel itself is made on the day by
motion.make_clip: the clip, cropped to 9:16, with the title and lines animated on top.

Text for a clip: put a .txt file with the same name next to it. First line = title, next lines
(up to 3) = short facts. Without a .txt, the file name becomes the title."""
import json
import os
import re
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
INBOX = os.path.join(HERE, "clips", "inbox")
BANK = os.path.join(HERE, "bank", "video.json")
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".3gp", ".webm")


def _load():
    if os.path.exists(BANK):
        with open(BANK, encoding="utf-8") as fh:
            return json.load(fh)
    return []


def _slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or str(abs(hash(name)) % 10 ** 8)


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


def has_audio(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                          "-of", "csv=p=0", path], capture_output=True, text=True).stdout.strip()
    return bool(out)


def ingest():
    """Add every new clip in the inbox to the bank. Returns the new cards."""
    if not os.path.isdir(INBOX):
        return []
    bank = _load()
    known = {b["clip"] for b in bank}
    new = []
    for name in sorted(os.listdir(INBOX)):
        base, ext = os.path.splitext(name)
        if ext.lower() not in VIDEO_EXT:
            continue
        rel = os.path.join("clips", "inbox", name)
        if rel in known:
            continue
        path = os.path.join(INBOX, name)
        d = duration(path)
        if d < 3:
            print(f"Skipping {name}: shorter than 3 seconds or unreadable")
            continue
        lines = []
        txt = os.path.join(INBOX, base + ".txt")
        if os.path.exists(txt):
            with open(txt, encoding="utf-8") as fh:
                lines = [l.strip() for l in fh if l.strip()]
        title = lines[0] if lines else re.sub(r"[-_]+", " ", base).strip()
        card = {"id": "v-" + _slug(base), "category": "video", "title": title[:60], "items": [l[:70] for l in lines[1:4]],
                "clip": rel, "seconds": round(min(d, 15), 1)}
        if any(b["id"] == card["id"] for b in bank):
            card["id"] += "-" + str(len(bank))
        bank.append(card)
        new.append(card)
    if new:
        with open(BANK, "w", encoding="utf-8") as fh:
            json.dump(bank, fh, ensure_ascii=False, indent=2)
    return new


def preview(post, out_path):
    """A 1080x1350 still for the weekly review page: a frame from the clip with the title on it."""
    from PIL import Image, ImageDraw
    import render
    src = os.path.join(HERE, post["clip"])
    tmp = out_path + ".frame.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "1", "-i", src, "-frames:v", "1",
                    "-vf", "scale=1080:1350:force_original_aspect_ratio=increase,crop=1080:1350", tmp], check=True)
    im = Image.open(tmp).convert("RGB")
    os.remove(tmp)
    d = ImageDraw.Draw(im, "RGBA")
    d.rectangle([0, 1000, 1080, 1350], fill=(0, 0, 0, 150))
    d.text((60, 1040), post["title"], font=render._font(True, 64), fill="white")
    d.text((60, 1150), "VIDEO · @mera.barwani", font=render._font(False, 38), fill=(250, 204, 21))
    im.save(out_path, "JPEG", quality=90)
    return out_path
