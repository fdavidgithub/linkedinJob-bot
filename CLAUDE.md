# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## O que é

Um monitor de vagas de emprego em Python (**Job Monitor Bot**). Pesquisa vagas em quatro sites —
LinkedIn, Indeed e Glassdoor (pela biblioteca JobSpy, sem navegador) e Gupy (página pública de busca,
cliente próprio) —, deduplica entre as fontes, filtra por regras, avalia cada vaga com IA contra o
perfil do usuário (export de dados do LinkedIn) e manda as boas pro Telegram para aprovação humana.
Ao aprovar: gera um currículo `.docx` por vaga e encaminha a candidatura pelo canal certo (manual para
Easy Apply/Indeed Apply, Glassdoor e Gupy; formulário externo automático com perguntas no Telegram; ou
e-mail). **Nada é enviado sem o clique do usuário** — o portão de aprovação é o núcleo do bot.

Base: adaptação do `99freelas-bot` (https://github.com/pedroforadori/99freelas-bot). As fontes de
proposta do 99Freelas, Workana, GitHub e APinfo foram removidas (ver `docs/specs/2026-12-06-job-monitor-linkedin.md`).
Feito para rodar continuamente (24/7) via Docker num servidor.

Idioma: **código novo** (nomes, comentários, logs, mensagens de erro) em **inglês** (regra do
`AGENTS.md`). **Textos do Telegram para o usuário em pt-BR.** Código existente em pt-BR não é
traduzido só por mexer nele; docs (README, CLAUDE.md, `docs/guidelines/`) em pt-BR.

## Setup e comandos

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
playwright install chromium        # só se application.auto_apply estiver ligado

cp .env.example .env               # Telegram, IA, SMTP e SALARY_EXPECTATION_* (não commitar)
cp config.example.yaml config.yaml # buscas, filtros e fontes (linkedin/indeed/glassdoor/gupy), caminho do export

python bot/dry_run.py [--once] [--no-resume]   # simulação: busca e avalia de verdade, NUNCA candidata/envia
python bot/main.py                             # bot de verdade (a partir da raiz do repo, não de dentro de bot/)
python bot/import_cookies.py --site linkedin caminho/export.json   # sessão do LinkedIn (não usada pela busca)
```

Rode primeiro localmente com `HEADLESS=false` no `.env` se for testar o formulário automático.

Deploy via Docker:
```bash
docker compose up -d --build
docker compose logs -f
```

**Testes (pytest) — rode antes de reiniciar o bot** (`pip install -r requirements-dev.txt`, depois
`python -m pytest`). Nada toca rede, Playwright ou o `data/` real: `tests/conftest.py` isola `data/`
num `tmp_path`, troca o Telegram por um fake que grava cada chamada (`requests.post`) e troca
`time.sleep` por no-op. `tests/snapshots/` guarda o texto/teclado exato das mensagens do Telegram — se um snapshot
quebrar, é mudança visível pro usuário; só regrave (`UPDATE_SNAPSHOTS=1 python -m pytest`) quando a
mudança for intencional, nunca pra "consertar" um refactor. O fixture `api` do conftest é o único
ponto dos testes que sabe onde cada função mora. Não há linter nem build.

**Produção: VPS Always Free da Oracle** (ver `deploy/README.md`). Push/merge na `master` →
`.github/workflows/deploy.yml` roda os testes e faz `git push --force` pro repositório do servidor
(`receive.denyCurrentBranch=updateInstead`, caminho `/home/ubuntu/99freelas-bot` no workflow); o hook
`deploy/post-receive` faz rebuild só se mudar Docker/`requirements.txt`, senão o hot reload aplica.
`.env`, `config.yaml` e `data/` do servidor ficam fora do git. O bot NÃO deve rodar no PC ao mesmo
tempo que no servidor (mesmo bot do Telegram). O `docker-compose.yml` define `container_name: job-monitor-bot`
(antes `99freelas-bot`): o nome muda no próximo `docker compose up -d` no servidor.

## Arquitetura

O bot roda um loop `while True` em `bot/main.py`, dormindo um intervalo aleatório entre varreduras
(`CHECK_INTERVAL_*`) e, entre elas, um loop interno que checa cliques do Telegram
(`APPROVAL_POLL_INTERVAL_SECONDS`, default 20). Tudo que é específico de uma **fonte** (LinkedIn,
Indeed, Glassdoor, Gupy, e-mail manual) vive em `bot/sources/<fonte>/`, atrás da interface `JobSource`
(`bot/sources/base.py`) — o núcleo (loop, portão de aprovação, roteamento do Telegram) nunca pergunta
"qual fonte é essa?". Os sites de vagas (LinkedIn, Indeed, Glassdoor, Gupy) são subclasses de
`JobBoardSource` (`bot/sources/jobboard/source.py`), que implementa a varredura, a deduplicação, o
canal de candidatura e o formulário; as fontes concretas são finas. Cada módulo tem uma responsabilidade única:

- `main.py` — ponto de entrada, só orquestra: carrega config/env, abre o Chromium **só se alguma fonte
  ativa tiver `needs_browser`** (hoje: LinkedIn e Indeed, quando `application.auto_apply` está ligado;
  Glassdoor e Gupy nunca precisam), chama `start(browser)` de
  cada fonte via `_SourceStarter` (False ou exceção → só ESSA fonte fica fora e é tentada de novo a cada
  varredura; notifica `source_disabled`/`source_started`), roda `run_cycle` de cada fonte ativa via
  `_CycleGuard` (try/except com contador de falhas consecutivas POR fonte — notifica `cycle_error`/
  `cycle_recovered` só na 1ª falha e na recuperação) e, no loop interno, `background_tick`:
  `dispatcher.poll()` + `process_pending_approvals(fora_do_ar)` + `tick(config)` de cada fonte, cada
  etapa com seu próprio `_protegido` (erro numa não faz as outras perderem a vez). Registra `SIGTERM`
  como `KeyboardInterrupt` (parada limpa com notificação). Hot reload só entre ticks.
- `dry_run.py` — mesmo modelo de fontes, mas chama `simulate_cycle(config, seen, with_resume)` de cada
  fonte com `supports_dry_run`. Não abre navegador, não grava em `data/<fonte>_jobs.json` nem em
  `pending_approvals.json`; o que viu fica em `data/dry_run_seen.json`. Mensagens com prefixo
  `[DRY RUN]` e sem botões; no máximo um `.docx` por fonte e por rodada (`--no-resume` desliga). Cada fonte envia o próprio aviso de bloqueio/falha e o resumo da rodada, com a sua tag (a própria fonte envia; `dry_run.py` não sabe de fonte). Todo módulo usa `get_logger(__name__)` (nunca `logging.getLogger` direto, senão INFO/arquivo somem); `tests/test_logging_setup.py` cobre. Não respeita
  `monitoring.interval_minutes` (só `CHECK_INTERVAL_*`).
- `sources/base.py` — o contrato `JobSource` (Strategy + Template Method). A fonte implementa:
  `run_cycle(config)` (varredura — só pede aprovação, nunca envia), `render_approval(project, proposal)`
  → (texto, teclado), `deliver(entry)` (envio de verdade → `(sucesso, detalhe)`, ou `(None, motivo)`
  = adiado), `on_delivered`/`on_rejected` (registro). Opcionais: `is_enabled(config)`, `start(browser)`,
  `tick(config)`, `owns_id`, `editable_fields` (`EditableField`: código de 1 char no `callback_data`),
  `callback_routes()` (prefixo → `CallbackRoute(arity, handler)`), `handle_reply`, `handle_message`,
  `retry_preparation`, `already_delivered`, `on_deferred`, `max_poll_interval`, `urgent`,
  `supports_dry_run`/`simulate_cycle`, `require_message_id`. Partes comuns: `queue_for_approval`
  (grava `project["source"]`, manda a mensagem, `approvals.add_pending`; com `require_message_id`
  não enfileira se o Telegram falhar), `resolve_approval` (rejeitado → `on_rejected`; aprovado →
  `already_delivered`? → `deliver` → `on_delivered` → `resolve` ou `mark_failed`), `notify`,
  `MAX_QUEUED_PER_CYCLE`.
- `sources/registry.py` — `ALL_SOURCES` (o ÚNICO lugar que lista as fontes; hoje `[LinkedInSource(),
  IndeedSource(), GlassdoorSource(), GupySource(), EmailManualSource()]`), `enabled_sources(config)`, `source_of(project)` (pelo campo `"source"`),
  `source_for_id(id)` (por `owns_id`). Fica fora de `sources/__init__.py` (vazio) pra evitar import
  circular.
- `sources/jobboard/` — núcleo comum dos sites de vagas:
  - `source.py` — `JobBoardSource(JobSource)`. Atributos de classe por fonte: `name`, `display_name`, `tag`,
    `section` (seção do `config.yaml`), `id_prefix`, `callback_prefix`, `client`, `store`, `answers`, `views`.
    `run_cycle` respeita o intervalo persistido (`store.last_search`, backoff dobrando por bloqueio, até 8×);
    por vaga: `accept_job` → duplicata (`store.duplicate_reason` e `cross_source_duplicate_reason`) → `filter`
    → `ai_writer.evaluate_job` → `min_score` → `queue_for_approval` (teto `max_per_cycle`, checado antes da IA;
    vaga acima do teto não é registrada nem avaliada, volta na próxima busca; se o Telegram falhar depois da
    avaliação, a vaga fica `notify_failed` com a avaliação e o próximo ciclo reenvia sem chamar a IA).
    `application_channel(job, config)` → `"external_form"` | `"email"` | `"manual"`; o padrão (LinkedIn) é: Easy
    Apply → manual; link externo lido da página pública (`fetch_application_url`) → `external_form`; sem link e
    `apply_by_email` com e-mail → `email`; resto → manual. `deliver` usa esse canal: fila de formulário
    (`answers.set_item`, `store.update_status(... "applying")`), e-mail (`email_sender.send`) ou manual
    (`lidone`-style, com "✅ Já me candidatei"). `tick` processa uma candidatura por vez com
    `apply_form.run_application` (contexto de navegador novo, sem cookies); máx. 3 rodadas de perguntas, depois
    manual. `callback_routes`: `<prefixo>done`, `<prefixo>qa`, `<prefixo>manual`. `handle_reply` recebe a
    resposta a uma pergunta (texto livre, `force_reply`). `already_delivered` impede reenvio após crash.
    Estados da fila (`<fonte>_apply.json`): `processing` (nunca clicou em enviar → reexecuta), `submitting`
    (gravado ANTES do clique → num crash vira `submitted_unconfirmed`), `failed` (erro de validação) e
    `manual_failed` (pacote manual não entregue); os dois últimos voltam por `retry_preparation`. `blocked` →
    manual; erro depois do clique → `submitted_unconfirmed`, nunca manual. Respostas de pretensão digitadas no
    Telegram ficam em `_salary_answers` (só em memória).
  - `jobspy_client.py` — adaptador JobSpy, parametrizado por `site_name`: `build_settings(config, section,
    site_name)` (valida o `config.yaml`; `ConfigError`), `build_queries` (produto `keywords × locations`;
    `easy_apply` e `country_indeed`), `search` (passada normal com descrição + passada extra `easy_apply=True`
    sem descrição, só se `detect_easy_apply`; bloqueio (403/429/"blocked") interrompe a busca da fonte na hora,
    sem espera; erro comum tenta até 3 vezes (15 s/30 s, teto de 60 s de espera por busca); `SearchResult.blocked`),
    `normalize_row(row, now, id_prefix)` (DataFrame → dict sem tipos do pandas; `is_remote` verdadeiro → `remote`,
    senão `detect_workplace`; `salary_estimated` = `salary_source == "estimated"`; em busca brasileira — `country` brazil ou
    local `Brasil`/`Brazil` — `fix_brazilian_location` troca "Cidade, UF, USA" por "..., Brazil", pois o JobSpy lê todo "XX"
    como estado americano), `detect_workplace` (remote/hybrid
    pt+en; nunca infere presencial), `normalize_url`, `fetch_application_url` (lê o `code#applyUrl` da página
    pública da vaga; link do próprio LinkedIn é recusado), `_public_host`.
  - `store.py` — `JobStore(name)`: `data/<name>_jobs.json` (registro por vaga, escrita atômica + `RLock`) e
    `data/<name>_state.json` (última busca + `blocked_streak`). `duplicate_reason`: mesmo id, mesma URL
    normalizada, ou mesma impressão `empresa+título` (`fingerprint`) nos últimos `dedupe_republished_days`.
    `cross_source_duplicate_reason`: a mesma impressão em registro de outra fonte de vagas (motivo
    `duplicate:<fonte>`), dentro do `dedupe_republished_days` da fonte atual.
  - `answers.py` — `ApplyQueue(name)` → `data/<name>_apply.json` (fila/estado das candidaturas em andamento) e
    a base de respostas compartilhada `data/linkedin_answers.json` (nome mantido; chave = rótulo normalizado).
  - `views.py` — `JobBoardViews(tag, source_name, callback_prefix, ...)`: textos/teclados do Telegram com a tag
    da fonte (`approval_text` com nota, salário, "(estimativa do Glassdoor)", "Sua pretensão (CLT|PJ)" quando
    há; `send_manual_application`, `ask_question`, `notify_failure`, textos do dry run).
