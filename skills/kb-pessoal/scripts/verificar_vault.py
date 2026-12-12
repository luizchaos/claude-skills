#!/usr/bin/env python3
"""Check an Obsidian vault written with the kb-pessoal conventions. Read-only.

Reports: wikilinks that point to no note, notes with the same name in different folders, notes without `type` or `tags` properties,
project folders missing from Home.md, possible secrets, and the tags in use (to reuse them).

Usage: python3 -I verificar_vault.py <vault> [--tags]
Exit code 1 when a problem is found.
"""
import os
import re
import sys
import unicodedata

SKIP_DIRS = {".obsidian", ".git", ".trash"}
CODE_RE = re.compile(r"(````.*?````|```.*?```|`[^`\n]*`)", re.S)
LINK_RE = re.compile(r"!?\[\[([^\]|#^]+)")
SECRET_RE = re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{30,}\b|\bptr_[A-Za-z0-9+/=]{20,}|\b(?:sk|sk-ant|sk-or)-[A-Za-z0-9_-]{16,}"
                       r"|\bgh[pousr]_[A-Za-z0-9]{20,}|\bglpat-[A-Za-z0-9_-]{16,}|\bAKIA[0-9A-Z]{16}\b|PRIVATE KEY-----")


def nfc(text):
    """Normalize to NFC so names typed in a note match file names on any OS (macOS may store NFD)."""
    return unicodedata.normalize("NFC", text)


def read_text(path):
    # Always UTF-8: on Windows the default encoding is cp1252 and accented links would not match.
    with open(path, encoding="utf-8", errors="replace") as fh:
        return nfc(fh.read())


def frontmatter(text):
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 4)
    if end < 0:
        return {}
    props, key = {}, None
    for line in text[4:end].splitlines():
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if m:
            key = m.group(1)
            props[key] = m.group(2).strip()
        elif key and line.strip().startswith("- "):
            props[key] = (props[key] + " " + line.strip()[2:]).strip()
    return props


def tag_list(value):
    return [t for t in re.split(r"[\s,\[\]\"']+", value or "") if t]


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    vault = os.path.expanduser(sys.argv[1])
    notes = {}
    for root, dirs, files in os.walk(vault):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            # Vault-relative path with "/" on every OS, as Obsidian writes it in links.
            rel = nfc(os.path.relpath(os.path.join(root, f), vault).replace(os.sep, "/"))
            notes[rel] = os.path.join(root, f)
    targets, seen = set(), {}
    for rel in notes:
        if rel.endswith(".md"):
            seen.setdefault(os.path.basename(rel), []).append(rel)
    for rel in notes:
        base, _ = os.path.splitext(rel)
        targets.update({rel, base, os.path.basename(rel), os.path.basename(base)})

    problems, tags = [f"duplicate    {' | '.join(sorted(r))}" for r in seen.values() if len(r) > 1], {}
    for rel, path in sorted(notes.items()):
        if not rel.endswith(".md"):
            continue
        text = read_text(path)
        props = frontmatter(text)
        in_templates = rel.startswith("Templates/")
        body = CODE_RE.sub("", text)
        for target in LINK_RE.findall(body):
            target = nfc(target.strip()).replace("\\", "/")
            if target not in targets and not in_templates and not target.startswith("<"):
                problems.append(f"broken link  {rel}  ->  [[{target}]]")
        if not in_templates and os.path.basename(rel) != "CLAUDE.md":
            if "type" not in props:
                problems.append(f"no type      {rel}")
            if not tag_list(props.get("tags")):
                problems.append(f"no tags      {rel}")
        for t in tag_list(props.get("tags")):
            tags[t] = tags.get(t, 0) + 1
        if SECRET_RE.search(text):
            problems.append(f"SECRET?      {rel}")

    home = os.path.join(vault, "Home.md")
    projects = os.path.join(vault, "Projetos")
    if os.path.isfile(home) and os.path.isdir(projects):
        home_text = read_text(home)
        for p in sorted(nfc(n) for n in os.listdir(projects)):
            if os.path.isdir(os.path.join(projects, p)) and f"[[{p}" not in home_text:
                problems.append(f"not in Home  Projetos/{p}")

    print("\n".join(problems) if problems else "vault ok")
    if "--tags" in sys.argv:
        print("\nTags in use:")
        for t, n in sorted(tags.items(), key=lambda x: (-x[1], x[0])):
            print(f"  {n:3d}  {t}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
