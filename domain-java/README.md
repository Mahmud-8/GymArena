# GymArena domain scenarios

Java 21 domain code of the eight GymArena services: the four PM2 design scenarios and one main scenario for each of the other four services, tested with JUnit 5 and Mockito, with JaCoCo coverage.

| Package | Scenario | Owner | Jira / FRs |
| --- | --- | --- | --- |
| `com.gymarena.membership` | Record a membership renewal | Mahmoud Emad | GYM-21 |
| `com.gymarena.session` | Pause and resume a local 1v1 attempt | Ahmed Ebrahim | GYM-40 |
| `com.gymarena.member` | Capture and confirm a scale reading | Mohamed Soliman | GYM-26 |
| `com.gymarena.challenge` | Approve and present versioned challenge rules | Mohamed Hegazy | GYM-31 |
| `com.gymarena.tracking` | Count full repetitions and report tracking loss | Mahmoud Emad | FR-01, FR-02 |
| `com.gymarena.notification` | Schedule, release and deliver renewal reminders | Ahmed Ebrahim | FR-07, FR-08 |
| `com.gymarena.recognition` | Enroll a face and identify a returning member | Mohamed Soliman | FR-11, FR-12 |
| `com.gymarena.scoring` | Score a finalized session and keep the leaderboard | Mohamed Hegazy | FR-15, FR-16 |

Design rules used by the tests:

- Objects in the object diagrams are the fixtures (`*Fixtures` classes).
- Messages in the collaboration diagrams are Mockito mocks checked with `InOrder.verify`.
- Every state-diagram transition, valid or invalid, has a test (`*StateTest` classes).
- Every test method starts with its test-case ID from the test report (`TC_MBS_01_...`).

```
mvn verify            # tests, JaCoCo report in target/site/jacoco, 80% line/branch gate
mvn verify org.sonarsource.scanner.maven:sonar-maven-plugin:sonar -Dsonar.host.url=<url> -Dsonar.token=<token> -Dsonar.qualitygate.wait=true
```

CI: `.github/workflows/domain-ci.yml` and the root `Jenkinsfile`. Diagrams: `docs/pm2/diagrams/`.
