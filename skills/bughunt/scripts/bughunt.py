#!/usr/bin/env python3
"""bughunt helper. Read-only on repos and exports, no network, never prints secret values.

  show <repo> <ref> <path> [--lines A:B]          print a file of a ref (no shell, no zsh modifiers)
  across <repo> <path> --refs a,b --control P     does the path (and --grep TEXT) exist on each ref
  lint <filters.md> --code repo@ref ...           check a filter file before sending it
  verify <filters.md> [--dir D]                   check the exports that came back
  summary <export> [--grep RE]                    per pod / message counts, first and last line
  attr <export> --id ID --key status              values that belong to the object with that id
  secrets <export>... [--redact DIR]              counts per category, optional redacted copies
  confidence --stage S n n n                      weakest link limited by the stage cap
  selftest
Repo: a name under $REPOS_HOME (default: the current directory) or a path.
Index checks: set BUGHUNT_INDEX_MAP="env=index,env2=index2" to check each row's namespace against its index.
Exit code: 0 ok, 1 findings, 2 usage or environment error.
"""
import argparse
import collections
import glob
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.environ.get("REPOS_HOME", os.getcwd())
CAPS = {"ticket": 40, "code": 70, "logs": 85, "logs-direct": 95, "reproduced": 98, "live": 99}

def index_map():
    """environment -> index, from BUGHUNT_INDEX_MAP="dev=nonprod-logs,uat=preprod-logs"."""
    m = {}
    for pair in os.environ.get("BUGHUNT_INDEX_MAP", "").split(","):
        env, _, idx = pair.partition("=")
        if env.strip() and idx.strip():
            m[env.strip().lower()] = idx.strip()
    return m


INDEX = index_map()
DECLARED = re.compile(r"(?i)\bindex\b\W{0,6}`([^`\s]+)`")


def word(name):
    return re.compile(r"(?<![\w.*-])%s(?![\w.*-])" % re.escape(name))


def indexes_in(text, known=()):
    """indexes the text names: declared as Index: `name`, or known names (map values, declared elsewhere)."""
    found = set(DECLARED.findall(text))
    for k in set(known) | set(INDEX.values()):
        if word(k).search(text):
            found.add(k)
    return found
FID = r"R\d+-[A-Za-z0-9]+"
TS = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[.\d]*Z? \| ")


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


# ------------------------------------------------------------------ git
def repo_dir(repo):
    for d in ((repo,) if os.path.isabs(repo) else (os.path.join(ROOT, repo), os.path.abspath(repo))):
        if os.path.exists(os.path.join(d, ".git")):
            return d
    die(f"not a git repo: {repo}")


def git(repo, *args):
    return subprocess.run(["git", "-C", repo_dir(repo), *args], capture_output=True, text=True, errors="replace")


def full_ref(repo, ref):
    # the remote branch first: local release branches are usually stale
    for r in (f"origin/{ref}", ref):
        p = git(repo, "rev-parse", "-q", "--verify", r + "^{commit}")
        if p.returncode == 0:
            return r, p.stdout.strip()[:9]
    die(f"{repo}: ref not found: {ref} (fetch it first)")


def cmd_show(a):
    ref, sha = full_ref(a.repo, a.ref)
    p = git(a.repo, "show", f"{ref}:{a.path}")
    if p.returncode:
        die(p.stderr.strip())
    lines = p.stdout.split("\n")
    lo, hi = (int(x) if x else None for x in a.lines.split(":")) if a.lines else (1, len(lines))
    print(f"# {a.repo} {ref} ({sha}) {a.path}")
    for n in range(lo or 1, min(hi or len(lines), len(lines)) + 1):
        print(f"{n:6d}  {lines[n - 1]}")


