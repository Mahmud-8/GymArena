"""Generate the Grafana dashboard k8s/monitoring/dashboards/gymarena-services.json (PM3).

    python scripts/gen_dashboard.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "k8s/monitoring/dashboards/gymarena-services.json"
DS = {"type": "prometheus", "uid": "prometheus"}
APP = 'job="gymarena-services"'
CONTAINERS = 'namespace="gymarena", container!="", container!="POD"'

_next_id = iter(range(1, 100))


def target(expr, legend="", instant=False, fmt=None):
    t = {"datasource": DS, "expr": expr, "legendFormat": legend, "refId": "ABCDEFGH"[0]}
    if instant:
        t["instant"], t["range"] = True, False
    if fmt:
        t["format"] = fmt
    return t


def panel(kind, title, grid, targets, unit=None, description="", **extra):
    for i, t in enumerate(targets):
        t["refId"] = "ABCDEFGH"[i]
    p = {"id": next(_next_id), "type": kind, "title": title, "description": description,
         "datasource": DS, "gridPos": dict(zip("xywh", grid)), "targets": targets,
         "fieldConfig": {"defaults": {}, "overrides": []}, "options": {}}
    if unit:
        p["fieldConfig"]["defaults"]["unit"] = unit
    if kind == "timeseries":
        p["fieldConfig"]["defaults"]["custom"] = {"lineWidth": 2, "fillOpacity": 10, "showPoints": "never"}
        p["options"] = {"legend": {"displayMode": "table", "placement": "right", "calcs": ["lastNotNull"]},
                        "tooltip": {"mode": "multi", "sort": "desc"}}
    p.update(extra)
    return p


def thresholds(*steps):
    return {"mode": "absolute", "steps": [{"color": c, "value": v} for v, c in steps]}


def stat(title, grid, expr, steps, description="", unit=None):
    p = panel("stat", title, grid, [target(expr, instant=True)], unit, description)
    p["fieldConfig"]["defaults"]["thresholds"] = thresholds(*steps)
    p["options"] = {"colorMode": "background", "graphMode": "none", "reduceOptions": {"calcs": ["lastNotNull"]},
                    "textMode": "value"}
    return p


panels = [
    {"id": next(_next_id), "type": "row", "title": "Availability", "gridPos": {"x": 0, "y": 0, "w": 24, "h": 1},
     "collapsed": False, "panels": []},
    stat("Services with a running pod", (0, 1, 6, 4), f'count(count by (service) (up{{{APP}}} == 1))',
         [(None, "red"), (7, "orange"), (8, "green")], "Out of the 8 GymArena microservices"),
    stat("Pods answering /metrics", (6, 1, 6, 4), f'sum(up{{{APP}}})', [(None, "red"), (1, "green")]),
    stat("Databases ready", (12, 1, 6, 4), "count(max by (service) (gymarena_database_ready) == 1)",
         [(None, "red"), (7, "orange"), (8, "green")], "Readiness check of each service's own PostgreSQL database"),
    stat("Firing alerts", (18, 1, 6, 4), 'count(ALERTS{alertstate="firing"}) or vector(0)',
         [(None, "green"), (1, "red")], "Prometheus alerts currently firing (e.g. GymArenaServiceDown)"),
]

up = panel("stat", "Service status", (0, 5, 24, 4),
           [target(f'max by (service) (up{{{APP}}}) or on(service) (0 * max by (service) (max_over_time(up{{{APP}}}[6h])))',
                   "{{service}}", instant=True)])
up["fieldConfig"]["defaults"].update({
    "thresholds": thresholds((None, "red"), (1, "green")),
    "mappings": [{"type": "value", "options": {"0": {"text": "DOWN", "color": "red"},
                                               "1": {"text": "UP", "color": "green"}}}]})
up["options"] = {"colorMode": "background", "graphMode": "none", "textMode": "value_and_name",
                 "orientation": "vertical", "reduceOptions": {"calcs": ["lastNotNull"]}}
panels.append(up)

panels += [
    panel("timeseries", "Running replicas per service (scaling)", (0, 9, 12, 8),
          [target(f'count by (service) (up{{{APP}}} == 1)', "{{service}}")], "short",
          "Number of pods of each Deployment that Prometheus can scrape. Changes when a Deployment is scaled."),
    panel("timeseries", "Running image version (rolling update / rollback)", (12, 9, 12, 8),
          [target("count by (service, version) (gymarena_build_info)", "{{service}} v{{version}}")], "short",
          "Pods per image version. A rolling update shows the new version rising while the old one falls."),
    {"id": next(_next_id), "type": "row", "title": "Application metrics", "collapsed": False, "panels": [],
     "gridPos": {"x": 0, "y": 17, "w": 24, "h": 1}},
    panel("timeseries", "Request rate by service", (0, 18, 12, 8),
          [target("sum by (service) (rate(gymarena_http_requests_total[2m]))", "{{service}}")], "reqps"),
    panel("timeseries", "p95 latency by service", (12, 18, 12, 8),
          [target("histogram_quantile(0.95, sum by (service, le) "
                  "(rate(gymarena_http_request_duration_seconds_bucket[5m])))", "{{service}}")], "s"),
    panel("timeseries", "HTTP responses by status code", (0, 26, 12, 8),
          [target("sum by (status) (rate(gymarena_http_requests_total[2m]))", "{{status}}")], "reqps",
          "503 means a service is up but its own database is not ready."),
    panel("timeseries", "Database readiness", (12, 26, 12, 8),
          [target("max by (service) (gymarena_database_ready)", "{{service}}")], "short"),
    {"id": next(_next_id), "type": "row", "title": "Container metrics (cAdvisor)", "collapsed": False,
     "panels": [], "gridPos": {"x": 0, "y": 34, "w": 24, "h": 1}},
    panel("timeseries", "Container CPU by pod", (0, 35, 12, 8),
          [target(f"sum by (pod) (rate(container_cpu_usage_seconds_total{{{CONTAINERS}}}[2m]))", "{{pod}}")],
          "cores"),
    panel("timeseries", "Container memory (working set) by pod", (12, 35, 12, 8),
          [target(f"sum by (pod) (container_memory_working_set_bytes{{{CONTAINERS}}})", "{{pod}}")], "bytes"),
]

alerts = panel("table", "Alerts (Prometheus)", (0, 43, 24, 6),
               [target('ALERTS', instant=True, fmt="table")])
alerts["transformations"] = [{"id": "organize", "options": {
    "excludeByName": {"Time": True, "Value": True, "__name__": True},
    "indexByName": {"alertname": 0, "alertstate": 1, "service": 2, "severity": 3}}}]
panels.append(alerts)

dashboard = {
    "uid": "gymarena-services",
    "title": "GymArena Services",
    "tags": ["gymarena", "pm3"],
    "timezone": "browser",
    "schemaVersion": 41,
    "version": 1,
    "refresh": "10s",
    "time": {"from": "now-30m", "to": "now"},
    "panels": panels,
}

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(dashboard, indent=2) + "\n", encoding="utf-8", newline="\n")
print("wrote", OUT.relative_to(ROOT))
