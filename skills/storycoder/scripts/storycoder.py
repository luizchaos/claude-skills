#!/usr/bin/env python3
"""storycoder helper. Read-only on repos and docs, no network, never prints secret values.

  show <repo> <ref> <path> [--lines A:B]        print a file of a ref (no shell, no zsh modifiers)
  state <repo>...                               branch, dirty, behind main, age of the last fetch, worktrees
  uses <regex> [--control RE] [--repos a,b]     which repos use it on origin/main, with a control
  pins <package> [--repos a,b] [--ref REF]      version pinned in each repo
  flag <NAME> --repos a,b [--env-marker F]      value of an env var / flag per deployment file
  diff <repo|worktree> [--base REF] [--no-ai] [--subject RE]
                                                pre-commit gate: kinds, EOL, leftovers, secrets, pins, conflicts
  same <repo> <A> <B>                           is the tested tree the pushed tree
  cover <worktree> <lcov> [--base REF]          changed lines that no test executed
  ac <dev-plan.md> [--need LEVEL]               acceptance table: weakest AC, missing evidence
  text <file.md>... [--repo W] [--base REF] [--no-ai]
                                                secrets, file counts, placeholders, attribution
  selftest
Repo: a name under $REPOS_HOME (default: the current directory) or a path, worktrees included.
--no-ai: AI attribution lines are a FAIL (teams that forbid them); without it they are a WARN.
Exit code: 0 ok, 1 findings, 2 usage or environment error.
"""
import argparse
import collections
import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import time

ROOT = os.environ.get("REPOS_HOME", os.getcwd())
LEVELS = ["none", "read", "unit", "real", "ci", "merged"]
SKIP = ("--", ":!*CHANGELOG*", ":!*package-lock.json", ":!*.min.js")
SECRET = [
    ("gitlab token", r"glpat-[\w-]{15,}"),
    ("jwt", r"eyJ[\w-]{15,}\.eyJ[\w-]{15,}"),
    ("private key", r"BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY"),
    ("client certificate data", r"client-(?:key|certificate)-data:\s*\S{20,}"),
    ("vault token", r"\bhv[sb]\.[\w-]{20,}"),
    ("auth token", r"_auth(?:Token)?\s*=\s*[\w+/=-]{12,}"),
    ("url with password", r"[a-z]+://[^\s/:@]+:[^\s/:@$<{]{4,}@"),
    ("password value", r"(?i)\b(?:password|passwd|client_secret|api_key)\b[\"']?\s*[:=]\s*[\"'][^\"'\s${<]{6,}[\"']"),
]
AI = re.compile(r"(?i)co-authored-by:.*(?:claude|anthropic|copilot|gpt)|generated (?:with|by) \[?(?:claude|an? ai|chatgpt)|"
                r"\b(?:by|with|from) claude\b|claude code|noreply@anthropic|\U0001F916")
LEFTOVER = [
    ("merge marker", r"^(?:<{7} |>{7} |={7}$)"),
    ("debug print", r"^\s*(?:console\.(?:log|debug)\(|print\(|breakpoint\(|debugger;?|import pdb)"),
    ("focused test", r"\b(?:describe|it|context|test)\.only\("),
    ("local path", r"/home/\w+/|/Users/\w+/|/tmp/claude"),
    ("encoded plus in a version", r"%2[bB](?:unstable|beta|feature)"),
]


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


# ------------------------------------------------------------------ git
def is_repo(d):
    return os.path.exists(os.path.join(d, ".git"))


def repo_dir(repo):
    for d in (os.path.join(ROOT, repo), os.path.abspath(repo)):
        if is_repo(d):
            return d
    die(f"not a git repo: {repo}")


def git(d, *args):
    return subprocess.run(["git", "-C", d, "-c", "core.quotepath=off", *args], capture_output=True, text=True, errors="replace")


def out(d, *args):
    p = git(d, *args)
    if p.returncode:
        die(f"git {' '.join(args[:3])}: {p.stderr.strip()[:200]}")
    return p.stdout


def full_ref(d, ref):
    # the remote branch first: local branches are usually stale
    # "main" is the default branch: some repos call it master or something else (origin/HEAD)
    names = [f"origin/{ref}", *(("origin/HEAD", "origin/master") if ref == "main" else ()), ref]
    for r in names:
        p = git(d, "rev-parse", "-q", "--verify", r + "^{commit}")
        if p.returncode == 0:
            if r == "origin/HEAD":
                r = git(d, "rev-parse", "--abbrev-ref", r).stdout.strip()
            return r, p.stdout.strip()[:9]
    return None, None


def need_ref(d, ref):
    r, sha = full_ref(d, ref)
    return (r, sha) if r else die(f"{d}: ref not found: {ref} (fetch it first)")


def repos(arg):
    if arg:
        return [x.strip() for x in arg.split(",") if x.strip()]
    if not os.path.isdir(ROOT):
        die(f"no workspace: {ROOT} (set REPOS_HOME)")
    # a worktree has .git as a file: the same repo again, not one more service
    return sorted(x for x in os.listdir(ROOT) if os.path.isdir(os.path.join(ROOT, x, ".git")))


