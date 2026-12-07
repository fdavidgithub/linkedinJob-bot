# Handoff — Chave única de IA (PROVIDER_API_KEY) e suporte ao OpenRouter

Spec: `docs/specs/2026-12-07-provider-api-key-openrouter.md`
Plano: `docs/plans/2026-12-07-provider-api-key-openrouter.md`

## Contexto

O bot usa IA (`bot/ai_writer.py`) para avaliar vagas, adaptar currículo, escrever carta de
apresentação e responder perguntas da Gupy. Hoje cada provedor lê a sua chave
(`ANTHROPIC_API_KEY`, `GEMINI_API_KEY`). O usuário quer uma chave única (`PROVIDER_API_KEY`),
o OpenRouter como terceiro provedor e o Gemini como padrão. A implementação do OpenRouter já
existe no commit `15476ec` de `fdavidgithub/99freelas-bot`:

```bash
gh api repos/fdavidgithub/99freelas-bot/commits/15476ecd4b150fdabc9158dca8aac6e994704d13 \
  --jq '.files[] | select(.filename|test("ai_writer.py$|test_openrouter.py$")) | .patch'
```

## Pontos de atenção

1. **Sem rede nos testes.** Troque `requests.post` por fake com `monkeypatch`.
2. **Não altere prompts, limites de tokens das funções de vaga nem o formato JSON.**
3. **Compatibilidade:** variáveis antigas continuam aceitas com aviso de obsoleta; `PROVIDER_API_KEY`
   tem precedência.
4. **Python 3.10** (CI/Docker): evite APIs 3.11+.
5. **Não edite:** `.env` (não versionado, é do usuário), `README.md`, `docs/guidelines/*`,
   `deploy/*`, `docs/application/version.md` (ficam para a etapa de documentação). Pode editar
   `bot/ai_writer.py`, `tests/*`, `.env.example` e `config.example.yaml`.
6. O nome do app enviado ao OpenRouter é genérico (`linkedinJob-bot`); nada de dados pessoais.

## Para o usuário (após o merge)

Renomear no `.env` real a chave atual (`GEMINI_API_KEY=...` ou `ANTHROPIC_API_KEY=...`) para
`PROVIDER_API_KEY=...`. Até lá o bot segue funcionando com aviso de obsoleta.

## Para o executor

- Worktree: `/mnt/storage/git/linkedinJob-bot/.worktrees/feat-provider-api-key-openrouter`
- Branch: `feat/provider-api-key-openrouter` (já checada)
- PR: ver `gh pr view` na branch (aberta pelo orquestrador).
- Trailer da PR, que deve ser mantido sem alteração (é de quem planejou):
  ```
  claude-session: 25859048-74cb-4897-96ad-5bfb21039525
  source: fdavidgithub/linkedinJob-bot
  ```
- Linha de base dos testes (antes de qualquer mudança):
  - Comando: `/home/fdavid/python_environments/linkedinJob-bot/bin/python -m pytest -o addopts= -q -p no:cacheprovider`
  - Resultado: 525 passaram, 1 pulado, 0 falhas.
- Escopo do executor: Tarefas 1 a 4 do plano. A Tarefa 5 (documentação e versão) é de outra etapa.
- Regras: siga `AGENTS.md`, a skill `git` (commits) e `docs/guidelines/testing.md` (TDD); commits na
  branch atual sem trailer de sessão; sem push, sem PR, sem merge; não atualize a versão.
- Formato da entrega:
  ```
  === ENTREGA EXECUTOR ===
  Status: concluido | parcial | bloqueado
  Commits: <hash curto — mensagem, um por linha>
  Testes: <comando exato> -> <resultado: N passaram, M falharam>
  Desvios do plano: <nenhum | lista>
  Pendências: <nenhuma | lista>
  === FIM ENTREGA ===
  ```
