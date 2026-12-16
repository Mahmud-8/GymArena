"""Level 2 component diagrams for the eight GymArena containers (updated for PM3).

Same five-part structure as PM1 (API, two domain components, gateway or adapter,
repository) with the PM3 changes:
* domain components carry the class names implemented in domain-java;
* every container now has the Health and Metrics component from
  packages/runtime/gymarena_runtime, used by the kubelet probes and Prometheus;
* the database is the service-owned PostgreSQL database in the postgres StatefulSet.
"""
import os

from c4svg import (SVG, assembly, database, element, frame, heading, lollipop, port)

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "png")
os.makedirs(OUT, exist_ok=True)

SERVICES = [
    {
        "file": "comp_exercise_tracking", "title": "Exercise Tracking Management", "iface": "IExerciseTracking",
        "folder": "exercise-tracking-service", "db": "gymarena_tracking", "dbi": "ITrackingDB",
        "api": "Tracking API",
        "d1": ("Exercise Tracker", ["ExerciseTracker, RepetitionCounter", "SquatCycle / JumpingJackCycle"]),
        "d2": ("Reliability Monitor", ["ReliabilityMonitor"]),
        "gw": ("Pose Frame Adapter", ["PoseFrame", "ISessionNotifier"]),
        "repo": ("Tracking Repository", ["IRepetitionSink"]),
        "api_d1": "IRepetitionCounting", "api_d2": "ITrackingReliability", "d2_d1": "IReliability",
        "d1_gw": "IPoseFrames", "d1_repo": "IRepetitionSink", "d2_repo": "ITrackingDiagnostics",
        "ext": [("external", "Camera", "ICameraFeed")],
    },
    {
        "file": "comp_membership", "title": "Membership Management", "iface": "IMembership",
        "folder": "membership-service", "db": "gymarena_membership", "dbi": "IMembershipDB",
        "api": "Membership API",
        "d1": ("Renewal Processor", ["RenewalProcessor", "Membership, RenewalRecord"]),
        "d2": ("Renewal Feed", ["IRenewalFeed", "RenewalChanged outbox"]),
        "gw": ("Member Lookup Client", ["IMemberLookup"]),
        "repo": ("Membership Repository", ["IMembershipStore"]),
        "api_d1": "IRenewals", "api_d2": "IRenewalChanges", "d2_d1": "IRenewalFeed",
        "d1_gw": "IMemberLookup", "d1_repo": "IMembershipStore", "d2_repo": "IRenewalOutbox",
        "ext": [("service", "Member\nManagement", "IMemberProfile")],
    },
    {
        "file": "comp_session", "title": "Session Management", "iface": "ISessionControl",
        "folder": "session-service", "db": "gymarena_session", "dbi": "ISessionDB",
        "api": "Session API",
        "d1": ("Session Lifecycle", ["SessionLifecycle", "ChallengeSession, RuleSnapshot"]),
        "d2": ("Recovery Policy", ["RecoveryPolicy"]),
        "gw": ("Session Gateway", ["ITrackingControl", "clients for 4 required contracts"]),
        "repo": ("Session Repository", ["ISessionStore"]),
        "api_d1": "ISessionLifecycle", "api_d2": "IRecoveryPolicy", "d2_d1": "IRecoveryPolicy",
        "d1_gw": "ISessionDependencies", "d1_repo": "ISessionStore",
        "ext": [("service", "Member\nManagement", "IMemberProfile"),
                ("service", "Face Recognition\nManagement", "IRecognition"),
                ("service", "Exercise Tracking\nManagement", "IExerciseTracking"),
                ("service", "Challenge\nManagement", "IChallenge")],
    },
    {
        "file": "comp_notification", "title": "Notification Management", "iface": "INotifications",
        "folder": "notification-service", "db": "gymarena_notification", "dbi": "INotificationDB",
        "api": "Notification API",
        "d1": ("Reminder Scheduler", ["ReminderScheduler", "ReminderJob, ReminderKey"]),
        "d2": ("Delivery Processor", ["DeliveryProcessor", "MessageRecord"]),
        "gw": ("Messaging Gateway", ["IMembershipCurrent, IMessageSender", "IDeliveryStatusReader"]),
        "repo": ("Reminder Repository", ["IReminderStore"]),
        "api_d1": "IReminders", "api_d2": "IDeliveries",
        "d1_gw": "IRenewalFeedReader", "d2_gw": "IDeliveryPorts", "d1_repo": "IReminderStore",
        "d2_repo": "IReminderStore",
        "ext": [("service", "Membership\nManagement", "IMembership"),
                ("service", "Score\nManagement", "IScoring"),
                ("external", "WhatsApp\nprovider", "IWhatsAppGateway")],
    },
    {
        "file": "comp_member", "title": "Member Management", "iface": "IMemberProfile",
        "folder": "member-service", "db": "gymarena_member", "dbi": "IMemberDB",
        "api": "Member API",
        "d1": ("Profile Manager", ["MemberProfile", "registration feed outbox"]),
        "d2": ("Measurement Service", ["MeasurementService", "ScaleReading, WeightReading"]),
        "gw": ("Scale Adapter", ["IScaleSource"]),
        "repo": ("Member Repository", ["IMemberStore, IMeasurementStore"]),
        "api_d1": "IRegistration", "api_d2": "IMeasurements",
        "d2_gw": "IScaleSource", "d1_repo": "IMemberStore", "d2_repo": "IMeasurementStore",
        "ext": [("external", "Electronic\nscale", "IScaleInput")],
    },
    {
        "file": "comp_recognition", "title": "Face Recognition Management", "iface": "IRecognition",
        "folder": "recognition-service", "db": "gymarena_recognition", "dbi": "IRecognitionDB",
        "api": "Recognition API",
        "d1": ("Enrollment Service", ["EnrollmentService", "FaceEnrollment"]),
        "d2": ("Identity Resolver", ["IdentityResolver", "FaceMatch, Identification"]),
        "gw": ("Recognition Gateway", ["ICameraFrames, IFaceMatcher", "IMemberAccess"]),
        "repo": ("Recognition Repository", ["IRecognitionStore"]),
        "api_d1": "IEnrollment", "api_d2": "IIdentification",
        "d1_gw": "IEnrollmentPorts", "d2_gw": "IResolverPorts", "d1_repo": "IRecognitionStore",
        "ext": [("service", "Member\nManagement", "IMemberProfile"),
                ("external", "Camera", "ICameraFeed")],
    },
    {
        "file": "comp_challenge", "title": "Challenge Management", "iface": "IChallenge",
        "folder": "challenge-service", "db": "gymarena_challenge", "dbi": "IChallengeDB",
        "api": "Challenge API",
        "d1": ("Challenge Planner", ["ChallengePlanner", "ChallengeRuleVersion, WinnerRule"]),
        "d2": ("Assessment Manager", ["assessments, level_approvals"]),
        "gw": ("Challenge Gateway", ["IMemberLookup", "IScoring client"]),
        "repo": ("Challenge Repository", ["IChallengeStore"]),
        "api_d1": "IChallengePlanning", "api_d2": "IAssessments", "d2_d1": "IApprovedLevels",
        "d1_gw": "IPlanningPorts", "d1_repo": "IChallengeStore", "d2_repo": "IAssessmentStore",
        "ext": [("service", "Member\nManagement", "IMemberProfile"),
                ("service", "Score\nManagement", "IScoring")],
    },
    {
        "file": "comp_scoring", "title": "Score Management", "iface": "IScoring",
        "folder": "scoring-service", "db": "gymarena_scoring", "dbi": "IScoringDB",
        "api": "Scoring API",
        "d1": ("Outcome Scoring Processor", ["OutcomeScoringProcessor", "PointRule, WinnerRule"]),
        "d2": ("Leaderboard Manager", ["LeaderboardManager", "LeaderboardEntry"]),
        "gw": ("Scoring Gateway", ["ISessionOutcomeReader", "registration feed reader"]),
        "repo": ("Scoring Repository", ["IScoringStore"]),
        "api_d1": "IOutcomeScoring", "api_d2": "ILeaderboard",
        "d1_gw": "ISessionOutcomeReader", "d2_gw": "IRegistrationFeed", "d1_repo": "IScoringStore",
        "d2_repo": "IScoringStore",
        "ext": [("service", "Session\nManagement", "ISessionControl"),
                ("service", "Member\nManagement", "IMemberProfile")],
    },
]