def fetch_age(d):
    f = os.path.join(d, out(d, "rev-parse", "--git-common-dir").strip(), "FETCH_HEAD")
    return (time.time() - os.path.getmtime(f)) / 3600 if os.path.exists(f) else None


def age_text(h):
    return "never fetched" if h is None else f"fetched {h:.0f} h ago" + ("  STALE" if h > 24 else "")


# ------------------------------------------------------------------ reading
def cmd_show(a):
    d = repo_dir(a.repo)
    ref, sha = need_ref(d, a.ref)
    lines = out(d, "show", f"{ref}:{a.path}").split("\n")
    try:
        lo, hi = (int(x) if x else None for x in a.lines.split(":")) if a.lines else (None, None)
    except ValueError:
        die("--lines is A:B")
    print(f"# {a.repo} {ref} ({sha}) {a.path}")
    for n in range(lo or 1, min(hi or len(lines), len(lines)) + 1):
        print(f"{n:6d}  {lines[n - 1]}")


def cmd_state(a):
    bad = 0
    for r in a.repos:
        d = repo_dir(r)
        branch = out(d, "rev-parse", "--abbrev-ref", "HEAD").strip()
        dirty = len(out(d, "status", "--porcelain").splitlines())
        age = fetch_age(d)
        main, sha = full_ref(d, "main")
        if not main or not main.startswith("origin/"):
            print(f"{r}: no remote default branch")
            bad = 1
            continue
        behind, ahead = out(d, "rev-list", "--left-right", "--count", f"{main}...HEAD").split()
        date = out(d, "log", "-1", "--format=%cd", "--date=short", main).strip()
        print(f"{r}: {branch}, {dirty} dirty, behind {behind}, ahead {ahead}; {main} {sha} ({date}), {age_text(age)}")
        for w in out(d, "worktree", "list").splitlines()[1:]:
            print(f"    worktree {w}")
        if age is None or age > 24:
            bad = 1
    return bad


def grep(d, ref, rx, *paths):
    p = git(d, "grep", "-n", "-I", "-E", "-e", rx, ref, *(paths or SKIP))
    if p.returncode > 1:
        die(f"bad expression or ref: {p.stderr.strip()[:200]}")
    return [l[len(ref) + 1:] for l in p.stdout.splitlines()]


def cmd_uses(a):
    hit, quiet, unknown = [], [], []
    for r in repos(a.repos):
        d = repo_dir(r)
        ref, sha = full_ref(d, "main")
        if not ref:
            unknown.append(f"{r} (no main)")
            continue
        lines = grep(d, ref, a.regex)
        if lines:
            files = collections.Counter(l.split(":", 1)[0] for l in lines)
            test = sum(n for f, n in files.items() if kind(f) == "test")
            print(f"{r} ({ref} {sha}, {age_text(fetch_age(d))}): {len(lines)} lines in {len(files)} files, {test} of the lines in tests")
            for f, n in files.most_common(a.limit):
                print(f"    {n:4d}  {f}")
            hit.append(r)
        elif a.control and not grep(d, ref, a.control):
            unknown.append(f"{r} (control not found)")
        else:
            quiet.append(r)
    print(f"\nused in {len(hit)}: {', '.join(hit) or '-'}")
    print(f"not found in {len(quiet)}: {', '.join(quiet) or '-'}")
    print(f"not conclusive in {len(unknown)}: {', '.join(unknown) or '-'}")
    print("Repos that are not cloned are not in this list: name them as unknown.")
    if not a.control:
        print("WARN no --control: 'not found' does not separate 'does not use it' from 'spelled another way'")
    return 1 if unknown or not a.control else 0


def cmd_pins(a):
    files = ("--", "*requirements*.txt", "*package.json", "*go.mod", "*pyproject.toml", "*Dockerfile*")
    name, bad, seen = re.escape(a.package).replace("_", "[-_]").replace(r"\-", "[-_]"), 0, 0
    for r in repos(a.repos):
        d = repo_dir(r)
        ref, sha = full_ref(d, a.ref)
        if not ref:
            print(f"{r:34s} no ref {a.ref}: unknown")
            bad = 1
            continue
        for l in grep(d, ref, name, *files):
            path, n, text = l.split(":", 2)
            text = re.sub(r"://[^/@\s]+@", "://***@", text.strip())
            m = re.search(r"\d+\.\d+\.\d+(?:[-+%._]?[\w.+%-]*)?", text.split("/")[-1] if "://" in text else text)
            if not m and "Dockerfile" in path:
                continue
            version = re.sub(r"(?:-py\d.*)?\.(?:whl|tar\.gz|tgz)$", "", m.group(0)) if m else "no version"
            note = ""
            if re.search(r"%2[bB]", text):
                note, bad = "  FAIL %2B: breaks the image tag on main", 1
            elif re.search(r"unstable|feature", version):
                note, bad = "  WARN unstable", 1
            print(f"{r:34s} {ref} {sha}  {version}{note}   {path}:{n}")
            seen += 1
    print(f"\n{seen} pins")
    if not seen:
        print("WARN nothing found: check the package name before saying nobody uses it")
    return 1 if bad or not seen else 0