- `sources/linkedin/` — `LinkedInSource(JobBoardSource)`: `site_name="linkedin"`, `id_prefix="li-"`, tag
  `[LinkedIn]`, `callback_prefix="li"` (`lidone`/`liqa`/`limanual`). Registro em `data/linkedin_jobs.json` e
  `data/linkedin_state.json`, fila em `data/linkedin_apply.json`. `client.py`, `store.py`, `answers.py` e
  `views.py` são fachadas que reexportam o `jobboard` com os valores do LinkedIn (mantidas porque o fixture `api`
  e os testes dependem delas).
  - `apply_form.py` — preenchimento de formulário externo, **conservador**, usado por qualquer fonte com link
    externo: `FIELD_RULES` (campo → dado do perfil, por rótulo normalizado), `contract_regime` (CLT/PJ por
    rótulo, pela vaga ou pelo `employment_type` `clt`/`pj` da Gupy), `_salary_value`, `plan(fields, facts,
    answers, ...)` (o que preencher, o que perguntar, o que bloqueia), `detect_blockers` (CAPTCHA/login/iframe de
    Turnstile → `blocked`), `run_application` (até 5 passos; sucesso só com texto de confirmação que não existia
    antes do envio). Os seletores do formulário estão aqui (não há `site_selectors.py`). `JS_EXTRACT` ainda não foi
    validado contra formulários reais.
