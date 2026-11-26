#!/usr/bin/env python3
"""生成 GitHub 个人主页的卡牌草稿（华丽符卡风格，红魔馆配色）。

    ../.venv/Scripts/python build_cards.py            输出 cards/*.svg
    ../.venv/Scripts/python build_cards.py --preview  另外用 GitHub 渲染 README.md，生成 preview.html
    可加 --font PATH 指定字体，默认 ../fonts/noto-serif-sc/NotoSerifSC[wght].ttf

卡牌在 README 中以 <img> 显示：SVG 里不能有脚本、外部字体和外链资源，内部 CSS 动画可以生效。
文字用 Noto Serif SC（OFL-1.1）转成路径，访客不需要安装字体；改文案后重新生成即可。
"""
import base64
import json
import math
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent
FONT_FILE = ROOT.parent / "fonts" / "noto-serif-sc" / "NotoSerifSC[wght].ttf"
ART_DIR = ROOT.parent / "art" / "cards"  # 裁好的插图 <key>.png（10:9）；有图就替换该卡的矢量图案
W, H = 240, 336
CX, CY = 120, 144  # 插画窗口中心
WIN_Y, WIN_H = 54, 180

# 整副牌共用蕾米莉亚的红色系，accent 只在红色系内变化。
# 主页上卡片只显示 150px 宽，卡面只放类别、卡名和插图，其余文字写在 README 里。
CARDS = [
    dict(key="01-player", kind="自机", name="晓煜", cost=None, motif="hitbox", accent="#b82838"),
    dict(key="02-spell", kind="符卡", name="工符「Godot 工坊」", cost="2", motif="seven", accent="#b83a64"),
    dict(key="03-item", kind="道具", name="红魔馆的请柬", cost="1", motif="mansion", accent="#d8485e"),
    dict(key="04-event", kind="事件", name="异变进行中", cost="0", motif="leaves", accent="#d9542f"),
    dict(key="05-curse", kind="诅咒", name="东方厨", cost=None, motif="notes", accent="#982848"),
]

CSS =(".spin{animation:spin 40s linear infinite}.spin-r{animation:spin 64s linear infinite reverse}"
       ".fall{animation:fall 9s linear infinite}.bob{animation:bob 3s ease-in-out infinite}"
       ".flap{animation:flap .45s ease-in-out infinite alternate}.drift{animation:drift 12s ease-in-out infinite alternate}"
       ".pulse{animation:pulse 4s ease-in-out infinite}.sheen{animation:sheen 7s ease-in-out infinite}"
       "@keyframes spin{to{transform:rotate(360deg)}}"
       "@keyframes fall{from{transform:translate(0,0) rotate(0)}to{transform:translate(18px,230px) rotate(320deg)}}"
       "@keyframes bob{50%{transform:translateY(-6px)}}@keyframes flap{to{transform:scaleY(.45)}}"
       "@keyframes drift{to{transform:translateX(36px)}}@keyframes pulse{50%{opacity:.55}}"
       "@keyframes sheen{0%{transform:translateX(0)}35%,100%{transform:translateX(480px)}}"
       "@media (prefers-reduced-motion:reduce){*{animation:none!important}}")

# 配色取自头像：浅粉、粉白、玫瑰色，点缀酒红
ROSE, LINE, WIN = "url(#rim)", "#e8a8b8", "#fdf0f5"  # 玫瑰金边框、细线、插画窗口底色
RED, WINE, INK = "#b82838", "#982838", "#481818"
SUB, SIL = "#a8606f", "#4f1a26"  # 叶柄等次要线条、红魔馆与蝙蝠剪影
LEAF = "M0,-13 L3,-6 L10,-8 L7,-1 L12,2 L5,4 L6,11 L0,7 L-6,11 L-5,4 L-12,2 L-7,-1 L-10,-8 L-3,-6 Z"
BAT = ("M-2.5,-7 L-1,-4.5 L1,-4.5 L2.5,-7 L3,-3 C6,-6 11,-8 18,-7 C16,-4 16,-1 19,2 C15,0 13,2 12,5 "
       "C10,2 7,2 5,4 C4,2 2,2 0,5 C-2,2 -4,2 -5,4 C-7,2 -10,2 -12,5 C-13,2 -15,0 -19,2 "
       "C-16,-1 -16,-4 -18,-7 C-11,-8 -6,-6 -3,-3 Z")