def cmd_flag(a):
    found, values = 0, collections.Counter()
    for r in repos(a.repos):
        if not is_repo(os.path.join(ROOT, r)):
            print(f"{r}: not cloned, unknown")
            continue
        d = repo_dir(r)
        for branch in a.refs.split(","):
            ref, sha = full_ref(d, branch)
            if not ref:
                print(f"{r} {branch}: no such ref, unknown")
                continue
            date = out(d, "log", "-1", "--format=%cd", "--date=short", ref).strip()
            print(f"== {r} {ref} {sha} ({date}), {age_text(fetch_age(d))}")
            places = {}
            # no \b: POSIX ERE in git grep (macOS) does not support it
            for l in grep(d, ref, rf"(^|[^A-Za-z0-9_]){re.escape(a.name)}([^A-Za-z0-9_]|$)"):
                path, n, text = l.split(":", 2)
                value = re.search(rf"{re.escape(a.name)}[\"']?\s*[:=]\s*([^,}}]+)", text)
                value = value.group(1).strip() if value else None
                if not value:
                    body = git(d, "show", f"{ref}:{path}").stdout.split("\n")[int(n):int(n) + 2]
                    m = re.search(r"value:\s*(.+)", "\n".join(body))
                    value = m.group(1).strip() if m else "(reference)"
                if any(re.search(rx, text) for _, rx in SECRET) or re.search(r"(?i)password|secret|token|key$", a.name):
                    value = "(hidden)"
                value = re.sub(r"[\"']?\s+#.*", "", value).strip("\"'")
                group = "/".join(path.split("/")[:-1][:3]) or "."
                places.setdefault(group, {}).setdefault(value, []).append(f"{path[len(group):].lstrip('/')}:{n}" if group != "." else f"{path}:{n}")
                found, values[value] = found + 1, values[value] + 1
            for group, vals in sorted(places.items()):
                for value, where in sorted(vals.items()):
                    more = f" … +{len(where) - a.limit}" if len(where) > a.limit else ""
                    print(f"   {group}: {value[:24]} x{len(where)}  {', '.join(where[:a.limit])}{more}")
            # environment folders (those holding --env-marker) with no mention at all: the code default applies there
            envs = {os.path.dirname(x) for x in out(d, "ls-tree", "-r", "--name-only", ref).splitlines() if a.env_marker and os.path.basename(x) == a.env_marker}
            rest = sorted(e for e in envs if not any(g == e or g.startswith(e + "/") for g in places))
            if rest:
                print(f"   not set in: {', '.join(rest)}")
    print(f"\n{found} places, values: {dict(values)}")
    print("Merged config, not deployed config. An environment that is not listed is unset: read the code default.")
    return 0 if found else 1


# ------------------------------------------------------------------ the change
def kind(path):
    p = path.lower()
    base = os.path.basename(p)
    if re.search(r"(^|/)(tests?|__tests__|spec|e2e)/", p) or re.search(r"(^test_|[._]test\.|\.spec\.|_test\.)", base):
        return "test"
    if base in ("package-lock.json", "yarn.lock", "go.sum", "poetry.lock"):
        return "lock"
    if base in ("package.json", "go.mod", "pyproject.toml", "changelog.md") or re.match(r"requirements.*\.txt", base):
        return "build"
    if base.endswith((".md", ".rst", ".png", ".pdf")):
        return "doc"
    return "prod"


def base_of(d, base):
    ref, sha = need_ref(d, base)
    return ref, sha, out(d, "merge-base", ref, "HEAD").strip()


def untracked(d):
    return out(d, "ls-files", "--others", "--exclude-standard").splitlines()


def changed(d, mb):
    files = {}
    # against the working tree: committed, staged and unstaged together
    for l in out(d, "diff", "--name-status", "--no-renames", mb).splitlines():
        st, path = l.split("\t", 1)
        files[path] = st
    for path in untracked(d):
        files.setdefault(path, "?")
    return files


def read_bytes(d, path):
    f = os.path.join(d, path)
    if os.path.islink(f) or not os.path.isfile(f):
        return b""
    with open(f, "rb") as h:
        return h.read()


def blob(d, rev, path):
    p = subprocess.run(["git", "-C", d, "show", f"{rev}:{path}"], capture_output=True)
    return p.stdout if p.returncode == 0 else b""


def added_lines(d, mb, path, status):
    if status == "?":
        for n, l in enumerate(read_bytes(d, path).decode("utf-8", "replace").splitlines(), 1):
            yield n, l
        return
    n = 0
    for l in out(d, "diff", "-U0", "--no-renames", mb, "--", path).split("\n"):
        m = re.match(r"@@ -\S+ \+(\d+)", l)
        if m:
            n = int(m.group(1))
        elif n and l.startswith("+"):
            yield n, l[1:].rstrip("\r")
            n += 1


def secrets_in(text):
    return [name for name, rx in SECRET if re.search(rx, text)]


