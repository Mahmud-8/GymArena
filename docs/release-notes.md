# GymArena v1.0.0

Final delivery of the CSE454 Advanced Software Engineering project (Alamein International University).

## What is in this release

Eight FastAPI services, each with its own PostgreSQL database, behind the interfaces of the design:

| Service | What works |
| --- | --- |
| exercise-tracking-service | Squat and jumping-jack counting from pose frames, movement cues, joint pause when tracking is lost, partial repetitions discarded |
| membership-service | Memberships with WhatsApp numbers, idempotent renewals, ordered renewal feed |
| session-service | Solo and 1v1 sessions with a fixed rule copy, one common timer, start only when tracked, joint pause and confirmed resume, explicit final status sent to scoring once, recovery after a restart |
| notification-service | Reminders 7, 3 and 1 days before expiry, cancelled after a renewal, follow-up from approved activity |
| member-service | Kiosk registration with a private member code, profile correction, confirmed scale readings with a private weight history |
| recognition-service | Optional face enrollment with an encrypted reference, identification suggestions, withdrawal of agreement |
| challenge-service | Trainer assessments, approved rule versions, adaptation within one level |
| scoring-service | Once-only scoring, 1v1 winners, approved summary and history, comparable rankings, live shared board, manager participation overview |

## Quality

- 243 Python unit and contract tests and 193 Java domain tests.
- 10 smoke suites (162 checks) run against the real images in every pipeline run.
- SonarQube quality gate before any image is published; images published to GHCR as `sha-<commit>`.
- Deployment to AWS EC2 after a manual approval in the `production` environment.

## Run it

- Docker Compose: `docker compose up -d --build --wait`, then the pages in the README.
- Kubernetes (Minikube): `python scripts/k8s_local.py build` and `python scripts/k8s_local.py up`.

## Project management

Five sprints in Jira (project GYM, board 3), all closed; 217 story points done. Burndown and velocity charts are in `docs/sprints`.

## Limits of the prototype

The camera pose frames and the scale are simulated through the same interfaces a real device would use. WhatsApp sending goes through a logging adapter that keeps the Cloud API contract.