NOTE_FLAG = "M7.5,-30 C14,-24 18,-18 13,-8 C15,-16 12,-20 7.5,-22 Z"
INFINITY = "M0,0 C-12,-24 -46,-24 -46,0 C-46,24 -12,24 0,0 C12,-24 46,-24 46,0 C46,24 12,24 0,0 Z"
SEVEN = "日月火水木金土"  # 帕秋莉的七曜
LEAF_SPOTS = [(-70, 0.0, 9), (-30, 3.2, 11), (12, 6.1, 10), (52, 1.4, 12), (84, 4.6, 9), (-52, 7.5, 13)]
NOTE_SPOTS = [(-58, -42, 0.0), (0, -60, 0.8), (58, -40, 1.6)]


FACE = {}  # 字重 -> (cmap, glyphSet)，在 load_font() 里填充
UPEM = 1000


def load_font(path):
    global UPEM
    font = TTFont(path, lazy=True)
    UPEM = font["head"].unitsPerEm
    cmap = font.getBestCmap()
    for wght in (400, 700):
        FACE[wght] = (cmap, font.getGlyphSet(location={"wght": wght}))


def num(v):
    s = f"{v:.1f}"
    return s[:-2] if s.endswith(".0") else s


def text(x, y, s, size, fill, anchor="middle", bold=False, max_w=None, ls=0.0):
    """把一行文字排成单个 <path>；超出 max_w 时整体横向压缩。"""
    cmap, gs = FACE[700 if bold else 400]
    names = []
    for ch in s:
        if ord(ch) not in cmap:
            sys.exit(f"字体里没有「{ch}」：{s}")
        names.append(cmap[ord(ch)])
    k = size / UPEM
    total = sum(gs[n].width for n in names) * k + ls * (len(names) - 1)
    sx = max_w / total if max_w and total > max_w else 1.0
    pen_x = x - total * sx / 2 if anchor == "middle" else x - total * sx if anchor == "end" else x
    pen = SVGPathPen(gs, ntos=num)
    for n in names:
        gs[n].draw(TransformPen(pen, (k * sx, 0, 0, -k, pen_x, y)))
        pen_x += (gs[n].width * k + ls) * sx
    return f'<path d="{pen.getCommands()}" fill="{fill}"/>'


def polar(r, deg):
    t = math.radians(deg)
    return r * math.cos(t), r * math.sin(t)


def star_poly(r, n, step, rot=-90):
    pts = [polar(r, rot + 360 * (k * step % n) / n) for k in range(n)]
    return "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + " Z"


def bullet_ring(r, n, rad, fill, stroke, phase=0.0):
    return "".join(f'<circle cx="{polar(r, phase + 360 * i / n)[0]:.1f}" cy="{polar(r, phase + 360 * i / n)[1]:.1f}" '
                   f'r="{rad}" fill="{fill}" stroke="{stroke}" stroke-width="1.4"/>' for i in range(n))


def bat(x, y, s, delay=0.0, fill=SIL):
    return (f'<g transform="translate({x} {y}) scale({s})"><g class="flap" style="animation-delay:-{delay}s">'
            f'<path d="{BAT}" fill="{fill}"/></g></g>')


