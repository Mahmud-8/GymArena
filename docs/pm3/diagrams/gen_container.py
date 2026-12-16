"""Level 1 container diagram (updated for PM3).

Containers, provided interfaces and dependencies are read from infra/services.json,
the same file that generates compose.yaml and the Kubernetes manifests, so the
diagram cannot drift from the deployed wiring. PM3 adds the monitoring container,
the shared PostgreSQL server and the IMetrics / IHealth endpoints on every container.
"""
import json
import os

from c4svg import SVG, assembly, database, element, frame, heading

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "png")
SERVICES = json.load(open(os.path.join(HERE, "..", "..", "..", "infra", "services.json"), encoding="utf-8"))
BY_ID = {s["id"]: s for s in SERVICES}
BY_IFACE = {s["interface"]: s["id"] for s in SERVICES}

BW, BH = 280, 150
POS = {
    "member": (400, 455),
    "recognition": (790, 320),
    "tracking": (790, 640),
    "challenge": (1180, 200),
    "session": (1180, 495),
    "membership": (1180, 820),
    "scoring": (1570, 330),
    "notification": (1960, 560),
}


def wrap(name):
    words = name.split()
    if len(words) <= 2:
        return name.replace(" ", "\n") if len(name) > 18 else name
    return " ".join(words[:-1]) + "\n" + words[-1]


def main():
    svg = SVG(2640, 1330)
    heading(svg, "GymArena Service Containers", "Level 1 container diagram (updated for PM3)")
    frame(svg, 330, 150, 1930, 1020, "system", "GymArena")
    box = {}
    for sid, (x, y) in POS.items():
        s = BY_ID[sid]
        box[sid] = element(svg, x, y, BW, BH, wrap(s["name"]), "service container",
                           [s["interface"], s["requirements"] + "  |  " + s["database"], "IMetrics, IHealth"],
                           details_bold_first=True, name_size=17)

    def R(b, f):
        return (b.x + b.w, b.y + b.h * f)

    def L(b, f):
        return (b.x, b.y + b.h * f)

    def T(b, f):
        return (b.x + b.w * f, b.y)

    def B(b, f):
        return (b.x + b.w * f, b.y + b.h)

    m, rec, trk, ch, ses, mem, sc, nt = (box[k] for k in
                                         ("member", "recognition", "tracking", "challenge", "session",
                                          "membership", "scoring", "notification"))
    edges = [
        ("IMemberProfile", [R(m, 0.2), L(rec, 0.55)], {"at": 0.3, "name_off": (-10, -18)}),
        ("IMemberProfile", [R(m, 0.55), L(ses, 0.45)], {"at": 0.55}),
        ("IMemberProfile", [B(m, 0.5), (m.cx, mem.y + 110), L(mem, 0.73)], {"seg": 1, "at": 0.86}),
        ("IMemberProfile", [T(m, 0.6), (m.x + m.w * 0.6, 255), L(ch, 0.37)], {"seg": 1, "at": 0.55}),
        ("IMemberProfile", [T(m, 0.3), (m.x + m.w * 0.3, 185), (sc.cx, 185), T(sc, 0.5)], {"seg": 1, "at": 0.62}),
        ("IRecognition", [R(rec, 0.6), L(ses, 0.2)], {"at": 0.45}),
        ("IExerciseTracking", [R(trk, 0.45), L(ses, 0.75)], {"at": 0.45, "name_off": (0, 26)}),
        ("IChallenge", [B(ch, 0.5), T(ses, 0.5)], {"name_off": (16, 5), "name_anchor": "start"}),
        ("ISessionControl", [L(sc, 0.75), R(ses, 0.3)], {"name_off": (6, 30)}),
        ("IScoring", [L(sc, 0.25), R(ch, 0.55)], {"name_off": (0, -18)}),
        ("IScoring", [R(sc, 0.5), L(nt, 0.3)], {}),
        ("IMembership", [R(mem, 0.4), (nt.cx, mem.y + mem.h * 0.4), B(nt, 0.5)], {"seg": 0, "at": 0.5}),
    ]
    for name, pts, kw in edges:
        assembly(svg, pts, name, **kw)

    # external systems
    scale = element(svg, 40, m.cy - 45, 220, 90, "Electronic scale", "external", name_size=16)
    assembly(svg, [(scale.x + scale.w, m.cy), L(m, 0.5)], "IScaleInput", at=0.45)
    cam = element(svg, trk.x + 30, 1205, 220, 90, "Camera", "external", name_size=16)
    assembly(svg, [(cam.x + 160, cam.y), B(trk, 0.68)], "ICameraFeed", at=0.32, name_off=(16, 5),
             name_anchor="start")
    assembly(svg, [(cam.x, cam.cy), (762, cam.cy), (762, rec.y + rec.h * 0.8), L(rec, 0.8)], "ICameraFeed",
             seg=1, at=0.45, name_off=(-14, 5), name_anchor="end")
    wa = element(svg, 2380, nt.cy - 45, 230, 90, "WhatsApp provider", "external", name_size=16)
    assembly(svg, [(wa.x, nt.cy), R(nt, 0.5)], "IWhatsAppGateway", at=0.45, name_off=(0, -18))

    # platform containers added in PM3
    mon = element(svg, 1570, 1010, 330, 120, "Monitoring", "container",
                  ["Prometheus, Alertmanager, Grafana", "scrapes IMetrics of all 8 containers"], name_size=17)
    database(svg, 2100, 1000, 300, 140, "PostgreSQL 16", details=["8 service-owned databases", "StatefulSet postgres"])
    return svg.save(os.path.join(OUT, "container_level1"))


if __name__ == "__main__":
    print(main())
