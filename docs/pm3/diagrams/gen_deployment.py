"""Deployment diagram (PM3) in the notation of the CSE454 deployment lab.

Every Pod, image tag, replica count, Service port and NodePort is read from the
manifests in k8s/base and k8s/monitoring, so the diagram names match the cluster.
The EC2 node shows the Compose deployment made by .github/workflows/deploy-ec2.yml.
"""
import os
import re

from c4svg import (SVG, artifact, comm, dnote, label, node3d, GREY)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "..")
OUT = os.path.join(HERE, "png")


def manifest(name):
    text = open(os.path.join(ROOT, "k8s", "base", f"20-{name}.yaml"), encoding="utf-8").read()
    replicas = int(re.search(r"replicas:\s*(\d+)", text).group(1))
    image = re.search(r"image:\s*(\S+)", text).group(1)
    return replicas, image.split("/")[-1]


def image_of(path, kind):
    text = open(os.path.join(ROOT, "k8s", *path), encoding="utf-8").read()
    return re.findall(r"image:\s*(\S+)", text)[kind]


LEFT = ["exercise-tracking-service", "recognition-service", "member-service", "notification-service"]
RIGHT = ["membership-service", "session-service", "challenge-service", "scoring-service"]
ROWS = [300, 495, 690, 885]
PW, PH = 330, 165


def pod(svg, x, y, name, image, replicas):
    b = node3d(svg, x, y, PW, PH, "executionEnvironment", f"Pod: {name}", kind="env", name_size=15)
    artifact(svg, x + 14, y + 72, PW - 28, image)
    dnote(svg, x + PW - 132, y + 124, [f"{{replicas = {replicas}}}"], size=12)
    return b


