# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## O que é

Um monitor de vagas de emprego em Python (**Job Monitor Bot**). Pesquisa vagas do LinkedIn com a
biblioteca JobSpy (sem navegador para a busca), deduplica, filtra por regras, avalia cada vaga com
IA contra o perfil do usuário (export de dados do LinkedIn) e manda as boas pro Telegram para
aprovação humana. Ao aprovar: gera um currículo `.docx` por vaga e encaminha a candidatura pelo
canal certo (manual para Easy Apply; formulário externo automático com perguntas no Telegram; ou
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
cp config.example.yaml config.yaml # busca, filtros, caminho do export do LinkedIn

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
(`APPROVAL_POLL_INTERVAL_SECONDS`, default 20). Tudo que é específico de uma **fonte de vagas**
(LinkedIn, e-mail manual) vive em `bot/sources/<fonte>/`, atrás da interface `JobSource`
(`bot/sources/base.py`) — o núcleo (loop, portão de aprovação, roteamento do Telegram) nunca pergunta
"qual fonte é essa?". Cada módulo tem uma responsabilidade única:

- `main.py` — ponto de entrada, só orquestra: carrega config/env, abre o Chromium **só se alguma fonte
  ativa tiver `needs_browser`** (hoje: LinkedIn com `application.auto_apply`), chama `start(browser)` de
  cada fonte via `_SourceStarter` (False ou exceção → só ESSA fonte fica fora e é tentada de novo a cada
  varredura; notifica `source_disabled`/`source_started`), roda `run_cycle` de cada fonte ativa via
  `_CycleGuard` (try/except com contador de falhas consecutivas POR fonte — notifica `cycle_error`/
  `cycle_recovered` só na 1ª falha e na recuperação) e, no loop interno, `background_tick`:
  `dispatcher.poll()` + `process_pending_approvals(fora_do_ar)` + `tick(config)` de cada fonte, cada
  etapa com seu próprio `_protegido` (erro numa não faz as outras perderem a vez). Registra `SIGTERM`
  como `KeyboardInterrupt` (parada limpa com notificação). Hot reload só entre ticks.
- `dry_run.py` — mesmo modelo de fontes, mas chama `simulate_cycle(config, seen, with_resume)` de cada
  fonte com `supports_dry_run`. Não abre navegador, não grava em `linkedin_jobs.json` nem em
  `pending_approvals.json`; o que viu fica em `data/dry_run_seen.json`. Mensagens com prefixo
  `[DRY RUN]` e sem botões; no máximo um `.docx` por ciclo (`--no-resume` desliga). A fonte LinkedIn avisa no Telegram quando a busca é bloqueada/falha e manda um resumo por rodada (a própria fonte envia; `dry_run.py` não sabe de fonte). Todo módulo usa `get_logger(__name__)` (nunca `logging.getLogger` direto, senão INFO/arquivo somem); `tests/test_logging_setup.py` cobre. Não respeita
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
  EmailManualSource()]`), `enabled_sources(config)`, `source_of(project)` (pelo campo `"source"`),
  `source_for_id(id)` (por `owns_id`). Fica fora de `sources/__init__.py` (vazio) pra evitar import
  circular.
- `sources/linkedin/` — fonte de vagas do LinkedIn (`enabled` em `config.yaml`):
  - `client.py` — adaptador JobSpy: `build_settings` (valida o `config.yaml`; `ConfigError`),
    `build_queries` (produto `keywords × locations`; `easy_apply` e `country_indeed`), `search`
    (passada normal com descrição + passada extra `easy_apply=True` sem descrição, só pra marcar
    Easy Apply; bloqueio (403/429/"blocked") interrompe a busca inteira na hora, sem espera; erro transitório tenta até 3 vezes (15 s/30 s, teto de 60 s de espera por busca); `SearchResult.blocked`),
    `normalize_row` (DataFrame → dict sem tipos do pandas; `id = "li-<n>"`, `job_url` normalizada),
    `detect_workplace` (remote/hybrid pt+en; nunca infere presencial), `fetch_application_url` (lê
    o `code#applyUrl` da página pública da vaga; link do próprio LinkedIn é recusado).
  - `source.py` (`LinkedInSource`) — `run_cycle` respeita o intervalo persistido (`store.last_search`,
    backoff dobrando por bloqueio, até 8×); por vaga: duplicata (`store.duplicate_reason`) → `filter`
    → `ai_writer.evaluate_job` → `min_score` → `queue_for_approval` (teto `max_per_cycle`; vaga acima
    do teto não é registrada nem avaliada, volta na próxima busca; se o Telegram falhar depois da avaliação, a vaga fica `notify_failed` com a avaliação e o próximo ciclo reenvia sem chamar a IA). `deliver` escolhe o canal (ver README, "Fluxo de
    candidatura"): `lidone`-manual, fila de formulário (`answers.set_item`, `store.update_status(... "applying")`),
    e-mail (`email_sender.send`). `tick` processa uma candidatura por vez com `apply_form.run_application`
    (contexto de navegador novo, sem cookies); máx. 3 rodadas de perguntas, depois manual. Callbacks
    próprios: `lidone:`, `liqa:`, `limanual:`. `handle_reply` recebe a resposta a uma pergunta
    (texto livre, `force_reply`). `already_delivered` impede reenvio após crash. Estados da fila
    (`linkedin_apply.json`): `processing` (nunca clicou em enviar → reexecuta), `submitting` (gravado
    ANTES do clique → num crash vira `submitted_unconfirmed`), `failed` (erro de validação) e
    `manual_failed` (pacote manual não entregue); os dois últimos voltam por `retry_preparation`.
    `blocked` → manual; erro depois do clique → `submitted_unconfirmed`, nunca manual.
  - `store.py` — `data/linkedin_jobs.json` (registro por vaga, escrita atômica + `RLock`),
    `data/linkedin_state.json` (última busca + `blocked_streak`). `duplicate_reason`: mesmo id, mesma
    URL normalizada, ou mesma impressão `empresa+título` (`fingerprint`) nos últimos
    `dedupe_republished_days`.
  - `apply_form.py` — preenchimento de formulário externo, **conservador**: `FIELD_RULES` (campo →
    dado do perfil, por rótulo normalizado), `contract_regime` (CLT/PJ por rótulo ou pela vaga),
    `_salary_value`, `plan(fields, facts, answers, ...)` (o que preencher, o que perguntar, o que
    bloqueia), `detect_blockers` (CAPTCHA/login/iframe de Turnstile → `blocked`), `run_application`
    (até 5 passos; sucesso só com texto de confirmação que não existia antes do envio). Os seletores
    do formulário estão aqui (não há `site_selectors.py`). `JS_EXTRACT` ainda não foi validado contra
    formulários reais.
  - `answers.py` — `data/linkedin_answers.json` (respostas reaproveitadas, chave = rótulo normalizado) e
    `data/linkedin_apply.json` (fila/estado das candidaturas em andamento).
  - `views.py` — textos/teclados do Telegram com `TAG = "<b>[LinkedIn]</b>"` (`approval_text` com nota,
    salário, "Sua pretensão (CLT|PJ)" quando há; `send_manual_application`, `ask_question`, `notify_failure`).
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
  e BOM. `load_profile` (cache por assinatura de arquivos), `profile_text` (texto pro prompt),
  `salary_expectations()` (lê `SALARY_EXPECTATION_CLT/PJ` do ambiente a cada chamada — **nunca gravado
  em `data/` nem em log**), `parse_money`, `format_brl`.
- `resume.py` — gera o `.docx` por vaga em `data/linkedin/resumes/<id>/` (python-docx; escrita atômica).
  Fatos vêm só do perfil. `validate_tailoring` descarta habilidade fora do perfil, cargo com índice
  inexistente e bullet com número que não existe na descrição original daquele cargo; resumo/headline
  com número fora do perfil volta ao original. IA falhou → currículo sem personalização, sinalizado
  (`warnings`). `detect_job_language` (pt/en por palavras comuns; ambíguo = pt).
- `filter.py` — `is_match(job, filters, now)` → `(bool, motivo)`: idade máxima, `require_all`,
  `require_any`, `exclude_keywords`, `exclude_companies`, `remote_only` (+ `accept_unknown_workplace`),
  `workplace_types`, `employment_types`, `seniority`, `min_salary` (só quando a vaga informa salário e a
  moeda bate; normalizado pra mensal conforme `salary_interval`, desconhecido = mensal). Idade máxima em dias
  inteiros (`published_at` é só data). Lista vazia/`null` = não filtra. Sem IA.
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
  `test_profile.py`, `test_salary_expectation.py`, `test_telegram_flow.py`, `test_dry_run.py` etc.).
  `conftest.py` isola `data/` e troca Telegram/`time.sleep`; `fakes.py` tem uma fonte fictícia pro teste
  do registro; `snapshots/` tem as mensagens exatas.

