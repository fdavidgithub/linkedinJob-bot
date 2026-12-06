# Handoff — Busca em várias fontes (Gupy, Indeed, Glassdoor)

Spec: `docs/specs/2026-12-06-multi-source-job-search.md`
Plano: `docs/plans/2026-12-06-multi-source-job-search.md`

## Contexto

O Job Monitor Bot (PR #1, já mergeada na `develop`) busca vagas só no LinkedIn via JobSpy,
avalia com IA, gera currículo por vaga e pede aprovação no Telegram. Toda fonte de vagas vive
em `bot/sources/<fonte>/` atrás de `JobSource` (`bot/sources/base.py`), registrada em
`bot/sources/registry.py`. Leia o `CLAUDE.md` da raiz antes de começar: ele descreve cada
módulo e as regras do projeto.

O IP do usuário está bloqueado (429) na busca pública do LinkedIn, e o usuário usa muito a
Gupy. Esta tarefa adiciona Indeed e Glassdoor (JobSpy) e Gupy (cliente próprio), extraindo
o que é comum do LinkedIn para `bot/sources/jobboard/`.

## Pontos de atenção

1. **Refatoração sem mudança visível (Tarefa 1).** Os snapshots do LinkedIn em
   `tests/snapshots/` não podem mudar. Se um snapshot quebrar, a refatoração mudou o texto:
   corrija o código, não regrave.
2. **Dados existentes:** `data/linkedin_jobs.json`, `linkedin_state.json`,
   `linkedin_apply.json` e `linkedin_answers.json` mantêm nome e formato. Nada em `data/` é
   apagado ou renomeado.
3. **Abstração:** nada de `if source == "gupy"` em `main.py`, `telegram_dispatcher.py`,
   `notifier.py` ou `dry_run.py`. Diferenças entre fontes ficam nas subclasses.
4. **Sem evasão:** nenhum proxy, troca de IP, User-Agent de navegador ou "stealth". 403/429 →
   `blocked` + backoff da própria fonte.
5. **Gupy, Glassdoor e Indeed sem link externo: candidatura sempre manual.** Nunca abrir
   navegador para eles.
6. **Testes sem rede:** JobSpy por `scrape` fake, Gupy por `http_get` fake com
   `tests/fixtures/gupy_search.html`.
7. **Python 3.10** (CI/Docker); o venv local é 3.12 — evite APIs 3.11+.
8. **Prefixos de callback** novos (`in*`, `gd*`, `gp*`) não podem colidir com os existentes;
   o dispatcher levanta `ValueError` em prefixo duplicado.
9. **Idioma:** código novo em inglês; textos do Telegram em pt-BR.
10. **Não edite:** `.env`, `.env.example`, `README.md`, `CLAUDE.md`, `docs/guidelines/*`,
    `deploy/*`, `docs/application/version.md` (são de outras etapas ou do usuário).

## Linha de base dos testes (antes de qualquer mudança)

- Comando: `/home/fdavid/python_environments/linkedinJob-bot/bin/python -m pytest -o addopts= -q -p no:cacheprovider`
- Resultado em 2026-12-06, commit `d2a4832` (merge da PR #1): **259 passed, 1 skipped**, 0 falhas.
- Referência para o fim: **zero falhas**, snapshots existentes inalterados.

## Para o executor

- Worktree: `/mnt/storage/git/linkedinJob-bot/.worktrees/feat-multi-source-job-search`
- Branch: `feat/multi-source-job-search` (já checada; não crie outra nem troque de branch).
- PR: #PR_NUMBER (base `develop`, repositório `fdavidgithub/linkedinJob-bot`).
- Trailer da PR (manter sem alteração; pertence a quem planejou):

  ```text
  claude-session: d6e4d4e0-9712-45e7-aeec-24822659751a
  source: fdavidgithub/linkedinJob-bot
  ```

- Python: `/home/fdavid/python_environments/linkedinJob-bot/bin/python` (venv com
  `python-jobspy==1.5.0`). Testes: `<python> -m pytest`.
- Regras:
  - siga o `AGENTS.md`, as regras de commit da skill `git` e `docs/guidelines/testing.md`;
  - siga o plano tarefa a tarefa, na ordem (1 → 6); não implemente nada fora dele;
  - escreva os testes junto com o código e rode a suíte ao fim de cada tarefa;
  - um commit por tarefa, na branch atual, sem trailer de sessão; sem push, sem PR, sem merge;
  - não altere o trailer da PR;
  - não atualize a versão do projeto;
  - nunca leia nem edite `.env`/`.env.example`.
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