- `sources/indeed/` — `IndeedSource(JobBoardSource)`: `site_name="indeed"`, `id_prefix="in-"`, tag `[Indeed]`,
  `callback_prefix="in"`. `country` padrão `brazil`. `application_channel`: `job_url_direct` público e fora de
  `indeed.com` → `external_form` (link vem da busca, sem `fetch_application_url`); sem isso → `email` (se
  `apply_by_email` e e-mail na vaga) ou `manual` ("Candidatura simplificada").
- `sources/glassdoor/` — `GlassdoorSource(JobBoardSource)`: `site_name="glassdoor"`, `id_prefix="gd-"`, tag
  `[Glassdoor]`, `callback_prefix="gd"`. `fetch_description=True`; `detect_easy_apply` e `easy_apply_only` forçados
  a `False`; `application_channel` sempre `manual`; `is_enabled` desliga `auto_apply` (sem navegador).
- `sources/gupy/` — `GupySource(JobBoardSource)`: `id_prefix="gp-"`, tag `[Gupy]`, `callback_prefix="gp"`, sem
  JobSpy. `client.py` próprio: `build_settings(config)` (`ConfigError`; `search.keywords`, `include_talent_pool`,
  `monitoring` com intervalo mínimo de 15 min, `max_per_cycle`), `search(settings, http_get=requests.get)` (uma
  requisição por termo em `https://portal.gupy.io/job-search/term=<termo>`, timeout 30 s, só a 1ª página; 403/429
  → `blocked` e para; outro erro ou HTML sem `__NEXT_DATA__` → erro registrado e segue), `parse_page`,
  `normalize_job` (host da `jobUrl` tem de terminar em `.gupy.io`; `workplaceType` `on-site` → `onsite`; `type`
  `vacancy_type_effective`/`vacancy_legal_entity` → `clt`/`pj`). `accept_job` descarta banco de talentos (sem
  `include_talent_pool`) e prazo vencido, sem registrar. `application_channel` sempre `manual`; `is_enabled`
  desliga `auto_apply`.
