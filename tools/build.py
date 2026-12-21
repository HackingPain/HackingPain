"""Build the profile's images from the private answer key.

    python tools/build.py <path-to-flags.json>

The answer key never enters this repository: the flags only exist here in the hidden forms the challenges use
(Morse timing, PNG metadata, ROT13, XOR, an HTML comment, a deleted file). Everything is static: viewing the
profile sends nothing to any third party. VT323 is SIL OFL 1.1 (licenses/); the embedded subset is renamed.
"""
import base64
import codecs
import io
import json
import math
import random
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools import subset
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont
from PIL.PngImagePlugin import PngInfo

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
ASSETS = ROOT / "assets"
sys.path.insert(0, str(ROOT / ".github" / "scripts"))
import check_flag  # noqa: E402

GREEN, DIM, DEEP, AMBER, BG = "#39ff88", "#2a8f58", "#123524", "#ffd166", "#07090d"
FONT = TOOLS / "VT323-Regular.ttf"
MORSE = {"A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.", "H": "....", "I": "..",
         "J": ".---", "K": "-.-", "L": ".-..", "M": "--", "N": "-.", "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.",
         "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-", "Y": "-.--", "Z": "--..",
         "0": "-----", "1": ".----", "2": "..---", "3": "...--", "4": "....-", "5": ".....", "6": "-....",
         "7": "--...", "8": "---..", "9": "----."}
XOR_KEY = "HackingPain"


def font_face():
    f = TTFont(FONT)
    opts = subset.Options()
    opts.flavor = "woff2"
    opts.name_IDs = []
    s = subset.Subsetter(opts)
    s.populate(text="".join(chr(i) for i in range(32, 127)))
    s.subset(f)
    for nid, val in ((1, "HP Terminal"), (2, "Regular"), (4, "HP Terminal"), (6, "HPTerminal")):
        f["name"].setName(val, nid, 3, 1, 0x409)
    f.flavor = "woff2"
    buf = io.BytesIO()
    f.save(buf)
    adv = TTFont(FONT)["hmtx"]["a"][0] / TTFont(FONT)["head"].unitsPerEm
    css = ("@font-face{font-family:'HP Terminal';src:url(data:font/woff2;base64,"
           f"{base64.b64encode(buf.getvalue()).decode()}) format('woff2')}}")
    return css, adv


def morse_keyframes(text, unit):
    """Opacity keyframes for a beacon that blinks `text` in Morse, then rests, then repeats."""
    seq = []  # (on?, units)
    for wi, word in enumerate(text.split(" ")):
        if wi:
            seq.append((False, 7))
        for li, ch in enumerate(word):
            if li:
                seq.append((False, 3))
            for si, sym in enumerate(MORSE[ch]):
                if si:
                    seq.append((False, 1))
                seq.append((True, 1 if sym == "." else 3))
    seq.append((False, 14))  # rest before repeating
    total = sum(u for _, u in seq)
    t, frames = 0, []
    for on, u in seq:
        frames.append(f"{100 * t / total:.3f}%{{opacity:{1 if on else .12}}}")
        t += u
    frames.append("100%{opacity:.12}")
    return "".join(frames), total * unit


VT = [(-73.343, 45.011), (-71.465, 45.013), (-71.505, 44.906), (-71.575, 44.752), (-71.648, 44.635),
      (-71.567, 44.496), (-71.795, 44.399), (-72.034, 44.158), (-72.118, 43.994), (-72.215, 43.775),
      (-72.380, 43.575), (-72.398, 43.283), (-72.450, 43.140), (-72.465, 42.990), (-72.556, 42.853),
      (-72.458, 42.727), (-73.265, 42.746), (-73.276, 42.940), (-73.250, 43.312), (-73.245, 43.567),
      (-73.400, 43.580), (-73.420, 43.810), (-73.380, 44.050), (-73.330, 44.250), (-73.390, 44.380),
      (-73.330, 44.560), (-73.360, 44.810), (-73.343, 45.011)]
PINGS = [(-73.21, 44.48), (-72.58, 44.26), (-72.97, 43.61), (-72.56, 42.86), (-73.19, 42.88), (-72.02, 44.42),
         (-72.32, 43.65), (-72.98, 44.94)]
BEACON = (-72.13, 44.95)