Fluxo de dados: `main` chama `run_cycle` de cada fonte ativa. LinkedIn: `client.search` (JobSpy) →
`store.duplicate_reason` → `filter.is_match` → `ai_writer.evaluate_job` → `queue_for_approval` (Telegram +
`approvals.add_pending`) + `store.register(..., "pending_approval")`. Clique no Telegram → `dispatcher`
grava a decisão → `process_pending_approvals` → `source_of(project).resolve_approval` → `deliver`
(`resume.build_resume` + canal escolhido) → registro em `linkedin_jobs.json` (`applied`, `manual_pending`,
`email_sent`, `applying`, `failed`...). Falha de envio fica em `"failed"` pro "🔄 Tentar de novo".

## Como adicionar uma nova fonte de vagas

1. Crie `bot/sources/<nome>/` com `__init__.py` vazio, `views.py` (textos/teclados do Telegram, com
   `TAG = "<b>[Nome]</b>"`, escapando com `esc` tudo que vier de fora) e `source.py` com uma subclasse de
   `JobSource`: `name`, `tag`, `run_cycle`, `deliver`, `on_delivered`, `on_rejected`, e `render_approval`
   se ela pede aprovação. Se tem cliente próprio (API/scraper), ponha em `client.py` no mesmo pacote.
2. Implemente o que precisar dos opcionais: `is_enabled(config)` (leia uma seção própria do
   `config.yaml` e documente em `config.example.yaml` e no README), `owns_id` (prefixo de id único; ids
   nunca podem conter `:`, e o `callback_data` inteiro tem limite de 64 bytes), `editable_fields`,
   `callback_routes` (prefixo novo, sem colidir com `approve`/`reject`/`editf`/`retry`/`lidone`/`liqa`/
   `limanual`), `start`/`needs_browser`, `tick`, `handle_message`, `retry_preparation`,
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

