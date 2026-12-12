# Git, PR and CI

## Worktree and branch

```bash
bash -c 'cd "$REPOS_HOME/<repo>" && git fetch origin && git worktree add -b <branch> <tmp>/wt-<repo> origin/main && git worktree add --detach <tmp>/wt-<repo>-base origin/main'
```

Check that `git fetch` exited 0. Branch name: the one the sibling PRs use, else `<ISSUE>` or `feature/<ISSUE>-<topic>`; check that it does not exist on the remote (merged and deleted names are confusing too). A temporary folder can be wiped: commit (after G2) or save the patch in `<docs>` if the work must survive.

Editing: keep CRLF / LF of each file. For scripted edits open with `newline=""`. `diff` flags a flip.

## Commit and push (after G2)

- Subject in the repo's convention (for example `[<ISSUE>] <message>` or `<ISSUE>: <message>`), imperative, what and why; `diff --subject '<regex>'` checks it. Attribution lines as the team's policy says. Match the last human commits of the repo.
- `git add <paths>`, never `.`; `git diff --cached --stat` equals the list in the report. `CHANGELOG.md` and automatic bumps belong to CI when the repo generates them.
- Temporary things stay out: `overrides`, local registries, debug logs, toggles flipped for a test.
- Push normally. Force only with lease, only on our own branch, only when asked (G4).

## Before G2 / ready / merge

```bash
python3 $S diff <worktree>
python3 $S same <repo> <tested-sha> <pushed-sha>
```

- behind `origin/main` or conflicts → rebase, retest what the incoming commits touch;
- a pin moved by an automatic update → test with **that** version; change or drop our bump and fix the commit body and the PR text;
- a newer PR by the library owner on the same repo → coordinate before pushing.

## Forge (GitHub, GitLab…)

Use the forge CLI (`gh`, `glab`) with the token read from where it is stored at call time (never echo it). GET first, then the single write that was approved, then GET again and compare with the approved text. Draft unless the user wants it ready. Reviewers, squash and delete-branch as in the sibling PRs. The result of a call is checked: an SSO portal can answer 200 with HTML.

Look for PRs by ticket key, by epic and by library name in each repo of the list (`gh pr list --search "<ISSUE>" --state all`, `glab mr list --search …`).

## CI traps

| Trap | Do |
|---|---|
| `%2B` instead of `+` in a version inside a URL | the package manager accepts it, an image tag may not: copy the literal of sibling repos |
| unstable / pre-release version on main | only through the agreed process, with the ticket that replaces it |
| PR pipeline green, main red | image and tag jobs may run only on main: read the template, watch main after the merge |
| base image tagged by the library version | a new pin needs its base image to exist |
| bot review BLOCKER | check against the code; often a false positive, sometimes not |
| `AGENTS.md`, docs, API tables with the version | update with the pin |
| red before us | compare with the last main pipeline before explaining it away |
| coverage gate | `cover` on the CI `lcov` artifact |

## After the merge

Main pipeline of the merge commit, all jobs. Then the deployed tag and the pod running it. Rollout steps in order (policy before the service, the shared library last, queue deletion after the old pods are gone). Remove worktrees and stale local branches **of this story only**.
