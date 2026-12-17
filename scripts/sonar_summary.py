"""Print the SonarQube quality-gate result of each project as a markdown table row.

Usage: python3 scripts/sonar_summary.py <server-url> <admin-password> <project-key>...
"""
import base64
import json
import sys
import urllib.request

METRICS = ["alert_status", "bugs", "vulnerabilities", "code_smells", "coverage",
           "duplicated_lines_density", "ncloc", "tests"]
SUFFIX = {"coverage": "%", "duplicated_lines_density": "%"}


def measures(url, password, project):
    request = urllib.request.Request(
        f"{url}/api/measures/component?component={project}&metricKeys={','.join(METRICS)}")
    request.add_header("Authorization", "Basic " + base64.b64encode(f"admin:{password}".encode()).decode())
    with urllib.request.urlopen(request, timeout=30) as response:
        found = json.load(response)["component"]["measures"]
    return {m["metric"]: m.get("value", "-") for m in found}


def main(url, password, *projects):
    print("### SonarQube quality gate\n")
    print("| Project | Gate | Bugs | Vulnerabilities | Code smells | Coverage | Duplication | Lines | Tests |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for project in projects:
        values = measures(url, password, project)
        cells = [values[m] + SUFFIX.get(m, "") if m in values else "-" for m in METRICS]
        print(f"| {project} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main(*sys.argv[1:])