def cmd_across(a):
    bad = 0
    for r in a.refs.split(","):
        ref, sha = full_ref(a.repo, r.strip())
        control = git(a.repo, "cat-file", "-e", f"{ref}:{a.control}").returncode == 0
        p = git(a.repo, "show", f"{ref}:{a.path}")
        out = "present" if p.returncode == 0 else "ABSENT"
        if a.grep and p.returncode == 0:
            hits = [i for i, l in enumerate(p.stdout.split("\n"), 1) if a.grep in l]
            out += f", text at line {hits}" if hits else ", text NOT found"
        if not control:
            bad, out = 1, out + "  [CONTROL MISSING: result not valid]"
        print(f"{ref:28s} {sha}  {out}")
    return bad


# ------------------------------------------------------------------ filter files
def rows(text):
    for n, line in enumerate(text.split("\n"), 1):
        m = re.match(r"^\|\s*\**(%s)\**\s*\|" % FID, line)
        if m:
            yield n, m.group(1), line


def spans(line):
    return re.findall(r"`([^`]+)`", line)


def phrases(line):
    out = []
    for s in spans(line):
        out += re.findall(r'"([^"]{6,})"', s)
    return out


def issue_of(path):
    m = re.match(r"([A-Za-z][A-Za-z0-9]*-\d+)", os.path.basename(path)) or die("file name does not start with an issue key (ABC-123)")
    return m.group(1)


def literal_parts(phrase):
    """The phrase, then the pieces left once ids and interpolation-like parts are removed."""
    yield phrase
    cut = re.sub(r"\b[0-9A-Fa-f]{24,}\b|<[^>]+>|…", "\0", phrase)
    for p in sorted((x.strip(" :.,") for x in cut.split("\0")), key=len, reverse=True):
        if len(p) >= 8 and p != phrase:
            yield p


def find_in_code(phrase, code):
    bare = re.sub(r"[()\[\]]", "", phrase)
    skip = ("--", ":!*test*", ":!*CHANGELOG*", ":!*.md", ":!*openAPI*", ":!*swagger*")

    def grep(how, what):
        return [(repo, l) for repo, ref in code for l in git(repo, "grep", "-n", "-i", how, "-e", what, ref, *skip).stdout.split("\n") if l]

    for part in dict.fromkeys([*literal_parts(phrase), *literal_parts(bare)]):
        hits = grep("-F", part)
        if hits:
            return part, hits
    # parentheses dropped from the query: match the words with punctuation in between
    words = re.findall(r"[A-Za-z]{2,}", re.sub(r"\b[0-9A-Fa-f]{24,}\b", "", phrase))
    if len(words) >= 3:
        rx = r"[^A-Za-z]{1,4}".join(map(re.escape, words))
        hits = grep("-E", rx)
        if hits:
            return phrase, hits
    return None


