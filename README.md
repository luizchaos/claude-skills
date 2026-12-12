# claude-skills

Skills (Agent Skills) para o Claude.

| Skill | O que faz |
|---|---|
| [`advogado-analise-de-caso`](skills/advogado-analise-de-caso/SKILL.md) | Analisa um caso cível brasileiro a partir de áudios, vídeos, fotos e PDFs. Transcreve as gravações, renomeia e organiza as provas, e gera em `docs/` a linha do tempo, a análise jurídica, os trechos-chave, o texto de reclamação e os próximos passos |
| [`evernote-knowledge-base`](skills/evernote-knowledge-base/SKILL.md) | Salva conteúdo no Evernote como base de conhecimento: ingere documentos (Markdown/PDF) ou entregáveis da conversa (análises, resumos, transcrições), uma nota por documento com o texto integral convertido para ENML, tags reaproveitadas (sempre `Knowledge Base`) e PDFs anexados. Requer o conector do Evernote |
| [`kb-pessoal`](skills/kb-pessoal/SKILL.md) | Monta ou atualiza uma knowledge base pessoal no Obsidian a partir dos projetos e das sessões do Claude Code de cada computador: uma pasta por projeto com nota principal, notas de sessão e know-how, Home, tags e links. Lê repositórios, transcrições e memórias do Claude (com segredos mascarados) e confere o vault no fim. Também instala o CLAUDE.md global a partir do vault |

## Como usar

- **No Claude (app):** em Configurações → Capabilities → Skills, faça upload da pasta da skill compactada em .zip (a pasta contém `SKILL.md` e, quando houver, `scripts/`).
- **No Claude Code:** copie a pasta para `~/.claude/skills/` (pessoal) ou `.claude/skills/` (projeto).

### Como plugin do Claude Code

Este repositório também é um marketplace de plugins (`.claude-plugin/marketplace.json`, nome `luizchaos`). Hoje ele publica a skill `kb-pessoal` como plugin:

```bash
claude plugin marketplace add luizchaos/claude-skills
claude plugin install kb-pessoal@luizchaos
```

Ou, dentro de uma sessão: `/plugin install kb-pessoal --marketplace luizchaos/claude-skills`.

Para receber versões novas: `claude plugin marketplace update luizchaos` e `claude plugin update kb-pessoal@luizchaos`. Ao mudar a skill, suba `version` em `skills/kb-pessoal/.claude-plugin/plugin.json` e na entrada do `marketplace.json`.

Se a skill já estiver copiada em `~/.claude/skills/kb-pessoal`, remova a cópia depois de instalar o plugin, para não carregar duas vezes.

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
  evernote-knowledge-base/
    SKILL.md                    # instruções da skill (usa o conector do Evernote)
  kb-pessoal/
    .claude-plugin/plugin.json  # manifesto do plugin kb-pessoal
    SKILL.md                    # instruções da skill
    references/estrutura.md     # estrutura do vault, propriedades, tags e templates
    scripts/
      coletar_contexto.py       # junta repositórios, sessões e memórias do Claude por projeto
      verificar_vault.py        # links quebrados, propriedades, tags e segredos no vault
```

> Aviso: a skill `advogado-analise-de-caso` organiza e analisa casos com apoio de IA e não substitui a orientação de um advogado.
