---
name: "kb-pessoal"
description: "Build or update a personal Obsidian knowledge base from the projects and Claude Code sessions on this computer: one folder per project with a main note, session notes and reusable know-how, plus Home, tags and links. Use when the user asks to create, fill, catch up or check their knowledge base / vault / notes from their projects or sessions, or to install their global CLAUDE.md on a new computer, even without naming the skill. Triggers in English or Portuguese (crie as notas da knowledge base, atualize minha KB, gere os .md do Obsidian com base nos meus projetos e sessões, documente esse projeto no vault, kb pessoal)."
---

You turn what a computer knows about the user's projects (git repositories, Claude Code session transcripts, Claude's memory files) into notes in the user's personal Obsidian vault. The vault is shared between computers, so you **add to it and merge**, never rebuild it.

## Tools and scripts

- `scripts/coletar_contexto.py`: read-only. Writes one Markdown context file per project (git remote, branch, tags, commits, README, `docs/` list, memory files, every user prompt of every session with dates) plus `INDEX.md`. Redacts tokens and keys.
- `scripts/verificar_vault.py`: read-only. Lists broken `[[links]]`, notes without `type`/`tags`, project folders missing from `Home.md`, possible secrets, and (with `--tags`) the tags in use.
- `references/estrutura.md`: the vault layout, properties, tag rules and the note templates. Read it before writing the first note.

Run the scripts with `python3 -I <skill-dir>/scripts/<script>.py`. Put their output in the session's scratchpad or a temporary folder, never in the vault or a repository.

## Workflow

### 1. Find the vault

`$KB_VAULT` if set; otherwise `~/dev/kb-personal/Personal`. If neither exists, ask the user once where the vault is (or whether to clone it from its git remote) and suggest setting `KB_VAULT`. Never create a second vault.

If the vault is a git repository with a remote, run `git pull --rebase --autostash` at the repository root first. If it conflicts, stop and tell the user.

If the vault has no `Home.md`, `Projetos/` or `Templates/`, create the layout from `references/estrutura.md`.

### 2. Collect the context

```bash
python3 -I <skill-dir>/scripts/coletar_contexto.py --out <scratch>/kb-context --scan ~/dev
```

Add `--scan` for every other folder that holds projects on this computer (ask if unsure), `--only <name>` for a single project, `--since YYYY-MM-DD` to catch up from a date. Read `INDEX.md`, then each project file.

Also run `verificar_vault.py <vault> --tags` to see the existing tags and project folders.

### 3. Decide, per project

- Match each project to an existing note by the `codigo` property of `Projetos/*/<Projeto>.md` (the repository folder name, the same on every computer). Search the vault for the remote URL too, in case the folder name differs.
- Existing project: **update** its main note (status, version, links, decisions, pending items, session list) and add only the sessions that are not there yet (compare dates and subjects). Keep what other computers wrote.
- New project: create `Projetos/<Nome legível>/<Nome legível>.md` and `Sessoes/`, and add a row to the table in `Home.md`.
- Not a code project (legal case, research, home infrastructure): a note in `Areas/` (one folder per subject when it has several notes).
- Work for an employer or client: ask before writing anything; by default it stays out of the personal vault.
- Third-party repository only used, not developed: short note with `status: uso-pessoal`.
- When unsure what a project is or whether it belongs, ask instead of guessing.

### 4. Write the notes

Follow `references/estrutura.md`. For each project:

- **Main note**: one-line description, situation (status, version, where it runs, branch), links (repo, local folder, releases), stack and architecture, how to run and publish, decisions with where they are recorded, pending items as `- [ ]`, list of session, analysis and plan notes.
- **One session note per session** (`Sessoes/AAAA-MM-DD <assunto>.md`, date of the session's first prompt): what was asked (paraphrase the prompts), what was done, decisions, result (commits, branch, PR numbers and links, releases, deploys, files), pending items. A session spanning several days or subjects may be split by subject.
- **Analysis and plan notes** when a session produced one (viability study, root cause, comparison of options, phased plan): `Analises/<assunto> - analise.md`, `Planos/<assunto> - plano.md`. When the full study already lives in the repository's `docs/`, write a short note that summarizes the conclusion and links the doc instead of copying it.
- **PR notes** (`PRs/<assunto> - pr-<repo>.md`) only when the description is worth keeping apart from GitHub; otherwise list the PRs with links in the session and main notes.
- **Know-how notes** for anything reusable found in memory files or sessions (release steps, pitfalls, commands), linked from the main note.
- Facts come from the context files only: git, READMEs, docs, memories, prompts. Do not invent versions, results or dates; write "não verificado" when a prompt shows an intent but not the outcome.
- Write in the vault's language (Portuguese unless the vault says otherwise).

### 5. Never put in the vault

- Secrets of any kind, even redacted placeholders: write only where the secret is kept (`~/dev/.portainer`, `.env`). If a prompt shows a secret was pasted in a chat, add a pending item to rotate it, without the value.
- Personal identifiers of third parties (CPF, documents, tax returns): keep a pointer to the folder where they are.
- Work content from an employer or client, unless the user said so.

### 6. Check and finish

1. `python3 -I <skill-dir>/scripts/verificar_vault.py <vault>`: fix every broken link, missing property, missing Home row and suspected secret.
2. Update the session note of the knowledge base project itself (`Projetos/Knowledge Base pessoal/Sessoes/`) with what was added from which computer.
3. If the vault is a git repository with a remote: `git add -A && git commit -m "kb: <assunto>" && git push`. If the push fails, tell the user; never force.
4. Tell the user what was created and updated (projects, sessions, areas), what was left out and why, and the questions still open.

## Installing the global CLAUDE.md on a computer

The master copy is `<vault>/Recursos/Claude Code/CLAUDE.md`. When the user asks to set up a computer, or when `~/.claude/CLAUDE.md` differs from it:

1. Show the difference (`diff`) and ask before replacing.
2. Back up the current file (`~/.claude/CLAUDE.md.bak-AAAA-MM-DD`), then copy the master copy to `~/.claude/CLAUDE.md` (Windows: `%USERPROFILE%\.claude\CLAUDE.md`).
3. If the vault is not at `~/dev/kb-personal/Personal`, tell the user to set `KB_VAULT` in their shell profile.
4. Secrets the CLAUDE.md points to (for example files in `~/dev/`) are not in the vault: tell the user which ones to copy to this computer.
