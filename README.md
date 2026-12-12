# claude-skills

Skills (Agent Skills) para o Claude.

| Skill | O que faz |
|---|---|
| [`advogado-analise-de-caso`](skills/advogado-analise-de-caso/SKILL.md) | Analisa um caso cível brasileiro a partir de áudios, vídeos, fotos e PDFs. Transcreve as gravações, renomeia e organiza as provas, e gera em `docs/` a linha do tempo, a análise jurídica, os trechos-chave, o texto de reclamação e os próximos passos |
| [`bughunt`](skills/bughunt/SKILL.md) | Investiga a causa raiz de um bug com você, sem mexer no código: tabela de afirmações, hipóteses com previsões, filtros de log (estilo OpenSearch/Kibana) conferidos contra o código, checagem dos exports (inclusive segredos), reprodução e a confiança na causa raiz em % a cada resposta. Script auxiliar com `lint`, `verify`, `summary`, `attr`, `secrets` e `confidence` |
| [`evernote-knowledge-base`](skills/evernote-knowledge-base/SKILL.md) | Salva conteúdo no Evernote como base de conhecimento: ingere documentos (Markdown/PDF) ou entregáveis da conversa (análises, resumos, transcrições), uma nota por documento com o texto integral convertido para ENML, tags reaproveitadas (sempre `Knowledge Base`) e PDFs anexados. Requer o conector do Evernote |
| [`evernote-public-notes-audit`](skills/evernote-public-notes-audit/SKILL.md) | Lista as notas de um caderno do Evernote compartilhadas por link (públicas), lendo o banco local do Evernote Web pelo Claude in Chrome, e, depois de perguntar, torna todas ou algumas privadas |
| [`investigacao-patrimonial`](skills/investigacao-patrimonial/SKILL.md) | Investigação patrimonial de devedor em processo judicial brasileiro: lê os autos, busca empresas, imóveis, outros bens, processos e pessoas vinculadas em fontes públicas e gera um dossiê com provas, linha do tempo e medidas recomendadas |
| [`kb-pessoal`](skills/kb-pessoal/SKILL.md) | Monta ou atualiza uma knowledge base pessoal no Obsidian a partir dos projetos e das sessões do Claude Code de cada computador: uma pasta por projeto com nota principal, notas de sessão e know-how, Home, tags e links. Lê repositórios, transcrições e memórias do Claude (com segredos mascarados) e confere o vault no fim. Também instala o CLAUDE.md global a partir do vault |
| [`storycoder`](skills/storycoder/SKILL.md) | Leva uma story da entrada ao PR mergeado com portões de aprovação: tabela de aceite, serviços e donos, PRs irmãos, flags por ambiente, plano, implementação num worktree, testes reais contra a base em todos os modos de flag e textos do PR. Script auxiliar com `uses`, `pins`, `flag`, `diff`, `same`, `cover`, `ac` e `text` |

## Como usar

- **No Claude (app):** em Configurações → Capabilities → Skills, faça upload da pasta da skill compactada em .zip (a pasta contém `SKILL.md` e, quando houver, `scripts/`).
- **No Claude Code:** copie a pasta para `~/.claude/skills/` (pessoal) ou `.claude/skills/` (projeto).

### Como plugin do Claude Code

Este repositório também é um marketplace de plugins (`.claude-plugin/marketplace.json`, nome `luizchaos`). Cada skill com `.claude-plugin/plugin.json` na sua pasta é um plugin: `kb-pessoal`, `bughunt`, `storycoder`, `investigacao-patrimonial` e `evernote-public-notes-audit`. Exemplo:

```bash
claude plugin marketplace add luizchaos/claude-skills
claude plugin install kb-pessoal@luizchaos
```

Ou, dentro de uma sessão: `/plugin install kb-pessoal --marketplace luizchaos/claude-skills`.

Para receber versões novas: `claude plugin marketplace update luizchaos` e `claude plugin update <plugin>@luizchaos`. Ao mudar uma skill, suba `version` em `skills/<skill>/.claude-plugin/plugin.json` e na entrada dela no `marketplace.json`.

Se a skill já estiver copiada em `~/.claude/skills/<skill>` ou instalada por outro plugin com o mesmo nome, remova a outra cópia depois de instalar, para não carregar duas vezes.

Os scripts de `bughunt` e `storycoder` têm autoteste: `python3 skills/bughunt/scripts/bughunt.py selftest` e `python3 skills/storycoder/scripts/storycoder.py selftest`.

## Estrutura

```
.claude-plugin/
  marketplace.json              # marketplace "luizchaos" (plugins deste repositório)
skills/
  advogado-analise-de-caso/
    SKILL.md                    # instruções da skill
    scripts/
      transcrever.py            # transcrição com faster-whisper (pt-BR)
      baixar_modelo_npm.sh      # baixa o modelo Whisper small via npm quando o Hugging Face está bloqueado
  bughunt/
    .claude-plugin/plugin.json
    SKILL.md                    # fluxo da investigação de causa raiz
    references/                 # filtros de log, entregáveis
    scripts/bughunt.py          # lint/verify de filtros, resumo de exports, segredos, confiança
  evernote-knowledge-base/
    SKILL.md                    # instruções da skill (usa o conector do Evernote)
  evernote-public-notes-audit/
    .claude-plugin/plugin.json
    SKILL.md                    # auditoria de notas públicas (Evernote Web + Claude in Chrome)
  investigacao-patrimonial/
    .claude-plugin/plugin.json
    SKILL.md                    # fases da investigação e modelo do dossiê
  kb-pessoal/
    .claude-plugin/plugin.json  # manifesto do plugin kb-pessoal
    SKILL.md                    # instruções da skill
    references/estrutura.md     # estrutura do vault, propriedades, tags e templates
    scripts/
      coletar_contexto.py       # junta repositórios, sessões e memórias do Claude por projeto
      verificar_vault.py        # links quebrados, propriedades, tags e segredos no vault
  storycoder/
    .claude-plugin/plugin.json
    SKILL.md                    # fluxo da story com portões de aprovação
    references/                 # testes, git e CI, entregáveis
    scripts/storycoder.py       # uses, pins, flag, diff, same, cover, ac, text
```

> Aviso: as skills `advogado-analise-de-caso` e `investigacao-patrimonial` organizam e analisam casos com apoio de IA e não substituem a orientação de um advogado. A `investigacao-patrimonial` usa só fontes públicas ou de acesso legítimo, para o processo em questão (LGPD art. 7º, VI).
