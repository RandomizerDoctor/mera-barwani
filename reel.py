"""Turn a finished 1080x1350 card into a short vertical Reel (1080x1920, H.264 + AAC, ~10 s).

The card sits over a blurred, darkened copy of itself and zooms in very slowly. The music is a
soft pad with a few plucked notes, made right here from sine waves, so there is no licence to
worry about. Instagram's own music library can't be used through the API."""
import hashlib
import math
import os
import struct
import subprocess
import tempfile
import wave

from PIL import Image

W, H = 1080, 1920
FPS = 30
RATE = 48000
SCALE = 0.86          # card width on screen; keeps it clear of Instagram's side buttons
TOP = 250             # card's top edge; keeps it clear of the caption area at the bottom

# a few gentle chords (Hz); the reel's date/slot picks one so they don't all sound the same
CHORDS = [
    [220.00, 261.63, 329.63, 392.00],   # A minor 7
    [174.61, 220.00, 261.63, 329.63],   # F major 7
    [196.00, 246.94, 293.66, 369.99],   # G major 7
    [146.83, 220.00, 261.63, 349.23],   # D minor 7
]


def _music(path, seconds, seed):
    chord = CHORDS[seed % len(CHORDS)]
    n = int(seconds * RATE)
    pluck = [chord[i % 4] * 2 for i in (0, 2, 1, 3, 2, 1)]
    step = seconds / (len(pluck) + 1)
    out = bytearray()
    for i in range(n):
        t = i / RATE
        env = min(1.0, t / 1.5, (seconds - t) / 1.5)          # fade in and out
        s = sum(math.sin(2 * math.pi * f * t) * (0.6 + 0.4 * math.sin(2 * math.pi * 0.2 * t + k))
                for k, f in enumerate(chord)) * 0.05
        for j, f in enumerate(pluck):
            dt = t - (j + 0.5) * step
            if 0 <= dt < 2.5:
                d = math.exp(-dt * 2.2)
                s += 0.09 * d * (math.sin(2 * math.pi * f * dt) + 0.3 * math.sin(4 * math.pi * f * dt))
        v = max(-1.0, min(1.0, s * env * 2.5))
        out += struct.pack("<hh", int(v * 22000), int(v * 22000))
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(out))


def make_reel(card_path, out_path, seconds=10, seed_text=""):
    card = Image.open(card_path).convert("RGB")
    cw = int(W * SCALE)
    ch = int(card.height * cw / card.width)
    big = card.resize((cw * 2, ch * 2), Image.LANCZOS)           # supersample for smooth zoom
    # background: the card's own header colour, a little darker towards the bottom
    r, g, b = card.getpixel((8, 8))
    bg = Image.new("RGB", (W, H))
    px = bg.load()
    for y in range(H):
        k = 0.85 - 0.35 * y / H
        row = (int(r * k), int(g * k), int(b * k))
        for x in range(W):
            px[x, y] = row
    seed = int(hashlib.md5(seed_text.encode()).hexdigest(), 16)
    with tempfile.TemporaryDirectory() as tmp:
        wav = os.path.join(tmp, "music.wav")
        _music(wav, seconds, seed)
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", wav,
               "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-pix_fmt", "yuv420p",
               "-profile:v", "high", "-c:a", "aac", "-b:a", "128k", "-ar", str(RATE),
               "-shortest", "-movflags", "+faststart", out_path]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        frames = seconds * FPS
        for f in range(frames):
            z = 1.0 + 0.045 * (f / (frames - 1))                 # 1.0 -> 1.045 zoom
            # crop a shrinking window from the 2x card, then scale it to the card's size
            vw, vh = cw * 2 / z, ch * 2 / z
            x0, y0 = (cw * 2 - vw) / 2, (ch * 2 - vh) / 2
            frame = big.transform((cw, ch), Image.EXTENT, (x0, y0, x0 + vw, y0 + vh), Image.BICUBIC)
            canvas = bg.copy()
            canvas.paste(frame, ((W - cw) // 2, TOP))
            p.stdin.write(canvas.tobytes())
        p.stdin.close()
        if p.wait() != 0:
            raise RuntimeError("ffmpeg could not make the reel")
    return out_path