- `sources/email_manual/` — e-mail manual pra recrutador: `Nome, Assunto, email` no chat do bot
  (`parse_request`; só o `TELEGRAM_CHAT_ID`). **Não é fonte de vagas** (`is_enabled` = False, não varre
  nada): existe pra reaproveitar o portão de aprovação (prévia com ✅/❌, campos editáveis `e`
  destinatário e `a` assunto, `deliver` = `email_sender.send`, "🔄 Tentar de novo"). Texto em
  `email_manual.texto`; anexo e `copia_para_mim` também em `email_manual` (com fallback para
  `apinfo_jobs.email`, resquício — ver "Dívida conhecida"). Id `me-<epoch ms>`.
- `telegram_api.py` — transporte puro da Bot API (`send_message`, `call`, `send_with_keyboard`,
  `send_document`, `edit_text`, `edit_reply_markup`, `answer_callback`, `static_label_keyboard`,
  `single_button_keyboard`, offset do `getUpdates` em `data/telegram_offset.json`, `esc`). Nunca levanta
  exceção. **Não renomear pra `telegram.py`** (colidiria com pacote de terceiros quando roda
  `python bot/x.py`).
- `telegram_dispatcher.py` — `TelegramDispatcher(ALL_SOURCES, config).poll()`: short-poll
  (`getUpdates` com `timeout=0`, nunca long-poll — bloquearia a única thread). Rotas genéricas:
  `approve:`/`reject:` (grava a decisão em `approvals` ANTES de tudo), `editf:<código>:<id>` + reply
  (prompt com `force_reply`, correlação por `approvals.find_by_prompt_message_id`), `retry:<id>`
  (entrada `"failed"` → volta pra `"approved"`; senão `source_for_id(id).retry_preparation`).
  Prefixos próprios vêm de `callback_routes()`; prefixo duplicado → `ValueError` na inicialização.
  Mensagem solta → primeira fonte cujo `handle_message` retorne True; reply que não é prompt de
  edição → primeira cujo `handle_reply` retorne True. Callback desconhecido → só responde o clique.
  Nunca toca o Playwright.
- `approvals.py` — fila de propostas aguardando decisão, em `data/pending_approvals.json` (escrita
  atômica). `add_pending`, `record_decision` (gravado IMEDIATAMENTE no clique, antes de qualquer envio:
  uma aprovação não se perde se o processo cair — `process_pending_approvals` a retoma), `approve_with_proposal`,
  `update_proposal`, `set_pending_edit`/`find_by_prompt_message_id`, `mark_failed`/`retry_failed`
  (`mark_failed` só descarta, após 7 dias, falhas de fontes registradas — entradas legadas nunca), `get_decided_unresolved`, `resolve`. Entradas de fontes removidas (sem
  `"source"` ou com nome antigo) ficam no arquivo e respondem "fonte removida" — nunca são entregues.
