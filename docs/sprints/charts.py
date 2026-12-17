"""Draw the README sprint charts from the Jira snapshot in jira.json.

Usage: python docs/sprints/charts.py   (needs matplotlib)
jira.json holds, per sprint, the scope and done changes Jira records in its scope-change burndown report
([time ms, scope change SP, done change SP]) and the committed and completed values of the velocity report.
Refresh jira.json from Jira and rerun after each sprint closes.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parent
DATA = json.loads((HERE / "jira.json").read_text(encoding="utf-8"))
# Jira's greenhopper reports store Cairo wall-clock time as UTC milliseconds, so they are read as UTC.
CAIRO_WALL_CLOCK = timezone.utc
BLUE, ORANGE, GUIDE, TEXT, MUTED, GRID = "#257de0", "#f47230", "#9c9c9c", "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 9, "axes.edgecolor": "#bbbbbb",
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED})


def when(ms):
    return datetime.fromtimestamp(ms / 1000, CAIRO_WALL_CLOCK)


def tidy(ax):
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)


def burndown(ax, sprint):
    start, end = when(sprint["start"]), when(sprint["end"])
    ax.plot([start, end], [sprint["initial"], 0], color=GUIDE, lw=1.6, ls=(0, (5, 3)), label="Guideline")
    top = sprint["initial"]
    if sprint["state"] != "future":
        scope, done = sprint["initial"], 0
        xs, remaining, scopes = [start], [scope], [scope]
        for ms, d_scope, d_done in sorted(sprint["events"]):
            scope += d_scope
            done += d_done
            xs.append(when(ms))
            remaining.append(scope - done)
            scopes.append(scope)
        xs.append(when(sprint.get("complete") or DATA["now"]))
        remaining.append(remaining[-1])
        scopes.append(scopes[-1])
        ax.step(xs, remaining, where="post", color=BLUE, lw=2, label="Remaining SP")
        if len(set(scopes)) > 1:
            ax.step(xs, scopes, where="post", color=ORANGE, lw=1.2, ls=(0, (2, 2)), label="Scope SP")
        ax.annotate(f"{remaining[-1]} SP", (xs[-1], remaining[-1]), textcoords="offset points", xytext=(4, 4),
                    fontsize=8, color=TEXT)
        top = max(scopes)
        state = "closed " + when(sprint["complete"]).strftime("%d %b") if sprint.get("complete") else \
            "active on " + DATA["snapshot"].rsplit(" ", 1)[0]
    else:
        state = "planned"
    ax.set_ylim(0, top * 1.15)
    ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=5))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    ax.set_title(f"{sprint['name']} ({start:%d %b} to {end:%d %b}, {state})", loc="left", fontsize=9.5,
                 color=TEXT, fontweight="bold")
    ax.set_ylabel("Story points")
    tidy(ax)


def burndowns():
    fig, axes = plt.subplots(2, 3, figsize=(12, 6.2), dpi=160)
    for ax, sprint in zip(axes.flat, DATA["sprints"]):
        burndown(ax, sprint)
    handles, labels = axes.flat[1].get_legend_handles_labels()
    summary = axes.flat[5]
    summary.axis("off")
    summary.legend(handles, labels, loc="upper left", frameon=False, fontsize=9)
    summary.text(0, 0.45, f"Source: Jira board GYM\nSnapshot: {DATA['snapshot']}\n\nSteps show the day each story\n"
                          "entered the sprint or reached Done.", fontsize=9, color=MUTED, va="top")
    fig.tight_layout()
    fig.savefig(HERE / "burndown.png", facecolor="white")
    plt.close(fig)


def velocity():
    rows = DATA["velocity"]
    fig, ax = plt.subplots(figsize=(8, 3.6), dpi=160)
    x = range(len(rows))
    width = 0.38
    ax.bar([i - width / 2 for i in x], [r["committed"] for r in rows], width, color=GUIDE, label="Committed")
    bars = ax.bar([i + width / 2 for i in x], [r["completed"] for r in rows], width, color=BLUE, label="Completed")
    for i, r in enumerate(rows):
        ax.text(i - width / 2, r["committed"] + 1.5, str(r["committed"]), ha="center", fontsize=8.5, color=TEXT)
        ax.text(i + width / 2, r["completed"] + 1.5, str(r["completed"]) + ("*" if r.get("open") else ""),
                ha="center", fontsize=8.5, color=TEXT)
        if r.get("open"):
            bars[i].set_hatch("////")
            bars[i].set_edgecolor("white")
    closed = [r["completed"] for r in rows if not r.get("open")]
    if closed:
        average = sum(closed) / len(closed)
        ax.axhline(average, color=ORANGE, lw=1.2, ls=(0, (4, 3)),
                   label=f"Average completed, closed sprints ({average:.1f} SP)")
    ax.set_xticks(list(x), [r["sprint"] for r in rows])
    ax.set_ylabel("Story points")
    ax.set_ylim(0, max(max(r["committed"], r["completed"]) for r in rows) * 1.25)
    note = " (* sprint still open)" if any(r.get("open") for r in rows) else ""
    ax.set_title(f"Velocity: committed vs completed{note}", loc="left", fontsize=10, fontweight="bold", color=TEXT)
    ax.legend(frameon=False, fontsize=8.5, loc="upper left")
    tidy(ax)
    fig.tight_layout()
    fig.savefig(HERE / "velocity.png", facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    burndowns()
    velocity()