- **Ficha da vaga e canal de candidatura (LinkedIn)**: Easy Apply nunca é automatizado (risco à conta);
  vaga com link externo + `auto_apply` vai pro formulário automático; sem link externo + `apply_by_email`
  + e-mail vai por SMTP; o resto é manual (currículo + link + "✅ Já me candidatei"). Candidatura
  automática só é declarada enviada com texto de confirmação que não existia antes do envio. CAPTCHA,
  login, criação de conta e upload que não seja o currículo bloqueiam (vão pro manual).
- **Não contornar proteções.** CAPTCHA, MFA, Cloudflare/Turnstile e qualquer bloqueio são barreira do
  site — nunca resolvedor de captcha, stealth ou troca de User-Agent pra escapar de detecção. Se a
  busca for bloqueada, o bot espera (backoff); não insista.
- **Dados históricos nunca são apagados.** Nenhum arquivo de `data/` é removido ou reescrito pelas fontes
  removidas. Entradas antigas de `pending_approvals.json` (fonte removida) só respondem "fonte removida".
- **Pretensão salarial** (`SALARY_EXPECTATION_CLT/PJ`): valor mensal bruto em R$, só número. Usada só pra
  responder campos de pretensão e na mensagem da vaga. Nunca em `data/`, nunca em log, nunca no currículo. Resposta digitada no Telegram a uma pergunta de pretensão fica só em memória (`LinkedInSource._salary_answers`, por vaga; a pergunta persistida só recebe `answered`) e some ao reiniciar.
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
  antes do `resolve`). Use status gravado em `linkedin_jobs.json` antes de qualquer envio que não tem como
  ser desfeito.
- **Tag de origem no Telegram**: toda mensagem ligada a vaga começa com `JobSource.tag` (`<b>[LinkedIn]</b>`,
  `<b>[E-mail]</b>`). Mensagens sobre o bot (online/offline, erros encaminhados) não têm tag.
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
  - `URGENT_POLL_INTERVAL_SECONDS` é lido por `main.py`, mas nenhuma fonte sobrescreve `urgent()` hoje.
  - `data/*.json` de fontes removidas ainda aparecem no `.gitignore` (`github_jobs.json`, `workana_*`, etc.);
    ficam como estão enquanto houver histórico.
