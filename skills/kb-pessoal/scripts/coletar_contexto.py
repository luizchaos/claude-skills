#!/usr/bin/env python3
"""Collect what this computer knows about the user's projects, for writing knowledge-base notes.

Reads Claude Code session transcripts (~/.claude/projects/*/*.jsonl), Claude's memory files,
and the git repositories the sessions ran in (plus any extra folders to scan), and writes one
Markdown context file per project into --out. Secrets found in prompts are redacted.

Read-only: it never changes a repository, a transcript or the vault.

Usage:
  python3 -I coletar_contexto.py --out /tmp/kb-context [--scan ~/dev] [--since 2026-01-01] [--only tcc]
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import unicodedata
from collections import defaultdict

SECRET_PATTERNS = [
    r"\b\d{6,12}:[A-Za-z0-9_-]{30,}\b",            # Telegram bot token
    r"\bptr_[A-Za-z0-9+/=]{20,}",                   # Portainer API key
    r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}",           # OpenAI / OpenRouter / Stripe style
    r"\bsk-ant-[A-Za-z0-9_-]{16,}",                 # Anthropic
    r"\bgh[pousr]_[A-Za-z0-9]{20,}",                # GitHub tokens
    r"\bglpat-[A-Za-z0-9_-]{16,}",                  # GitLab tokens
    r"\bxox[abprs]-[A-Za-z0-9-]{10,}",              # Slack
    r"\bAKIA[0-9A-Z]{16}\b",                        # AWS access key id
    r"\bAIza[0-9A-Za-z_-]{30,}",                    # Google API key
    r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}",  # JWT
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----",
    r"\b(?i:password|senha|passwd|token|api[_-]?key|secret)\s*[:=]\s*\S+",
]
SECRET_RE = re.compile("|".join(SECRET_PATTERNS))
# Long random-looking strings (digits, upper and lower case, no separators), e.g. raw API keys.
LONG_RANDOM_RE = re.compile(r"(?<![\w./-])(?=[A-Za-z0-9+=_]*\d)(?=[A-Za-z0-9+=_]*[A-Z])(?=[A-Za-z0-9+=_]*[a-z])[A-Za-z0-9+=_]{32,}(?![\w./-])")


def nfc(text):
    return unicodedata.normalize("NFC", text)


def redact(text):
    text = SECRET_RE.sub("[REDACTED]", text)
    return LONG_RANDOM_RE.sub("[REDACTED]", text)


def run(cmd, cwd):
    try:
        out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=30,
                             encoding="utf-8", errors="replace")
        return nfc(out.stdout.strip()) if out.returncode == 0 else ""
    except Exception:
        return ""


def git_root(path):
    return run(["git", "rev-parse", "--show-toplevel"], path) if os.path.isdir(path) else ""


def head_file(path, limit):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return nfc(fh.read(limit))
    except OSError:
        return ""


def prompt_texts(entry):
    content = entry.get("message", {}).get("content")
    if isinstance(content, str):
        return [content]
    if isinstance(content, list):
        return [c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"]
    return []


def read_sessions(claude_dir, since):
    """Return {cwd: [session dict]} and {cwd: [memory file paths]}."""
    sessions = defaultdict(list)
    memories = defaultdict(list)
    for proj_dir in sorted(glob.glob(os.path.join(claude_dir, "projects", "*"))):
        proj_cwd = None
        for jsonl in sorted(glob.glob(os.path.join(proj_dir, "*.jsonl"))):
            sess = {"id": os.path.basename(jsonl)[:8], "first": None, "last": None,
                    "branches": set(), "prompts": [], "summaries": []}
            cwd = None
            with open(jsonl, encoding="utf-8", errors="replace") as fh:
                for raw in fh:
                    try:
                        e = json.loads(raw)
                    except ValueError:
                        continue
                    if e.get("type") == "summary" and e.get("summary"):
                        sess["summaries"].append(redact(e["summary"]))
                    if e.get("type") != "user" or e.get("isMeta") or e.get("isSidechain"):
                        continue
                    cwd = cwd or e.get("cwd")
                    ts = (e.get("timestamp") or "")[:10]
                    if e.get("gitBranch"):
                        sess["branches"].add(e["gitBranch"])
                    for t in prompt_texts(e):
                        t = t.strip()
                        if not t or t.startswith("<") or t.startswith("Caveat:"):
                            continue
                        if t.startswith("This session is being continued"):
                            # Compaction summary: keep a short piece, it may be all that is left.
                            t = re.sub(r"<[^>]+>[\s\S]*?</[^>]+>", " ", t)
                            sess["summaries"].append(redact(" ".join(t.split()))[:1500])
                            sess["first"] = sess["first"] or ts
                            sess["last"] = ts
                            continue
                        sess["first"] = sess["first"] or ts
                        sess["last"] = ts
                        sess["prompts"].append((ts, redact(" ".join(t.split()))[:600]))
            if not (sess["prompts"] or sess["summaries"]) or (since and (sess["last"] or "") < since):
                continue
            proj_cwd = proj_cwd or cwd
            sessions[cwd or proj_dir].append(sess)
        mem = sorted(glob.glob(os.path.join(proj_dir, "memory", "*.md")))
        if mem and proj_cwd:
            memories[proj_cwd].extend(mem)
    return sessions, memories


def repo_info(path):
    root = git_root(path) or path
    info = {"root": root, "is_git": bool(git_root(path))}
    if info["is_git"]:
        info["remote"] = run(["git", "remote", "get-url", "origin"], root)
        info["branch"] = run(["git", "branch", "--show-current"], root)
        info["tags"] = run(["git", "tag", "--sort=-v:refname"], root).splitlines()[:8]
        info["count"] = run(["git", "rev-list", "--count", "HEAD"], root)
        info["first"] = (run(["git", "log", "--reverse", "--format=%ad", "--date=short"], root).splitlines() or [""])[0]
        info["log"] = run(["git", "log", "-15", "--format=%ad %h %s", "--date=short"], root)
    files = sorted(os.listdir(root)) if os.path.isdir(root) else []
    info["files"] = [f for f in files if not f.startswith(".")][:40]
    info["docs"] = []
    docs = os.path.join(root, "docs")
    if os.path.isdir(docs):
        for r, _, fs in os.walk(docs):
            for f in fs:
                if f.endswith(".md"):
                    info["docs"].append(os.path.relpath(os.path.join(r, f), root))
    info["docs"] = sorted(info["docs"])[:60]
    for name in ("README.md", "readme.md", "README", "CLAUDE.md", "AGENTS.md"):
        p = os.path.join(root, name)
        if os.path.isfile(p) and name.lower() not in info:
            info[name.lower()] = redact(head_file(p, 2500))
    return info


def write_project(out_dir, path, info, sessions, memories):
    name = os.path.basename(info["root"].rstrip("/")) or "root"
    lines = [f"# {name}", "", f"- Path: `{info['root']}`"]
    if info.get("is_git"):
        lines += [f"- Remote: {info.get('remote') or '(none)'}", f"- Branch: {info.get('branch')}",
                  f"- Commits: {info.get('count')} (first {info.get('first')})",
                  f"- Tags: {', '.join(info.get('tags') or []) or '(none)'}"]
    else:
        lines.append("- Not a git repository")
    lines += ["", "## Files", " ".join(info["files"]) or "(folder not found on this computer)"]
    if info["docs"]:
        lines += ["", "## docs/", *[f"- {d}" for d in info["docs"]]]
    if info.get("log"):
        lines += ["", "## Recent commits", "```", info["log"], "```"]
    for key in ("readme.md", "readme", "claude.md", "agents.md"):
        if info.get(key):
            lines += ["", f"## {key} (first 2500 chars)", "````", info[key], "````"]
    if memories:
        lines += ["", "## Claude memory files"]
        for m in memories:
            lines += ["", f"### {os.path.basename(m)}", "````", redact(head_file(m, 4000)), "````"]
    if sessions:
        lines += ["", "## Sessions"]
        for s in sorted(sessions, key=lambda x: x["first"] or ""):
            lines += ["", f"### Session {s['id']} ({s['first']} to {s['last']}), branches: {', '.join(sorted(s['branches'])) or '-'}"]
            lines += [f"- Summary: {x}" for x in s["summaries"]]
            lines += [f"- [{ts}] {p}" for ts, p in s["prompts"]]
    fname = re.sub(r"[^A-Za-z0-9._-]+", "-", name) + ".md"
    with open(os.path.join(out_dir, fname), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    return name, fname, len(sessions)


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--scan", action="append", default=[], help="extra folder whose subfolders are projects (repeatable)")
    ap.add_argument("--since", default="", help="only sessions active on or after YYYY-MM-DD")
    ap.add_argument("--only", default="", help="only projects whose folder name contains this text")
    ap.add_argument("--claude-dir", default=os.path.expanduser("~/.claude"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    sessions, memories = read_sessions(a.claude_dir, a.since)
    by_root = defaultdict(lambda: {"sessions": [], "memories": []})
    for cwd, ss in sessions.items():
        by_root[git_root(cwd) or cwd]["sessions"].extend(ss)
    for cwd, ms in memories.items():
        by_root[git_root(cwd) or cwd]["memories"].extend(ms)
    for folder in a.scan:
        folder = os.path.expanduser(folder)
        for sub in sorted(glob.glob(os.path.join(folder, "*"))):
            if os.path.isdir(sub) and not os.path.basename(sub).startswith("."):
                by_root[git_root(sub) or sub]  # touch: adds projects without sessions

    index = ["# Context index", "", "| Project | Sessions | File |", "|---|---|---|"]
    for root in sorted(by_root):
        if a.only and a.only.lower() not in os.path.basename(root).lower():
            continue
        data = by_root[root]
        name, fname, n = write_project(a.out, root, repo_info(root), data["sessions"], data["memories"])
        index.append(f"| {name} | {n} | {fname} |")
    with open(os.path.join(a.out, "INDEX.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(index) + "\n")
    print("\n".join(index))


if __name__ == "__main__":
    main()