W, H = 1820, 1215
DX = 90  # room on the left for the required interfaces
X0, X1, Y0, Y1 = 360, 1610, 200, 985
CX = 985


def draw(s):
    svg = SVG(W, H)
    heading(svg, s["title"], "Level 2 component diagram (updated for PM3)")
    svg.items.append(f'<g transform="translate({DX},0)">')
    frame(svg, X0, Y0, X1 - X0, Y1 - Y0, "container", f'{s["title"]}  ({s["folder"]})')

    api = element(svg, CX - 190, 250, 380, 120, s["api"], "component",
                  ["api/routes.py (FastAPI)"], icon=True)
    health = element(svg, 1330, 250, 260, 120, "Health and Metrics", "component",
                     ["gymarena_runtime", "/health/*  /metrics"], icon=True, name_size=17)
    d1 = element(svg, 420, 470, 400, 120, s["d1"][0], "component", s["d1"][1], icon=True)
    d2 = element(svg, 1150, 470, 400, 120, s["d2"][0], "component", s["d2"][1], icon=True)
    gw = element(svg, 420, 720, 400, 120, s["gw"][0], "component", s["gw"][1], icon=True)
    repo = element(svg, 1150, 720, 400, 120, s["repo"][0], "component", s["repo"][1], icon=True)

    # provided interface of the container
    svg.line(CX, api.y, CX, Y0, stroke="#2E5378", sw=1.5)
    port(svg, CX, api.y)
    lollipop(svg, (CX, Y0), (CX, 132), s["iface"])

    # health / metrics consumers above the frame
    prom = element(svg, 1250, 30, 210, 84, "Prometheus", "service", ["namespace monitoring"], name_size=16)
    kube = element(svg, 1490, 30, 220, 84, "kubelet", "node", ["readiness / liveness"], name_size=16)
    for x, box, name in ((1385, prom, "IMetrics"), (1535, kube, "IHealth")):
        assembly(svg, [(x, health.y), (x, box.y + box.h)], name, at=0.7, name_off=(16, 5), name_anchor="start")
        port(svg, x, Y0)

    # API -> domain components (provider listed first)
    d1c, d2c = d1.cx, d2.cx
    assembly(svg, [(d1c, d1.y), (d1c, 420), (CX - 110, 420), (CX - 110, api.y + api.h)], s["api_d1"], seg=1)
    assembly(svg, [(d2c, d2.y), (d2c, 420), (CX + 110, 420), (CX + 110, api.y + api.h)], s["api_d2"], seg=1)
    if s.get("d2_d1"):
        assembly(svg, [(d2.x, 530), (d1.x + d1.w, 530)], s["d2_d1"])

    # domain -> gateway / repository
    if s.get("d1_gw"):
        assembly(svg, [(560, gw.y), (560, d1.y + d1.h)], s["d1_gw"], name_off=(-16, 5), name_anchor="end")
    if s.get("d2_repo"):
        assembly(svg, [(1410, repo.y), (1410, d2.y + d2.h)], s["d2_repo"], name_off=(16, 5), name_anchor="start")
    if s.get("d1_repo"):
        assembly(svg, [(repo.x, 800), (950, 800), (950, 650), (720, 650), (720, d1.y + d1.h)],
                 s["d1_repo"], seg=0, name_off=(0, -18))
    if s.get("d2_gw"):
        assembly(svg, [(gw.x + gw.w, 760), (900, 760), (900, 625), (1250, 625), (1250, d2.y + d2.h)],
                 s["d2_gw"], seg=2, at=0.6)

    # repository -> service-owned database
    db = database(svg, repo.cx, 1040, 330, 120, s["db"], details=["PostgreSQL 16, StatefulSet postgres"])
    assembly(svg, [(repo.cx, db.y), (repo.cx, repo.y + repo.h)], s["dbi"], at=0.14, name_off=(18, 5),
             name_anchor="start")
    port(svg, repo.cx, Y1)

    svg.items.append("</g>")

    # required interfaces -> other containers / external systems on the left
    gx = gw.x + DX
    ext = s["ext"]
    n = len(ext)
    mid = (n - 1) / 2
    for i, (kind, name, iface) in enumerate(ext):
        yc = 780 + (i - mid) * 125
        yg = gw.y + gw.h * (i + 1) / (n + 1)
        box = element(svg, 24, yc - 47, 215, 94, name, kind, name_size=16)
        xb = 300 + 60 * abs(i - mid)
        if abs(yc - yg) < 1:
            pts = [(box.x + box.w, yc), (gx, yg)]
            assembly(svg, pts, iface, at=0.32)
        else:
            pts = [(box.x + box.w, yc), (xb, yc), (xb, yg), (gx, yg)]
            assembly(svg, pts, iface, seg=0, at=0.5)
        port(svg, X0 + DX, yg)
    return svg.save(os.path.join(OUT, s["file"]))


if __name__ == "__main__":
    for s in SERVICES:
        print(draw(s))
