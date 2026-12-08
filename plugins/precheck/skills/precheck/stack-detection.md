# Stack detection and running unit tests

For each changed source file, walk up from its folder to the nearest build file. That folder is the
module. Group changed files by module and handle each module once.

| Build file | Stack | Test framework | Test folder |
|---|---|---|---|
| `pom.xml` | Maven | JUnit 5 if the pom (or its parent) has `junit-jupiter` or `spring-boot-starter-test` for Spring Boot 2.2+; JUnit 4 if it has `junit:junit` and the module's existing tests import `org.junit.Test` | `src/test/java/<same package>` |
| `build.gradle` / `build.gradle.kts` | Gradle | Same rules, from the dependencies block | `src/test/java/<same package>` |
| `package.json` | Node | `jest` or `mocha` from `devDependencies` / `scripts.test`; none → not run | Next to existing tests (look for `*.test.ts`, `__tests__/`, `test/`) |
| `pyproject.toml`, `setup.py`, `setup.cfg`, `requirements*.txt` | Python | **pytest** if the repo uses it (`pytest` in dependencies, `pytest.ini`, `[tool.pytest…]` in `pyproject.toml`, `conftest.py`, or existing tests written as plain `test_` functions with `assert`); otherwise **unittest** if existing tests subclass `unittest.TestCase` | Where existing tests live (`tests/`, `test/`, or next to the code) |
| `go.mod` | Go | `go test` (standard `testing` package; use `testify` only if existing tests do) | The same folder and package as the changed `.go` file |
| `Cargo.toml`, `*.csproj`, `pubspec.yaml`, other | Not supported yet | — | Report "tests not run: stack not supported" |

**Generated test file names** (the clean-up step removes exactly these, so use them):
Java `Precheck_<ClassName>Test.java` · JS/TS `precheck.<name>.test.ts` (or `.js`) ·
Python `test_precheck_<name>.py` · Go `precheck_<name>_test.go` with test functions named `TestPrecheck_<What>`.

**Copy the module's own style.** Open one or two existing tests in the module and follow them:
the JUnit version, Mockito (`@ExtendWith(MockitoExtension.class)` or `@RunWith(MockitoJUnitRunner.class)`),
assertion library, and how they build test data. Prefer plain unit tests with mocks; do not start a
Spring context, database or Kafka.

**Java version.** Read `<java.version>` / `maven.compiler.source` / `<release>` from the pom (Gradle:
`sourceCompatibility` or the toolchain). Compare with `java -version`. Try the default JDK first. If the
build or the tests fail because of the Java version (unsupported class version, Lombok/Mockito or
reflection errors on a newer JDK), look for a matching installed JDK and set `JAVA_HOME` for that
command only: Linux `/usr/lib/jvm/*<n>*`, macOS `/usr/libexec/java_home -v <n>` (1.8 for Java 8),
SDKMAN `~/.sdkman/candidates/java/<n>*`, Windows `C:/Program Files/*/jdk*<n>*`. Example:
`JAVA_HOME=/usr/lib/jvm/java-8-openjdk-amd64 python3 -I <SKILL_DIR>/scripts/run_with_timeout.py 600 mvn ...`.
None installed → report "not run: module needs Java <n>, not installed".

## Commands (run from the module folder, each with a time limit)
Always wrap commands in the portable time-limit helper (macOS has no `timeout`):
below, `$T` stands for `python3 -I <SKILL_DIR>/scripts/run_with_timeout.py` — write it out in full in every
command (shell variables do not survive between Bash calls). Exit code 124 = ran out of time.
On Windows use Git Bash or WSL; there `mvnw.cmd` / `gradlew.bat` may replace `mvn` / `./gradlew`.
Prefer the module's wrapper (`./mvnw`, `./gradlew`) when it exists.
Maven, only the generated tests:
```bash
$T 600 mvn -q -o -Dtest='Precheck_*' -Dsurefire.failIfNoSpecifiedTests=false -DfailIfNoTests=false test
```
If it fails because of missing dependencies in offline mode (`-o`), retry once without `-o`. If it
still cannot resolve dependencies, report "not run: dependencies not available" instead of guessing.

Gradle: `$T 600 ./gradlew test --tests 'Precheck_*'` (use `gradle` if there is no wrapper).

Jest: `$T 300 npx jest --runTestsByPath <file>` · Mocha: `$T 300 npx mocha <file>`.
If `node_modules` is missing, report "not run: dependencies not installed" (do not run `npm install`).

Python — first find the project's interpreter, in this order: `.venv/bin/python`, `venv/bin/python`
(Windows: `Scripts\python.exe`), `poetry run python` if there is a `poetry.lock`, `uv run python` if there is
a `uv.lock`, else `python3`. Check the framework is importable (`<python> -c "import pytest"`); if not,
report "not run: pytest not installed in the project environment" (never `pip install`).
- pytest: `$T 600 <python> -m pytest -q -p no:cacheprovider <path/to/test_precheck_x.py>`
- unittest: `$T 600 <python> -m unittest -v <path/to/test_precheck_x.py>` (run from the folder that makes
  the package imports work, usually the project root)

Go — from the module folder (the one with `go.mod`), for the changed package's folder:
`$T 600 go test -count=1 -run '^TestPrecheck' ./<package-folder>/`
Try offline first with `GOPROXY=off` set for that command (it never edits `go.mod`); if modules are missing, retry
once without it. Still failing to resolve → "not run: Go modules not available".

Regression (only with `--regression`, or recommend it): the module's whole unit suite,
`$T 1200 mvn -q -o test` / `npx jest` / `./gradlew test` / `<python> -m pytest -q` / `go test ./...`.

## Reading results
- Maven: `target/surefire-reports/*Precheck_*.txt` and `.xml` give per-test results and messages.
- pytest `-q`, unittest `-v` and `go test` print one line per failing test with the assertion message;
  add `-v` to `go test` if you need the passing ones listed too.
- A compile error in a generated test is a test issue: fix the test (at most two attempts), never the code.
- A failing assertion: decide "likely code bug" or "likely test issue" and give the reason. Re-read
  the expectation against the docs and callers before calling it a code bug.
