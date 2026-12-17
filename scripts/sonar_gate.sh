#!/usr/bin/env bash
# SonarQube quality gate for the CI pipeline (PM4).
#
# Starts a throw-away SonarQube Community container, analyses the Java domain module
# (JUnit + JaCoCo) and the Python services (pytest + coverage), and fails the job when
# either quality gate fails. Nothing leaves the runner: the server lives only for this job,
# so no account, token secret or external service is needed.
#
# Expects, before it runs:
#   domain-java/target/site/jacoco/jacoco.xml and surefire-reports   (mvn verify)
#   coverage/coverage.xml and coverage/junit.xml                       (pytest --cov)
#
# Environment (all optional):
#   SONAR_IMAGE         server image                      default sonarqube:26.12.0.136340-community
#   SONAR_SCANNER_IMAGE scanner image for the Python code default sonarsource/sonar-scanner-cli:12
#   SONAR_PORT          host port of the server           default 9000
#   SONAR_SCANNER_HOST  server address seen from the scanner container
#                       default http://localhost:$SONAR_PORT (with --network host)
#   SCANNER_NETWORK     docker network of the scanner     default host
#   SOURCE_MOUNT        repository path for docker -v     default the repository root
#   SONAR_ADMIN_PASSWORD  admin password to set (local demos keep the dashboard open with it;
#                       CI leaves it empty and a random one is generated)
#   SUMMARY_FILE        markdown summary target           default $GITHUB_STEP_SUMMARY or /dev/null
set -euo pipefail

SONAR_IMAGE=${SONAR_IMAGE:-sonarqube:26.12.0.136340-community}
SONAR_SCANNER_IMAGE=${SONAR_SCANNER_IMAGE:-sonarsource/sonar-scanner-cli:12}
SONAR_PORT=${SONAR_PORT:-9000}
SONAR_URL="http://localhost:${SONAR_PORT}"
SONAR_SCANNER_HOST=${SONAR_SCANNER_HOST:-$SONAR_URL}
SUMMARY_FILE=${SUMMARY_FILE:-${GITHUB_STEP_SUMMARY:-/dev/null}}
SCANNER_NETWORK=${SCANNER_NETWORK:-host}
CONTAINER=gymarena-sonarqube
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SOURCE_MOUNT=${SOURCE_MOUNT:-$ROOT}

log() { printf '\n==> %s\n' "$*"; }

start_server() {
  log "Starting $SONAR_IMAGE"
  docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
  docker run -d --name "$CONTAINER" -p "${SONAR_PORT}:9000" \
    -e SONAR_ES_BOOTSTRAP_CHECKS_DISABLE=true "$SONAR_IMAGE" >/dev/null
  for _ in $(seq 1 90); do
    if curl -fsS "$SONAR_URL/api/system/status" 2>/dev/null | grep -q '"status":"UP"'; then
      log "SonarQube is UP"
      return 0
    fi
    sleep 4
  done
  docker logs --tail 80 "$CONTAINER" || true
  echo "SonarQube did not start in time" >&2
  exit 1
}

issue_token() {
  # The server is local to this job. Replace the image's default admin password with a
  # random one first, then issue an analysis token; neither value leaves the runner.
  local password=${SONAR_ADMIN_PASSWORD:-}
  [ -n "$password" ] || password="Ci-$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  curl -fsS -u admin:admin -X POST "$SONAR_URL/api/users/change_password" \
    --data-urlencode "login=admin" --data-urlencode "previousPassword=admin" \
    --data-urlencode "password=$password" >/dev/null
  SONAR_TOKEN=$(curl -fsS -u "admin:$password" -X POST "$SONAR_URL/api/user_tokens/generate" \
    --data-urlencode "name=ci-$(date +%s)" --data-urlencode "type=GLOBAL_ANALYSIS_TOKEN" |
    python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
  [ -n "${GITHUB_ACTIONS:-}" ] && echo "::add-mask::$SONAR_TOKEN"
  export SONAR_TOKEN ADMIN_PASSWORD="$password"
}

scan_java() {
  log "Analysing the Java domain module (JUnit, Mockito, JaCoCo)"
  # The full plugin coordinates take the version pinned in pom.xml and skip the prefix lookup, which downloads
  # every plugin group's maven-metadata.xml from Maven Central and fails when Central rate-limits the runner (429).
  (cd "$ROOT/domain-java" && mvn -B -ntp org.sonarsource.scanner.maven:sonar-maven-plugin:sonar \
    -Dsonar.host.url="$SONAR_URL" -Dsonar.token="$SONAR_TOKEN" \
    -Dsonar.qualitygate.wait=true -Dsonar.qualitygate.timeout=300)
}

scan_python() {
  log "Analysing the Python services and the React kiosk (pytest coverage)"
  docker run --rm --network "$SCANNER_NETWORK" -v "$SOURCE_MOUNT:/usr/src" -w /usr/src \
    -e SONAR_HOST_URL="$SONAR_SCANNER_HOST" -e SONAR_TOKEN="$SONAR_TOKEN" \
    "$SONAR_SCANNER_IMAGE" \
    -Dsonar.projectKey=gymarena-services -Dsonar.projectName="GymArena Services" \
    -Dsonar.sources=services,packages/runtime,apps/web/src \
    -Dsonar.tests=tests \
    -Dsonar.exclusions="**/db/**,**/node_modules/**,**/dist/**" \
    -Dsonar.python.version=3.12 \
    -Dsonar.python.coverage.reportPaths=coverage/coverage.xml \
    -Dsonar.python.xunit.reportPath=coverage/junit.xml \
    -Dsonar.scm.disabled=true \
    -Dsonar.working.directory=/tmp/scannerwork \
    -Dsonar.qualitygate.wait=true -Dsonar.qualitygate.timeout=300
}

summary() {
  python3 "$ROOT/scripts/sonar_summary.py" "$SONAR_URL" "$ADMIN_PASSWORD" gymarena-domain gymarena-services |
    tee -a "$SUMMARY_FILE"
}

start_server
issue_token
scan_java
scan_python
summary
log "Dashboards: $SONAR_URL/dashboard?id=gymarena-domain and $SONAR_URL/dashboard?id=gymarena-services"