def cmd_lint(a):
    text = open(a.file, encoding="utf-8").read()
    issue, fails, warns, ids = issue_of(a.file), [], [], []
    code = []
    for c in a.code:
        repo, _, ref = c.partition("@")
        code.append((repo, full_ref(repo, ref or "origin/main")[0]))
    doc_index = indexes_in(text)
    for n, fid, line in rows(text):
        ids.append(fid)
        tag = f"{fid} (line {n})"
        if "-DB" in fid:
            continue
        files = [s for s in spans(line) if re.search(r"\.(txt|csv|log|json)$", s)]
        if not files:
            fails.append(f"{tag}: no export file name")
        elif not all(f.startswith(f"{issue}_{fid}_") for f in files):
            fails.append(f"{tag}: export name must start with {issue}_{fid}_")
        low = " ".join(spans(line)).lower()
        ns = [e for e in INDEX if re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(e), low)]
        row_idx = {s for s in spans(line) if s in doc_index | set(INDEX.values())}
        idx = row_idx or doc_index
        if not row_idx and len(doc_index) > 1:
            warns.append(f"{tag}: the file names {sorted(doc_index)} and the row does not say which one")
        for e in ns:
            if idx and INDEX[e] not in idx:
                fails.append(f"{tag}: namespace '{e}' is in {INDEX[e]}, the filter says {sorted(idx)}")
        for ph in phrases(line):
            if re.fullmatch(r"[0-9A-Fa-f]{24,}", ph):
                warns.append(f"{tag}: query on an id alone, or joined by AND: ids glued with a dot will not match")
                continue
            if re.search(r"[()\[\]{}]", ph):
                warns.append(f'{tag}: punctuation is dropped by the analyzer: "{ph[:60]}"')
            if re.search(r"\b[0-9A-Fa-f]{24,}\b", ph):
                warns.append(f'{tag}: id inside the phrase: "{ph[:40]}…"')
            if not code:
                continue
            hit = find_in_code(ph, code)
            if not hit:
                (warns if ph.startswith("/") else fails).append(f'{tag}: text not found in the repos given (add the one that logs it?): "{ph[:70]}"')
            else:
                part, hits = hit
                if all(re.search(r"\.(debug|trace)\(", h) for _, h in hits):
                    warns.append(f'{tag}: only logged at DEBUG: "{part[:50]}"')
                at = [f"{os.path.basename(repo)} {':'.join(h.split(':', 3)[1:3])}" for repo, h in hits]
                print(f"  ok   {fid}: \"{part[:52]}\"")
                for x in at[:4]:
                    print(f"         {x}")
                if len(at) > 4:
                    print(f"         +{len(at) - 4} more: every place is a different hypothesis, or the text is too generic")
    if not ids:
        fails.append("no filter rows found (| R1-1 | … table)")
    if not code:
        warns.append("no --code given: the texts were not checked against the code")
    if not doc_index:
        fails.append("no index named (write Index: `name` in the file)")
    if not re.search(r"\bUTC\b", text):
        fails.append("no time zone (UTC) in the file")
    body = "\n".join(l for _, _, l in rows(text)).lower()
    if "must" not in body:
        fails.append("no must filter")
    if "control" not in body:
        fails.append("no control filter: zero hits in this round would prove nothing")
    for i, c in collections.Counter(ids).items():
        if c > 1:
            fails.append(f"{i}: duplicated id")
    for w in dict.fromkeys(warns):
        print("  WARN", w)
    for f in dict.fromkeys(fails):
        print("  FAIL", f)
    print(f"{len(ids)} filters, {len(set(fails))} FAIL, {len(set(warns))} WARN")
    return 1 if fails else 0


# ------------------------------------------------------------------ exports
def parse(path):
    """-> (header dict, list of row dicts). Rows empty when the shape is not recognised."""
    head, cols, data = collections.defaultdict(list), None, []
    for line in open(path, encoding="utf-8", errors="replace"):
        line = line.rstrip("\n")
        m = re.match(r"#\s*(filter|range \(UTC\)|query[^:]*|hits|note|pods|columns|source)[^:]*:\s*(.*)", line)
        if m:
            key = m.group(1).split(" ")[0]
            head[key].append(m.group(2))
            if key == "columns":
                cols = [re.sub(r"[@(].*?[ )]|\(.*", "", c).strip() or "timestamp" for c in m.group(2).split(" | ")]
                cols[0] = "timestamp"
        elif TS.match(line):
            parts = line.split(" | ", len(cols) - 1 if cols else 4)
            names = cols or ["timestamp", "level", "pod", "file:line", "message"]
            r = dict(zip(names, (p.strip() for p in parts)))
            r["message"] = parts[-1]
            data.append(r)
    return head, data


def exports_of(filters, folder):
    issue = issue_of(filters)
    by = collections.defaultdict(list)
    for f in sorted(glob.glob(os.path.join(glob.escape(folder), f"{issue}_R*"))):
        m = re.match(r"%s_(%s)_" % (re.escape(issue), FID), os.path.basename(f))
        if m:
            by[m.group(1)].append(f)
    return by


