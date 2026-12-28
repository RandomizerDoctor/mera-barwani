"""Animated Reels: short scenes with moving text, count-up numbers, a stamp, emoji icons and
cuts on the beat of generated music. Everything is drawn here frame by frame (PIL + ffmpeg).

A reel is a list of scenes. Each scene lasts a whole number of beats and draws itself for a
time t (seconds since the scene started). New scenes slide in over the old one on the beat."""
import math
import os
import random
import re
import struct
import subprocess
import tempfile
import wave

from PIL import Image, ImageDraw, ImageFont

W, H, FPS, RATE = 1080, 1920, 30, 48000
BPM = 100
BEAT = 60 / BPM                       # 0.6 s
FONT_DIRS = ["/usr/share/fonts/truetype/freefont", os.path.join(os.path.dirname(__file__), "fonts")]
EMOJI_FONT = ["/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
              "/usr/share/fonts/noto-color-emoji/NotoColorEmoji.ttf"]
THEMES = {  # background, accent, highlight
    "mandi": ((20, 83, 45), (250, 204, 21), (134, 239, 172)),
    "sach": ((127, 29, 29), (254, 202, 202), (250, 204, 21)),
    "poll": ((131, 24, 67), (251, 207, 232), (250, 204, 21)),
    "default": ((23, 37, 84), (165, 180, 252), (250, 204, 21)),
}
_fonts, _emoji = {}, {}


def font(size, bold=True):
    key = (size, bold)
    if key not in _fonts:
        name = "FreeSansBold.ttf" if bold else "FreeSans.ttf"
        path = next(os.path.join(d, name) for d in FONT_DIRS if os.path.exists(os.path.join(d, name)))
        _fonts[key] = ImageFont.truetype(path, size, layout_engine=ImageFont.Layout.RAQM)
    return _fonts[key]


def emoji(ch, size):
    """Colour emoji as an RGBA image, or None if the emoji font is missing."""
    key = (ch, size)
    if key not in _emoji:
        path = next((p for p in EMOJI_FONT if os.path.exists(p)), None)
        if not path:
            _emoji[key] = None
        else:
            f = ImageFont.truetype(path, 109)
            im = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
            ImageDraw.Draw(im).text((80, 80), ch, font=f, embedded_color=True, anchor="mm")
            _emoji[key] = im.crop(im.getbbox()).resize((size, size), Image.LANCZOS)
    return _emoji[key]


# ---------- easing ----------
def clamp(x):
    return max(0.0, min(1.0, x))


def out_cubic(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def out_back(x, s=1.9):
    x = clamp(x)
    return 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2


def wrap(text, f, maxw):
    d = ImageDraw.Draw(Image.new("L", (1, 1)))
    lines, cur = [], ""
    for w in text.split(" "):
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def text_img(text, size, color, maxw=W - 160, bold=True, align="center", spacing=1.25, shadow=True):
    """Render (wrapped) text once to a transparent image."""
    f = font(size, bold)
    lines = wrap(text, f, maxw)
    lh = int(size * spacing)
    d0 = ImageDraw.Draw(Image.new("L", (1, 1)))
    width = int(max(d0.textlength(l, font=f) for l in lines)) + 20
    im = Image.new("RGBA", (width, lh * len(lines) + int(size * 0.45)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, l in enumerate(lines):
        x = (width - d.textlength(l, font=f)) / 2 if align == "center" else 10
        if shadow:
            d.text((x + 4, i * lh + 5), l, font=f, fill=(0, 0, 0, 110))
        d.text((x, i * lh), l, font=f, fill=color)
    return im


def paste(canvas, im, cx, cy, scale=1.0, alpha=1.0, rot=0):
    """Paste an RGBA image centred at (cx, cy) with scale, opacity and rotation."""
    if im is None or alpha <= 0.01 or scale <= 0.01:
        return
    if scale != 1.0:
        im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.BILINEAR)
    if rot:
        im = im.rotate(rot, resample=Image.BICUBIC, expand=True)
    if alpha < 1.0:
        a = im.getchannel("A").point(lambda v: int(v * alpha))
        im = im.copy()
        im.putalpha(a)
    canvas.alpha_composite(im, (int(cx - im.width / 2), int(cy - im.height / 2)))


def pill(w, h, fill, outline=None, r=None):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle([0, 0, w - 1, h - 1], radius=r or h // 2, fill=fill,
                                         outline=outline, width=5 if outline else 0)
    return im


# ---------- background: gradient + drifting circles + flowing river lines ----------
class Background:
    def __init__(self, base, seed=1):
        r, g, b = base
        self.grad = Image.new("RGBA", (W, H))
        px = ImageDraw.Draw(self.grad)
        for y in range(0, H, 4):
            k = 1.15 - 0.55 * y / H
            px.rectangle([0, y, W, y + 4], fill=(min(255, int(r * k)), min(255, int(g * k)), min(255, int(b * k)), 255))
        rnd = random.Random(seed)
        self.dots = [(rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(40, 160), rnd.uniform(-30, 30),
                      rnd.uniform(-40, -10)) for _ in range(9)]

    def frame(self, t):
        im = self.grad.copy()
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        for x, y, r, vx, vy in self.dots:
            cx, cy = (x + vx * t) % W, (y + vy * t) % H
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, 12))
        for k in range(3):   # the river (Narmada) flowing along the bottom
            pts = [(x, H - 230 + k * 55 + 22 * math.sin(x / 140 + t * 2.2 + k)) for x in range(0, W + 20, 20)]
            d.line(pts, fill=(255, 255, 255, 40 - k * 10), width=6)
        im.alpha_composite(ov)
        return im


