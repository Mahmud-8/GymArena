"""Activity diagram for the main GymArena business flow (PM3).

Local 1v1 challenge: kiosk check-in, session set-up, parallel repetition counting,
tracking-loss recovery, finalisation and scoring. Swimlanes are the actors and the
subsystems that perform each step (notation of the activity-diagram lab).
"""
import os

from c4svg import (SVG, action, bar, diamond, end_node, flow, object_node, start_node)

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "png")

TOP = 70
LANES = [("Member", 170), ("Face Recognition Management", 170), ("Trainer", 170),
         ("Session Management", 250), ("Exercise Tracking Management", 170), ("Score Management", 170)]
W = 3000
LABEL_W = 58


def lanes(svg):
    y = TOP
    ys = {}
    for name, h in LANES:
        svg.rect(40, y, W - 70, h, fill="none", stroke="#1E1E1E", sw=1.4)
        svg.rect(40, y, LABEL_W, h, fill="#E5F0DA", stroke="#1E1E1E", sw=1.4)
        words = name.split()
        lines = [name] if len(words) < 3 else [" ".join(words[:-1]), words[-1]]
        for i, line in enumerate(lines):
            cx = 40 + LABEL_W / 2 + 5 + (i - (len(lines) - 1) / 2) * 17
            cy = y + h / 2
            svg.items.append(f'<text x="{cx:.1f}" y="{cy:.1f}" font-family="Arial, Helvetica, sans-serif" '
                             f'font-size="14" text-anchor="middle" fill="#1E1E1E" '
                             f'transform="rotate(-90 {cx:.1f} {cy:.1f})">{line}</text>')
        ys[name] = (y, h)
        y += h
    return ys, y


def main():
    total_h = TOP + sum(h for _, h in LANES) + 30
    svg = SVG(W, total_h)
    svg.text(W / 2, 40, "Local 1v1 Challenge - Check-in to Leaderboard Update (Activity Diagram)", size=18,
             anchor="middle", bold=True)
    ys, _ = lanes(svg)

    def c(name):
        y, h = ys[name]
        return y + h / 2

    MEM, REC, TRN, TRK, SCO = (c("Member"), c("Face Recognition Management"), c("Trainer"),
                               c("Exercise Tracking Management"), c("Score Management"))
    s_top = ys["Session Management"][0]
    S_LOOP, S_MAIN = s_top + 62, s_top + 170

    # check-in
    start_node(svg, 140, MEM)
    a1 = action(svg, 290, MEM, "Stand in front of\nkiosk camera")
    flow(svg, [(151, MEM), (a1.x, MEM)])
    a2 = action(svg, 470, REC, "Suggest identity\nfrom face")
    flow(svg, [(a1.x + a1.w, MEM), (470, MEM), (470, a2.y)])
    d1 = diamond(svg, 640, REC)
    flow(svg, [(a2.x + a2.w, REC), (d1.x, REC)])
    a3 = action(svg, 640, MEM, "Enter member code")
    flow(svg, [(640, d1.y), (640, a3.y + a3.h)], "[no match]", at=(650, d1.y - 30))
    m1 = diamond(svg, 820, REC)
    flow(svg, [(d1.x + d1.w, REC), (m1.x, REC)], "[match found]", at=(672, REC + 26))
    flow(svg, [(a3.x + a3.w, MEM), (820, MEM), (820, m1.y)])
    a4 = action(svg, 990, MEM, "Confirm identity\non the kiosk")
    flow(svg, [(m1.x + m1.w, REC), (990, REC), (990, a4.y + a4.h)])

    # session set-up
    a5 = action(svg, 1160, S_MAIN, "Create local 1v1 session\nwith rule snapshot")
    flow(svg, [(a4.x + a4.w, MEM), (1160, MEM), (1160, a5.y)])
    a6 = action(svg, 1360, TRN, "Confirm participant\npositions")
    flow(svg, [(a5.x + a5.w, S_MAIN), (1360, S_MAIN), (1360, a6.y + a6.h)])
    a7 = action(svg, 1500, S_MAIN, "Start session\ntimer")
    flow(svg, [(a6.x + a6.w, TRN), (1500, TRN), (1500, a7.y)])
    m2 = diamond(svg, 1640, S_MAIN)
    flow(svg, [(a7.x + a7.w, S_MAIN), (m2.x, S_MAIN)])

    # parallel counting
    bar(svg, 1720, TRK, 130)
    flow(svg, [(1640, m2.y + m2.h), (1640, TRK), (1716, TRK)])
    up, dn = TRK - 40, TRK + 40
    l1 = action(svg, 1880, up, "Count LEFT member repetitions", size=13)
    l2 = action(svg, 1880, dn, "Count RIGHT member repetitions", size=13)
    flow(svg, [(1724, up), (l1.x, up)])
    flow(svg, [(1724, dn), (l2.x, dn)])
    bar(svg, 2060, TRK, 130)
    flow(svg, [(l1.x + l1.w, up), (2056, up)])
    flow(svg, [(l2.x + l2.w, dn), (2056, dn)])

    # interruption handling
    d2 = diamond(svg, 2160, S_MAIN)
    flow(svg, [(2064, TRK), (2160, TRK), (2160, d2.y + d2.h)])
    a8 = action(svg, 2160, S_LOOP, "Pause session\nand counting")
    flow(svg, [(2160, d2.y), (2160, a8.y + a8.h)], "[tracking lost]", at=(2170, d2.y - 22))
    a9 = action(svg, 1900, TRN, "Confirm member\nassignments")
    flow(svg, [(a8.x, S_LOOP), (1900, S_LOOP), (1900, a9.y + a9.h)])
    flow(svg, [(a9.x, TRN), (1640, TRN), (1640, m2.y)])

    # finalisation and scoring
    a10 = action(svg, 2360, S_MAIN, "Finalize session\noutcome")
    flow(svg, [(d2.x + d2.w, S_MAIN), (a10.x, S_MAIN)], "[timer ended]", at=(2190, S_MAIN + 28))
    o1 = object_node(svg, 2360, SCO, "SessionOutcome", "FINALIZED")
    flow(svg, [(2360, a10.y + a10.h), (2360, o1.y)])
    a11 = action(svg, 2590, SCO, "Award points to\nwinner and members")
    flow(svg, [(o1.x + o1.w, SCO), (a11.x, SCO)])
    a12 = action(svg, 2800, SCO, "Update\nleaderboard")
    flow(svg, [(a11.x + a11.w, SCO), (a12.x, SCO)])
    end_node(svg, 2920, SCO)
    flow(svg, [(a12.x + a12.w, SCO), (2905, SCO)])
    return svg.save(os.path.join(OUT, "activity_challenge_flow"))


if __name__ == "__main__":
    print(main())