def cmd_verify(a):
    folder = a.dir or os.path.dirname(os.path.abspath(a.file))
    text, by, bad = open(a.file, encoding="utf-8").read(), exports_of(a.file, folder), 0
    wanted = [(fid, line) for _, fid, line in rows(text) if "-DB" not in fid]
    doc_index = indexes_in(text)
    ctrl = False
    for fid, line in wanted:
        pr = "must" if "must" in line.lower() else "control" if "control" in line.lower() else "optional"
        if not by.get(fid):
            print(f"{fid:6s} {pr:8s} MISSING"); bad |= pr != "optional"; continue
        for f in by[fid]:
            head, data = parse(f)
            name = os.path.basename(f)
            if f.endswith(".csv"):
                print(f"{fid:6s} {pr:8s} {name}: csv, read by hand"); continue
            if not head.get("hits"):
                print(f"{fid:6s} {pr:8s} {name}: shape not recognised, read by hand"); bad = 1; continue
            hits = sum(int(re.match(r"\d+", h).group()) for h in head["hits"] if re.match(r"\d+", h))
            notes = []
            if hits != len(data):
                notes.append(f"header says {hits} hits, file has {len(data)} lines")
            if hits and hits % 10000 == 0:
                notes.append("exactly a multiple of 10000: probably truncated")
            # "index X (uat is not in Y)": only the first index named is the one used
            used = re.search(r"\bindex\s+`?([^\s`,()]+)", " ".join(head.get("source", [])))
            want = {s for s in spans(line) if s in doc_index | set(INDEX.values())} or doc_index
            if used and want and used.group(1) not in want:
                notes.append(f"exported from {used.group(1)}, filter asked for {sorted(want)}")
            if hits == 0:
                notes.append("0 hits: valid only if the control of this round returned hits")
            if "control" in pr and hits:
                ctrl = True
            print(f"{fid:6s} {pr:8s} {name}: {hits} hits" + ("  !! " + "; ".join(notes) if notes else ""))
            for n in head.get("note", []):
                print(f"         note from the exporter: {n}")
            bad |= bool(notes)
    extra = sorted(set(by) - {w[0] for w in wanted})
    rnd = re.match(r"R\d+", wanted[0][0]).group() if wanted else ""
    for fid in extra:
        if fid.startswith(rnd):
            print(f"{fid:6s} extra    {', '.join(map(os.path.basename, by[fid]))}")
    if not ctrl:
        print("!! no control with hits in this round: zero-hit filters prove nothing yet"); bad = 1
    return int(bad)


def norm(m):
    m = re.sub(r"\b[0-9A-Fa-f]{24,}\b", "<ID>", m)
    m = re.sub(r"[0-9a-f]{8}-[0-9a-f-]{20,}", "<UUID>", m)
    return re.sub(r"\d+", "N", m)[:100]


def cmd_summary(a):
    _, data = parse(a.file)
    if not data:
        die("no rows recognised")
    rx = re.compile(a.grep) if a.grep else None
    data = [r for r in data if not rx or rx.search(r["message"])]
    pods, kinds = {}, collections.Counter()
    for r in data:
        p = r.get("pod", "?")
        x = pods.setdefault(p, [0, r["timestamp"], r["timestamp"], collections.Counter()])
        x[0] += 1; x[1] = min(x[1], r["timestamp"]); x[2] = max(x[2], r["timestamp"]); x[3][r.get("level") or "-"] += 1
        kinds[(p, r.get("level") or "-", r.get("file:line", ""), norm(r["message"]))] += 1
    print(f"{len(data)} rows, {len(pods)} pods. First/last are of THIS export (its query), not of the pod's life.")
    for p, x in sorted(pods.items(), key=lambda i: i[1][1]):
        print(f"  {x[1]} .. {x[2]}  {p}  {x[0]}  {dict(x[3])}")
    print("by message:")
    for (p, l, s, m), n in kinds.most_common(a.limit):
        print(f"  {n:6d}  {p[-24:]:24s} {l:8s} {s[-44:]:44s} {m}")


def objects_with_id(line, oid):
    for m in re.finditer(r"\{[^{}]*\}", line):
        if re.search(r'"id"\s*:\s*"%s"' % re.escape(oid), m.group()):
            yield m.group()