def mansion():
    """红魔馆剪影：两翼、主楼、钟楼，窗户透出暖光。"""
    sil = SIL
    parts = [f'<rect x="-104" y="44" width="76" height="52" fill="{sil}"/><rect x="28" y="44" width="76" height="52" fill="{sil}"/>',
             f'<rect x="-30" y="22" width="60" height="74" fill="{sil}"/>',
             f'<rect x="-11" y="-6" width="22" height="30" fill="{sil}"/><polygon points="-14,-6 0,-34 14,-6" fill="{sil}"/>']
    for x in (-42, 32):
        parts.append(f'<rect x="{x}" y="30" width="10" height="16" fill="{sil}"/>'
                     f'<polygon points="{x - 2},30 {x + 5},14 {x + 12},30" fill="{sil}"/>')
    parts += [f'<rect x="{x}" y="40" width="5" height="5" fill="{sil}"/>' for x in range(-104, -28, 9)]
    parts += [f'<rect x="{x}" y="40" width="5" height="5" fill="{sil}"/>' for x in range(28, 104, 9)]
    windows = [(x, y) for y in (54, 68) for x in list(range(-96, -34, 14)) + list(range(38, 100, 14))]
    windows += [(x, y) for y in (36, 54, 68) for x in (-20, -4, 12)]
    parts += [f'<rect x="{x}" y="{y}" width="5" height="7" rx="2.5" fill="#ffd9a8" opacity=".85"/>' for x, y in windows]
    parts.append('<circle cx="0" cy="6" r="6" fill="#3a121c" stroke="#f4b8c8" stroke-width="1"/>'
                 '<path d="M0,6 L0,2 M0,6 L3,7.5" stroke="#fff" stroke-width="1" stroke-linecap="round"/>')
    return "".join(parts)


def note(fill):
    return (f'<ellipse cx="0" cy="0" rx="7" ry="5" transform="rotate(-20)" fill="{fill}"/>'
            f'<rect x="5.5" y="-30" width="2.2" height="30" fill="{fill}"/><path d="{NOTE_FLAG}" fill="{fill}"/>')


def motif(c):
    a, m = c["accent"], c["motif"]
    if m == "hitbox":  # 自机：判定点与红色弹幕
        return (f'<g class="spin-r">{bullet_ring(32, 10, 3.6, "#fff", a)}</g>'
                f'<g class="spin">{bullet_ring(56, 16, 4.5, "#ffe3ea", a, phase=11)}</g>'
                f'<g class="spin-r">{bullet_ring(84, 14, 8, "url(#orb)", "#fff", phase=5)}</g>'
                f'<circle r="10" fill="none" stroke="{a}" stroke-width="2"/>'
                f'<circle r="4.5" fill="#fff" stroke="{a}" stroke-width="1"/>')
    if m == "seven":  # 符卡：七曜魔法阵
        glyphs = "".join(
            f'<g transform="translate({polar(67, -90 + k * 360 / 7)[0]:.1f} {polar(67, -90 + k * 360 / 7)[1]:.1f}) '
            f'rotate({k * 360 / 7:.1f})">{text(0, 4, ch, 11, WINE)}</g>' for k, ch in enumerate(SEVEN))
        dots = "".join(f'<circle cx="{polar(67, -90 + (k + .5) * 360 / 7)[0]:.1f}" cy="{polar(67, -90 + (k + .5) * 360 / 7)[1]:.1f}" '
                       f'r="1.6" fill="{LINE}"/>' for k in range(7))
        tips = "".join(f'<circle cx="{polar(58, -90 + k * 360 / 7)[0]:.1f}" cy="{polar(58, -90 + k * 360 / 7)[1]:.1f}" '
                       f'r="3.6" fill="{a}" stroke="#fff" stroke-width="1"/>' for k in range(7))
        return (f'<g class="spin"><circle r="76" fill="none" stroke="{ROSE}" stroke-width="1.6"/>'
                f'<circle r="58" fill="none" stroke="{LINE}" stroke-width=".8"/>{glyphs}{dots}'
                f'<path d="{star_poly(58, 7, 3)}" fill="none" stroke="{ROSE}" stroke-width="1.3" stroke-linejoin="round"/>{tips}</g>'
                f'<g class="spin-r"><circle r="26" fill="none" stroke="{a}" stroke-width="1.4" stroke-dasharray="5 4"/>'
                f'<path d="{star_poly(18, 7, 2)}" fill="none" stroke="{LINE}" stroke-width=".9"/></g>'
                f'<circle r="4.5" fill="{ROSE}"/>')
    if m == "mansion":  # 道具：红月下的红魔馆
        craters = "".join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="#781828" opacity=".25"/>'
                          for x, y, r in ((-14, -34, 7), (12, -12, 5), (18, -38, 3.5), (-4, -6, 3)))
        return (f'<circle cy="-22" r="70" fill="url(#glow)" class="pulse"/>'
                f'<circle cy="-22" r="44" fill="url(#moon)"/>{craters}'
                + bat(-24, -44, .55, 0) + bat(26, -52, .42, .2) + bat(32, -16, .34, .1)
                + mansion())
    if m == "leaves":  # 事件：红雾与秋叶
        mist = "".join(f'<g class="drift" style="animation-delay:-{d}s"><ellipse cx="{x}" cy="{y}" rx="70" ry="22" fill="url(#mist)"/></g>'
                       for x, y, d in ((-60, -30, 0), (10, 20, 4), (-30, 64, 8)))
        colors = ["#e2522f", RED, "#f07a3a"]
        return mist + "".join(
            f'<g transform="translate({x} -110) scale({s / 11:.2f})"><g class="fall" style="animation-delay:-{d}s">'
            f'<path d="{LEAF}" fill="{colors[i % 3]}" stroke="#fff" stroke-width=".8"/>'
            f'<line x1="0" y1="7" x2="0" y2="15" stroke="{SUB}" stroke-width="1"/></g></g>'
            for i, (x, d, s) in enumerate(LEAF_SPOTS))
    staff = "".join(f'<line x1="-100" y1="{y}" x2="100" y2="{y}" stroke="{LINE}" stroke-width=".7" opacity=".8"/>'
                    for y in range(28, 61, 8))
    notes = "".join(f'<g transform="translate({x} {y})"><g class="bob" style="animation-delay:-{d}s">{note(WINE)}</g></g>'
                    for x, y, d in NOTE_SPOTS)
    return (f'{staff}<path d="{INFINITY}" transform="translate(0 30)" fill="none" stroke="{a}" stroke-width="7" opacity=".25"/>'
            f'<path d="{INFINITY}" transform="translate(0 30)" fill="none" stroke="{RED}" stroke-width="2.2"/>{notes}')