- `notifier.py` — só notificações comuns a todas as fontes, falhando sempre em silêncio:
  `notify_activity` (log de atividade no Telegram, desligável com `ACTIVITY_LOG_TELEGRAM=false`),
  `install_error_forwarding` (WARNING/ERROR de qualquer módulo vira mensagem, com dedupe de 60s),
  `notify_bot_status(event, detail, simulated)` (só transições: `started`, `stopped`, `stopped_error`,
  `cycle_error`, `cycle_recovered`, `source_disabled`, `source_started`, `reloaded`),
  `send_approval_message` e `finalize_approval_message` (troca só o teclado pelo rótulo final).
- `ai_writer.py` — chamadas à IA (Anthropic ou Gemini, `resolve_provider(config)`: `ai.provider`/`ai.model`,
  com fallback para `proposal.ia_*`). `evaluate_job` (JSON validado: `score` 0–100 inteiro, `summary`,
  `strengths`, `gaps`; qualquer desvio → `None`, a vaga segue como "avaliação indisponível") e
  `tailor_resume` (JSON com `language`, `headline`, `summary`, `skills`, `positions[{index, bullets}]`).
  A descrição da vaga vai entre `<job_posting>` como dado não confiável; o system prompt manda ignorar
  instruções dentro dela. Pretensão salarial entra no prompt de `evaluate_job`, nunca no currículo.
- `profile.py` — lê o export do LinkedIn (pasta ou `.zip`, caminho em `profile.linkedin_export`):
  `Profile.csv` e `Positions.csv` obrigatórios; demais CSVs opcionais; tolera "Notes:" antes do cabeçalho
  e BOM; texto fora do alfabeto latino (ex: cirílico) gera um WARNING por carga, só com arquivo/coluna/linhas. `load_profile` (cache por assinatura de arquivos), `profile_text` (texto pro prompt),
  `salary_expectations()` (lê `SALARY_EXPECTATION_CLT/PJ` do ambiente a cada chamada — **nunca gravado
  em `data/` nem em log**), `parse_money`, `format_brl`.
- `resume.py` — gera o `.docx` por vaga em `data/linkedin/resumes/<id>/` (python-docx; escrita atômica).
  Fatos vêm só do perfil. `validate_tailoring` descarta habilidade fora do perfil, cargo com índice
  inexistente e bullet com número que não existe na descrição original daquele cargo; resumo/headline
  com número fora do perfil volta ao original. IA falhou → currículo sem personalização, sinalizado
  (`warnings`). `detect_job_language` (pt/en por palavras comuns; ambíguo = pt). Datas "Mês AAAA" do export saem no
  idioma do currículo (`format_date`/`date_range`: `jan 2022 – atual`/`Jan 2022 – Present`; só o ano e o que não
  der pra interpretar passam como estão).
- `filter.py` — `is_match(job, filters, now)` → `(bool, motivo)`: idade máxima, `require_all`,
  `require_any`, `exclude_keywords`, `exclude_companies`, `countries` (último trecho de `location` com aliases brasil/usa/eua; só país conhecido
  identifica, o resto passa; remota não é exceção), `remote_only` (+ `accept_unknown_workplace`),
  `workplace_types`, `employment_types`, `seniority`, `min_salary` (só quando a vaga informa salário e a
  moeda bate; normalizado pra mensal conforme `salary_interval`, desconhecido = mensal). Idade máxima em dias
  inteiros (`published_at` é só data). Lista vazia/`null` = não filtra. Sem IA. `effective_filters(filters,
  config)` soma `global_filters.exclude_companies` (topo do `config.yaml`, vale pra todas as fontes) ao da fonte.
- `email_sender.py` — SMTP (`SMTP_*`, `EMAIL_FROM`, `EMAIL_FROM_NAME`): `send(to, subject, body, attachment,
  body_html, bcc)` → `(ok, detalhe)`, nunca levanta exceção. `render_links` gera a versão HTML de
  `[texto](url)`.
- `import_cookies.py` — importa cookies exportados do navegador (Cookie-Editor, JSON) para
  `data/<site>_auth_state.json`. `SITES` = `{"linkedin": ...}` (`--site linkedin` é o default). Filtra
  o domínio, converte pro `storage_state` do Playwright e valida o login. Sem credenciais no código.
- `hot_reload.py` — `CodeWatcher` (mtime+tamanho dos `.py` de `bot/`, `config.yaml` e `.env`), checado só
  entre ticks do loop interno. Alteração estável (`HOT_RELOAD_DEBOUNCE_SECONDS`, default 5) que passa em
  `_validar` (YAML + import de `main.py` em processo separado) → reinício (`os.execve` no Linux/Docker).
  Se a validação falhar, avisa e segue com o código antigo. `BOT_HOT_RELOADED_FILES` troca "Bot online"
  por "🔄 Bot recarregado".