def attr_counts(path, oid, key):
    """(values in the id's own JSON object, values of other objects in the same lines)."""
    own, other = collections.Counter(), collections.Counter()
    k = re.compile(r'"%s"\s*:\s*"([^"]*)"' % re.escape(key))
    for line in open(path, encoding="utf-8", errors="replace"):
        if oid not in line:
            continue
        mine = list(objects_with_id(line, oid))
        for o in mine:
            own.update(k.findall(o)[:1])
        rest = line
        for o in mine:
            rest = rest.replace(o, "", 1)
        other.update(k.findall(rest))
    return own, other


def cmd_attr(a):
    own, other = attr_counts(a.file, a.id, a.key)
    print(f"{a.key} in the object of {a.id}: {dict(own)}  total {sum(own.values())}")
    print(f"{a.key} of OTHER objects in the same lines (do not count these): {dict(other)}")


# ------------------------------------------------------------------ secrets
_Q = r'\\*["\']?'
_KEYS = r"(?:[\w-]*password|passwd|pwd|client_secret|secret_id|[\w-]*secret|api_?key|access_token|refresh_token|id_token|client_token|wrapping_token|x-vault-token|vault_token|authorization|private_key|set-cookie)"
_MASK = r"(?!\*{2,}|<|\[?REDACTED|MASKED|null\b|None\b|true\b|false\b|undefined\b|\{|\[)"
PATTERNS = [
    ("SECRET", "credential value", re.compile(r"(?i)(%s%s%s\s*[:=]\s*%s)%s([^\s\"'\\,;}]{4,})" % (_Q, _KEYS, _Q, _Q, _MASK)), 2),
    ("SECRET", "bearer token", re.compile(r"(?i)(bearer\s+)([A-Za-z0-9._~+/-]{16,}=*)"), 2),
    ("SECRET", "jwt", re.compile(r"()(eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]*)?)"), 2),
    ("SECRET", "uri with credentials", re.compile(r"(\w+(?:\+srv)?://)([^/\s:@\"']+:[^/\s@\"']+)(?=@)"), 2),
    ("SECRET", "private key", re.compile(r"()(-----BEGIN [A-Z ]*PRIVATE KEY-----)"), 2),
    ("SENSITIVE", "vault lease / request id", re.compile(r'("(?:lease_id|accessor|request_id)\\*"\s*:\s*\\*")(?!<)([^"\\]{6,})'), 2),
    ("SENSITIVE", "vault dynamic user", re.compile(r'("username\\*"\s*:\s*\\*")(?!<)([vV][_-][^"\\]{6,})'), 2),
    ("PERSONAL", "e-mail", re.compile(r"()((?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+)"), 2),
]


def scan(text):
    c = collections.Counter()
    for sev, name, rx, _ in PATTERNS:
        n = len(rx.findall(text))
        if n:
            c[(sev, name)] += n
    return c


def redact(text, level):
    sev = {"SECRET": 0, "SENSITIVE": 1, "PERSONAL": 2}
    for s, _, rx, _g in PATTERNS:
        if sev[s] <= sev[level]:
            text = rx.sub(lambda m: m.group(1) + "<REDACTED>", text)
    return text


def cmd_secrets(a):
    total = collections.Counter()
    for f in a.files:
        text = open(f, encoding="utf-8", errors="replace").read()
        c = scan(text)
        total.update(c)
        blocking = {k: v for k, v in c.items() if k[0] != "PERSONAL"}
        if c:
            print(f"{os.path.basename(f)}: " + ", ".join(f"{s} {n} x{v}" for (s, n), v in sorted(c.items())))
        if a.redact and (blocking or a.personal):
            os.makedirs(a.redact, exist_ok=True)
            out = os.path.join(a.redact, os.path.basename(f))
            if os.path.abspath(out) == os.path.abspath(f):
                die("--redact must be another folder")
            new = redact(text, "PERSONAL" if a.personal else "SENSITIVE")
            open(out, "w", encoding="utf-8").write(new)
            left = {k: v for k, v in scan(new).items() if k[0] != "PERSONAL" or a.personal}
            print(f"   redacted copy: {out}  lines {text.count(chr(10))} -> {new.count(chr(10))}, left: {left or 0}")
    if not total:
        print("nothing found by the patterns (they do not prove absence)")
    return 1 if any(k[0] != "PERSONAL" for k in total) else 0


