# GymArena

GymArena is a gym system for camera-based fitness challenges and membership follow-up. Members register at a kiosk with a private member code, can optionally enroll their face, and train squats and jumping jacks in solo or 1v1 challenges. Trainers approve their levels and challenge rules. Each finalized outcome is scored once and feeds a leaderboard. Staff record membership renewals, and WhatsApp reminders and follow-ups are sent from the current expiry and approved activity only.

Alamein International University · CSE454 Advanced Software Engineering

## Project links

| | |
| --- | --- |
| Repository | https://github.com/Mahmud-8/GymArena |
| Release v1.0.0 (source zip) | [v1.0.0](https://github.com/Mahmud-8/GymArena/releases/tag/v1.0.0) · [release notes](docs/release-notes.md) |
| Jira board (project GYM) | https://7udaemad.atlassian.net/jira/software/c/projects/GYM/boards/3/backlog |
| Demo video | [GymArena final demo (Google Drive)](https://drive.google.com/drive/folders/11LqK4k0p81pDelHT_zDQR4rpta1tKM37) |
| CI runs | [Foundation CI and GHCR](https://github.com/Mahmud-8/GymArena/actions/workflows/foundation.yml) · [Deploy to AWS EC2](https://github.com/Mahmud-8/GymArena/actions/workflows/deploy-ec2.yml) |
| Container images | `ghcr.io/mahmud-8/gymarena-<service>` ([GHCR packages](docs/github-delivery.md)) |
| Interface design | [Figma foundations](https://www.figma.com/design/BLI0uf9XDv3LMcz7EUFYSU) · [26-screen prototype](design/index.html) |

## Team and services

| Member | GitHub | Sprint 5 stories |
| --- | --- | --- |
| Mahmoud Emad | [@Mahmud-8](https://github.com/Mahmud-8) | US-02/GYM-38, US-04/GYM-37 |
| Ahmed Ebrahim | [@AhmedEbrahem25](https://github.com/AhmedEbrahem25) | US-14/GYM-24, US-16/GYM-48 |
| Mohamed Soliman | [@xchan404](https://github.com/xchan404) | US-22/GYM-46 |
| Mohamed Hegazy | [@mohamed-hegazy1](https://github.com/mohamed-hegazy1) | US-27/GYM-33, US-30/GYM-43 |

| Service folder | Owner | GitHub | Requirements |
| --- | --- | --- | --- |
| exercise-tracking-service | Mahmoud Emad | [@Mahmud-8](https://github.com/Mahmud-8) | FR-01, FR-02 |
| membership-service | Mahmoud Emad | [@Mahmud-8](https://github.com/Mahmud-8) | FR-03, FR-04 |
| session-service | Ahmed Ebrahim | [@AhmedEbrahem25](https://github.com/AhmedEbrahem25) | FR-05, FR-06 |
| notification-service | Ahmed Ebrahim | [@AhmedEbrahem25](https://github.com/AhmedEbrahem25) | FR-07, FR-08 |
| member-service | Mohamed Soliman | [@xchan404](https://github.com/xchan404) | FR-09, FR-10 |
| recognition-service | Mohamed Soliman | [@xchan404](https://github.com/xchan404) | FR-11, FR-12 |
| challenge-service | Mohamed Hegazy | [@mohamed-hegazy1](https://github.com/mohamed-hegazy1) | FR-13, FR-14 |
| scoring-service | Mohamed Hegazy | [@mohamed-hegazy1](https://github.com/mohamed-hegazy1) | FR-15, FR-16 |

| Service (port) | Interface | What it does now | Try it |
| --- | --- | --- | --- |
| exercise-tracking-service (8101) | `IExerciseTracking` | Counts squats and jumping jacks from pose frames, gives form cues, pauses both counters when tracking is lost and discards partial repetitions. | [Display](http://localhost:8101/display/) |
| membership-service (8102) | `IMembership` | Memberships with E.164 WhatsApp numbers, idempotent renewals and an ordered renewal feed. | [Console](http://localhost:8102/console/) |
| session-service (8103) | `ISessionControl` | Solo and 1v1 attempts with a fixed rule copy, one common active timer, a joint pause and confirmed resume, and an explicit final status sent to Scoring once. | [Session desk](http://localhost:8103/console/) |
| notification-service (8104) | `INotifications` | Reminders 7, 3 and 1 days before expiry; cancels obsolete ones after a renewal and rechecks expiry before sending; follow-up from approved activity. | [Console](http://localhost:8104/console/) |
| member-service (8105) | `IMemberProfile` | Kiosk registration with a private member code, profile correction, the kiosk gateway for face enrollment, and confirmed scale readings with a private weight history. | [Kiosk](http://localhost:8105/kiosk/) |
| recognition-service (8106) | `IRecognition` | Optional face enrollment with an encrypted reference, identification suggestions and withdrawal of agreement. | Kiosk |
| challenge-service (8107) | `IChallenge` | Trainer assessments, trainer-approved rules and adaptation within one level of the approved level. | [Challenge desk](http://localhost:8107/console/) |
| scoring-service (8108) | `IScoring` | Scores each outcome once, decides 1v1 winners, approved summary and history, comparable rankings, a live shared board and the manager participation overview. | [Score console](http://localhost:8108/console/) · [Board](http://localhost:8108/console/board.html) |

Every service also exposes `/health/live`, `/health/ready` (checks its own database), `/metrics` (Prometheus) and `/docs` (OpenAPI). The per-service READMEs under `services/` and the [slice documents](docs/) describe the rules and APIs.

## Architecture

Eight FastAPI services, one per subsystem of the design. Each service owns one PostgreSQL database and logs in with its own credentials. Services call each other only through their HTTP interfaces, never another service's database. Inside a service, the code follows a hexagonal layout: `domain/` (rules, no I/O), `application/` (use cases behind store and client ports), `infrastructure/` (PostgreSQL and HTTP adapters) and `api/` (FastAPI routes). The same rules are modeled in Java in `domain-java/`, with JUnit and Mockito tests.

![Level 1 container diagram](docs/pm3/diagrams/png/container_level1.png)

The diagram shows the provided interfaces (lollipops) and required interfaces (sockets) between the eight service containers, the external camera, scale and WhatsApp provider, and the monitoring stack. Per-service component diagrams are in [docs/pm3/diagrams/png](docs/pm3/diagrams/png); class, sequence, state and collaboration diagrams are in [docs/pm2/diagrams/png](docs/pm2/diagrams/png).

![Deployment diagram](docs/pm3/diagrams/png/deployment.png)

The same images run in three places:
- Docker Compose for development and CI;
- Kubernetes (Minikube) with Prometheus, Alertmanager and Grafana;
- an AWS EC2 host that the deployment workflow updates after a manual approval.

See [the eight-service decision](docs/architecture-decisions/0001-eight-service-runtime.md).

## Technology stack

| Area | Used |
| --- | --- |
| Services | Python 3.12, FastAPI, Pydantic, psycopg 3 (SQL migrations in each service's `db/`, applied at start-up under an advisory lock) |
| Shared runtime | `packages/runtime/gymarena_runtime`: app factory, health and readiness, Prometheus metrics, database settings |
| Database | PostgreSQL 16: one database and login per service, transactional outboxes and feeds between services |
| Kiosk | React 19, TypeScript and Vite, built into the member-service image and served on the same origin |
| Consoles | Static HTML pages served by each service (`/console/`, `/display/`) |
| Domain model | Java 21, Maven, JUnit 5, Mockito, JaCoCo (100% line and branch gate) |
| Tests | pytest with coverage, HTTP smoke suites against the running stack |
| Containers | Docker multi-stage images with non-root users and pinned wheel hashes (`infra/requirements.lock`) |
| Orchestration | Docker Compose; Kubernetes on Minikube (generated manifests, probes, rolling updates) |
| Monitoring | Prometheus, Alertmanager and Grafana (dashboard "GymArena Services", service-down and error-rate alerts) |
| CI/CD | GitHub Actions, SonarQube quality gate, GitHub Container Registry, approval-gated AWS EC2 deployment (Jenkinsfile kept for the domain pipeline) |
| Planning | Jira Scrum board GYM: 5 sprints with story points |

Prototype boundaries:
- The camera input is simulated: pose angles are posted as frames, and the face camera is `SimulatedCamera`.
- WhatsApp sending goes through a logging adapter that keeps the Cloud API contract.
- The scale is simulated: the kiosk posts the fields a connected scale supplies (weight, stable, connected).

The rules, persistence and interfaces around them are the real implementation.

## Folder structure

| Path | Contents |
| --- | --- |
| `services/<service>/` | One folder per service: `api/`, `domain/`, `application/`, `infrastructure/`, `db/`, `web/`, `Dockerfile`, `README.md` |
| `apps/web/` | React kiosk (built into member-service) |
| `apps/api/`, `apps/worker/`, `apps/device-agent/` | Reserved for a gateway, a background worker and local device adapters |
| `packages/runtime/` | Shared FastAPI runtime used by all services |
| `domain-java/` | Java domain model with unit tests and the JaCoCo gate |
| `tests/unit/` | pytest unit, HTTP and SQL-adapter tests (TC IDs per service) and repository contract tests |
| `tests/smoke_*.py` | Smoke suites run against the Compose stack |
| `infra/` | Service inventory (`services.json`), credential bootstrap, dependency lock, database bootstrap |
| `k8s/` | Kubernetes manifests (`base/`) and monitoring (`monitoring/`) |
| `deploy/ec2/` | Compose override and scripts for the EC2 host |
| `scripts/` | Manifest and dashboard generators, Minikube helper, CI image export, SonarQube gate |
| `docs/` | Architecture decisions, slice documents, diagrams, sprint charts and evidence |
| `.github/workflows/` | CI, unit tests, domain tests and EC2 deployment |

## Run locally

### Docker Compose

Requirements: Docker Desktop (or Docker Engine with Compose v2).

```powershell
git clone https://github.com/Mahmud-8/GymArena.git
cd GymArena
docker compose up -d --build --wait
```

- Compose generates random database passwords and service keys into a private volume on first start. No secrets are stored in the repository.
- The services listen on ports 8101 to 8108; the links are in the table above.
- To stop: `docker compose down` (add `--volumes` to delete the data).

Run the checks against the stack:

```powershell
python -m pip install -r infra/requirements.lock -r tests/requirements.txt
python -m pytest --cov=packages/runtime/gymarena_runtime --cov=services
python tests/smoke_foundation.py
python tests/smoke_challenge_scoring.py
```

- The other smoke suites are `smoke_members`, `smoke_tracking`, `smoke_membership`, `smoke_notifications`, `smoke_recognition`, `smoke_scale`, `smoke_sessions` and `smoke_rankings`.
- Java domain tests: `cd domain-java` then `mvn -B verify` (JDK 21).

### Kubernetes (Minikube)

```powershell
minikube start --driver=docker --cpus=4 --memory=5g
python scripts/k8s_local.py build --version 1.0.0
python scripts/k8s_local.py up
python scripts/k8s_local.py status
```

- Grafana: run `kubectl -n monitoring port-forward svc/grafana 3000:3000`, then open http://localhost:3000. The user is `admin`; get the password with `python scripts/k8s_local.py grafana-password`.
- Scaling, rolling updates, rollback and firing the service-down alert are described in [k8s/README.md](k8s/README.md).

## CI/CD pipeline

```mermaid
flowchart LR
  push["Push or pull request"] --> verify["verify<br/>build 8 images<br/>Compose up<br/>10 smoke suites"]
  push --> quality["quality<br/>JUnit + JaCoCo<br/>pytest + coverage<br/>SonarQube quality gate"]
  verify --> publish["publish (main)<br/>push the tested images<br/>to GHCR"]
  quality --> publish
  publish --> approval{"Manual approval<br/>environment production"}
  approval --> deploy["Deploy to AWS EC2<br/>pull images, Compose up<br/>smoke every service"]
```

| Stage | Workflow / job | What happens |
| --- | --- | --- |
| Build and integration | `foundation.yml` → `verify` | Builds the eight images and starts them with PostgreSQL in an isolated Compose project. Runs the smoke suites (contracts, members, tracking, membership, notifications, recognition, scale readings, challenges and scoring, sessions, rankings) and keeps the evidence as an artifact. |
| Unit tests and quality | `foundation.yml` → `quality` | Java tests with the JaCoCo gate and pytest with coverage. Analyzes both projects in a temporary SonarQube server and fails on a red quality gate. |
| Publish | `foundation.yml` → `publish` | Only on `main`, and only after both jobs pass. Pushes the exact tested images to GHCR, tagged with the commit SHA. |
| Deploy | `deploy-ec2.yml` | Starts after a successful CI run on `main` and waits for approval of the `production` environment. Copies the runtime files over SSH, pulls the images on EC2, restarts Compose and smoke-tests every service. |
| Fast feedback | `unit-tests.yml`, `domain-ci.yml` | pytest and the Java domain tests on every branch and pull request. |

Details: [CI and GHCR](docs/ci-and-ghcr.md) and [testing](docs/testing.md).

## Sprints, burndown and velocity

The Jira snapshot is in [docs/sprints/jira.json](docs/sprints/jira.json). Regenerate the charts with `python docs/sprints/charts.py` after refreshing it.

All five sprints are closed and the backlog is empty: the 217 story points planned in Jira are done, an average of 43.4 SP per sprint. Sprint 1 completed none of its stories inside the sprint; they moved on and were done in later sprints.

![Sprint burndown charts](docs/sprints/burndown.png)

![Velocity chart](docs/sprints/velocity.png)

| Sprint | Dates | Committed SP | Completed SP | Notes |
| --- | --- | --- | --- | --- |
| Sprint 1 | 23 Oct to 5 Nov | 48 | 0 | Goal: registration, scale history, memberships, renewal events, reminder configuration and supervised assessment data. No story reached Done inside the sprint; all of them moved on. |
| Sprint 2 | 6 to 22 Nov | 42 | 12 | Kiosk registration and profile correction (US-17, US-18) and unit tests with coverage in GitHub Actions (US-33). |
| Sprint 3 | 23 Nov to 6 Dec | 51 | 74 | Repetition counting (US-01), face enrollment (US-21), solo and 1v1 attempts (US-09, US-10), scale readings (US-19, US-20), challenge rules (US-28), the Jenkinsfile (US-35) and carried-over stories. |
| Sprint 4 | 7 to 20 Dec (closed 18 Dec) | 75 | 98 | WhatsApp reminders (US-15), tracking reliability and pause (US-03, US-11), face match (US-23), rewards and rankings (US-29, US-32), SonarQube (US-34), Kubernetes, monitoring and EC2 (US-36 to US-38), final diagrams (US-39). All stories done; closed 18 Dec. |
| Sprint 5 | 18 Dec | 33 | 33 | The seven feature stories in the team table above, built as service slices (PRs #11 to #15) before the sprint started; Jira recorded them when the sprint opened and closed on 18 Dec. |

## Branches and collaboration

- `main` is the release baseline. Every change arrives through a pull request with green CI.
- Feature branches: one per story or piece, named `feature/<topic>`, `ci/<topic>` or `docs/<topic>`.
- CODEOWNERS maps each service folder to its owner. See [CONTRIBUTING.md](CONTRIBUTING.md).
- No access tokens, passwords, real member data, face images or scale records are stored in the repository.

## Domain rules

- Losing reliable tracking for either participant pauses both counters and the common active timer. Unfinished repetitions are discarded, and counting resumes only after tracking is reliable again.
- Only valid completed outcomes enter scoring and the approved history. An outcome changes points at most once; an unfinished competition has no automatic winner.
- Challenge targets, points, levels and winner rules need trainer approval. Adaptation stays within one level of the approved level.
- A renewal cancels obsolete pending reminders, and every reminder rechecks the current expiry before it is sent.
- Face enrollment is optional and can be withdrawn at any time; the member code always works. A missing camera-session record does not mean the member was absent from the gym.