- `logger_setup.py` — `get_logger(name)`: console + `logs/bot.log` rotativo; redige tokens do Telegram.
- `tests/` — um arquivo por área, flat (`test_linkedin_*.py`, `test_email_manual.py`, `test_resume.py`,
  `test_profile.py`, `test_salary_expectation.py`, `test_telegram_flow.py`, `test_dry_run.py`, `test_jobboard_*.py`,
  `test_indeed_source.py`, `test_glassdoor_source.py`, `test_gupy_client.py`, `test_multi_source_integration.py` etc.).
  `conftest.py` isola `data/` e troca Telegram/`time.sleep`; `fakes.py` tem uma fonte fictícia pro teste
  do registro; `snapshots/` tem as mensagens exatas.

Fluxo de dados: `main` chama `run_cycle` de cada fonte ativa. Site de vagas (`JobBoardSource.run_cycle`):
`client.search` (JobSpy em `jobspy_client`, ou `gupy/client.py`) → `accept_job` → `store.duplicate_reason` +
`cross_source_duplicate_reason` → `filter.is_match` → `ai_writer.evaluate_job` → `queue_for_approval` (Telegram +
`approvals.add_pending`) + `store.register(..., "pending_approval")`. Clique no Telegram → `dispatcher` grava a
decisão → `process_pending_approvals` → `source_of(project).resolve_approval` → `deliver` (`resume.build_resume` +
`application_channel`) → registro em `data/<fonte>_jobs.json` (`applied`, `manual_pending`, `email_sent`,
`applying`, `failed`...). Falha de envio fica em `"failed"` pro "🔄 Tentar de novo". Cada fonte tem o seu
`data/<fonte>_state.json` (backoff) e a sua fila `data/<fonte>_apply.json`; as respostas reaproveitadas
(`data/linkedin_answers.json`) são compartilhadas.

## Como adicionar uma nova fonte de vagas

### Site de vagas (LinkedIn, Indeed, Glassdoor, Gupy)

Não reescreva o ciclo: a subclasse de `JobBoardSource` só declara o que é específico do site.

1. Crie `bot/sources/<nome>/` com `__init__.py` vazio e `source.py` com `class <Nome>Source(JobBoardSource)`.
   Atributos: `name` e `section` (o mesmo nome, que é a seção do `config.yaml`, ex.: `"indeed"`),
   `display_name`, `tag = "<b>[Nome]</b>"`, `id_prefix` (prefixo único terminado em `-`, sem `:`),
   `callback_prefix` (2 letras, único), `client`, `store = store.JobStore(name)`,
   `answers = answers.ApplyQueue(name)` e `views = views.JobBoardViews(tag, "Nome", callback_prefix)`.
   O `client` tem `ConfigError`, `build_settings(config)` e `search(settings) -> SearchResult`. Com JobSpy, é o
   `jobspy_client` com o `site_name` certo (ver `bot/sources/indeed/source.py`); com site próprio, um `client.py`
   no pacote (ver `bot/sources/gupy/client.py`). Texto vindo de fora sempre passa por `esc`.
2. Implemente `application_channel(job, config)`, que devolve `"external_form"`, `"email"` ou `"manual"` e grava
   `job["application_url"]` quando há link externo. Se a fonte não tem formulário, desligue `auto_apply` em
   `is_enabled` (como Glassdoor e Gupy). Para descartar vagas antes do filtro, sem registrá-las, sobrescreva
   `accept_job` (como a Gupy).
3. Registre a instância em `ALL_SOURCES` (`bot/sources/registry.py`). Nada em `main.py`, `telegram_dispatcher.py`
   ou `notifier.py` deve precisar mudar.
4. Seção `<nome>:` em `config.example.yaml` (com `enabled: false`, comentada em pt-BR), seção correspondente no
   README, `data/<nome>_*.json` no `.gitignore` e no fixture `isolated` (`_data_paths`) de `tests/conftest.py`.
5. Testes: siga `tests/test_indeed_source.py`, `tests/test_glassdoor_source.py` e `tests/test_gupy_client.py`;
   snapshot da mensagem de aprovação em `tests/snapshots/`; ajuste `tests/test_sources_registry.py` se o contrato
   mudar.

### Outro tipo de fonte (sem busca de vagas, como `email_manual`)

Subclasse direta de `JobSource`:

1. Crie `bot/sources/<nome>/` com `__init__.py` vazio, `views.py` (textos/teclados do Telegram, com
   `TAG = "<b>[Nome]</b>"`, escapando com `esc` tudo que vier de fora) e `source.py` com uma subclasse de
   `JobSource`: `name`, `tag`, `run_cycle`, `deliver`, `on_delivered`, `on_rejected`, e `render_approval`
   se ela pede aprovação. Se tem cliente próprio (API/scraper), ponha em `client.py` no mesmo pacote.
