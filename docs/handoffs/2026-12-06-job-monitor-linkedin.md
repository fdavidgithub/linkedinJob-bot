# Handoff — Job Monitor Bot (LinkedIn via JobSpy + currículo por vaga)

Spec: `docs/specs/2026-12-06-job-monitor-linkedin.md`
Plano: `docs/plans/2026-12-06-job-monitor-linkedin.md`

## Contexto

O repositório é o `99freelas-bot`: um processo Python 24/7 (`bot/main.py`) com fontes de
vagas plugáveis (`bot/sources/base.py` → `JobSource`, registradas em
`bot/sources/registry.py`), portão de aprovação no Telegram (`bot/approvals.py`,
`bot/telegram_dispatcher.py`, `bot/notifier.py`, `bot/telegram_api.py`), IA (Anthropic ou
Gemini, `bot/ai_writer.py`), e-mail SMTP (`bot/email_sender.py`), hot reload
(`bot/hot_reload.py`) e Docker. A arquitetura de fontes já resolve o que a migração pede:
o núcleo não sabe qual fonte é qual. O `CLAUDE.md` do repositório descreve tudo isso em
detalhe (e vai ser atualizado na etapa de documentação).

O usuário decidiu (spec §2): sair 99Freelas, Workana, GitHub e APinfo; entrar LinkedIn
(JobSpy); currículo gerado por vaga a partir do export de dados do LinkedIn; Easy Apply é
manual (currículo + link no Telegram); vaga com formulário externo, depois de aprovada, o bot
tenta candidatar sozinho e pergunta no Telegram o que não souber.

## Pontos de atenção

1. **JobSpy 1.5.0 no LinkedIn** ignora `is_remote`/`job_type`, não devolve `job_url_direct`
   nem flag de Easy Apply, e não levanta exceção em bloqueio (erro vai em `df.attrs`). O
   plano já trata cada um (spec §4). Não troque de versão.
2. **Entradas antigas** em `data/pending_approvals.json` (99Freelas sem `"source"`, GitHub,
   Workana) existem em produção. Nunca apagar, nunca entregar, nunca quebrar o loop por causa
   delas (Tarefa 1, itens 5–7 e 11).
3. **Nada de contornar proteção**: CAPTCHA, senha/conta, Cloudflare → manual. Não usar
   stealth, User-Agent falso no formulário externo, resolvedor de CAPTCHA.
4. **Nunca dizer "enviada" sem envio**: rótulos `manual`/`queued` (Tarefa 2) e
   `submitted_unconfirmed` (Tarefa 7).
5. **Prompt injection**: descrição da vaga só entra em prompt dentro de `<job_posting>`; a IA
   nunca decide ação; o preenchimento de formulário não usa IA.
6. **Python 3.10** no CI e no Docker (venv local é 3.12): evite APIs 3.11+.
7. **Idioma**: código novo em inglês (AGENTS.md); Telegram em pt-BR. O `CLAUDE.md` antigo diz
   "comentários em pt-BR" — o `AGENTS.md` prevalece para código novo.
8. **Estrutura de testes**: `docs/guidelines/testing.md` descreve `tests/units|integration|e2e`,
   mas o repositório usa `tests/` plano com `conftest.py` central (isolamento de `data/` e
   Telegram falso). Mantenha a estrutura plana atual; a etapa de documentação ajusta o
   `testing.md` ao que existe.
9. **`.env` / `.env.example`**: nunca leia nem edite `.env` (skill `git`); `.env.example` fica
   para a etapa de documentação. As variáveis novas (`SALARY_EXPECTATION_CLT`,
   `SALARY_EXPECTATION_PJ`, spec RF13) entram só no código e nos testes.
10. **Executor**: Codex com o modelo padrão configurado (`gpt-6.1-terra`), no lugar do
    OpenCode (sem limite no momento) — decisão do usuário. Plano aprovado em 2026-12-06,
    já com a pretensão salarial (Tarefa 7b).

## Linha de base dos testes (antes de qualquer mudança)

- Comando: `/home/fdavid/python_environments/linkedinJob-bot/bin/python -m pytest`
- Resultado em 2026-12-06, commit `f4ea081`: **468 passed, 1 skipped**, 0 falhas
  (370 warnings de `datetime.utcnow()` deprecated — preexistentes).
- A maior parte desses testes é das fontes removidas e sai junto com elas (plano, Tarefa 1).
  A referência para a nova suíte é: **zero falhas**.

## Para o executor (Codex)

- Worktree: `/home/fdavid/orca/workspaces/linkedinJob-bot/develop`
- Branch: `fdavidgithub/develop` (já checada; decisão do usuário — não crie outra).
- PR: **a definir** (o push e a PR para `pedroforadori/99freelas-bot` dependem de
  confirmação do usuário; o executor nunca faz push).
- Trailer da PR (manter sem alteração; pertence a quem planejou):

  ```text
  claude-session: d6e4d4e0-9712-45e7-aeec-24822659751a
  source: pedroforadori/99freelas-bot
  ```

- Venv: `/home/fdavid/python_environments/linkedinJob-bot` (já tem `python-jobspy==1.5.0`).
  Use sempre `/home/fdavid/python_environments/linkedinJob-bot/bin/python`.
- Arquivos não commitados do usuário na worktree (`.gitignore` modificado, `.envrc`,
  `docs/guidelines/`, `docs/application/`): **não commite nem altere**, exceto acrescentar
  linhas ao `.gitignore` (Tarefa 6) — nesse caso commite só as suas linhas com
  `git add -p` não interativo indisponível: faça `git diff .gitignore > /tmp/x.patch`, edite o
  patch para conter só as suas linhas e `git apply --cached`. Se não conseguir, deixe o
  `.gitignore` sem commitar e registre em Pendências.
- Regras:
  - siga o `AGENTS.md`, as regras de commit da skill `git` e `docs/guidelines/testing.md`
    (TDD), com a ressalva do ponto 8 acima;
  - siga o plano tarefa a tarefa, na ordem; não implemente nada fora dele;
  - escreva os testes junto com o código e rode a suíte ao fim de cada tarefa;
  - commits na branch atual, sem trailer de sessão; sem push, sem PR, sem merge;
  - não altere o trailer da PR;
  - não atualize a versão do projeto (`docs/application/version.md`);
  - não edite `README.md`, `CLAUDE.md`, `.env.example`, `deploy/README.md` nem `docs/guidelines/*`.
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
