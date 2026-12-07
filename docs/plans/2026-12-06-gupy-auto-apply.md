# Plano — Candidatura automática na Gupy

Spec: `docs/specs/2026-12-06-gupy-auto-apply.md`
Handoff: `docs/handoffs/2026-12-06-gupy-auto-apply.md`

Regras gerais para todas as tarefas:
- TDD (`docs/guidelines/testing.md`), estrutura plana de `tests/`, sem rede e sem navegador real.
- Um commit por tarefa (mensagem convencional, sem trailer).
- Rodar a suíte inteira ao fim de cada tarefa:
  `/home/fdavid/python_environments/linkedinJob-bot/bin/python -m pytest -o addopts= -q -p no:cacheprovider`.
- **Snapshots existentes não podem mudar.** `UPDATE_SNAPSHOTS=1` só para snapshots novos
  (confira com `git status tests/snapshots` que nenhum arquivo existente foi alterado).
- Código novo em inglês; textos do Telegram em pt-BR; Python 3.10.
- Nenhum `if source == "gupy"` em `main.py`, `dry_run.py`, `telegram_dispatcher.py` ou
  `notifier.py`: diferenças ficam nas subclasses.

## Tarefa 0 — Descoberta com a sessão do usuário (orquestrador, ANTES do executor)

**Concluída em 2026-12-06** (resultado na spec §5; fixtures em `tests/fixtures/gupy_*.html`).
Spec §5. Feita pelo Claude orquestrador com o usuário, não pelo executor.

1. O usuário exporta os cookies da Gupy (Cookie-Editor, logado em `*.gupy.io`).
2. O orquestrador converte os cookies num `storage_state` no scratchpad (fora do repositório)
   e percorre, com navegador visível, o `/apply` de uma vaga real **sem clicar no envio
   final**.
3. Registra na spec (§5 vira "verificado") a URL de validação da sessão, os passos, os
   rótulos, os seletores, o sinal de sucesso, o "já inscrito" e o pedido de completar o
   perfil.
4. Salva fixtures **anonimizadas** em `tests/fixtures/gupy_job_page.html` (página pública,
   descrição truncada) e `tests/fixtures/gupy_apply_*.html` (um arquivo por passo do
   formulário), e as commita (`test: add Gupy application fixtures`).

O executor só começa depois desta tarefa.

## Tarefa 1 — Canal automático genérico e limite diário

Spec RF4 e RF5.

1. Testes primeiro (`tests/test_auto_apply_limit.py`):
   - `max_auto_per_day` padrão 1: com um item da fila com `submitted_at` de hoje
     (`America/Sao_Paulo`), o `tick` não processa o segundo item `queued`. Ele continua
     `queued` e o aviso sai uma única vez, mesmo com dois ticks.
   - `submitted_at` de ontem não conta. Na virada do dia o item é processado. Use um relógio
     injetável: função de módulo `_now()` que o teste substitui.
   - `max_auto_per_day: 0` nunca processa. Valor negativo ou não inteiro é rejeitado como o
     padrão de validação da fonte.
   - `_mark_submitting` grava `submitted_at`.
   - LinkedIn com `external_form` continua enfileirando como hoje (`auto_channel` padrão).
2. Implementar no `bot/sources/jobboard/source.py`:
   - atributo `auto_channel = "external_form"`;
   - `deliver`: `channel == self.auto_channel and app_config.get("auto_apply")`;
   - `run_auto_application(item, facts, answers, on_submit, dry_run=False)` com o corpo atual
     da chamada a `apply_form.run_application`; o `tick` passa a chamá-la;
   - contagem diária e aviso (`views.daily_limit_text(job, limit)`, mensagem da spec RF5).
3. `config.example.yaml`: `max_auto_per_day: 1` comentado em `linkedin.application` e
   `indeed.application`.

## Tarefa 2 — Sessão e página pública da Gupy

Spec RF1 e RF2.

1. Testes primeiro:
   - `tests/test_import_cookies.py`: `--site gupy` filtra cookies de `gupy.io` e grava em
     `data/gupy_auth_state.json` (validador falso).
   - `tests/test_gupy_client.py`: `fetch_job_details` com `tests/fixtures/gupy_job_page.html`
     devolve `job_id`, `apply_url` no mesmo host, `open=True` e `steps` ordenados por `order`.
     `status != "published"` → `open=False`; `registerEndDate` no passado → `open=False`;
     HTML sem `__NEXT_DATA__`, HTTP ≠ 200 ou exceção → `None`. `http_get` falso.
2. Implementar `SITES["gupy"]` (validador pela URL da Tarefa 0) e `fetch_job_details` em
   `bot/sources/gupy/client.py`. Constante `GUPY_AUTH_PATH` num lugar só, importada pelos
   demais.
3. `.gitignore` (`data/gupy_auth_state.json`) e fixture `isolated` do `tests/conftest.py`.

## Tarefa 3 — Texto de apresentação e respostas por IA

Spec RF6.

