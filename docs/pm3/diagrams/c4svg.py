"""Drawing helpers for the PM3 diagrams.

Container and component diagrams keep the PM1 Level 1 / Level 2 look
(light blue boxes, square ports, ball-and-socket assembly connectors).
Deployment nodes follow the CSE454 deployment lab (lavender devices, green
execution environments, artifact boxes) and activity nodes follow the
activity-diagram lab. The SVG base class comes from the PM2 renderer.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "pm2", "diagrams"))
from umlsvg import SVG, Box, tw  # noqa: E402,F401

NAVY = "#1B3A5C"
LINE = "#2E5378"
FILL = "#EDF4FB"
PORT = "#5B9BD5"
GREY = "#55657A"
FRAME = "#5F7189"
FRAME_FILL = "#FAFCFE"
EXT_FILL = "#F4F6F9"
WHITE = "#FFFFFF"


# ---------------------------------------------------------------------------
# generic text helpers
# ---------------------------------------------------------------------------

def label(svg, x, y, text, size=13, anchor="middle", bold=False, fill=NAVY, bg=True):
    if bg:
        w = tw(text, size, bold)
        x0 = x - w / 2 if anchor == "middle" else (x - w if anchor == "end" else x)
        svg.rect(x0 - 3, y - size + 1, w + 6, size + 5, fill=WHITE, stroke=WHITE, sw=0)
    svg.text(x, y, text, size=size, anchor=anchor, bold=bold, fill=fill)


def heading(svg, title, level, x=40, y=48):
    svg.text(x, y, title, size=26, bold=True, fill=NAVY)
    svg.text(x, y + 28, level, size=15, fill=GREY)


# ---------------------------------------------------------------------------
# container / component notation (PM1 style)
# ---------------------------------------------------------------------------

def _component_icon(svg, x, y):
    svg.rect(x + 5, y, 16, 22, fill=FILL, stroke=LINE, sw=1.2)
    svg.rect(x, y + 4, 10, 5, fill=FILL, stroke=LINE, sw=1.2)
    svg.rect(x, y + 13, 10, 5, fill=FILL, stroke=LINE, sw=1.2)


def element(svg, x, y, w, h, name, stereo=None, details=(), icon=False, fill=FILL, name_size=18,
            details_bold_first=False):
    """Rounded box with a stereotype, a bold name (may contain \\n) and detail lines."""
    svg.rect(x, y, w, h, fill=fill, stroke=LINE, sw=1.6, rx=7)
    names = name.split("\n")
    lines_h = (20 if stereo else 0) + len(names) * (name_size + 4) + (len(details) * 18 + 6 if details else 0)
    yy = y + (h - lines_h) / 2 + 13
    if stereo:
        svg.text(x + w / 2, yy, f"«{stereo}»", size=13, anchor="middle", fill=GREY)
        yy += 20 + name_size - 12
    else:
        yy += name_size - 12
    for n in names:
        svg.text(x + w / 2, yy + 2, n, size=name_size, anchor="middle", bold=True, fill=NAVY)
        yy += name_size + 4
    if details:
        yy += 8
        for i, d in enumerate(details):
            bold = details_bold_first and i == 0
            svg.text(x + w / 2, yy, d, size=13, anchor="middle", bold=bold, fill=NAVY if bold else GREY)
            yy += 18
    if icon:
        _component_icon(svg, x + w - 34, y + 12)
    return Box(x, y, w, h)


def database(svg, cx, y, w, h, name, stereo="database", details=()):
    x = cx - w / 2
    ry = 12
    svg.items.append(
        f'<path d="M {x:.1f} {y + ry:.1f} L {x:.1f} {y + h - ry:.1f} A {w / 2:.1f} {ry} 0 0 0 {x + w:.1f} '
        f'{y + h - ry:.1f} L {x + w:.1f} {y + ry:.1f}" fill="{EXT_FILL}" stroke="{LINE}" stroke-width="1.6"/>')
    svg.items.append(
        f'<ellipse cx="{cx:.1f}" cy="{y + ry:.1f}" rx="{w / 2:.1f}" ry="{ry}" fill="{EXT_FILL}" '
        f'stroke="{LINE}" stroke-width="1.6"/>')
    yy = y + ry + (h - ry - 20 - 22 - len(details) * 17) / 2 + 16
    svg.text(cx, yy, f"«{stereo}»", size=13, anchor="middle", fill=GREY)
    svg.text(cx, yy + 24, name, size=17, anchor="middle", bold=True, fill=NAVY)
    for i, d in enumerate(details):
        svg.text(cx, yy + 44 + i * 17, d, size=12, anchor="middle", fill=GREY)
    return Box(x, y, w, h)


def frame(svg, x, y, w, h, kind, name):
    svg.rect(x, y, w, h, fill=FRAME_FILL, stroke=FRAME, sw=1.5, rx=10, dash="7,5")
    svg.rich(x + 18, y + 30, [(f"«{kind}» ", NAVY, True), (name, NAVY, True)], size=17)
    return Box(x, y, w, h)


def port(svg, x, y, s=10):
    svg.rect(x - s / 2, y - s / 2, s, s, fill=PORT, stroke=LINE, sw=1.1)


def _socket(svg, c, u, r=13):
    px, py = -u[1], u[0]
    pts = []
    for k in range(25):
        t = math.pi * k / 24
        pts.append((c[0] + r * (px * math.cos(t) + u[0] * math.sin(t)),
                    c[1] + r * (py * math.cos(t) + u[1] * math.sin(t))))
    svg.polyline(pts, stroke=LINE, sw=1.6)


def ball(svg, c, r=8):
    svg.circle(c[0], c[1], r, fill=PORT, stroke=LINE, sw=1.4)


def assembly(svg, pts, name=None, seg=None, at=0.5, ports=(True, True), name_off=(0, -18),
             name_anchor="middle", sockets=True):
    """Assembly connector: pts runs from the PROVIDER end to the REQUIRER end.

    The ball sits on segment `seg` (default: longest) at fraction `at`; the socket
    cups it from the requirer side.
    """
    svg.polyline(pts, stroke=LINE, sw=1.5)
    if seg is None:
        seg = max(range(len(pts) - 1), key=lambda i: math.dist(pts[i], pts[i + 1]))
    (x1, y1), (x2, y2) = pts[seg], pts[seg + 1]
    n = math.dist((x1, y1), (x2, y2)) or 1
    u = ((x2 - x1) / n, (y2 - y1) / n)
    c = (x1 + (x2 - x1) * at, y1 + (y2 - y1) * at)
    if sockets:
        _socket(svg, c, u)
    ball(svg, c)
    if ports[0]:
        port(svg, *pts[0])
    if ports[1]:
        port(svg, *pts[-1])
    if name:
        label(svg, c[0] + name_off[0], c[1] + name_off[1], name, anchor=name_anchor)
    return c


def lollipop(svg, base, tip, name, name_off=(14, 6), anchor="start"):
    """Provided interface drawn as a line from a port to a free ball."""
    svg.line(base[0], base[1], tip[0], tip[1], stroke=LINE, sw=1.5)
    port(svg, *base)
    ball(svg, tip, r=10)
    svg.text(tip[0] + name_off[0], tip[1] + name_off[1], name, size=17, anchor=anchor, bold=True, fill=NAVY)


def dashed_dep(svg, pts, text=None, at=None, anchor="middle"):
    svg.arrow(pts, head="open", dash="6,4", color=LINE, sw=1.3)
    if text:
        label(svg, at[0], at[1], text, size=12, anchor=anchor)


# ---------------------------------------------------------------------------
# deployment notation (deployment lab)
# ---------------------------------------------------------------------------

DEV_LINE, DEV_FILL, DEV_TEXT = "#5546C8", "#EEEDFB", "#25205E"
ENV_LINE, ENV_FILL, ENV_TEXT = "#16705A", "#E3F4EE", "#0F3D31"
EXT_LINE, EXT_BG = "#6B6658", "#F2F0EA"
NOTE_LINE, NOTE_FILL = "#C9A227", "#FFF8DC"


def node3d(svg, x, y, w, h, stereo, name, kind="device", depth=14, sub=None, name_size=16):
    line, fill, text = {"device": (DEV_LINE, DEV_FILL, DEV_TEXT), "env": (ENV_LINE, ENV_FILL, ENV_TEXT),
                        "ext": (EXT_LINE, EXT_BG, "#2E2B24")}[kind]
    d = depth
    svg.polygon([(x, y + d), (x + d, y), (x + w + d, y), (x + w + d, y + h), (x + w, y + h + d), (x + w, y + d)],
                fill=fill, stroke=line, sw=1.6)
    svg.polyline([(x + w, y + d), (x + w + d, y)], stroke=line, sw=1.6)
    svg.rect(x, y + d, w, h, fill=fill, stroke=line, sw=1.6)
    ty = y + d + 22
    if stereo:
        svg.text(x + 12, ty, f"«{stereo}»", size=12, fill=GREY)
        ty += 21
    svg.text(x + 12, ty, name, size=name_size, bold=True, fill=text)
    if sub:
        for i, s in enumerate(sub if isinstance(sub, (list, tuple)) else [sub]):
            svg.text(x + 12, ty + 19 + i * 16, s, size=12, italic=True, fill=GREY)
    return Box(x, y + d, w, h)


def artifact(svg, x, y, w, name, h=42, stereo="artifact"):
    svg.rect(x, y, w, h, fill=WHITE, stroke="#4A4A4A", sw=1.3)
    svg.text(x + 10, y + 15, f"«{stereo}»", size=11, fill=GREY)
    svg.text(x + 10, y + 33, name, size=13, bold=True, fill="#1A1A1A")
    ix, iy = x + w - 24, y + 7
    svg.polygon([(ix, iy), (ix + 9, iy), (ix + 14, iy + 5), (ix + 14, iy + 18), (ix, iy + 18)], fill=WHITE,
                stroke="#4A4A4A")
    svg.polyline([(ix + 9, iy), (ix + 9, iy + 5), (ix + 14, iy + 5)], stroke="#4A4A4A")
    return Box(x, y, w, h)


def dnote(svg, x, y, lines, size=13):
    w = max(tw(l, size) for l in lines) + 30
    h = len(lines) * 17 + 14
    f = 11
    svg.polygon([(x, y), (x + w - f, y), (x + w, y + f), (x + w, y + h), (x, y + h)], fill=NOTE_FILL,
                stroke=NOTE_LINE, sw=1.3)
    svg.polyline([(x + w - f, y), (x + w - f, y + f), (x + w, y + f)], stroke=NOTE_LINE, sw=1.3)
    for i, l in enumerate(lines):
        svg.text(x + 11, y + 19 + i * 17, l, size=size, fill="#3A3220")
    return Box(x, y, w, h)


def comm(svg, pts, text=None, at=None, anchor="middle", dash=None):
    svg.polyline(pts, stroke="#1E1E1E", sw=1.5, dash=dash)
    if text:
        label(svg, at[0], at[1], f"«{text}»", size=13, anchor=anchor, fill="#1E1E1E")


# ---------------------------------------------------------------------------
# activity notation (activity-diagram lab)
# ---------------------------------------------------------------------------

ACT_FILL, ACT_LINE = "#7FCCF2", "#2C5F7C"


def action(svg, cx, cy, text, w=None, size=14):
    lines = text.split("\n")
    w = w or max(tw(l, size) for l in lines) + 34
    h = max(46, len(lines) * 18 + 22)
    svg.rect(cx - w / 2, cy - h / 2, w, h, fill=ACT_FILL, stroke=ACT_LINE, sw=1.5, rx=14)
    y0 = cy - (len(lines) - 1) * 9 + 5
    for i, l in enumerate(lines):
        svg.text(cx, y0 + i * 18, l, size=size, anchor="middle", fill="#0E2433")
    return Box(cx - w / 2, cy - h / 2, w, h)


def object_node(svg, cx, cy, name, state, size=13):
    w = max(tw(name, size), tw(state, size)) + 22
    h = 44
    svg.rect(cx - w / 2, cy - h / 2, w, h, fill=WHITE, stroke="#1E1E1E", sw=1.4)
    svg.text(cx, cy - 4, name, size=size, anchor="middle")
    svg.text(cx, cy + 14, f"[{state}]", size=size, anchor="middle")
    return Box(cx - w / 2, cy - h / 2, w, h)


def diamond(svg, cx, cy, r=15):
    svg.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill=ACT_FILL, stroke=ACT_LINE, sw=1.5)
    return Box(cx - r, cy - r, 2 * r, 2 * r)


def bar(svg, cx, cy, length=120, vertical=True):
    if vertical:
        svg.rect(cx - 4, cy - length / 2, 8, length, fill="#111111", stroke="#111111")
    else:
        svg.rect(cx - length / 2, cy - 4, length, 8, fill="#111111", stroke="#111111")


def start_node(svg, x, y):
    svg.circle(x, y, 11, fill="#111111", stroke="#111111")


def end_node(svg, x, y):
    svg.circle(x, y, 14, fill=WHITE, stroke="#111111", sw=1.6)
    svg.circle(x, y, 8, fill="#111111", stroke="#111111")


def flow(svg, pts, guard=None, at=None, anchor="start"):
    svg.arrow(pts, head="open", color="#1E1E1E", sw=1.4, size=11)
    if guard:
        label(svg, at[0], at[1], guard, size=13, anchor=anchor, fill="#1E1E1E")
