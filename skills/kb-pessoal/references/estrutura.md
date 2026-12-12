# Vault layout and note templates

## Folders

| Path | Content |
|---|---|
| `Home.md` | Index: table of projects (name, what it is, status), areas, resources, the vault conventions |
| `Projetos.base` | Obsidian Base listing projects and recent sessions |
| `Projetos/<Projeto>/<Projeto>.md` | Main note of a project |
| `Projetos/<Projeto>/Sessoes/AAAA-MM-DD <assunto>.md` | One note per work session |
| `Projetos/<Projeto>/Analises/<assunto> - analise.md` | Analysis: bug root cause, viability, investigation, comparison of options |
| `Projetos/<Projeto>/Planos/<assunto> - plano.md` | Development plan: files that change, tests, delivery order, risks, effort |
| `Projetos/<Projeto>/PRs/<assunto> - pr-<repo>.md` | Full description of a PR and its link |
| `Projetos/<Projeto>/Mensagens/<assunto> - <destino>.md` | Text ready to send (message, e-mail, post) and whether it was sent |
| `Projetos/<Projeto>/<know-how>.md` | Reusable knowledge of the project (release process, pitfalls) |
| `Areas/` | Ongoing subjects with no end date (homelab, legal, finance); a folder per subject when it has several notes |
| `Recursos/` | Reusable reference (`Recursos/Claude Code/CLAUDE.md` is the master copy of the global CLAUDE.md) |
| `Templates/` | `Projeto (template).md`, `Sessao (template).md` (Obsidian's Templates core plugin points here) |
| `Arquivo/` | Finished projects: move the whole folder here |

Create the `Analises/`, `Planos/`, `PRs/` and `Mensagens/` subfolders only when needed. Folder names are ASCII (`Areas`, `Sessoes`) so shell commands work the same everywhere; note names may have accents.

## Properties

| Property | Used in | Values |
|---|---|---|
| `type` | every note | `moc`, `projeto`, `sessao`, `analise`, `plano`, `pr`, `mensagem`, `conhecimento`, `area`, `referencia` |
| `projeto` | every note except the main one | `"[[<Projeto>]]"` |
| `status` | projects, areas | `ativo`, `pausado`, `planejamento`, `concluido`, `uso-pessoal`, or a short free value |
| `codigo` | projects | repository folder name (identifies the project on every computer) |
| `repo` | projects | remote URL |
| `stack` | projects | list |
| `versao` | projects with releases | latest released version |
| `created`, `updated` | projects, areas, references | `AAAA-MM-DD` |
| `date` | every note except main notes and areas | `AAAA-MM-DD` |
| `tags` | every note | list, see below |

## Tags

- The note type (`projeto`, `sessao`, `area`, `referencia`) plus 1 to 4 topics.
- Lowercase, no accents, hyphen between words: `android`, `macos`, `scraping`, `homelab`, `juridico`, `release`, `open-source`.
- Reuse the tags already in the vault (`verificar_vault.py <vault> --tags`); create a new one only when none fits.
- A topic that keeps coming back gets its own note in `Areas/` or `Recursos/`, linked from the notes about it.

## Links

- Between notes: `[[Nome da nota]]` or `[[Nome da nota|texto]]`. Note names are unique in the vault.
- To repository files: inline code with the path (`docs/adr/0002.md`), or a full GitHub URL.
- Every session links its project (property `projeto`); every main note lists its sessions.

## Templates

### `Templates/Projeto (template).md`

````markdown
---
type: projeto
status: ativo
codigo: <nome-da-pasta-do-repo>
repo: <https://github.com/...>
stack: []
created: {{date:YYYY-MM-DD}}
updated: {{date:YYYY-MM-DD}}
tags: [projeto]
---

# {{title}}

> Uma frase: o que é e para quem.

## Situação

- Status / versão atual:
- Onde roda:
- Próximo passo:

## Links

- Repositório:
- Pasta local: `~/dev/<codigo>`
- Docs no repo: `docs/`

## Stack e arquitetura

## Como rodar / publicar

## Decisões

| Data | Decisão | Onde está |
|---|---|---|

## Pendências

- [ ]

## Sessões
````

### `Templates/Sessao (template).md`

````markdown
---
type: sessao
projeto: "[[<Projeto>]]"
date: {{date:YYYY-MM-DD}}
tags: [sessao]
---

# {{title}}

## Pedido

## O que foi feito

## Decisões

## Resultado

- Commits / branch:
- PR:
- Release / deploy:
- Arquivos criados:

## Pendências e próximos passos

- [ ]
````

### `Projetos.base`

````yaml
filters:
  and:
    - 'type == "projeto"'
properties:
  note.status:
    displayName: Status
  note.stack:
    displayName: Stack
  note.updated:
    displayName: Atualizado
views:
  - type: table
    name: "Projetos"
    sort:
      - property: updated
        direction: DESC
    order:
      - file.name
      - status
      - stack
      - updated
  - type: table
    name: "Sessões recentes"
    filters:
      and:
        - 'type == "sessao"'
    limit: 30
    sort:
      - property: date
        direction: DESC
    order:
      - file.name
      - projeto
      - date
````