def main():
    svg = SVG(2780, 1640)
    laptop = node3d(svg, 300, 30, 1960, 1560, "device", "Developer Laptop",
                    sub="Windows 11, Docker Desktop", name_size=18)
    k8s = node3d(svg, 330, 120, 1610, 1440, "executionEnvironment", "Kubernetes (Minikube v1.39, containerd)",
                 kind="env", name_size=18)
    # namespaces (dashed packages)
    svg.rect(360, 225, 1130, 1310, fill="none", stroke="#16705A", sw=1.3, dash="7,5", rx=6)
    svg.text(375, 247, "«namespace» gymarena", size=14, bold=True, fill="#0F3D31")
    svg.rect(1525, 225, 390, 1310, fill="none", stroke="#16705A", sw=1.3, dash="7,5", rx=6)
    svg.text(1540, 247, "«namespace» monitoring", size=14, bold=True, fill="#0F3D31")

    boxes = {}
    for col, names in ((420, LEFT), (1100, RIGHT)):
        for y, n in zip(ROWS, names):
            replicas, image = manifest(n)
            boxes[n] = pod(svg, col, y, n, image, replicas)

    # HTTP/REST between services through ClusterIP Services
    bus_x = 925
    svg.line(bus_x, 280, bus_x, 1060, stroke="#1E1E1E", sw=2.2)
    for n, b in boxes.items():
        yy = b.y + 40
        if n in LEFT:
            svg.line(b.x + b.w, yy, bus_x, yy, stroke="#1E1E1E", sw=1.5)
        else:
            svg.line(bus_x, yy, b.x, yy, stroke="#1E1E1E", sw=1.5)
    label(svg, bus_x, 1085, "«HTTP/REST»  ClusterIP Service :8000", size=13, fill="#1E1E1E")

    # PostgreSQL StatefulSet
    pg_img = re.search(r"image:\s*(\S+)",
                       open(os.path.join(ROOT, "k8s", "base", "10-postgres.yaml"), encoding="utf-8").read()).group(1)
    pg = node3d(svg, 640, 1125, 560, 200, "executionEnvironment", "Pod: postgres-0 (StatefulSet postgres)",
                kind="env", name_size=15)
    artifact(svg, 655, 1195, 250, pg_img)
    artifact(svg, 920, 1195, 265, "PVC data-postgres-0 (1Gi)")
    dnote(svg, 655, 1255, ["8 databases: gymarena_tracking ... gymarena_scoring"], size=12)
    for side, x in (("L", 395), ("R", 1465)):
        names = LEFT if side == "L" else RIGHT
        ys = [boxes[n].y + 110 for n in names]
        for n, yy in zip(names, ys):
            b = boxes[n]
            if side == "L":
                svg.line(x, yy, b.x, yy, stroke="#1E1E1E", sw=1.3, dash="2,0")
            else:
                svg.line(b.x + b.w, yy, x, yy, stroke="#1E1E1E", sw=1.3)
        end_x = pg.x if side == "L" else pg.x + pg.w
        comm(svg, [(x, ys[0]), (x, 1225), (end_x, 1225)])
    label(svg, 520, 1218, "«TCP/PostgreSQL» :5432", size=13, fill="#1E1E1E")
    label(svg, 1335, 1218, "«TCP/PostgreSQL» :5432", size=13, fill="#1E1E1E")

    # configuration objects
    artifact(svg, 400, 1380, 250, "ConfigMap gymarena-config")
    artifact(svg, 665, 1380, 290, "Secret gymarena-db-credentials")
    artifact(svg, 970, 1380, 400, "ConfigMaps postgres-init, gymarena-schemas")
    dnote(svg, 400, 1440, ["Deployments: RollingUpdate maxSurge 1, maxUnavailable 0;",
                           "probes /health/ready (readiness), /health/live (liveness)"], size=12)

    # monitoring namespace
    prom = node3d(svg, 1560, 300, 300, 165, "executionEnvironment", "Pod: prometheus", kind="env", name_size=15)
    artifact(svg, 1574, 372, 272, image_of(("monitoring", "prometheus.yaml"), 0).split("/")[-1])
    dnote(svg, 1574, 425, ["NodePort 30090"], size=12)
    am = node3d(svg, 1560, 620, 300, 165, "executionEnvironment", "Pod: alertmanager", kind="env", name_size=15)
    artifact(svg, 1574, 692, 272, image_of(("monitoring", "prometheus.yaml"), 1).split("/")[-1])
    dnote(svg, 1574, 745, ["NodePort 30093"], size=12)
    gf = node3d(svg, 1560, 940, 300, 165, "executionEnvironment", "Pod: grafana", kind="env", name_size=15)
    artifact(svg, 1574, 1012, 272, image_of(("monitoring", "grafana.yaml"), 0).split("/")[-1])
    dnote(svg, 1574, 1065, ["NodePort 30300"], size=12)

    comm(svg, [(prom.x, 345), (1505, 345), (1505, 268), (bus_x, 268), (bus_x, 280)], "HTTP GET /metrics",
         at=(1215, 272))
    comm(svg, [(1710, prom.y + prom.h), (1710, am.y)], "HTTP alerts", at=(1710, 572))
    comm(svg, [(gf.x + gf.w + 14, 1000), (1895, 1000), (1895, 400), (prom.x + prom.w + 14, 400)], "HTTP PromQL",
         at=(1895, 860))

    # browser on the laptop
    br = node3d(svg, 1985, 1000, 245, 230, "executionEnvironment", "Web Browser", kind="env", name_size=15)
    artifact(svg, 1997, 1075, 220, "GymArena Services", stereo="dashboard")
    artifact(svg, 1997, 1130, 220, "Prometheus alerts", stereo="page")
    comm(svg, [(gf.cx, gf.y + gf.h + 14), (gf.cx, 1290), (br.cx, 1290), (br.cx, br.y + br.h + 14)],
         "HTTP :30300", at=(1950, 1290))

    # external systems used by the domain services (design interfaces)
    cam = node3d(svg, 20, 360, 230, 120, None, "Camera", kind="ext", sub="(external system)", name_size=15)
    sc = node3d(svg, 20, 720, 230, 110, None, "Electronic scale", kind="ext", sub="(external system)", name_size=15)
    wa = node3d(svg, 20, 920, 230, 110, None, "WhatsApp provider", kind="ext", sub="(external system)",
                name_size=15)
    tr, rc, mb, nt = (boxes[n] for n in LEFT)
    comm(svg, [(cam.x + cam.w, 410), (tr.x, 410)], "video", at=(300, 404))
    comm(svg, [(cam.x + cam.w, 455), (330, 455), (330, 575), (rc.x, 575)], "video", at=(300, 520))
    comm(svg, [(sc.x + sc.w, 775), (mb.x, 775)], "USB serial", at=(305, 769))
    comm(svg, [(wa.x + wa.w, 975), (nt.x, 975)], "HTTPS", at=(305, 969))

    # GitHub and AWS
    gh = node3d(svg, 2330, 40, 400, 170, None, "GitHub", kind="ext",
                sub=["Actions: foundation CI, deploy-ec2", "GHCR: ghcr.io/mahmud-8/gymarena-*", "(external system)"],
                name_size=16)
    ec2 = node3d(svg, 2330, 420, 400, 560, "device", "AWS EC2 Server", sub="Ubuntu 24.04", name_size=17)
    dk = node3d(svg, 2350, 530, 350, 430, "executionEnvironment", "Docker Engine + Compose", kind="env",
                name_size=15)
    artifact(svg, 2364, 610, 322, "compose.yaml + compose.ec2.yaml")
    artifact(svg, 2364, 665, 322, "gymarena-<service>:sha-<commit>")
    artifact(svg, 2364, 720, 322, "postgres:16-bookworm")
    dnote(svg, 2364, 780, ["8 service containers + 8 databases", "ports 8101-8108", "{environment = production}"],
          size=12)
    comm(svg, [(2440, gh.y + gh.h + 14), (2440, ec2.y)], "SSH/SCP", at=(2440, 330))
    comm(svg, [(2640, gh.y + gh.h + 14), (2640, ec2.y)], "HTTPS pull", at=(2640, 330))
    dnote(svg, 2330, 1040, ["Deploy runs after CI on main", "and waits for manual approval", "of environment production"],
          size=12)
    label(svg, 1140, 214, "images: ghcr.io/mahmud-8/gymarena-<service>:1.0.0 (loaded with minikube image load)",
          size=12, fill=GREY, bg=False)
    return svg.save(os.path.join(OUT, "deployment"))


if __name__ == "__main__":
    print(main())