1. Testes primeiro (`tests/test_ai_writer.py` e `tests/test_gupy_texts.py`, IA falsa):
   - `write_cover_letter`: JSON válido → texto. Texto com mais de 1500 caracteres → `None`.
     JSON inválido ou provedor ausente → `None`. A descrição vai escapada dentro de
     `<job_posting>`.
   - `answer_questions`: opção fora da lista → `None` para aquele `qid`; `qid` desconhecido é
     ignorado; `qid` faltando → `None`.
   - Validação: número que não está no perfil descarta o texto ou a resposta. Resposta vazia
     ou com mais de 1000 caracteres → `None`.
2. Implementar no `ai_writer.py` (sem mudar `evaluate_job`/`tailor_resume`) e a validação em
   `bot/sources/gupy/texts.py`, reaproveitando `resume._NUMBERS` e `profile.profile_text`.

## Tarefa 4 — Fluxo da candidatura no navegador

Spec RF7. Depende das fixtures da Tarefa 0.

1. Testes primeiro (`tests/test_gupy_apply.py`), com página falsa no padrão de
   `tests/test_linkedin_apply.py` e/ou `page.set_content` das fixtures, **sem rede**:
   - caminho feliz: perfil + resposta salva + resposta da IA + texto → `on_submit` chamado uma
     vez antes do clique → `applied`;
   - pergunta sem base → `needs_answers` só com ela, sem clicar em enviar;
   - salário por `apply_form._salary_value`, nunca pela IA;
   - login/CAPTCHA → `blocked` com o motivo de sessão; passo desconhecido → `blocked`;
   - sequência completa usando as fixtures `gupy_apply_*.html` na ordem do §5 da spec
     (rádios "Não" só quando vazios; pergunta `disabled` ignorada; `needs_answers` antes de
     "Salvar e continuar" nas perguntas da empresa);
   - vaga sem perguntas da empresa (pula do "Dados adicionais" direto para o modal);
   - erro depois do clique → `submitted_unconfirmed`; sem sinal de sucesso →
     `submitted_unconfirmed`;
   - `dry_run=True` → nunca clica em "Finalizar candidatura" **nem** no "Salvar e continuar"
     das perguntas da empresa (respostas definitivas); devolve `filled` com o texto e as
     respostas planejadas;
   - o contexto é criado com `storage_state=GUPY_AUTH_PATH` e sempre fechado.
2. Implementar `bot/sources/gupy/apply.py` com os seletores e textos da Tarefa 0 em
   constantes. Adicionar o campo opcional `filled` ao `apply_form.Outcome` (padrão lista
   vazia, sem quebrar os usos atuais).

## Tarefa 5 — `GupySource` automática e mensagens

Spec RF3 e RF8.

1. Testes primeiro (`tests/test_gupy_source.py`, snapshots novos):
   - sem `auto_apply` → `manual` (snapshot existente `gupy_candidatura_manual.json` inalterado);
   - sem `data/gupy_auth_state.json` → `manual` com o motivo; vaga fechada → `manual`;
   - com sessão → `auto_form`, item na fila com `application_url`, `gupy_steps` e
     `cover_letter` gerado uma vez (uma nova tentativa não chama a IA de novo);
   - falha dupla do texto → segue a candidatura automática sem texto gerado
     (`cover_letter=None`, o `textarea` não é mexido), e a mensagem de sucesso diz "Enviada
     sem texto de apresentação gerado" (spec RF6); não vai pro manual;
   - `tick` → `applied` → mensagem de sucesso com as próximas etapas (snapshot
     `gupy_candidatura_enviada.json`);
   - `blocked` por sessão → manual + aviso de reimportação, no máximo uma vez por dia
     (snapshot `gupy_sessao_expirada.json`);
   - resposta digitada no Telegram é salva e reaproveitada na vaga seguinte (critério 3 da
     spec).
2. Implementar em `bot/sources/gupy/source.py` (`auto_channel = "auto_form"`, `is_enabled`,
   `start`, `application_channel`, `run_auto_application`) e as mensagens em
   `JobBoardViews`.
3. `config.example.yaml`: seção `gupy.application` (spec RF10).

## Tarefa 6 — Dry run com navegador visível

Spec RF9.

1. Testes primeiro (`tests/test_dry_run.py`):
   - nenhuma fonte com `needs_browser` → não chama o Playwright (como hoje);
   - com `needs_browser` → `launch(headless=False)`; `--headless` → `True`; `start(browser)`
     chamado nas fontes que precisam; o navegador é fechado no fim;
   - falha ao abrir o Chromium → WARNING, a rodada segue sem simulação de candidatura;
   - `simulate_cycle` da Gupy com navegador falso: uma simulação por rodada, mensagem
     `[DRY RUN]` (snapshot `gupy_dry_run_candidatura.json`), `run_auto_application` com
     `dry_run=True` e nenhum registro em `data/<fonte>_jobs.json`/`_apply.json`.
2. Implementar em `bot/dry_run.py` e `JobBoardSource.simulate_cycle`.

## Fora do executor (etapas seguintes do pipeline)

- Documentação (Haiku): README e `docs/guidelines/architecture.md` conforme a spec RF10.
- Versão (`docs/application/version.md`): MINOR → `1.4.0`, no fim, pelo orquestrador.
- Validação real (usuário + orquestrador): `python bot/dry_run.py --once` com a sessão
  importada, e depois uma candidatura real escolhida pelo usuário.