def cmd_diff(a):
    d = repo_dir(a.repo)
    ref, sha, mb = base_of(d, a.base)
    fails, warns = [], []
    files = changed(d, mb)
    print(f"# {d}\n# base {ref} {sha}, merge-base {mb[:9]}, HEAD {out(d, 'rev-parse', '--short=9', 'HEAD').strip()}, {age_text(fetch_age(d))}")
    groups = collections.defaultdict(list)
    for f in sorted(files):
        groups[kind(f)].append(f)
    for k in ("prod", "test", "build", "lock", "doc"):
        if groups[k]:
            print(f"{k}: {len(groups[k])} files")
            for f in groups[k]:
                print(f"    {files[f]} {f}")
    if not files:
        fails.append("no change against the base")
    if groups["prod"] and not groups["test"]:
        warns.append("production files changed and no test file changed")
    for f, st in files.items():
        if os.path.basename(f) in (".npmrc", "pip.conf", ".env") or f.endswith(("kubeconfig", ".pem", ".key")):
            fails.append(f"{f}: credential file in the change")
        if os.path.basename(f) == "CHANGELOG.md":
            warns.append(f"{f}: generated by CI")
        if st == "?":
            warns.append(f"{f}: untracked (add it by path or leave it out)")
        new, old = read_bytes(d, f), blob(d, mb, f)
        if st == "M" and old and new and b"\0" not in old[:8000]:
            crlf_old, crlf_new = old.count(b"\r\n"), new.count(b"\r\n")
            if (crlf_old > old.count(b"\n") / 2) != (crlf_new > new.count(b"\n") / 2):
                fails.append(f"{f}: line endings changed ({crlf_old} -> {crlf_new} CRLF)")
        if st == "D" or b"\0" in new[:8000] or kind(f) == "lock":
            continue
        for n, line in added_lines(d, mb, f, st):
            for name in secrets_in(line):
                fails.append(f"{f}:{n}: {name}")
            if AI.search(line) and not f.endswith(("AGENTS.md", "CLAUDE.md")):
                (fails if a.no_ai else warns).append(f"{f}:{n}: AI attribution")
            for name, rx in LEFTOVER:
                if re.search(rx, line) and not (name == "debug print" and kind(f) == "test"):
                    (fails if name in ("merge marker", "focused test", "encoded plus in a version") else warns).append(f"{f}:{n}: {name}")
            if os.path.basename(f) == "package.json" and '"overrides"' in line:
                fails.append(f"{f}:{n}: overrides (temporary for local tests?)")
            if kind(f) == "build" and re.search(r"unstable|feature-", line):
                warns.append(f"{f}:{n}: unstable version")
    for l in out(d, "log", "--format=%h%x00%s%x00%b%x01", f"{mb}..HEAD").split("\x01"):
        if l.strip():
            h, subject, body = (l.strip() + "\0\0").split("\0")[:3]
            if AI.search(subject + "\n" + body):
                (fails if a.no_ai else warns).append(f"commit {h}: AI attribution")
            if a.subject and not re.search(a.subject, subject):
                warns.append(f"commit {h}: subject does not match {a.subject!r}")
    behind = int(out(d, "rev-list", "--count", f"HEAD..{ref}"))
    if behind:
        moved = set(out(d, "diff", "--name-only", "--no-renames", mb, ref).splitlines()) & set(files)
        warns.append(f"behind {ref} by {behind} commits" + (f"; both changed: {', '.join(sorted(moved))}" if moved else ""))
        p = git(d, "merge-tree", "--write-tree", "--name-only", ref, "HEAD")
        if p.returncode == 1:
            fails.append(f"conflicts with {ref} (committed part): " + ", ".join(x for x in p.stdout.split("\n\n")[0].splitlines()[1:]))
        elif p.returncode > 1:
            warns.append("conflict check not available (git merge-tree)")
    for x in fails:
        print(f"FAIL {x}")
    for x in warns:
        print(f"WARN {x}")
    print(f"{len(fails)} FAIL, {len(warns)} WARN")
    return 1 if fails else 0


def cmd_same(a):
    d = repo_dir(a.repo)
    for r in (a.a, a.b):
        if git(d, "rev-parse", "-q", "--verify", r + "^{commit}").returncode:
            die(f"unknown commit {r}")
    files = out(d, "diff", "--name-only", "--no-renames", a.a, a.b).splitlines()
    code = [f for f in files if kind(f) != "doc"]
    for f in files:
        print(f"  {kind(f):5s} {f}")
    print("identical trees" if not files else "only docs differ" if not code else f"{len(code)} files that matter differ: tests of {a.a} do not cover {a.b}")
    return 1 if code else 0


def read_lcov(path):
    hits, cur = {}, None
    for l in open(path, encoding="utf-8", errors="replace"):
        l = l.strip()
        if l.startswith("SF:"):
            cur = hits.setdefault(l[3:].replace("\\", "/"), {})
        elif l.startswith("DA:") and cur is not None:
            n, c = l[3:].split(",")[:2]
            cur[int(n)] = cur.get(int(n), 0) + int(float(c))
    return hits