2. Implemente o que precisar dos opcionais: `is_enabled(config)` (leia uma seção própria do
   `config.yaml` e documente em `config.example.yaml` e no README), `owns_id` (prefixo de id único; ids
   nunca podem conter `:`, e o `callback_data` inteiro tem limite de 64 bytes), `editable_fields`,
   `callback_routes` (prefixo novo, sem colidir com `approve`/`reject`/`editf`/`retry` nem com os prefixos
   de sites de vagas `li`, `in`, `gd`, `gp`), `start`/`needs_browser`, `tick`, `handle_message`, `retry_preparation`,
   `already_delivered` (se `deliver` não for idempotente), `require_message_id`, `simulate_cycle` +
   `supports_dry_run`.
3. Registre uma instância em `ALL_SOURCES` (`bot/sources/registry.py`). Nada em `main.py`,
   `telegram_dispatcher.py` ou `notifier.py` deve precisar mudar — se precisar, a abstração está
   vazando; ajuste `base.py` em vez de por um `if` por fonte.
4. Registro de resultados: use um arquivo próprio em `data/` e adicione ao `.gitignore` e ao fixture
   `isolated` de `tests/conftest.py` (`_data_paths`).
5. Testes: siga `tests/test_sources_registry.py` (fonte fictícia de ponta a ponta), adicione snapshots das
   mensagens novas e ajuste o teste que verifica que toda fonte registrada é completa.

## Contexto importante para mudanças

- **Canal de candidatura por fonte**: LinkedIn: Easy Apply nunca é automatizado (risco à conta); vaga com
  link externo + `auto_apply` vai pro formulário automático; sem link externo + `apply_by_email` + e-mail vai
  por SMTP; o resto é manual (currículo + link + "✅ Já me candidatei"). Indeed: link externo público (vindo
  da busca) segue o mesmo fluxo do LinkedIn; "Candidatura simplificada" é manual. Glassdoor e Gupy: sempre
  manual (`is_enabled` desliga `auto_apply`; Glassdoor ignora `apply_by_email`). Candidatura automática só é
  declarada enviada com texto de confirmação que não existia antes do envio. CAPTCHA, login, criação de conta
  e upload que não seja o currículo bloqueiam (vão pro manual).
- **Não contornar proteções.** CAPTCHA, MFA, Cloudflare/Turnstile e qualquer bloqueio são barreira do
  site — nunca resolvedor de captcha, stealth ou troca de User-Agent pra escapar de detecção. Se a
  busca for bloqueada, o bot espera (backoff); não insista. Gupy: 403/429 é bloqueio (para a busca da
  Gupy); o cliente usa o User-Agent padrão do `requests`, sem disfarce.
- **Bloqueio e intervalo são por fonte.** Cada fonte tem o seu `data/<fonte>_state.json` (`last_search`,
  `blocked_streak`). O bloqueio de uma fonte não atrasa as outras no mesmo ciclo. Nunca proxy nem troca de
  IP/User-Agent.
- **Deduplicação entre fontes**: além do id, da URL e da impressão `empresa+título` da própria fonte,
  `cross_source_duplicate_reason` descarta a vaga se a mesma impressão estiver registrada em outra fonte de
  vagas dentro do `dedupe_republished_days` da fonte atual (motivo `duplicate:<fonte>`). Dentro da mesma
  varredura, a primeira fonte que registra a vaga fica com ela.
- **Prefixos de callback dos sites de vagas**: `<prefixo>done`, `<prefixo>qa` e `<prefixo>manual`, com o
  prefixo `li` (LinkedIn: `lidone`/`liqa`/`limanual`), `in` (Indeed), `gd` (Glassdoor) ou `gp` (Gupy). Novo
  site tem de usar prefixo novo de 2 letras, sem colidir com `approve`/`reject`/`editf`/`retry`.
- **Estimativa salarial do Glassdoor**: `salary_estimated` (salário com `salary_source == "estimated"`) aparece
  na mensagem como "(estimativa do Glassdoor)" e nunca reprova a vaga no `min_salary`.
- **Dados históricos nunca são apagados.** Nenhum arquivo de `data/` é removido ou reescrito pelas fontes
  removidas. Entradas antigas de `pending_approvals.json` (fonte removida) só respondem "fonte removida".
- **Pretensão salarial** (`SALARY_EXPECTATION_CLT/PJ`): valor mensal bruto em R$, só número. Usada só pra
  responder campos de pretensão e na mensagem da vaga. Nunca em `data/`, nunca em log, nunca no currículo. Resposta digitada no Telegram a uma pergunta de pretensão fica só em memória (`JobBoardSource._salary_answers`, por vaga; a pergunta persistida só recebe `answered`) e some ao reiniciar.
  Não pode aparecer em `.env.example` com valor real.
- **Conteúdo da vaga é não confiável.** Vai entre `<job_posting>` escapado; a saída da IA é só JSON
  validado e nunca dispara ação por si só.