def header(flags, css, adv):
    w, h, cx, cy, r = 900, 380, 205, 190, 160
    k = 95  # px per degree of latitude

    def proj(lon, lat):
        return cx + (lon + 72.4) * k * math.cos(math.radians(44)), cy - (lat - 43.87) * k

    vt = " ".join(f"{x:.1f},{y:.1f}" for x, y in (proj(*p) for p in VT))
    pings = []
    for i, p in enumerate(PINGS):
        x, y = proj(*p)
        ang = (math.degrees(math.atan2(y - cy, x - cx)) + 90) % 360  # sweep starts pointing up, turns clockwise
        pings.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{GREEN}" class="ping" '
                     f'style="animation-delay:{ang / 360 * 4:.2f}s"/>')
    bx, by = proj(*BEACON)
    beacon_text = flags["2-beacon"][3:-1]  # morse has no braces: players wrap it in HP{...}
    mk, mdur = morse_keyframes(beacon_text, 0.22)

    name = "DOMENIC LAURENZI"
    rng = random.Random(7)
    glyphs = "#$%&*+<>?@[]{}/\\|=~01"
    frames = []
    for i in range(9):
        txt = "".join(c if (j < i * 2 or c == " ") else rng.choice(glyphs) for j, c in enumerate(name))
        frames.append(f'<text x="372" y="150" class="nm fr" style="animation-delay:{.9 + i * .11:.2f}s">'
                      f'{escape(txt)}</text>')
    rot = codecs.encode(flags["5-offmap"], "rot13")
    xor = bytes(ord(c) ^ ord(XOR_KEY[i % len(XOR_KEY)]) for i, c in enumerate(flags["6-xor"])).hex()
    tw = len("> 6 signals are hidden in this profile. find them.") * adv * 20

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Domenic Laurenzi, HackingPain: security and IT. A radar sweeps over Vermont; six signals are hidden in this profile.">
<!-- curious? good. you are already doing it right. -->
<style>
{css}
text{{font-family:'HP Terminal',ui-monospace,Consolas,monospace}}
.nm{{font-size:62px;fill:{GREEN};letter-spacing:1px}}
.fr{{opacity:0;animation:fr .11s steps(1,end) forwards}}
@keyframes fr{{0%,99%{{opacity:1}}100%{{opacity:0}}}}
.in{{opacity:0;animation:in .4s ease-out forwards}}
@keyframes in{{to{{opacity:1}}}}
.sweep{{transform-origin:{cx}px {cy}px;animation:spin 4s linear infinite}}
@keyframes spin{{to{{transform:rotate(360deg)}}}}
.ping{{opacity:0;animation:ping 4s ease-out infinite}}
@keyframes ping{{0%{{opacity:1}}70%{{opacity:0}}100%{{opacity:0}}}}
.bc{{animation:mo {mdur:.2f}s step-end infinite}}
@keyframes mo{{{mk}}}
.ty{{transform-box:fill-box;transform-origin:right;animation:ty 1.6s steps(50,end) 2.6s forwards}}
@keyframes ty{{to{{transform:scaleX(0)}}}}
.cu{{animation:bl 1s steps(1) infinite}}
@keyframes bl{{50%{{opacity:0}}}}
.scan{{animation:sc 7s linear infinite}}
@keyframes sc{{from{{transform:translateY(-40px)}}to{{transform:translateY({h}px)}}}}
@media (prefers-reduced-motion:reduce){{.sweep,.ping,.scan,.cu{{animation:none}}.fr{{display:none}}.in{{opacity:1;animation:none}}.ty{{display:none}}}}
</style>
<defs>
<pattern id="sl" width="4" height="4" patternUnits="userSpaceOnUse"><rect width="4" height="2" fill="#000" opacity=".35"/></pattern>
<linearGradient id="sw" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{GREEN}" stop-opacity="0"/><stop offset="1" stop-color="{GREEN}" stop-opacity=".45"/></linearGradient>
<radialGradient id="glow"><stop offset="0" stop-color="{GREEN}" stop-opacity=".10"/><stop offset="1" stop-color="{GREEN}" stop-opacity="0"/></radialGradient>
<clipPath id="rad"><circle cx="{cx}" cy="{cy}" r="{r}"/></clipPath>
<clipPath id="all"><rect width="{w}" height="{h}" rx="14"/></clipPath>
</defs>
<g clip-path="url(#all)">
<rect width="{w}" height="{h}" fill="{BG}"/>
<circle cx="{cx}" cy="{cy}" r="{r + 40}" fill="url(#glow)"/>
<g stroke="{DEEP}" fill="none">
{"".join(f'<circle cx="{cx}" cy="{cy}" r="{r * f:.0f}"/>' for f in (.25, .5, .75, 1))}
<line x1="{cx - r}" y1="{cy}" x2="{cx + r}" y2="{cy}"/><line x1="{cx}" y1="{cy - r}" x2="{cx}" y2="{cy + r}"/>
</g>
<polygon points="{vt}" fill="{GREEN}" fill-opacity=".04" stroke="{DIM}" stroke-width="1.4" stroke-linejoin="round"/>
<g clip-path="url(#rad)"><path class="sweep" d="M{cx},{cy} L{cx},{cy - r} A{r},{r} 0 0 0 {cx - r * math.sin(math.radians(50)):.1f},{cy - r * math.cos(math.radians(50)):.1f} Z" fill="url(#sw)" transform="rotate(0)"/></g>
{chr(10).join(pings)}
<circle cx="{bx:.1f}" cy="{by:.1f}" r="5" fill="{AMBER}" class="bc"/>
<circle cx="{bx:.1f}" cy="{by:.1f}" r="11" fill="none" stroke="{AMBER}" stroke-opacity=".35"/>
<text x="{cx - r}" y="{cy + r + 22}" fill="{DIM}" font-size="15">SWEEP 4.0s  //  CONTACTS 8  //  1 BEACON</text>
<text x="372" y="70" fill="{DIM}" font-size="20" class="in" style="animation-delay:.2s">&gt; incoming transmission ... decrypting</text>
{chr(10).join(frames)}
<text x="372" y="150" class="nm in" style="animation-delay:1.9s">{name}</text>
<text x="374" y="186" fill="#c8ffe0" font-size="24" class="in" style="animation-delay:2.2s">security + IT. I build tools for problems I run into.</text>
<text x="374" y="218" fill="{DIM}" font-size="20" class="in" style="animation-delay:2.4s">aka HackingPain  |  Vermont  |  company: DarkHorse-InfoSec</text>
<g class="in" style="animation-delay:2.6s">
<text x="374" y="290" fill="{AMBER}" font-size="20">&gt; 6 signals are hidden in this profile. find them.</text>
<rect x="388" y="273" width="{tw:.0f}" height="24" fill="{BG}" class="ty"/>
</g>
<rect x="{374 + tw + 6:.0f}" y="276" width="10" height="18" fill="{AMBER}" class="cu"/>
<text x="374" y="350" fill="#1f6b45" font-size="15">0x{xor}</text>
<g transform="translate(-4000 0)"><text x="0" y="40" fill="{GREEN}">{escape(rot)}</text></g>
<rect class="scan" x="0" y="0" width="{w}" height="40" fill="{GREEN}" opacity=".035"/>
<rect width="{w}" height="{h}" fill="url(#sl)"/>
</g>
<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="14" fill="none" stroke="{DEEP}"/>
</svg>
'''


def postcard(flags):
    w, h = 900, 150
    im = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(im)
    big = ImageFont.truetype(str(FONT), 34)
    small = ImageFont.truetype(str(FONT), 20)
    rng = random.Random(11)
    pts = []
    for x in range(0, w, 3):
        env = math.exp(-((x - 600) / 170) ** 2)
        pts.append((x, 92 + math.sin(x / 7) * 22 * env + rng.uniform(-3, 3) * (0.3 + env)))
    d.line(pts, fill=(57, 255, 136), width=2)
    for y in range(0, h, 4):
        d.line([(0, y), (w, y)], fill=(4, 6, 9))
    d.text((24, 14), "POSTCARD FROM THE NORTHEAST KINGDOM", font=big, fill=(57, 255, 136))
    d.text((24, 120), "carrier 145.000 MHz  //  greetings, operator. look closer than the pixels.", font=small,
           fill=(42, 143, 88))
    meta = PngInfo()
    meta.add_text("Software", "a radio, a laptop and too much coffee")
    meta.add_text("Comment", base64.b64encode(flags["3-postcard"].encode()).decode())
    im.save(ASSETS / "postcard.png", pnginfo=meta, optimize=True)


def readme(flags):
    t = (TOOLS / "README.template.md").read_text(encoding="utf8")
    assert t.count("{{FLAG1}}") == 1
    (ROOT / "README.md").write_text(t.replace("{{FLAG1}}", flags["1-source"]), encoding="utf8")


def main():
    flags = json.loads(Path(sys.argv[1]).read_text(encoding="utf8"))
    assert set(flags) == set(check_flag.NAMES), "flag ids must match the checker"
    ASSETS.mkdir(exist_ok=True)
    css, adv = font_face()
    (ASSETS / "header.svg").write_text(header(flags, css, adv), encoding="utf8")
    postcard(flags)
    sb = ASSETS / "scoreboard.svg"
    data = json.loads((ROOT / "data" / "scoreboard.json").read_text(encoding="utf8"))
    sb.write_text(check_flag.render(data, len(flags)), encoding="utf8")
    readme(flags)
    print("built header.svg, postcard.png, scoreboard.svg, README.md")


if __name__ == "__main__":
    main()