def match_lcov(hits, path):
    # lcov paths may be absolute or relative to a subfolder: longest common suffix, at least 2 parts unless unique
    parts, best = path.split("/"), []
    for k in hits:
        kp, n = k.split("/"), 0
        while n < min(len(kp), len(parts)) and kp[-1 - n] == parts[-1 - n]:
            n += 1
        # one path must be fully contained in the other, so another folder's file with that name is not taken
        if n and (n == len(parts) or n == len([x for x in kp if x not in ("", ".")])):
            best.append((n, k))
    best.sort(reverse=True)
    if not best or (len(best) > 1 and best[0][0] == best[1][0]):
        return None
    return best[0][1]


def cmd_cover(a):
    d = repo_dir(a.repo)
    if not os.path.isfile(a.lcov):
        die(f"no such file: {a.lcov}")
    ref, sha, mb = base_of(d, a.base)
    hits = read_lcov(a.lcov)
    if not any(hits.values()):
        die("no DA: lines in the lcov file: the run measured nothing")
    total = miss = 0
    absent = []
    for f, st in sorted(changed(d, mb).items()):
        if kind(f) != "prod" or st == "D" or not f.endswith((".py", ".js", ".ts", ".mjs", ".cjs", ".go")):
            continue
        k = match_lcov(hits, f)
        if not k:
            absent.append(f)
            continue
        for n, line in added_lines(d, mb, f, st):
            if n in hits[k]:
                total += 1
                if not hits[k][n]:
                    miss += 1
                    print(f"  {f}:{n}: {line.strip()[:110]}")
    for f in absent:
        print(f"  {f}: not in the coverage file (no test loads it, or excluded)")
    print(f"{total - miss} of {total} changed executable lines executed, {miss} not; {len(absent)} files without data")
    return 1 if miss or absent else 0


