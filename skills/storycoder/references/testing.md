# Testing a story

Contents: 1 order · 2 unit · 3 real service on a test host · 4 what to exercise · 5 harness traps · 6 cleanup · 7 report

## 1. Order

Baseline first, always. A number without the same number on the base commit says nothing ("265 passing" needs "254 on main"). Write the expected result before running. Every mode of every flag the change depends on (`true`, `false`, and unset if an environment leaves it unset).

## 2. Unit

- Run as CI does: same runtime version, `requirements.txt` / `package-lock`, same services (database, broker, secret store in local containers). Local environments lag behind the pins: an import error on both base and branch is the environment, and then **CI must confirm**; say so.
- The whole suite, not only the touched files. Compare failures with the baseline by name, not by count.
- New tests **must fail on the base code** (stash the change or run them on the base worktree). For security or filtering tests, mutate the code (remove the escape, the filter, the flag check) and see them fail.
- Slow or flaky test: run it on base and branch with a longer limit before calling it either.
- Coverage of changed lines, from local or CI `lcov`: `python3 $S cover <worktree> <lcov.info>` (`coverage lcov` for Python). For each uncovered line: covered by the real run, dead code, or a gap test.

## 3. Real service on a test host

Only on a test host or cluster the user gave for it. Goal: the **branch code running as the real service**, not a script that imports functions.

1. Read-only look first: pod, image, env, flag values, library versions **in the pod** (they may not be the ones on main). Checksum pod code against main.
2. Copy code and dependencies to a writable, temporary path in the pod (`/dev/shm`, the service data dir); bundle without `.npmrc`, `pip.conf`, `.git`, tests. Do not change `/app`, the deployment, the image or the env of the running process.
3. Start the real entrypoint as a **second process** on `127.0.0.1:<other port>`, attached to `kubectl exec` (a detached process becomes a zombie). Same env as the pod except the flag under test.
4. Call it with a real service-to-service token and the headers the gateway would add. Stub only what leaves the company or touches customers, and list the stubs.
5. A second process competes with the pod for queues, timers and locks: know which consumer takes the message; use a test tenant and ids prefixed with the ticket (`ABC123-…`). Never run on real data: check that the tenant is empty, record the initial counts.
6. Same script on: base code, branch with flag on, branch with flag off. Compare responses, not only status codes (byte-identical when nothing should change).
7. Logs of the run: 0 errors that the baseline does not have, plus a positive line that proves the **new path** ran (a log line, a library name, a connection).

No test host: run the real entrypoint against local containers and say that the level is `real (local)`.

## 4. What to exercise

| Area | Check |
|---|---|
| each API of the touched files | happy, 4xx, empty, not found |
| writes | create, update, partial update, delete, bulk; result read back from the DB |
| access scope | no scope, empty scope, all, one group / resource; reads **and writes**; list, detail, count, aggregate |
| background | consumers, timers, migrations, startup; they may carry the user's context through the queue |
| lifecycle | start, readiness, idle (sockets 3 → 0 after the timeout, reopen on the next call), reconnect, shutdown |
| data | documents from the previous version, missing fields, many documents (the scale given in the story or the largest real tenant) |
| upgrade | old and new pods together (duplicates, re-created queues), mixed library versions, rollback to the previous image |
| indexes | before and after: created, dropped |
| performance | time and peak memory against the baseline when the path is hot or the data large |
| UI / browser | real browser; note the ones not run |

## 5. Harness traps (each one produced a wrong result before)

| Symptom | Was |
|---|---|
| 4xx on a write | payload of another version, missing service token or gateway header |
| service "does not start" | started with the wrong call (`uvicorn.run` vs `Config`), missing `LD_LIBRARY_PATH`, readiness poll too short |
| event "received" | counting any message of the log collector; filter by the id of this run |
| 0 errors | grep on the wrong level name or the wrong file: **needs a control line that must match** |
| empty output, green | DB not ready, test file not collected: a run that printed nothing is discarded |
| fails only for us | SSO expired: the package index returned an HTML login page; ask the user to re-authenticate |
| method "filters correctly" | wrong arguments, or a boolean that is always true: inconclusive, not passed |
| deployed ≠ tested | pod library older than main, or tree rebased after the test |

Found a harness bug → rerun **everything** that used it, baseline included, and say which earlier results are withdrawn.

## 6. Cleanup (part of the test)

Remove what you created: processes, files in the pod and on the test host, test documents, queues, temporary stores, kubeconfig on the test host and on the workstation, containers, images, worktrees. Then **verify**: initial counts equal final counts, pods 0 new restarts, no process left. Anything written outside the test scope by accident (a line in a real job log) is an incident: undo, verify, and report it first. Anything that has to stay (a workaround on the deployment) is listed with the ticket that replaces it.

## 7. Report

| Check | Base | Branch, flag on | Branch, flag off |
|---|---|---|---|
| unit | 254 | 265 | 264 + 1 pending (why) |
| real, n checks | 30/30 | 30/30 | 30/30 |
| idle sockets | 6 → 0 | 6 → 0 | 6 → 0 |

Then: SHA of base and branch, library versions, where, when (UTC), stubs, not tested and why, cleanup result. Scripts that matter are embedded in `<ISSUE>-real-tests-YYYY-MM-DD.md` without hosts' credentials.