def window_art(c):
    """插画窗口内容：优先用 ART_DIR 里的插图（以 data URI 内嵌，SVG 作为 <img> 时不能引用外部文件）。"""
    path = ART_DIR / f'{c["key"]}.png'
    if path.exists():
        data = base64.b64encode(path.read_bytes()).decode()
        return (f'<image href="data:image/png;base64,{data}" x="20" y="{WIN_Y}" width="200" height="{WIN_H}" '
                'preserveAspectRatio="xMidYMid slice"/>')
    return (f'<circle cx="{CX}" cy="{CY}" r="100" fill="url(#glow)"/>'
            f'<g transform="translate({CX} {CY})">{motif(c)}</g>')


def card(c):
    a = c["accent"]
    defs = ('<defs><radialGradient id="bg" cx="50%" cy="42%" r="75%"><stop offset="0" stop-color="#fff6f9"/>'
            '<stop offset="1" stop-color="#f8c8d8"/></radialGradient>'
            '<linearGradient id="rim" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#f6c3d0"/>'
            '<stop offset=".5" stop-color="#c45a74"/><stop offset="1" stop-color="#f4b8c8"/></linearGradient>'
            f'<radialGradient id="glow"><stop offset="0" stop-color="{a}" stop-opacity=".4"/>'
            f'<stop offset="1" stop-color="{a}" stop-opacity="0"/></radialGradient>'
            '<radialGradient id="orb" cx="40%" cy="38%"><stop offset="0" stop-color="#fff"/>'
            f'<stop offset=".45" stop-color="#f28aa0"/><stop offset="1" stop-color="{WINE}"/></radialGradient>'
            '<radialGradient id="moon" cx="42%" cy="40%"><stop offset="0" stop-color="#ff8a9c"/>'
            f'<stop offset=".6" stop-color="#d8203f"/><stop offset="1" stop-color="{WINE}"/></radialGradient>'
            f'<radialGradient id="mist"><stop offset="0" stop-color="{RED}" stop-opacity=".3"/>'
            f'<stop offset="1" stop-color="{RED}" stop-opacity="0"/></radialGradient>'
            '<linearGradient id="sheen"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
            '<stop offset=".5" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
            f'<clipPath id="card"><rect width="{W}" height="{H}" rx="14"/></clipPath>'
            f'<clipPath id="win"><rect x="20" y="{WIN_Y}" width="200" height="{WIN_H}" rx="6"/></clipPath></defs>')
    corners = "".join(f'<path d="M{x},{y - 5} L{x + 5},{y} L{x},{y + 5} L{x - 5},{y} Z" fill="{ROSE}"/>'
                      for x, y in ((11, 11), (229, 11), (11, 325), (229, 325)))
    crest = f'<g transform="translate(120 9) scale(.95)"><path d="{BAT}" fill="{RED}"/><circle cy="-.5" r="1.8" fill="#fff"/></g>'
    cost = ""
    if c["cost"]:
        cost = (f'<circle cx="32" cy="34" r="14" fill="#fff" stroke="{ROSE}" stroke-width="1.6"/>'
                + text(32, 39.5, c["cost"], 15, RED, bold=True))
    body = (defs + f'<rect width="{W}" height="{H}" rx="14" fill="url(#bg)"/>'
            f'<rect x="6" y="6" width="228" height="324" rx="10" fill="none" stroke="{ROSE}" stroke-width="2"/>'
            f'<rect x="11" y="11" width="218" height="314" rx="7" fill="none" stroke="{LINE}" stroke-opacity=".7" stroke-width=".8"/>'
            + corners + crest + cost
            + text(120, 40, c["kind"], 15, WINE, ls=4)
            + f'<rect x="20" y="{WIN_Y}" width="200" height="{WIN_H}" rx="6" fill="{WIN}"/>'
            f'<g clip-path="url(#win)">{window_art(c)}</g>'
            f'<rect x="20" y="{WIN_Y}" width="200" height="{WIN_H}" rx="6" fill="none" stroke="{ROSE}" stroke-width="1.2"/>'
            f'<path d="M14,248 L226,248 L217,271 L226,294 L14,294 L23,271 Z" fill="#fff8fb" stroke="{ROSE}" stroke-width="1.2"/>'
            + text(120, 279, c["name"], 22, INK, bold=True, max_w=188)
            + f'<path d="M64,311 L108,311 M132,311 L176,311" stroke="{LINE}" stroke-width="1"/>'
            f'<path d="M120,306 L125,311 L120,316 L115,311 Z" fill="{ROSE}"/>'
            + '<g clip-path="url(#card)"><g transform="skewX(-18)"><rect class="sheen" x="-120" y="-40" width="90" '
              'height="420" fill="url(#sheen)"/></g></g>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img">'
            f'<title>{escape(c["kind"] + "：" + c["name"])}</title><style>{CSS}</style>{body}</svg>\n')


def build_preview():
    md = (ROOT / "README.md").read_text(encoding="utf-8")
    html = subprocess.run(
        ["gh", "api", "-X", "POST", "markdown", "--input", "-"],
        input=json.dumps({"text": md, "mode": "gfm", "context": "stmluyuer/stmluyuer"}),
        capture_output=True, text=True, encoding="utf-8", check=True).stdout
    tpl = (ROOT / "preview.template.html").read_text(encoding="utf-8")
    (ROOT / "preview.html").write_text(tpl.replace("<!--README-->", html), encoding="utf-8")
    print("preview.html")


def main():
    args = sys.argv[1:]
    font = Path(args[args.index("--font") + 1]) if "--font" in args else FONT_FILE
    if not font.exists():
        sys.exit(f"找不到字体：{font}（用 --font 指定 Noto Serif SC 可变字体）")
    load_font(font)
    out = ROOT / "cards"
    out.mkdir(exist_ok=True)
    for c in CARDS:
        (out / f'{c["key"]}.svg').write_text(card(c), encoding="utf-8")
    print(f"cards: {len(CARDS)} 张")
    if "--preview" in sys.argv:
        build_preview()


if __name__ == "__main__":
    main()