# ------------------------------------------------------------------ confidence
def overall(stage, links):
    return min(min(links), CAPS[stage])


def cmd_confidence(a):
    if any(not 0 <= x <= 99 for x in a.links):
        die("links go from 0 to 99")
    print(f"weakest link {min(a.links)}%, cap of stage '{a.stage}' {CAPS[a.stage]}%  ->  overall {overall(a.stage, a.links):g}%")


# ------------------------------------------------------------------ selftest
def cmd_selftest(_):
    ok = bad = 0

    def check(name, cond):
        nonlocal ok, bad
        ok, bad = (ok + 1, bad) if cond else (ok, bad + 1)
        if not cond:
            print("FAIL", name)

    planted = [
        '"password":"hunter2hunter2"', '\\"password\\":\\"hunter2hunter2\\"', "password=hunter2hunter2", "'db_password': 'hunter2hunter2'",
        '"client_secret":"abcd1234"', "Authorization: Basic YWJjZDoxMjM0", "X-Vault-Token: hvs.CAESIabcdefgh", "Bearer abcdefghijklmnop1234",
        "eyJhbGciOiJI.eyJzdWIiOiIx.sig", "mongodb+srv://user:pa55word@host/db", "-----BEGIN RSA PRIVATE KEY-----",
        '"lease_id":"database/creds/ABC/xyz123"', '"username":"v-kubernetes-app-abc123"',
    ]
    for p in planted:
        check(f"detects planted: {p[:24]}", any(k[0] != "PERSONAL" for k in scan(p)))
        check(f"redacts planted: {p[:24]}", not any(k[0] != "PERSONAL" for k in scan(redact(p, "SENSITIVE"))))
    for p in ['"password":"***"', '"password":null', "password: <REDACTED>", '"tokenCount":12', "no secrets here", '"passwordPolicy":{"min":8}']:
        check(f"ignores: {p}", not any(k[0] != "PERSONAL" for k in scan(p)))
    A, B = "A" * 32, "B" * 32
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "BUG-1_R1-1_x_uat.txt")
        open(f, "w").write(
            "# source: LogTool, index preprod-logs (uat is not in nonprod-logs)\n# hits: 2\n# note: query widened\n"
            "# columns: @timestamp (UTC) | level | app | pod | file:line | message\n"
            f'2026-01-01T00:00:00.1Z | INFO | app | pod-a | f:1 | returned [{{"id":"{B}","status":"deleted"}},{{"id":"{A}","status":"active"}}]\n'
            f'2026-01-01T00:00:01.1Z | ERROR | app | pod-b | f:2 | a | b {A}\n')
        head, data = parse(f)
        check("parse rows", len(data) == 2 and data[0]["pod"] == "pod-a" and data[1]["level"] == "ERROR")
        check("message keeps pipes", data[1]["message"].startswith("a | b"))
        check("parse note", head["note"] == ["query widened"])
        own, other = attr_counts(f, A, "status")
        check("attr own object only", own == {"active": 1} and other == {"deleted": 1})
        md = os.path.join(d, "BUG-1-log-filters-round1.md")
        open(md, "w").write("UTC, Index: `nonprod-logs`\n| R1-1 | **must** | `x` / `uat` | `\"some text here\"` | `BUG-1_R1-1_x.txt` |\n")
        env = dict(os.environ, BUGHUNT_INDEX_MAP="dev=nonprod-logs,uat=preprod-logs,prod=prod-logs")
        run = lambda *v: subprocess.run([sys.executable, "-I", __file__, *v], capture_output=True, text=True, env=env).stdout
        out = run("lint", md)
        check("lint flags index", "preprod-logs" in out and "FAIL" in out)
        check("lint flags missing control", "no control" in out)
        out = subprocess.run([sys.executable, "-I", __file__, "lint", md], capture_output=True, text=True, env={k: v for k, v in env.items() if k != "BUGHUNT_INDEX_MAP"}).stdout
        check("lint without a map does not invent an index error", "namespace 'uat'" not in out)
        out = run("verify", md)
        check("verify flags other index", "exported from preprod-logs" in out)
        check("verify shows exporter note", "query widened" in out)
        r = os.path.join(d, "repo")
        g = lambda *x: subprocess.run(["git", "-C", r, "-c", "user.name=t", "-c", "user.email=t@t", *x], capture_output=True)
        os.makedirs(r); g("init", "-q", "-b", "main"); os.makedirs(os.path.join(r, "src"))
        open(os.path.join(r, "src", "a.py"), "w").write('logger.warning(f"Item does not exist (from cache): {k}")\n')
        g("add", "-A"); g("commit", "-qm", "x")
        check("finds text with parentheses dropped", find_in_code("Item does not exist from cache", [(r, "main")]) is not None)
        check("finds text with an id in it", find_in_code(f"Item does not exist (from cache): {A}", [(r, "main")]) is not None)
        check("absent text is not found", find_in_code("this text was never logged", [(r, "main")]) is None)
        x = lambda *v: subprocess.run([sys.executable, "-I", __file__, "across", r, *v], capture_output=True, text=True).stdout
        c = os.path.join(d, "clone"); subprocess.run(["git", "clone", "-q", r, c], capture_output=True)
        open(os.path.join(r, "src", "new.py"), "w").write("x=1\n"); g("add", "-A"); g("commit", "-qm", "y")
        subprocess.run(["git", "-C", c, "fetch", "-q"], capture_output=True)
        out = subprocess.run([sys.executable, "-I", __file__, "across", c, "src/new.py", "--refs", "main", "--control", "src/a.py"], capture_output=True, text=True).stdout
        check("stale local branch does not win over origin", "present" in out and "origin/main" in out)
        open(md, "a").write("corrected later: Index: `preprod-logs`\n")
        out = run("lint", md)
        check("lint warns about two indexes", "does not say which one" in out)
        check("across present", "present" in x("src/a.py", "--refs", "main", "--control", "src/a.py"))
        check("across absent with valid control", "ABSENT" in x("no/such", "--refs", "main", "--control", "src/a.py"))
        check("across invalid control is flagged", "CONTROL MISSING" in x("no/such", "--refs", "main", "--control", "no/control"))
    check("confidence weakest link", overall("live", [99, 99, 70]) == 70)
    check("confidence cap", overall("code", [99, 99]) == 70)
    print(f"selftest: {ok} ok, {bad} failed")
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("show"); p.add_argument("repo"); p.add_argument("ref"); p.add_argument("path"); p.add_argument("--lines")
    p = sp.add_parser("across"); p.add_argument("repo"); p.add_argument("path"); p.add_argument("--refs", required=True); p.add_argument("--control", required=True); p.add_argument("--grep")
    p = sp.add_parser("lint"); p.add_argument("file"); p.add_argument("--code", action="append", default=[])
    p = sp.add_parser("verify"); p.add_argument("file"); p.add_argument("--dir")
    p = sp.add_parser("summary"); p.add_argument("file"); p.add_argument("--grep"); p.add_argument("--limit", type=int, default=30)
    p = sp.add_parser("attr"); p.add_argument("file"); p.add_argument("--id", required=True); p.add_argument("--key", required=True)
    p = sp.add_parser("secrets"); p.add_argument("files", nargs="+"); p.add_argument("--redact"); p.add_argument("--personal", action="store_true", help="redact e-mails too")
    p = sp.add_parser("confidence"); p.add_argument("--stage", choices=CAPS, required=True); p.add_argument("links", nargs="+", type=float)
    sp.add_parser("selftest")
    a = ap.parse_args()
    sys.exit(globals()["cmd_" + a.cmd](a) or 0)


if __name__ == "__main__":
    main()
