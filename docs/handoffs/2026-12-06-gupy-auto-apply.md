# Handoff — Candidatura automática na Gupy

Spec: `docs/specs/2026-12-06-gupy-auto-apply.md`
Plano: `docs/plans/2026-12-06-gupy-auto-apply.md`

## Contexto

O Job Monitor Bot busca vagas em LinkedIn, Indeed, Glassdoor e Gupy, avalia com IA e pede
aprovação no Telegram. Na Gupy toda candidatura é manual hoje. Esta tarefa faz o ✅ do
usuário candidatar automaticamente na Gupy, usando a sessão importada por cookies, um texto
de apresentação e respostas gerados por IA, e um limite diário por plataforma. Leia
`AGENTS.md` e `docs/guidelines/architecture.md` antes de começar.

## Pontos de atenção

1. **O ✅ é a única confirmação.** Não crie etapa de revisão do texto no Telegram (decisão
   do usuário, spec G1).
2. **Nada muda com `auto_apply` desligado.** Os snapshots existentes não podem mudar. Se um
   quebrar, corrija o código, não regrave o snapshot.
3. **Grava antes de enviar:** `submitting` + `submitted_at` gravados antes do clique final;
   erro depois do clique = `submitted_unconfirmed`, nunca manual nem nova tentativa.
4. **Sem evasão:** nada de stealth, User-Agent de navegador, proxy, pausas aleatórias ou
   CAPTCHA. Login, CAPTCHA ou upload extra → `blocked` → manual.
5. **A IA nunca responde salário** e nunca inventa número. A validação descarta e cai na
   pergunta pelo Telegram (respostas) ou no manual (texto).
6. **Respostas digitadas pelo usuário são salvas** na base compartilhada
   (`data/linkedin_answers.json`). As respostas da IA não são salvas. Pretensão salarial
   digitada continua só em memória.
7. **Seletores da Gupy** só a partir das fixtures da Tarefa 0 (`tests/fixtures/gupy_apply_*.html`).
   Não invente seletores. Se faltar algo nas fixtures, pare e reporte como bloqueio.
8. **Abstração:** sem `if` por fonte no núcleo; `dry_run.py` só usa `needs_browser`/`start`.
9. **Testes sem rede e sem Chromium real.** O relógio do limite diário é injetável.
10. **Python 3.10** (CI/Docker); o venv local pode ser mais novo — evite APIs 3.11+.
    `zoneinfo` é permitido.
11. **Não edite:** `.env`, `.env.example`, `README.md`, `docs/guidelines/*`, `deploy/*`,
    `docs/application/version.md` (ficam para outras etapas ou para o usuário). Pode editar
    `config.example.yaml`, `.gitignore` e `tests/conftest.py`.

## Linha de base dos testes (antes de qualquer mudança)

- Comando: `/home/fdavid/python_environments/linkedinJob-bot/bin/python -m pytest -o addopts= -q -p no:cacheprovider`
- Resultado em 2026-12-06, commit `a3be826` (`develop`): **361 passed**, 0 falhas.
- Referência para o fim: **zero falhas**, snapshots existentes inalterados.

## Para o executor

**Executor desta tarefa: Codex (`gpt-6.1-terra`), por decisão do usuário (spec G10).** O
OpenCode está com o limite mensal esgotado. Esta decisão substitui, para esta tarefa, a regra
"Implementação → OpenCode" do `AGENTS.md`. O executor Codex implementa normalmente e entrega no
formato abaixo (o nome do bloco "ENTREGA OPENCODE" é mantido).

- Diretório: `/mnt/storage/git/linkedinJob-bot` (diretório principal; o usuário escolheu
  branch em vez de worktree).
- Branch: `feat/gupy-auto-apply` (já checada; não crie outra nem troque de branch).
- PR: #5 (base `develop`, repositório `fdavidgithub/linkedinJob-bot`).
- Trailer da PR (manter sem alteração; pertence a quem planejou):

  ```text
  claude-session: 03600108-f7ea-4e87-ab2b-2c07a5f434f1
  source: fdavidgithub/linkedinJob-bot
  ```
- Python: `/home/fdavid/python_environments/linkedinJob-bot/bin/python`.
- Pré-requisito: a Tarefa 0 (descoberta e fixtures) já está commitada pelo orquestrador.
- Regras:
  - siga o `AGENTS.md`, as regras de commit da skill `git` e `docs/guidelines/testing.md`;
  - siga o plano tarefa a tarefa, na ordem (1 → 6); não implemente nada fora dele;
  - escreva os testes junto com o código e rode a suíte ao fim de cada tarefa;
  - um commit por tarefa, na branch atual, sem trailer de sessão; sem push, sem PR, sem merge;
  - não atualize a versão do projeto;
  - nunca leia nem edite `.env`/`.env.example` nem `data/gupy_auth_state.json`.
- Formato da entrega:

  ```text
  === ENTREGA OPENCODE ===
  Status: concluido | parcial | bloqueado
  Commits: <hash curto — mensagem, um por linha>
  Testes: <comando exato> -> <resultado: N passaram, M falharam>
  Desvios do plano: <nenhum | lista>
  Pendências: <nenhuma | lista>
  === FIM ENTREGA ===
  ```
