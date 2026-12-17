"""Run GymArena on Minikube (PM3).

    python scripts/k8s_local.py build [--version 1.0.0]   build the 8 images and load them into Minikube
    python scripts/k8s_local.py up                        secrets + config + manifests + monitoring, then wait
    python scripts/k8s_local.py all                       build, then up
    python scripts/k8s_local.py status                    pods, services and rollout history
    python scripts/k8s_local.py grafana-password          print the generated Grafana admin password

Images are tagged with their GHCR names (ghcr.io/mahmud-8/gymarena-<service>:<version>), the same
names as in the manifests and the deployment diagram, so no registry pull is needed on Minikube.
Secrets get random values and are never written to the repository.
"""
import argparse
import base64
import json
import secrets
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICES = json.loads((ROOT / "infra/services.json").read_text(encoding="utf-8"))
REGISTRY = "ghcr.io/mahmud-8"
NS = "gymarena"


def run(*args, input_text=None, env=None, check=True, capture=False):
    print("+", " ".join(args), flush=True)
    result = subprocess.run(args, input=input_text, text=True, env=env, cwd=ROOT,
                            capture_output=capture)
    if check and result.returncode:
        sys.exit(f"command failed ({result.returncode}): {' '.join(args[:4])}\n{result.stderr or ''}")
    return result


def kubectl(*args, **kw):
    return run("kubectl", *args, **kw)


def apply_yaml(text):
    kubectl("apply", "-f", "-", input_text=text)


def build(version):
    """Build on the host Docker engine, then copy each image into Minikube's container runtime."""
    revision = run("git", "rev-parse", "--short", "HEAD", capture=True, check=False).stdout.strip() or "local"
    for s in SERVICES:
        tag = f"{REGISTRY}/gymarena-{s['folder']}:{version}"
        run("docker", "build", "-f", f"services/{s['folder']}/Dockerfile", "-t", tag,
            "--build-arg", f"APP_VERSION={version}", "--build-arg", f"VCS_REF={revision}", ".")
        run("minikube", "image", "load", "--overwrite=true", tag)


def exists(kind, name, namespace):
    return kubectl("get", kind, name, "-n", namespace, check=False, capture=True).returncode == 0


def configmap_from_files(name, namespace, files):
    args = ["create", "configmap", name, "-n", namespace, "--dry-run=client", "-o", "yaml"]
    args += [f"--from-file={key}={path}" for key, path in files.items()]
    apply_yaml(kubectl(*args, capture=True).stdout)


def secret(name, namespace, values):
    """Create the Secret with random values; on an existing one keep every value and add only missing keys."""
    if exists("secret", name, namespace):
        current = json.loads(kubectl("get", "secret", name, "-n", namespace, "-o", "json", capture=True).stdout)
        missing = {k: v for k, v in values.items() if k not in current.get("data", {})}
        if not missing:
            print(f"secret {namespace}/{name} already exists; keeping its values")
            return
        current["data"].update({k: base64.b64encode(v.encode()).decode() for k, v in missing.items()})
        for field in ("resourceVersion", "uid", "creationTimestamp", "managedFields", "annotations"):
            current["metadata"].pop(field, None)
        apply_yaml(json.dumps(current))      # through stdin, so no value appears in the printed command
        print(f"secret {namespace}/{name}: added {', '.join(sorted(missing))}; existing values kept")
        return
    data = {k: base64.b64encode(v.encode()).decode() for k, v in values.items()}
    apply_yaml(json.dumps({"apiVersion": "v1", "kind": "Secret", "type": "Opaque",
                           "metadata": {"name": name, "namespace": namespace}, "data": data}))


def up():
    kubectl("apply", "-f", "k8s/base/00-namespace.yaml")
    kubectl("apply", "-f", "k8s/monitoring/prometheus.yaml")   # creates the monitoring namespace first
    keys = ["admin"] + [s["id"] for s in SERVICES]
    secret("gymarena-db-credentials", NS, {k: secrets.token_urlsafe(24) for k in keys})
    secret("gymarena-member-keys", NS, {k: secrets.token_hex(32) for k in ("session_key", "staff_key", "feed_key")})
    secret("gymarena-recognition-keys", NS, {"reference_key": secrets.token_hex(32)})
    secret("grafana-admin", "monitoring", {"password": secrets.token_urlsafe(16)})
    configmap_from_files("postgres-init", NS, {"10-gymarena.sh": "infra/postgres-init.sh"})
    configmap_from_files("gymarena-schemas", NS, {
        f"{s['id']}.sql": f"services/{s['folder']}/db/001_initial.sql" for s in SERVICES})
    configmap_from_files("prometheus-rules", "monitoring", {"gymarena.yml": "k8s/monitoring/rules/alert-rules.yml"})
    configmap_from_files("grafana-dashboards", "monitoring", {
        "gymarena-services.json": "k8s/monitoring/dashboards/gymarena-services.json"})
    kubectl("apply", "-f", "k8s/base/")
    kubectl("apply", "-f", "k8s/monitoring/")
    kubectl("rollout", "status", "statefulset/postgres", "-n", NS, "--timeout=240s")
    for s in SERVICES:
        kubectl("rollout", "status", f"deployment/{s['folder']}", "-n", NS, "--timeout=240s")
    for d in ["prometheus", "alertmanager", "grafana"]:
        kubectl("rollout", "status", f"deployment/{d}", "-n", "monitoring", "--timeout=240s")
    status()


def status():
    kubectl("get", "deploy,statefulset,svc,configmap,secret", "-n", NS)
    kubectl("get", "pods", "-n", NS, "-o", "wide")
    kubectl("get", "deploy,svc,pods", "-n", "monitoring")


def grafana_password():
    out = kubectl("get", "secret", "grafana-admin", "-n", "monitoring", "-o",
                  "jsonpath={.data.password}", capture=True).stdout
    print(base64.b64decode(out).decode())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["build", "up", "all", "status", "grafana-password"])
    parser.add_argument("--version", default="1.0.0")
    args = parser.parse_args()
    if args.command in ("build", "all"):
        build(args.version)
    if args.command in ("up", "all"):
        up()
    if args.command == "status":
        status()
    if args.command == "grafana-password":
        grafana_password()


if __name__ == "__main__":
    main()