# ---------- scenes ----------
class Scene:
    beats = 4

    def __init__(self, beats=None):
        if beats:
            self.beats = beats

    @property
    def dur(self):
        return self.beats * BEAT

    def draw(self, canvas, t, th):
        raise NotImplementedError


class Hook(Scene):
    """Big question that pops in at once: the first 1 to 2 seconds that stop the scroll."""
    def __init__(self, text, icon=None, sub=None, beats=4):
        super().__init__(beats)
        self.text, self.icon, self.sub = text, icon, sub

    def draw(self, c, t, th):
        bg, acc, hi = th
        ic = emoji(self.icon, 260) if self.icon else None
        paste(c, ic, W / 2, 560 + 12 * math.sin(t * 6), out_back(t / 0.35), 1, rot=8 * math.sin(t * 4))
        img = text_img(self.text, 92, "white")
        paste(c, img, W / 2, 960, out_back((t - 0.1) / 0.4) * (1 + 0.025 * math.sin(t * 2 * math.pi / BEAT)), clamp((t - 0.1) / 0.2))
        if self.sub:
            s = text_img(self.sub, 58, hi)
            paste(c, s, W / 2, 960 + img.height / 2 + 90, 1, clamp((t - 0.9) / 0.3))


class Bullets(Scene):
    """Title on top, then one line slides in per beat."""
    def __init__(self, title, items, icon=None, numbered=False, beats=None):
        super().__init__(beats or 2 + len(items) * 2)
        self.title, self.items, self.icon, self.numbered = title, items, icon, numbered

    def draw(self, c, t, th):
        bg, acc, hi = th
        top = 560 if len(self.items) <= 3 else 400
        ti = text_img(self.title, 72, hi)
        paste(c, ti, W / 2, top - 60 * (1 - out_cubic(t / 0.4)), 1, clamp(t / 0.3))
        y = top + ti.height / 2 + 80
        for i, it in enumerate(self.items):
            start = BEAT * (1 + 2 * i)
            p = out_cubic((t - start) / 0.35)
            if p <= 0:
                break
            ln = text_img(it, 54 if len(self.items) <= 3 else 50, "white", maxw=W - 300, align="left")
            box = pill(W - 120, ln.height + 50, (255, 255, 255, 34), r=34)
            x = W / 2 + (1 - p) * W
            paste(c, box, x, y + box.height / 2, 1, p)
            badge = pill(70, 70, acc + (255,))
            if self.numbered:
                n = text_img(str(i + 1), 46, bg)
                badge.alpha_composite(n, ((70 - n.width) // 2, (70 - n.height) // 2 + 4))
            paste(c, badge, x - (W - 120) / 2 + 70, y + box.height / 2, out_back((t - start) / 0.4))
            c.alpha_composite(ln, (int(x - (W - 120) / 2 + 130), int(y + 26))) if p > 0.98 else \
                paste(c, ln, x - (W - 120) / 2 + 130 + ln.width / 2, y + 26 + ln.height / 2, 1, p)
            y += box.height + 22


class Stamp(Scene):
    """A verdict slammed onto the screen (झूठ! / सच!) with a shake."""
    def __init__(self, word, sub=None, good=False, beats=4):
        super().__init__(beats)
        self.word, self.sub, self.good = word, sub, good

    def draw(self, c, t, th):
        bg, acc, hi = th
        col = (34, 197, 94) if self.good else (239, 68, 68)
        p = clamp(t / 0.22)
        scale = 2.6 - 1.6 * out_cubic(p)
        shake = 18 * math.sin(t * 70) * max(0, 0.5 - t) * 2 if t > 0.22 else 0
        tag = text_img(self.word, 200, "white")
        box = pill(tag.width + 120, tag.height + 60, col + (255,), r=40)
        box.alpha_composite(tag, (60, 40))
        paste(c, box, W / 2 + shake, 820, scale, clamp(p * 3), rot=-6)
        if self.sub:
            paste(c, text_img(self.sub, 58, "white"), W / 2, 1160, 1, clamp((t - 0.7) / 0.3))


class Table(Scene):
    """Rows slide in one per beat; the money values count up."""
    def __init__(self, title, rows, sub=None, beats=None):
        super().__init__(beats or 2 + len(rows) + 3)
        self.title, self.rows, self.sub = title, rows, sub

    def draw(self, c, t, th):
        bg, acc, hi = th
        ti = text_img(self.title, 70, hi)
        paste(c, ti, W / 2, 470, out_back(t / 0.4), clamp(t / 0.3))
        if self.sub:
            paste(c, text_img(self.sub, 44, "white", bold=False), W / 2, 470 + ti.height / 2 + 40, 1, clamp((t - 0.3) / 0.3))
        y = 640
        for i, (a, b) in enumerate(self.rows):
            start = BEAT * (1 + i)
            p = out_cubic((t - start) / 0.3)
            if p <= 0:
                break
            m = re.search(r"[\d,]+", b)
            if m:  # count the number up over 0.7 s
                target = int(m.group().replace(",", ""))
                v = int(target * out_cubic((t - start) / 0.7))
                b = b[:m.start()] + f"{v:,}" + b[m.end():]
            step = 140 if len(self.rows) <= 6 else 118
            rh = step - 20
            fa, fb = (font(54), font(58)) if len(self.rows) <= 6 else (font(46), font(48))
            row = pill(W - 120, rh, (255, 255, 255, 40 if i % 2 else 26), r=28)
            d = ImageDraw.Draw(row)
            d.text((40, (rh - fa.size) // 2 - 4), a, font=fa, fill="white")
            d.text((W - 160 - d.textlength(b, font=fb), (rh - fb.size) // 2 - 6), b, font=fb, fill=hi)
            paste(c, row, W / 2 - (1 - p) * W, y + rh / 2, 1, p)
            y += step


class Poll(Scene):
    def __init__(self, question, options, beats=None):
        super().__init__(beats or 3 + len(options) + 4)
        self.q, self.opts = question, options

    def draw(self, c, t, th):
        bg, acc, hi = th
        q = text_img(self.q, 74, "white")
        paste(c, q, W / 2, 560, out_back(t / 0.4), clamp(t / 0.3))
        y = 560 + q.height / 2 + 90
        for i, o in enumerate(self.opts):
            start = BEAT * (2 + i)
            p = out_back((t - start) / 0.4)
            if p <= 0:
                break
            box = pill(W - 160, 130, (255, 255, 255, 235), r=65)
            d = ImageDraw.Draw(box)
            d.ellipse([18, 15, 118, 115], fill=bg)
            L = "ABCD"[i]
            d.text((68 - d.textlength(L, font=font(56)) / 2, 30), L, font=font(56), fill="white")
            d.text((150, 32), o, font=font(56), fill=(30, 30, 30))
            paste(c, box, W / 2, y + 65, p, clamp((t - start) / 0.2))
            y += 160
        last = BEAT * (2 + len(self.opts))
        if t > last:
            cta = text_img("कमेंट में लिखो", 64, hi)
            pulse = 1 + 0.06 * math.sin((t - last) * 8)
            paste(c, cta, W / 2 - 50, y + 90, pulse, clamp((t - last) / 0.3))
            paste(c, emoji("👇", 80), W / 2 + cta.width / 2 + 10, y + 90 + 10 * math.sin((t - last) * 8), 1, clamp((t - last) / 0.3))


class Outro(Scene):
    def __init__(self, line="ऐसी काम की बातें रोज़", beats=4):
        super().__init__(beats)
        self.line = line

    def draw(self, c, t, th):
        bg, acc, hi = th
        paste(c, text_img(self.line, 70, "white"), W / 2, 760, out_back(t / 0.4), clamp(t / 0.3))
        btn = pill(640, 150, hi + (255,), r=75)
        tx = text_img("फॉलो करें", 70, bg)
        btn.alpha_composite(tx, ((640 - tx.width) // 2, (150 - tx.height) // 2 + 8))
        paste(c, btn, W / 2, 1000, out_back((t - 0.4) / 0.4) * (1 + 0.05 * math.sin(t * 9)))
        paste(c, text_img("@mera.barwani", 60, "white"), W / 2, 1160, 1, clamp((t - 0.8) / 0.3))


# ---------- music: soft chords + kick on the beat + hat on the off-beat + whoosh on cuts ----------
def music(path, seconds, cuts, seed=0):
    rnd = random.Random(seed)
    chords = [[220.0, 261.63, 329.63], [174.61, 220.0, 261.63], [196.0, 246.94, 293.66], [164.81, 196.0, 246.94]]
    n = int(seconds * RATE)
    noise = [rnd.uniform(-1, 1) for _ in range(RATE // 2)]
    out = bytearray()
    for i in range(n):
        t = i / RATE
        bar = int(t / (BEAT * 4)) % 4
        env = min(1.0, t / 0.3, (seconds - t) / 0.8)
        s = sum(math.sin(2 * math.pi * f * t) for f in chords[bar]) * 0.045
        bt = t % BEAT
        s += 0.55 * math.sin(2 * math.pi * (50 + 90 * math.exp(-bt * 30)) * bt) * math.exp(-bt * 9)  # kick
        ht = (t - BEAT / 2) % BEAT
        if ht < 0.05:
            s += 0.06 * noise[i % len(noise)] * (1 - ht / 0.05)                                    # hat
        for ct in cuts:
            dt = t - (ct - 0.15)
            if 0 <= dt < 0.3:
                s += 0.12 * noise[(i * 7) % len(noise)] * math.sin(math.pi * dt / 0.3)              # whoosh
        v = max(-1.0, min(1.0, s * env))
        out += struct.pack("<hh", int(v * 26000), int(v * 26000))
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(out))


def make(scenes, theme, out_path, seed=0):
    th = theme if isinstance(theme, tuple) else THEMES.get(theme, THEMES["default"])
    bgk = Background(th[0], seed)
    starts, t0 = [], 0.0
    for s in scenes:
        starts.append(t0)
        t0 += s.dur
    total = t0
    frames = int(total * FPS)
    head = text_img("मेरा बड़वानी", 44, "white")
    with tempfile.TemporaryDirectory() as tmp:
        wav = os.path.join(tmp, "m.wav")
        music(wav, total, starts[1:], seed)
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
               "-r", str(FPS), "-i", "-", "-i", wav, "-c:v", "libx264", "-preset", "medium", "-crf", "21",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-ar", str(RATE), "-shortest",
               "-movflags", "+faststart", out_path]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        prev = None
        for f in range(frames):
            t = f / FPS
            k = max(i for i, s in enumerate(starts) if s <= t + 1e-9)
            lt = t - starts[k]
            c = bgk.frame(t)
            scene_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            scenes[k].draw(scene_layer, lt, th)
            tr = 0.25
            if k > 0 and lt < tr:   # whip: old scene flies left, new one comes in from the right
                e = out_cubic(lt / tr)
                old = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                scenes[k - 1].draw(old, scenes[k - 1].dur, th)
                c.alpha_composite(old, (int(-e * W), 0))
                c.alpha_composite(scene_layer, (int((1 - e) * W), 0))
            else:
                c.alpha_composite(scene_layer)
            d = ImageDraw.Draw(c)
            d.rectangle([0, 0, int(W * t / total), 12], fill=th[2] + (255,))      # progress bar
            c.alpha_composite(head, (50, 60))
            p.stdin.write(c.convert("RGB").tobytes())
        p.stdin.close()
        if p.wait() != 0:
            raise RuntimeError("ffmpeg failed")
    return out_path


# ---------- from a post (bank card, mandi or weather) to scenes ----------
ICONS = {"mandi": "🌾", "mausam": "🌤️", "sehat": "🩺", "sach": "🤔", "yojana": "📢", "aankde": "📊",
         "poll": "🙋", "quiz": "🧠", "jagah": "📍", "itihas": "📜", "tyohar": "🎉", "jankari": "💡"}
OUTROS = {"mandi": ["रोज़ शाम 6:30 बजे मंडी भाव", "किसान भाइयों तक शेयर करें"],
          "mausam": ["हर सोम और गुरु मौसम अपडेट", "खेती की प्लानिंग के लिए शेयर करें"],
          "sehat": ["सेहत की बातें, हर हफ्ते", "घर वालों को शेयर करें"],
          "sach": ["शेयर करें, गलतफहमी दूर करें"], "poll": ["दोस्तों को टैग करो", "आपका जवाब कमेंट में"],
          "quiz": ["जवाब कैप्शन में नीचे है", "दोस्तों से पूछो"],
          "default": ["बड़वानी की हर काम की बात", "ऐसी जानकारी रोज़", "शेयर करें, सबको पता चले"]}
HOOKS = {"poll": ["बड़वानी वालों, एक सवाल!", "आप बताओ!"], "quiz": ["बड़वानी GK: जानते हो?", "आज का सवाल!"]}


def theme_for(category):
    import render
    main, acc = render.THEMES.get(category, ((23, 37, 84), (165, 180, 252)))
    dark = tuple(int(v * 0.8) for v in main)
    return (dark, acc, (250, 204, 21))


def scenes_for(post, seed=0):
    rnd = random.Random(seed)
    cat = post["category"]
    icon = ICONS.get(cat, "✨")
    outro = Outro(rnd.choice(OUTROS.get(cat, OUTROS["default"])), beats=4)
    title = post.get("title") or ""
    if cat in ("poll", "quiz"):
        return [Hook(rnd.choice(HOOKS[cat]), icon=icon, beats=3), Poll(post["question"], post["items"]), outro]
    if cat == "sach":
        items = list(post["items"])
        verdict = "झूठ!" if "झूठ" in items[0] else ("सच!" if "सच" in items[0] else None)
        if verdict:
            items = items[1:]
        sc = [Hook(title, icon=icon, sub="सच या झूठ?", beats=4)]
        if verdict:
            sc.append(Stamp(verdict, good=verdict == "सच!", beats=3))
        return sc + [Bullets("सच यह है", items, numbered=True), outro]
    if post.get("rows"):
        hook = {"mandi": f"आज बड़वानी मंडी में {post['rows'][0][0]} का भाव?",
                "mausam": "इस हफ्ते बड़वानी का मौसम कैसा रहेगा?"}.get(cat, title)
        return [Hook(hook, icon=icon, sub=post.get("date_label") if cat in ("mandi", "mausam") else post.get("subtitle"), beats=4),
                Table(title, [tuple(r) for r in post["rows"]], sub=post.get("subtitle")), outro]
    sub = post.get("subtitle") or post.get("date_label") if cat in ("yojana", "tyohar") else post.get("subtitle")
    return [Hook(title, icon=icon, sub=sub, beats=4),
            Bullets(post.get("tag") or "", post["items"], numbered=post.get("layout") == "numbered"), outro]


def make_for_post(post, out_path, seed_text=""):
    seed = sum(ord(ch) for ch in seed_text)
    return make(scenes_for(post, seed), theme_for(post["category"]), out_path, seed)


# ---------- phone clip -> reel: the clip itself, with animated text over it ----------
def make_clip(post, out_path, seed_text=""):
    import clips
    here = os.path.dirname(os.path.abspath(__file__))
    src = os.path.join(here, post["clip"])
    secs = min(15.0, max(4.0, clips.duration(src)))
    frames = int(secs * FPS)
    th = theme_for("jagah")
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", src, "-t", str(secs), "-vf",
                            f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS}",
                            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    head = text_img("मेरा बड़वानी", 44, "white")
    title = text_img(post["title"], 84, "white")
    items = [text_img(i, 50, "white", maxw=W - 220) for i in post.get("items", [])]
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    for y in range(H):   # dark at top and bottom so text reads on any footage
        a = int(150 * max(0, 1 - y / 520) + 170 * max(0, (y - H * 0.55) / (H * 0.45)))
        sd.line([(0, y), (W, y)], fill=(0, 0, 0, a))
    seed = sum(ord(ch) for ch in seed_text)
    with tempfile.TemporaryDirectory() as tmp:
        wav = os.path.join(tmp, "m.wav")
        music(wav, secs, [], seed)
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
               "-r", str(FPS), "-i", "-", "-i", wav]
        if clips.has_audio(src):   # keep a little of the real sound under the music
            cmd += ["-i", src, "-filter_complex",
                    f"[1:a]volume=0.8[m];[2:a]atrim=0:{secs},volume=0.35[o];[m][o]amix=inputs=2:duration=first[a]",
                    "-map", "0:v", "-map", "[a]"]
        else:
            cmd += ["-map", "0:v", "-map", "1:a"]
        cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "22", "-pix_fmt", "yuv420p", "-c:a", "aac",
                "-b:a", "128k", "-ar", str(RATE), "-shortest", "-movflags", "+faststart", out_path]
        enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        size = W * H * 3
        last = None
        for f in range(frames):
            raw = dec.stdout.read(size)
            if len(raw) < size:
                if last is None:
                    break
                raw = last        # clip shorter than planned: hold the last frame
            last = raw
            t = f / FPS
            c = Image.frombytes("RGB", (W, H), raw).convert("RGBA")
            c.alpha_composite(shade)
            c.alpha_composite(head, (50, 60))
            paste(c, title, W / 2, 330, out_back((t - 0.2) / 0.45), clamp((t - 0.2) / 0.25))
            y = H - 260 - sum(i.height + 40 for i in items)
            for k, im in enumerate(items):
                start = 1.2 + k * 1.2
                p = out_cubic((t - start) / 0.35)
                box = pill(W - 120, im.height + 36, (0, 0, 0, 120), r=30)
                paste(c, box, W / 2 + (1 - p) * W, y + box.height / 2, 1, p)
                paste(c, im, W / 2 + (1 - p) * W, y + box.height / 2 + 4, 1, p)
                y += box.height + 22
            if t > secs - 2.2:   # follow button at the end
                q = t - (secs - 2.2)
                btn = pill(560, 130, th[2] + (255,), r=65)
                tx = text_img("फॉलो करें", 62, (30, 30, 30), shadow=False)
                btn.alpha_composite(tx, ((560 - tx.width) // 2, (130 - tx.height) // 2 + 8))
                paste(c, btn, W / 2, H / 2 + 150, out_back(q / 0.4) * (1 + 0.04 * math.sin(q * 9)))
            ImageDraw.Draw(c).rectangle([0, 0, int(W * t / secs), 12], fill=th[2] + (255,))
            enc.stdin.write(c.convert("RGB").tobytes())
        dec.stdout.close()
        dec.wait()
        enc.stdin.close()
        if enc.wait() != 0:
            raise RuntimeError("ffmpeg failed on the clip")
    return out_path