# ------------------------------------------------------------------ docs
def cells(line):
    return [c.strip().strip("*`").strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def read_ac(text):
    head, rows = None, []
    for line in text.split("\n"):
        if not line.strip().startswith("|"):
            head = None
            continue
        c = cells(line)
        low = [x.lower() for x in c]
        if head is None:
            head = low if "ac" in low and "level" in low else []
        elif head and not re.match(r"^[:\- ]*$", c[0]):
            rows.append(dict(zip(head, c + [""] * len(head))))
    return rows


def cmd_ac(a):
    rows = read_ac(open(a.file, encoding="utf-8").read())
    if not rows:
        die("no acceptance table (header with the columns AC and Level)")
    bad, ids, live = [], collections.Counter(r["ac"] for r in rows), []
    need = LEVELS.index(a.need)
    for r in rows:
        lv, ev = r["level"].lower().split(" ")[0], re.sub(r"^[-–—]+$", "", r.get("evidence", ""))
        note = ""
        if lv == "n/a":
            note = "" if ev else "n/a without a reason"
        elif lv not in LEVELS:
            note = f"unknown level '{r['level']}'"
        else:
            live.append((LEVELS.index(lv), r["ac"]))
            if lv != "none" and not ev:
                note = "level without evidence"
            elif LEVELS.index(lv) < need:
                note = f"below {a.need}"
        if ids[r["ac"]] > 1:
            note = (note + "; " if note else "") + "duplicated id"
        if note:
            bad.append(r["ac"])
        print(f"{r['ac']:6s} {lv:7s} {r.get('what', '')[:60]:60s} {note}")
    if not live:
        die("every AC is n/a or invalid: nothing to measure")
    low = min(live)[0]
    print(f"\n{len(rows)} AC, weakest: {LEVELS[low]} ({', '.join(i for l, i in live if l == low)})")
    ok = sum(l >= need for l, _ in live)
    print(f"at {a.need} or above: {ok} of {len(live)} -> {'OK' if not bad else 'NOT READY: ' + ', '.join(dict.fromkeys(bad))}")
    return 1 if bad else 0


def cmd_text(a):
    bad = 0
    counts = None
    if a.repo:
        d = repo_dir(a.repo)
        files = changed(d, base_of(d, a.base)[2])
        prod = sum(kind(f) == "prod" for f in files)
        counts = {"total": len(files), "prod": prod, "test": sum(kind(f) == "test" for f in files)}
    for path in a.files:
        if not os.path.isfile(path):
            die(f"no such file: {path}")
        text = open(path, encoding="utf-8").read()
        body = re.search(r"<!-- (?:PR|MR)-BODY-START -->(.*?)<!-- (?:PR|MR)-BODY-END -->", text, re.S)
        found = []
        for n, line in enumerate(text.split("\n"), 1):
            for name in secrets_in(line):
                found.append(("FAIL", n, name))
            if AI.search(line):
                found.append(("FAIL" if a.no_ai else "WARN", n, "AI attribution or name"))
            if re.search(r"\b(?:TODO|TBD|FIXME)\b|<ISSUE>|<repo>|XXXX", line):
                found.append(("WARN", n, "placeholder"))
            if counts:
                for m in re.finditer(r"(?<![\w.])(\d+)\s+(?:(production|prod|test)\s+)?files\b", line):
                    k = {"production": "prod", "prod": "prod", "test": "test"}.get(m.group(2))
                    good = {counts[k]} if k else set(counts.values())
                    if int(m.group(1)) not in good:
                        found.append(("FAIL", n, f"'{m.group(0)}' but the diff has {counts['total']} (prod {counts['prod']}, test {counts['test']})"))
        if re.search(r"(?:pr|mr)-description", os.path.basename(path)):
            if not body:
                found.append(("FAIL", 0, "no PR-BODY-START / PR-BODY-END markers"))
            else:
                start = text[:body.start(1)].count("\n")
                for i, line in enumerate(body.group(1).split("\n"), start + 1):
                    if re.search(r"[\w/-]+\.md\b", line) and not re.search(r"README|AGENTS|CHANGELOG|docs/", line):
                        found.append(("WARN", i, "reference to a local .md in the body"))
                    if re.search(r"\b10\.\d+\.\d+\.\d+\b|kubeconfig|/home/", line):
                        found.append(("FAIL", i, "internal host or path in the body"))
        for lvl, n, msg in found:
            print(f"{lvl} {os.path.basename(path)}:{n}: {msg}")
        bad += sum(f[0] == "FAIL" for f in found)
        print(f"{os.path.basename(path)}: {sum(f[0] == 'FAIL' for f in found)} FAIL, {sum(f[0] == 'WARN' for f in found)} WARN")
    return 1 if bad else 0


# ------------------------------------------------------------------ selftest
def cmd_selftest(_):
    global ROOT
    checks, saved = [], ROOT

    def ok(name, cond):
        checks.append((name, bool(cond)))

    def run(*argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            try:
                code = main(list(argv))
            except SystemExit as e:
                code = e.code
        return code or 0, buf.getvalue()

    with tempfile.TemporaryDirectory() as t:
        ROOT = t
        env = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"]
        up, w = os.path.join(t, "up.git"), os.path.join(t, "svc")

        def g(*args, d=w):
            p = subprocess.run(["git", *env, "-C", d, *args], capture_output=True, text=True)
            if p.returncode:
                raise RuntimeError(f"{args}: {p.stderr}")
            return p.stdout.strip()

        def put(path, text):
            f = os.path.join(w, path)
            os.makedirs(os.path.dirname(f), exist_ok=True)
            with open(f, "w", encoding="utf-8", newline="") as h:
                h.write(text)

        def read(path):
            with open(os.path.join(w, path), encoding="utf-8", newline="") as h:
                return h.read()

        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", up], check=True)
        subprocess.run(["git", "clone", "-q", up, w], check=True, capture_output=True)
        g("checkout", "-q", "-b", "main")
        put("src/a.py", "import rabbit\nx = 1\ny = 2\n")
        put("src/crlf.py", "a = 1\r\nb = 2\r\nc = 3\r\n")
        put("requirements.txt", "https://packages.example/x/common_utils-27.1.1+beta.whl\n")
        put("chart/values.yaml", "env:\n  - name: USE_X\n    value: \"false\"\n  USE_Y: true\n")
        put("values/c/dev/values-global.yaml", "A: 1\n"); put("values/c/prod/values-global.yaml", "A: 1\n")
        put("values/c/dev/svc/values.yaml", "USE_X: 'true'\n")
        put("values/c/prod/svc/values.yaml", "OTHER: 1\n")
        g("add", "."); g("commit", "-qm", "[ABC-1] base"); g("push", "-q", "origin", "main"); g("fetch", "-q")
        base = g("rev-parse", "HEAD")

        ok("show reads the ref", "x = 1" in run("show", "svc", "main", "src/a.py")[1])
        ok("show lines", run("show", "svc", "main", "src/a.py", "--lines", "2:2")[1].count("\n") == 2)
        ok("show unknown ref is 2", run("show", "svc", "nope", "src/a.py")[0] == 2)
        ok("uses finds", "used in 1: svc" in run("uses", "rabbit", "--control", "import")[1])
        ok("uses control missing is not conclusive", run("uses", "zzz", "--control", "qqq")[0] == 1)
        ok("uses without control warns", "WARN" in run("uses", "zzz")[1])
        ok("uses bad regex is 2", run("uses", "(", "--control", "x")[0] == 2)
        ok("pins version, - and _ equal", "27.1.1+beta" in run("pins", "common-utils")[1])
        ok("pins nothing is a finding", run("pins", "other-lib")[0] == 1)
        ok("pins without the wheel suffix", "27.1.1+beta   requirements.txt:1" in run("pins", "common-utils")[1])
        ok("pins ref missing is unknown", run("pins", "common-utils", "--ref", "nope")[0] == 1)
        ok("flag block form", "chart: false x1" in run("flag", "USE_X", "--repos", "svc")[1])
        ok("flag inline form", "chart: true x1" in run("flag", "USE_Y", "--repos", "svc")[1])
        o = run("flag", "USE_X", "--repos", "svc", "--env-marker", "values-global.yaml")[1]
        ok("flag names the environment without it", "values/c/dev: true x1" in o and "not set in: values/c/prod" in o)
        g("worktree", "add", "-q", "--detach", os.path.join(t, "wt-svc"))
        ok("worktrees are not services", "wt-svc" not in run("pins", "common-utils")[1])
        g("worktree", "remove", os.path.join(t, "wt-svc"))
        ok("flag whole word", run("flag", "USE", "--repos", "svc")[0] == 1)
        ok("state clean and fresh", run("state", "svc")[0] == 0)
        ok("state stale", (os.utime(os.path.join(w, ".git/FETCH_HEAD"), (1, 1)), run("state", "svc"))[1][0] == 1)
        ok("diff with no change fails", run("diff", "svc")[0] == 1)

        g("checkout", "-q", "-b", "feat")
        put("src/a.py", "import rabbit\nx = 10\ny = 2\nif x:\n    y = 3\n")
        put("tests/test_a.py", "def test_a():\n    print('x')\n")
        g("add", "."); g("commit", "-qm", "[ABC-1] change")
        code, o = run("diff", "svc")
        ok("diff clean", code == 0 and "prod: 1 files" in o and "test: 1 files" in o)
        feat = g("rev-parse", "HEAD")
        put("src/crlf.py", read("src/crlf.py").replace("\r\n", "\n"))
        ok("diff EOL flip", "line endings changed" in run("diff", "svc")[1])
        g("checkout", "--", "src/crlf.py")
        put("src/crlf.py", read("src/crlf.py").replace("b = 2", "b = 5"))
        ok("diff CRLF edit kept is fine", run("diff", "svc")[0] == 0)
        g("checkout", "--", "src/crlf.py")
        token = "glpat-" + "A1b2C3d4E5f6G7h8"
        put("src/a.py", read("src/a.py") + f"t = '{token}'\nprint(t)\n")
        code, o = run("diff", "svc")
        ok("diff secret, value not printed", code == 1 and "gitlab token" in o and token not in o)
        ok("diff debug print is a warning", "debug print" in o)
        g("checkout", "--", "src/a.py")
        put(".npmrc", "x\n")
        ok("diff credential file", "credential file" in run("diff", "svc")[1])
        os.remove(os.path.join(w, ".npmrc"))
        put("requirements.txt", "https://packages.example/x/common_utils-0.0.522%2Bunstable.f.whl\n")
        ok("diff %2B", "encoded plus" in run("diff", "svc")[1])
        g("commit", "-qam", "[ABC-1] pin\n\nCo-Authored-By: Claude <noreply@anthropic.com>")
        ok("diff commit attribution is a warning", (lambda o: "WARN commit" in o and "FAIL commit" not in o)(run("diff", "svc")[1]))
        ok("diff commit attribution with --no-ai fails", (lambda r: r[0] == 1 and "FAIL commit" in r[1])(run("diff", "svc", "--no-ai")))
        ok("diff subject rule", "does not match" in run("diff", "svc", "--subject", r"^ABC-\d+: ")[1])
        ok("pins %2B fails", "FAIL %2B" in run("pins", "common-utils", "--ref", "feat")[1])
        ok("same differs", run("same", "svc", feat, "HEAD")[0] == 1)
        g("reset", "-q", "--hard", feat)
        put("README.md", "doc\n"); g("add", "."); g("commit", "-qm", "[ABC-1] doc")
        ok("same, only docs", run("same", "svc", feat, "HEAD") == (0, "  doc   README.md\nonly docs differ\n"))
        g("reset", "-q", "--hard", feat)

        g("checkout", "-q", "main"); put("src/a.py", "import rabbit\nx = 77\ny = 2\n"); g("commit", "-qam", "[ABC-2] other")
        g("push", "-q", "origin", "main"); g("fetch", "-q"); g("checkout", "-q", "feat")
        code, o = run("diff", "svc")
        ok("diff conflict with a moved main", code == 1 and "conflicts" in o and "behind origin/main by 1" in o)
        g("push", "-q", "-f", "origin", f"{base}:main"); g("fetch", "-q")
        g("push", "-q", "origin", f"{feat}:refs/heads/master"); g("fetch", "-q"); g("update-ref", "-d", "refs/remotes/origin/main")
        subprocess.run(["git", "-C", w, "remote", "set-head", "origin", "-d"], capture_output=True)
        ok("default branch with another name", "origin/master" in run("show", "svc", "main", "src/a.py")[1])
        g("fetch", "-q")

        lcov = os.path.join(t, "lcov.info")

        def cover(text):
            with open(lcov, "w") as h:
                h.write(text)
            return run("cover", "svc", lcov)

        c = cover("SF:/ci/build/src/a.py\nDA:1,1\nDA:2,1\nDA:4,1\nDA:5,0\nend_of_record\n")
        ok("cover finds the line not executed", c[0] == 1 and "src/a.py:5" in c[1] and "2 of 3" in c[1])
        ok("cover all executed", cover("SF:src/a.py\nDA:2,1\nDA:4,1\nDA:5,2\nend_of_record\n")[0] == 0)
        ok("cover file without data", "not in the coverage file" in cover("SF:src/z.py\nDA:1,1\nend_of_record\n")[1])
        ok("cover does not take another folder", "not in the coverage file" in cover("SF:/ci/lib/a.py\nDA:2,1\nend_of_record\n")[1])
        ok("cover empty run is 2", cover("SF:src/a.py\nend_of_record\n")[0] == 2)

        plan = os.path.join(t, "ABC-1-dev-plan.md")

        def ac(*rows, need="read"):
            with open(plan, "w") as h:
                h.write("| Other | x |\n|---|---|\n| a | b |\n\n| AC | What | Level | Evidence |\n|---|---|---|---|\n" + "\n".join(rows) + "\n")
            return run("ac", plan, "--need", need)

        ok("ac ready", ac("| AC1 | a | real | §1 |", "| AC2 | b | n/a | no-doc |", need="real")[0] == 0)
        ok("ac weakest", "weakest: unit (AC2)" in ac("| AC1 | a | real | §1 |", "| **AC2** | b | `unit` | §2 |")[1])
        ok("ac below", ac("| AC1 | a | unit | §1 |", need="real")[0] == 1)
        ok("ac without evidence", "without evidence" in ac("| AC1 | a | unit | – |")[1])
        ok("ac n/a without reason", ac("| AC1 | a | read | x |", "| AC2 | a | n/a | |")[0] == 1)
        ok("ac unknown level", "unknown level" in ac("| AC1 | a | done | x |", "| AC2 | a | read | x |")[1])
        ok("ac duplicated id", "duplicated" in ac("| AC1 | a | read | x |", "| AC1 | b | read | x |")[1])
        ok("ac no table is 2", (open(plan, "w").close(), run("ac", plan))[1][0] == 2)

        md = os.path.join(t, "ABC-1-pr-description-svc.md")

        def text(body, markers=True, *extra):
            with open(md, "w") as h:
                h.write(f"head\n<!-- PR-BODY-START -->\n{body}\n<!-- PR-BODY-END -->\n" if markers else body)
            return run("text", md, *extra)

        ok("text clean", text("## What\n2 files, 1 test files", True, "--repo", "svc")[0] == 0)
        ok("text wrong count", "but the diff has 2" in text("19 files", True, "--repo", "svc")[1])
        ok("text wrong production count", text("2 production files", True, "--repo", "svc")[0] == 1)
        ok("text attribution is a warning", (lambda r: r[0] == 0 and "WARN" in r[1])(text("tested by Claude")))
        ok("text attribution with --no-ai", text("tested by Claude", True, "--no-ai")[0] == 1)
        ok("text attribution trailer with --no-ai", text("Generated with [Claude Code](x)", True, "--no-ai")[0] == 1)
        ok("text normal sentence is fine", text("the report is generated with the exporter")[0] == 0)
        ok("text secret not printed", (lambda r: r[0] == 1 and token not in r[1])(text(f"use {token}")))
        ok("text markers", text("x", False)[0] == 1)
        ok("text internal host", text("on 10.1.2.3")[0] == 1)
        ok("text local md is a warning", "local .md" in text("see ABC-1-analysis.md")[1])
        ok("kind", [kind(x) for x in ("src/a.py", "test/x.test.js", "a/spec/b.ts", "package.json", "go.sum", "docs/a.md", "src/contest.py")]
           == ["prod", "test", "test", "build", "lock", "doc", "prod"])
    ROOT = saved
    for name, good in checks:
        if not good:
            print(f"FAIL {name}")
    print(f"{sum(g for _, g in checks)}/{len(checks)} ok")
    return 0 if all(g for _, g in checks) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog="storycoder.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("show"); p.add_argument("repo"); p.add_argument("ref"); p.add_argument("path"); p.add_argument("--lines")
    p = sp.add_parser("state"); p.add_argument("repos", nargs="+")
    p = sp.add_parser("uses"); p.add_argument("regex"); p.add_argument("--control"); p.add_argument("--repos"); p.add_argument("--limit", type=int, default=8)
    p = sp.add_parser("pins"); p.add_argument("package"); p.add_argument("--repos"); p.add_argument("--ref", default="main")
    p = sp.add_parser("flag"); p.add_argument("name"); p.add_argument("--repos", required=True, help="deployment / config repos")
    p.add_argument("--refs", default="main"); p.add_argument("--limit", type=int, default=4)
    p.add_argument("--env-marker", help="file name that marks an environment folder (e.g. values.yaml): lists the environments where the flag is unset")
    p = sp.add_parser("diff"); p.add_argument("repo"); p.add_argument("--base", default="main")
    p.add_argument("--no-ai", action="store_true", help="AI attribution is a FAIL"); p.add_argument("--subject", help="regex the commit subjects must match")
    p = sp.add_parser("same"); p.add_argument("repo"); p.add_argument("a"); p.add_argument("b")
    p = sp.add_parser("cover"); p.add_argument("repo"); p.add_argument("lcov"); p.add_argument("--base", default="main")
    p = sp.add_parser("ac"); p.add_argument("file"); p.add_argument("--need", choices=LEVELS, default="read")
    p = sp.add_parser("text"); p.add_argument("files", nargs="+"); p.add_argument("--repo"); p.add_argument("--base", default="main")
    p.add_argument("--no-ai", action="store_true", help="AI attribution is a FAIL")
    sp.add_parser("selftest")
    a = ap.parse_args(argv)
    if a.cmd == "ac" and not os.path.isfile(a.file):
        die(f"no such file: {a.file}")
    return globals()[f"cmd_{a.cmd}"](a)


if __name__ == "__main__":
    try:
        sys.exit(main() or 0)
    except BrokenPipeError:
        sys.exit(0)