- **O envio real sempre passa por aprovação humana no Telegram.** Mesmo assim, seja conservador em
  `filter.py`, `resume.py` e `apply_form.py`: um currículo com fato inventado ou um formulário preenchido
  errado incomoda o usuário.
- **Pedido de aprovação é gravado antes de tudo** (`record_decision` no clique). Uma decisão só é marcada
  como resolvida depois do envio; falha fica `mark_failed` e volta com "🔄 Tentar de novo" sem pedir
  aprovação de novo.
- **`already_delivered` é a proteção contra reenvio após crash** (ex: candidatura enviada e processo caiu
  antes do `resolve`). Use status gravado em `data/<fonte>_jobs.json` antes de qualquer envio que não tem como
  ser desfeito.
- **Tag de origem no Telegram**: toda mensagem ligada a vaga começa com `JobSource.tag` (`<b>[LinkedIn]</b>`,
  `<b>[Indeed]</b>`, `<b>[Glassdoor]</b>`, `<b>[Gupy]</b>`, `<b>[E-mail]</b>`). Mensagens sobre o bot (online/offline,
  erros encaminhados) não têm tag.
- **Hot reload (`HOT_RELOAD=true`, default)** — ver `bot/hot_reload.py`. No Docker, `./bot` é montado em
  `/app/bot` (somente leitura); dependência nova exige `docker compose up -d --build`. Estado só em memória
  se perde no reinício.
- **`telegram_api.py` não se renomeia pra `telegram.py`** (colide com pacote de terceiros).
- **Seletores em um só lugar, por fonte.** Os seletores do formulário externo estão em
  `bot/sources/linkedin/apply_form.py`. Não há mais `site_selectors.py`. Quando um formulário mudar,
  ajuste ali, e nunca em `selectors.py` (esse nome colide com o módulo `selectors` da stdlib do Python
  quando roda `python bot/algo.py`).
- **Checagem de presença, nunca clique.** Se reintroduzir uma verificação "existe X na página", nunca use
  `page.click()` pra testar presença: o elemento pode ter efeito colateral. Use `query_selector`.
- **Gemini: `thinking_config=ThinkingConfig(thinking_budget=0)` em `ai_writer._generate_with_gemini`** —
  sem isso, modelos "thinking" (ex: `gemini-3.6-flash`) consomem `max_output_tokens` com raciocínio e cortam
  o texto final na metade. Não remover sem motivo forte.
- **Gemini: retentativas com backoff** pra 503/429/UNAVAILABLE/RESOURCE_EXHAUSTED (transitórios).
- **Chaves de API vazam e são detectadas**: já aconteceu com `GEMINI_API_KEY` ("reported as leaked"). Se
  acontecer de novo, revogue e troque em https://aistudio.google.com/apikey — não adianta reusar a chave.
- **`config.yaml`, `.env` e `data/` são gitignored e específicos do usuário**; só os `.example` vão pro git.
  Nunca commite credenciais, cookies de sessão ou um `config.yaml` preenchido.
- **Limite conhecido do monitoramento via Telegram (`notify_bot_status`)**: cobre parada limpa
  (Ctrl+C/SIGTERM), erro fatal capturado, falha de start e problema/recuperação de ciclo. **Não** cobre
  `SIGKILL`, OOM killer ou o host morrendo de forma abrupta — não há como rodar código antes do processo
  sumir. Não adicione heartbeat periódico sem alinhar com o usuário (ele pediu não receber nada quando está
  tudo normal).
- **Dívida conhecida (resquícios do 99Freelas, ainda no código):**
  - `sources/email_manual/source.py` cai no bloco `apinfo_jobs.email` do `config.yaml` como fallback, e o
    docstring menciona o APinfo.
  - `sources/base.py` (docstring) e `telegram_dispatcher.py` mencionam fontes removidas; `tests/conftest.py`
    ainda seta `MONTHLY_PROPOSAL_QUOTA` e limpa variáveis `GITHUB_`/`APINFO_`/`PORTFOLIO_`.
  - O núcleo `sources/jobboard/` ainda depende do pacote `sources/linkedin/`: `jobboard/source.py` importa
    `answers`, `apply_form`, `client`, `store` e `views` de lá e usa esses módulos como padrão da classe
    (`client`, `store`, `answers`, `views`); `jobboard/views.py` importa `contract_regime` de
    `linkedin/apply_form.py`; `registry.py` importa `LinkedInSource`. Mover `apply_form.py` e os padrões
    para `jobboard/` deixaria o núcleo genérico.
  - `URGENT_POLL_INTERVAL_SECONDS` é lido por `main.py`, mas nenhuma fonte sobrescreve `urgent()` hoje.
  - `data/*.json` de fontes removidas ainda aparecem no `.gitignore` (`github_jobs.json`, `workana_*`, etc.);
    ficam como estão enquanto houver histórico.
