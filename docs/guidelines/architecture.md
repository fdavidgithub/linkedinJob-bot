# Arquitetura do Sistema Job Monitor Bot

## Visão Geral

Bot em Python que monitora vagas de emprego em quatro sites (LinkedIn, Indeed e Glassdoor pela JobSpy,
sem navegador; Gupy pela página pública de busca), deduplica entre as fontes, filtra e avalia cada vaga
com IA contra o perfil do usuário (export de dados do LinkedIn) e manda as vagas pro Telegram para
aprovação humana. Depois da aprovação, gera um currículo `.docx` por vaga e encaminha a candidatura pelo
canal adequado: manual (Easy Apply, Indeed Apply, Glassdoor; Gupy sem sessão importada), formulário externo
automático com perguntas no Telegram, candidatura automática na Gupy (com sessão importada), ou e-mail. Roda 24/7 em Docker numa VPS. Detalhes de uso em
`README.md`; regras de desenvolvimento neste arquivo e nos demais de `docs/guidelines/`.

---

## Módulos Principais

```
bot/
├── main.py                 # Ponto de entrada: loop de varreduras + loop interno (Telegram, aprovações, ticks)
├── dry_run.py              # Modo simulação: mesmo modelo de fontes, sem envio (abre navegador só para simular candidatura)
├── telegram_api.py         # Transporte puro da Bot API (sem regra de negócio)
├── telegram_dispatcher.py  # Short-poll do Telegram e roteamento de cliques/respostas
├── notifier.py             # Notificações comuns (atividade, ciclo de vida, aprovação)
├── approvals.py            # Fila de decisões pendentes (data/pending_approvals.json)
├── profile.py              # Lê o export do LinkedIn e os valores de pretensão salarial
├── resume.py               # Gera o currículo .docx por vaga (fatos só do perfil)
├── ai_writer.py            # Chamadas à IA: avaliação da vaga, personalização do currículo, texto de apresentação e respostas da Gupy
├── filter.py               # Filtros locais das vagas (sem IA)
├── email_sender.py         # Envio SMTP com anexo
├── import_cookies.py       # Importa cookies exportados (sessões do LinkedIn e da Gupy, opcional)
├── hot_reload.py           # Reinício automático quando código, config ou .env mudam
├── logger_setup.py         # Logging para console e logs/bot.log (redige tokens)
└── sources/
    ├── base.py             # Contrato JobSource (Strategy + Template Method)
    ├── registry.py         # ALL_SOURCES: único lugar que lista as fontes
    ├── jobboard/           # Núcleo comum dos sites de vagas
    │   ├── source.py       #   JobBoardSource: varredura, deduplicação, canal, formulário, dry run
    │   ├── jobspy_client.py#   adaptador JobSpy parametrizado por site (busca, normalização, URL externa)
    │   ├── store.py        #   JobStore(name): registro e estado por fonte (JSON) + deduplicação
    │   ├── answers.py      #   ApplyQueue(name) e respostas reutilizáveis (compartilhadas)
    │   └── views.py        #   textos e teclados do Telegram, com a tag da fonte
    ├── linkedin/           # Fonte LinkedIn: LinkedInSource(JobBoardSource) + apply_form.py
    │   ├── source.py       #   LinkedInSource (site "linkedin", prefixo li-)
    │   ├── apply_form.py   #   preenchimento conservador de formulário externo (usado por qualquer fonte)
    │   └── client.py, store.py, answers.py, views.py  # fachadas que reexportam o jobboard
    ├── indeed/             # Fonte Indeed (JobSpy): IndeedSource (prefixo in-)
    ├── glassdoor/          # Fonte Glassdoor (JobSpy): GlassdoorSource (prefixo gd-), sempre manual
    └── gupy/               # Fonte Gupy (página pública, sem JobSpy): GupySource (prefixo gp-), candidatura automática com sessão
        ├── client.py       #   busca na página pública, leitura da página da vaga (fetch_job_details), normalização (reexporta GUPY_AUTH_PATH)
        ├── paths.py        #   GUPY_AUTH_PATH (módulo leve, usado também pelo import_cookies sem importar o cliente)
        ├── source.py       #   GupySource: descarta banco de talentos e prazo vencido; canal auto_form
        ├── apply.py        #   fluxo da candidatura no navegador (passos e perguntas da Gupy)
        └── texts.py        #   valida o texto de apresentação e as respostas geradas pela IA; lista de perguntas sensíveis (nunca vão para a IA)
    └── email_manual/       # E-mail manual para recrutador (não varre nada; usa o mesmo portão)
        ├── source.py
        └── views.py
tests/                      # pytest, flat; conftest.py isola data/ e fala com um Telegram falso
docs/                       # specs, plans, guidelines e controle de versão
deploy/                     # Deploy na VPS (hook post-receive, setup do servidor)
```

---

## Fluxo de Dados

```
main.py (loop de varreduras, CHECK_INTERVAL_*)
  └─ JobBoardSource.run_cycle (LinkedIn, Indeed, Glassdoor, Gupy: uma varredura por fonte)
       client.search (JobSpy ou página da Gupy; passada normal + passada Easy Apply quando há)
         → accept_job (só Gupy: banco de talentos e prazo vencido, sem registrar)
         → store.duplicate_reason (id, URL, empresa+cargo recente) e cross_source_duplicate_reason (outras fontes)
         → filter.is_match (regras do config.yaml)
         → ai_writer.evaluate_job (nota 0–100; abaixo de min_score → registrada, sem Telegram)
         → queue_for_approval → Telegram (botões ✅ / ❌) + approvals.add_pending
         → store.register(..., "pending_approval")

loop interno (APPROVAL_POLL_INTERVAL_SECONDS): background_tick
  ├─ TelegramDispatcher.poll (getUpdates com timeout=0)
  │    clique approve/reject → approvals.record_decision   (gravado ANTES de qualquer envio)
  │    reply de edição/valor → approvals (campos editáveis)
  ├─ process_pending_approvals → source_of(project).resolve_approval
  │    rejeitada → on_rejected
  │    aprovada  → deliver:
  │                resume.build_resume (.docx)
  │                canal: manual (Telegram) | formulário (apply_form, fila + tick) | Gupy (auto_form, fila + tick) | e-mail (SMTP)
  │                → store.update_status → approvals.resolve (ou mark_failed → "🔄 Tentar de novo")
  └─ tick de cada fonte: candidatura automática em andamento, perguntas ao usuário, mensagens
```

---

## Camadas Arquiteturais

O projeto não tem camadas de API ou banco. Ele se organiza em três níveis:

1. **Núcleo** (`main.py`, `telegram_dispatcher.py`, `approvals.py`, `notifier.py`, `telegram_api.py`):
   conhece o ciclo de vida genérico (varredura → pedido de aprovação → decisão → entrega) e nunca
   pergunta qual fonte é a dona de um item. Só o `main.py` e o `dry_run.py` abrem o navegador (Playwright); as fontes
   recebem o `browser` em `start` e só o usam se precisarem (`needs_browser`).
2. **Fontes** (`sources/<fonte>/`): tudo que é específico de um site ou canal. Implementam `JobSource`
   e são registradas em `sources/registry.py`. As fontes LinkedIn, Indeed e Gupy usam o navegador, só para
   a candidatura (formulário externo ou Gupy) e só com `auto_apply` ligado.
3. **Serviços de apoio** (`profile`, `resume`, `ai_writer`, `filter`, `email_sender`): funções puras
   ou chamadas externas isoladas, reutilizadas pelas fontes. `ai_writer` e `email_sender` têm
   falha silenciosa (retornam `None` ou `(False, motivo)`), e nunca derrubam o ciclo.

Regra de dependência: o núcleo não importa fontes específicas, e fontes não importam `main.py`.
`sources/__init__.py` é vazio de propósito (evita import circular com o `registry`).

---

## Infraestrutura

- **Runtime:** Python (imagem `mcr.microsoft.com/playwright/python:v1.47.0-jammy`, definida no `Dockerfile`).
- **Orquestração:** `docker-compose.yml` (serviço `bot`, container `job-monitor-bot`, `restart: unless-stopped`,
  `shm_size: 1gb`, log rotativo de 10 MB × 3). Volumes: `./bot` (somente leitura, para o hot reload),
  `config.yaml`, `data/` e `logs/`.
- **Servidor:** VPS da Oracle (Ubuntu). Deploy automático por GitHub Actions (`.github/workflows/deploy.yml`):
  testes e, se passarem, `git push --force` para o repositório do servidor (`/home/ubuntu/99freelas-bot`,
  com `receive.denyCurrentBranch=updateInstead`). O hook `deploy/post-receive` faz rebuild só se mudar
  Docker/`requirements.txt`; senão o hot reload aplica. `.env`, `config.yaml` e `data/` do servidor ficam
  fora do git. Ver `deploy/README.md`.
- **Uma instância só:** o bot não deve rodar no PC e no servidor ao mesmo tempo (mesmo bot do Telegram).
- **Serviços externos:** LinkedIn, Indeed e Glassdoor (dados públicos, via JobSpy), Gupy (página pública de
  busca e da vaga, via `requests`; candidatura no Chromium, com a sessão importada), Telegram Bot API (só `getUpdates`
  com `timeout=0`, sem long-poll), Gemini, Anthropic ou OpenRouter (IA), servidor SMTP (e-mail).
- **Persistência:** arquivos JSON em `data/` com escrita atômica (ver `database.md`).

---

## Princípios Arquiteturais

- **Aprovação humana antes de qualquer envio.** Nenhuma candidatura, e-mail ou proposta sai sem o
  clique do usuário no Telegram. A decisão é gravada em disco antes de qualquer ação, para que um
  crash logo depois não perca a aprovação.
- **Uma fonte não derruba as outras.** Cada `run_cycle`, `start` e `tick` roda protegido, com contador
  de falhas consecutivas por fonte. Uma fonte que não inicia continua sendo tentada a cada ciclo.
- **Fatos só do perfil.** O currículo e as respostas de formulário usam apenas dados do export do
  LinkedIn e das respostas já dadas pelo usuário. A IA ordena e reescreve, mas não inventa.
- **Conteúdo externo é dado, não instrução.** A descrição da vaga vai delimitada no prompt; a saída
  da IA é JSON validado e nunca dispara ação por si só.
- **Não contornar barreiras.** CAPTCHA, login, MFA e bloqueios do site são tratados como "não dá para
  candidatar sozinho": a vaga cai no fluxo manual com o motivo.
- **Estado simples e recuperável.** Sem banco, sem fila externa, sem agendador: tudo em JSON com
  escrita atômica (`.tmp` + `os.replace`) e um lock por módulo.
- **Simulação fiel.** `dry_run.py` executa busca, filtros e IA reais, mas nunca grava o registro real
  nem candidata ou envia. A exceção é o rascunho que a Gupy cria ao abrir a vaga, que fica na conta do usuário.
- **Segredos só no ambiente.** Credenciais, chaves de IA e pretensão salarial vêm do `.env`. Nada disso
  é gravado em `data/` nem em log.

---

## Responsabilidades por Módulo

Cada módulo tem uma responsabilidade única.

- **`main.py`** — ponto de entrada, só orquestra. Carrega config e env; abre o Chromium **só se alguma
  fonte ativa tiver `needs_browser`** (hoje: LinkedIn, Indeed e Gupy com `application.auto_apply` ligado;
  Glassdoor nunca precisa). Chama `start(browser)` de cada fonte via `_SourceStarter` (False ou
  exceção → só ESSA fonte fica fora e é tentada de novo a cada varredura; notifica `source_disabled`/
  `source_started`). Roda `run_cycle` de cada fonte ativa via `_CycleGuard` (contador de falhas
  consecutivas POR fonte; notifica `cycle_error`/`cycle_recovered` só na 1ª falha e na recuperação). No
  loop interno, `background_tick`: `dispatcher.poll()` + `process_pending_approvals(fora_do_ar)` +
  `tick(config)` de cada fonte, cada etapa com seu próprio `_protegido`. Registra `SIGTERM` como
  `KeyboardInterrupt` (parada limpa com notificação). Hot reload só entre ticks.
- **`dry_run.py`** — mesmo modelo de fontes, mas chama `simulate_cycle(config, seen, with_resume)` de
  cada fonte com `supports_dry_run`. Abre o Chromium visível (`headless=False`; `--headless` força headless) só se
  alguma fonte ativa com `supports_dry_run` tiver `needs_browser`, e chama `start(browser)` dessas fontes; se o
  Chromium não abrir, loga WARNING e segue sem simulação de candidatura. Não grava em `data/<fonte>_jobs.json`
  ou `pending_approvals.json`; o que viu fica em `data/dry_run_seen.json`. `JobBoardSource.simulate_cycle` roda
  `run_auto_application(..., dry_run=True)` na primeira vaga de canal automático de cada fonte e rodada. Mensagens com prefixo `[DRY RUN]`
  e sem botões; no máximo um `.docx` por fonte e por rodada (`--no-resume` desliga). Cada fonte envia o
  próprio aviso de bloqueio/falha e o resumo da rodada, com a sua tag (`dry_run.py` não sabe de fonte).
  Não respeita `monitoring.interval_minutes` (só `CHECK_INTERVAL_*`).
- **`sources/base.py`** — o contrato `JobSource` (Strategy + Template Method). A fonte implementa:
  `run_cycle(config)` (varredura; só pede aprovação, nunca envia), `render_approval(project, proposal)` →
  (texto, teclado), `deliver(entry)` (envio de verdade → `(sucesso, detalhe)`, ou `(None, motivo)` =
  adiado), `on_delivered`/`on_rejected`. Opcionais: `is_enabled(config)`, `start(browser)`,
  `tick(config)`, `owns_id`, `editable_fields` (`EditableField`: código de 1 char no `callback_data`),
  `callback_routes()` (prefixo → `CallbackRoute(arity, handler)`), `handle_reply`, `handle_message`,
  `retry_preparation`, `already_delivered`, `on_deferred`, `max_poll_interval`, `urgent`,
  `supports_dry_run`/`simulate_cycle`, `require_message_id`. Partes comuns: `queue_for_approval` (grava
  `project["source"]`, manda a mensagem, `approvals.add_pending`; com `require_message_id` não enfileira
  se o Telegram falhar), `resolve_approval` (rejeitado → `on_rejected`; aprovado → `already_delivered`? →
  `deliver` → `on_delivered` → `resolve` ou `mark_failed`), `notify`, `MAX_QUEUED_PER_CYCLE`.
- **`sources/registry.py`** — `ALL_SOURCES` (o ÚNICO lugar que lista as fontes; hoje `[LinkedInSource(),
  IndeedSource(), GlassdoorSource(), GupySource(), EmailManualSource()]`), `enabled_sources(config)`,
  `source_of(project)` (pelo campo `"source"`), `source_for_id(id)` (por `owns_id`).
- **`sources/jobboard/source.py`** — `JobBoardSource(JobSource)`. Atributos de classe por fonte: `name`,
  `display_name`, `tag`, `section` (seção do `config.yaml`), `id_prefix`, `callback_prefix`, `client`,
  `store`, `answers`, `views`. `run_cycle` respeita o intervalo persistido (`store.last_search`, backoff
  dobrando por bloqueio, até 8×); por vaga: `accept_job` → duplicata (`store.duplicate_reason` e
  `cross_source_duplicate_reason`) → `filter` (com `filter.effective_filters`) → `ai_writer.evaluate_job`
  → `min_score` → `queue_for_approval`. O teto `max_per_cycle` é checado antes da IA: vaga acima do teto
  não é registrada nem avaliada e volta na próxima busca. Se o Telegram falhar depois da avaliação, a
  vaga fica `notify_failed` com a avaliação e o próximo ciclo reenvia sem chamar a IA.
  `application_channel(job, config)` → `"external_form"` | `"email"` | `"manual"` | `"auto_form"` (Gupy); o padrão (LinkedIn) é:
  Easy Apply → manual; link externo lido da página pública (`fetch_application_url`) → `external_form`;
  sem link e `apply_by_email` com e-mail → `email`; resto → manual. `tick` processa uma candidatura por
  vez com `run_auto_application(item, facts, answers, on_submit, dry_run=False)` (padrão: `apply_form.run_application`, contexto de navegador novo, sem cookies; a Gupy usa `gupy/apply.py` com a sessão importada); máx. 3 rodadas de
  perguntas, depois manual. `callback_routes`: `<prefixo>done`, `<prefixo>qa`, `<prefixo>manual`.
  `handle_reply` recebe a resposta a uma pergunta (texto livre, `force_reply`). Estados da fila
  (`<fonte>_apply.json`): `processing` (nunca clicou em enviar → reexecuta), `submitting` (gravado ANTES
  do clique → num crash vira `submitted_unconfirmed`), `failed` (erro de validação) e `manual_failed`
  (pacote manual não entregue); os dois últimos voltam por `retry_preparation`. `blocked` → manual; erro
  depois do clique → `submitted_unconfirmed`, nunca manual. Respostas de pretensão digitadas no Telegram
  ficam em `_salary_answers` (só em memória). `auto_channel` (atributo de classe: `external_form` por padrão, `auto_form` na Gupy) é o canal que enfileira a candidatura quando `auto_apply` está ligado, então LinkedIn e Indeed não mudam. `_mark_submitting` grava `submitted_at` (ISO, UTC) antes do clique. Limite diário: `start` valida `application.max_auto_per_day` (inteiro ≥ 0, padrão 1; inválido → `ConfigError`), e `tick` conta os itens da própria fonte com `submitted_at` no dia de hoje (`America/Sao_Paulo`). Acima do limite, o item fica `queued` e `daily_limit_text` sai uma vez (`limit_notified`). `simulate_cycle` chama `run_auto_application(..., dry_run=True)` na primeira vaga de canal automático da rodada e manda `simulation_text`.
- **`sources/jobboard/jobspy_client.py`** — adaptador JobSpy parametrizado por `site_name`:
  `build_settings(config, section, site_name)` (valida o `config.yaml`; `ConfigError`), `build_queries`
  (produto `keywords × locations`), `search` (passada normal com descrição + passada extra
  `easy_apply=True` sem descrição, só se `detect_easy_apply`; bloqueio 403/429/"blocked" interrompe a
  busca da fonte na hora; erro comum tenta até 3 vezes com 15 s/30 s, teto de 60 s por busca),
  `normalize_row` (DataFrame → dict sem tipos do pandas; `salary_estimated`; `fix_brazilian_location` em
  busca brasileira), `detect_workplace` (remote/hybrid pt+en; nunca infere presencial), `normalize_url`,
  `fetch_application_url` (lê o `code#applyUrl` da página pública; link do próprio LinkedIn é recusado).
- **`sources/jobboard/store.py`** — `JobStore(name)`: registro por vaga e estado (última busca +
  `blocked_streak`), escrita atômica + `RLock`. `duplicate_reason` (mesmo id, URL normalizada ou impressão
  `empresa+título` dentro de `dedupe_republished_days`) e `cross_source_duplicate_reason` (mesma
  impressão em outra fonte de vagas; motivo `duplicate:<fonte>`).
- **`sources/jobboard/answers.py`** — `ApplyQueue(name)` (fila das candidaturas em andamento) e a base de
  respostas compartilhada `data/linkedin_answers.json` (chave = rótulo normalizado).
- **`sources/jobboard/views.py`** — `JobBoardViews(tag, source_name, callback_prefix, ...)`: textos e
  teclados do Telegram com a tag da fonte (`approval_text` com nota, salário, "(estimativa do
  Glassdoor)", "Sua pretensão (CLT|PJ)"; `send_manual_application`, `ask_question`, `notify_failure`,
  textos do dry run; `daily_limit_text` e `simulation_text` da candidatura simulada; `gupy_success_text` e `gupy_session_text` da Gupy).
- **`sources/linkedin/`** — `LinkedInSource` (`site_name="linkedin"`, `id_prefix="li-"`,
  `callback_prefix="li"`). `client.py`, `store.py`, `answers.py` e `views.py` são fachadas que reexportam
  o `jobboard` (mantidas porque o fixture `api` e os testes dependem delas). `apply_form.py` é o
  preenchimento **conservador** de formulário externo, usado por qualquer fonte com link externo:
  `FIELD_RULES` (campo → dado do perfil, por rótulo normalizado), `contract_regime` (CLT/PJ por rótulo,
  pela vaga ou pelo `employment_type` da Gupy), `plan(...)` (o que preencher, perguntar ou bloquear),
  `detect_blockers` (CAPTCHA/login/Turnstile → `blocked`), `run_application` (até 5 passos; sucesso só com
  texto de confirmação que não existia antes do envio). `Outcome` tem o campo `filled` (campos preenchidos, para o dry run); `classify_field` e `_salary_value` também são usados pela Gupy. Os seletores do formulário estão aqui; `JS_EXTRACT`
  ainda não foi validado contra formulários reais.
- **`sources/indeed/`** — `IndeedSource` (`in-`, `in`). `country` padrão `brazil`. `job_url_direct`
  público e fora de `indeed.com` → `external_form` (sem `fetch_application_url`); senão `email` ou `manual`.
- **`sources/glassdoor/`** — `GlassdoorSource` (`gd-`, `gd`). `fetch_description=True`;
  `detect_easy_apply` e `easy_apply_only` forçados a `False`; canal sempre `manual`; `is_enabled` desliga
  `auto_apply`.
- **`sources/gupy/`** — `GupySource` (`gp-`, `gp`), sem JobSpy. `client.py`: `build_settings` (intervalo
  mínimo de 15 min), `search` (uma requisição por termo, timeout 30 s, só a 1ª página; 403/429 →
  `blocked`; outro erro ou HTML sem `__NEXT_DATA__` → erro registrado e segue), `parse_page`,
  `normalize_job` (host da `jobUrl` termina em `.gupy.io`; `on-site` → `onsite`; tipo → `clt`/`pj`).
  `accept_job` descarta banco de talentos e prazo vencido, sem registrar. `client.fetch_job_details(job_url)` lê o
  `__NEXT_DATA__` da página da vaga (`job_id`, `apply_url`, `open`, `steps`; erro → `None`), e a reexportação de `GUPY_AUTH_PATH` (definido em `paths.py`)
  aponta para `data/gupy_auth_state.json`. `auto_channel = "auto_form"`. `application_channel`: sem `auto_apply` →
  `manual`; sem sessão → `manual` ("Sessão da Gupy não importada"); página indisponível ou vaga encerrada →
  `manual` com o motivo; senão grava `application_url` e `gupy_steps` no job e devolve `auto_form`. `start` só
  avisa (WARNING, uma vez) se a sessão não existe. `run_auto_application` gera `cover_letter` uma vez (duas
  tentativas; sem texto válido fica `None`) e chama `apply.run_application`. `_manual` manda o aviso de
  reimportação da sessão no máximo uma vez por dia (quando o erro é `SESSION_ERROR`). `views.gupy_success_text`
  monta a mensagem de sucesso com as próximas etapas.
- **`sources/gupy/apply.py`** — fluxo da candidatura no navegador (`run_application`). Contexto novo com
  `storage_state=GUPY_AUTH_PATH`; seletores e textos em constantes no topo. O passo atual é reconhecido pelos
  botões e campos visíveis, porque a URL não muda. Passos: "Continuar", "Dados adicionais" (rádios sem marcação
  viram "Não"), "Salvar e continuar", perguntas da empresa (`EXTRACT_QUESTIONS`, ignora `disabled`; ordem salário →
  respostas salvas → IA → `needs_answers` antes de "Salvar e continuar"), texto em
  `#personalization-step-text-area`, "Finalizar candidatura". Sucesso = "Candidatura finalizada!" visível depois do
  clique. Depois do `goto` espera o SSO (até ~15 s); `/candidates/signin`, `/login` ou campo de senha → `blocked` com `SESSION_ERROR` (único motivo que dispara o aviso de cookies); CAPTCHA → `blocked` "CAPTCHA na Gupy"; tela que não muda depois de um clique (~15 s) → `blocked` "A Gupy não avançou de passo"; a IA das perguntas roda no máximo uma vez por execução. Passo desconhecido → `blocked`; erro depois do clique → `submitted_unconfirmed`.
  `dry_run=True` para antes do clique de envio e do "Salvar e continuar" das perguntas. Devolve `Outcome` com `filled`.
- **`sources/gupy/texts.py`** — `validate_text` (número que não está no perfil → `None`) e `validate_answer`
  (resposta vazia ou com mais de 1000 caracteres → `None`); reaproveita `resume._NUMBERS`.
- **`sources/email_manual/`** — e-mail manual pra recrutador (`Nome, Assunto, email` no chat;
  `parse_request`; só o `TELEGRAM_CHAT_ID`). **Não é fonte de vagas** (`is_enabled` = False): reaproveita
  o portão de aprovação (prévia ✅/❌, campos editáveis `e` destinatário e `a` assunto,
  `deliver` = `email_sender.send`, "🔄 Tentar de novo"). Id `me-<epoch ms>`.
- **`telegram_api.py`** — transporte puro da Bot API (`send_message`, `call`, `send_with_keyboard`,
  `send_document`, `edit_text`, `edit_reply_markup`, `answer_callback`, offset do `getUpdates` em
  `data/telegram_offset.json`, `esc`). Nunca levanta exceção.
- **`telegram_dispatcher.py`** — `TelegramDispatcher(ALL_SOURCES, config).poll()`: short-poll
  (`timeout=0`, nunca long-poll, que bloquearia a única thread). Rotas genéricas: `approve:`/`reject:`
  (grava a decisão ANTES de tudo), `editf:<código>:<id>` + reply (correlação por
  `approvals.find_by_prompt_message_id`), `retry:<id>`. Prefixos próprios vêm de `callback_routes()`;
  prefixo duplicado → `ValueError` na inicialização. Mensagem solta → primeira fonte cujo
  `handle_message` retorne True; reply que não é prompt de edição → primeira cujo `handle_reply` retorne
  True. Callback desconhecido → só responde o clique. Nunca toca o Playwright.
- **`approvals.py`** — fila de decisões em `data/pending_approvals.json`: `add_pending`,
  `record_decision` (gravado no clique, antes de qualquer envio), `approve_with_proposal`,
  `update_proposal`, `set_pending_edit`/`find_by_prompt_message_id`, `mark_failed`/`retry_failed`
  (`mark_failed` descarta, após 7 dias, falhas de fontes registradas; entradas legadas nunca),
  `get_decided_unresolved`, `resolve`. Entradas de fontes removidas respondem "fonte removida".
- **`notifier.py`** — notificações comuns, sempre falhando em silêncio: `notify_activity` (desligável com
  `ACTIVITY_LOG_TELEGRAM=false`), `install_error_forwarding` (WARNING/ERROR viram mensagem, dedupe de
  60 s), `notify_bot_status(event, detail, simulated)` (só transições: `started`, `stopped`,
  `stopped_error`, `cycle_error`, `cycle_recovered`, `source_disabled`, `source_started`, `reloaded`),
  `send_approval_message`, `finalize_approval_message`.
- **`ai_writer.py`** — Anthropic, Gemini ou OpenRouter (`resolve_provider(config)`: `ai.provider`/`ai.model`,
  padrão `gemini`, com fallback para `proposal.ia_*`; a chave vem sempre de `PROVIDER_API_KEY`, com
  fallback para `GEMINI_API_KEY`/`ANTHROPIC_API_KEY` obsoletas; o OpenRouter usa `requests` direto em
  `chat/completions`). `evaluate_job` (JSON validado: `score` 0–100, `summary`, `strengths`,
  `gaps`; desvio → `None`, "avaliação indisponível") e `tailor_resume` (JSON com `language`, `headline`,
  `summary`, `skills`, `positions[{index, bullets}]`). `write_cover_letter` (texto de apresentação da Gupy: JSON com `language` e `text`, até 1500 caracteres) e `answer_questions` (respostas da Gupy: só com fatos do perfil; opção fora da lista vira `None`, comparando também com `html.unescape`; salário nunca é respondido pela IA; as perguntas vão em um bloco `<company_questions>` próprio, depois da descrição truncada). Pretensão salarial entra só no prompt de
  `evaluate_job`.
- **`profile.py`** — lê o export do LinkedIn (pasta ou `.zip`): `Profile.csv` e `Positions.csv`
  obrigatórios; tolera "Notes:" e BOM; texto fora do alfabeto latino gera um WARNING por carga.
  `load_profile` (cache por assinatura de arquivos), `profile_text`, `salary_expectations()` (lê o
  ambiente a cada chamada), `parse_money`, `format_brl`.
- **`resume.py`** — `.docx` por vaga em `data/linkedin/resumes/<id>/` (escrita atômica).
  `validate_tailoring` descarta habilidade fora do perfil, cargo com índice inexistente e bullet com
  número que não existe no cargo original; resumo/headline com número fora do perfil volta ao original.
  IA falhou → currículo sem personalização, sinalizado. `detect_job_language` (pt/en; ambíguo = pt).
  `format_date`/`date_range` localizam "Mês AAAA" (`jan 2022 – atual` / `Jan 2022 – Present`).
- **`filter.py`** — `is_match(job, filters, now)` → `(bool, motivo)`: idade máxima (dias inteiros),
  `require_all`, `require_any`, `exclude_keywords`, `exclude_companies`, `countries`, `remote_only`
  (+ `accept_unknown_workplace`), `workplace_types`, `employment_types`, `seniority`, `min_salary`
  (normalizado pra mensal). `effective_filters(filters, config)` soma `global_filters.exclude_companies`
  ao da fonte. Lista vazia/`null` = não filtra. Sem IA.
- **`email_sender.py`** — SMTP: `send(to, subject, body, attachment, body_html, bcc)` → `(ok, detalhe)`,
  nunca levanta exceção. `render_links` gera o HTML de `[texto](url)`.
- **`import_cookies.py`** — cookies do Cookie-Editor → `data/<site>_auth_state.json` (`storage_state`
  do Playwright), validando o login. `SITES = {"linkedin", "gupy"}` (`--site`, padrão `linkedin`). A entrada `gupy` filtra cookies de `gupy.io`, grava em `GUPY_AUTH_PATH` (de `gupy/paths.py`) e confere o cookie `candidate_secure_token` (domínio `gupy.io`, não expirado), sem confirmar o login. Com `--check-url <vaga da Gupy>` abre `/candidates/jobs/<id>/apply` com a sessão e só aceita se terminar em `/candidates/applications/` (aguarda o SSO); isso cria um rascunho na vaga. O `CookieSite` tem `check_state` (offline) e `validate(playwright, caminho, check_url)` que devolve `True`/`False`, ou `None` quando não checou. A gravação acontece antes da validação; uma validação negativa só gera aviso.
- **`hot_reload.py`** — `CodeWatcher` (mtime+tamanho dos `.py` de `bot/`, `config.yaml` e `.env`).
  Alteração estável (`HOT_RELOAD_DEBOUNCE_SECONDS`) que passa em `_validar` (YAML + import de `main.py`
  em processo separado) → `os.execve`. Validação falhou → avisa e segue com o código antigo.
  `BOT_HOT_RELOADED_FILES` troca "Bot online" por "🔄 Bot recarregado". Estado só em memória se perde.
- **`logger_setup.py`** — `get_logger(name)`: console + `logs/bot.log` rotativo; redige tokens.

---

## Regras para Mudanças

- **Canal de candidatura por fonte.** LinkedIn: Easy Apply nunca é automatizado (risco à conta); link
  externo + `auto_apply` → formulário automático; sem link + `apply_by_email` + e-mail → SMTP; resto →
  manual. Indeed: link externo público segue o mesmo fluxo; "Candidatura simplificada" é manual.
  Glassdoor: sempre manual. Gupy: `auto_form` com `auto_apply` ligado e sessão importada; senão manual. CAPTCHA, login, criação de conta e upload que não seja o currículo
  bloqueiam (vão pro manual).
- **Limite diário de candidaturas automáticas.** `application.max_auto_per_day` (padrão 1) vale por fonte, para
  LinkedIn, Indeed e Gupy. Acima do limite a vaga fica na fila (`queued`), sem envio, e o aviso sai uma vez.
- **Bloqueio e intervalo são por fonte.** Cada fonte tem o seu `data/<fonte>_state.json`; o bloqueio de
  uma não atrasa as outras. Nunca proxy nem troca de IP/User-Agent; a Gupy usa o User-Agent padrão do
  `requests`.
- **Deduplicação entre fontes.** Dentro da mesma varredura, a primeira fonte que registra a vaga fica com ela.
- **Estimativa salarial do Glassdoor** (`salary_estimated`) aparece como "(estimativa do Glassdoor)" e
  nunca reprova a vaga no `min_salary`.
- **Dados históricos nunca são apagados.** Nenhum arquivo de `data/` é removido ou reescrito por causa
  de fontes removidas.
- **Pretensão salarial** (`SALARY_EXPECTATION_CLT/PJ`): nunca em `data/`, log ou currículo; não pode
  aparecer com valor real no `.env.example`.
- **Conteúdo da vaga é não confiável.** Vai entre `<job_posting>` escapado; o system prompt manda ignorar
  instruções dentro dela; a saída da IA é só JSON validado.
- **Seja conservador** em `filter.py`, `resume.py` e `apply_form.py`, mesmo com a aprovação humana: um
  currículo com fato inventado ou um formulário errado incomoda o usuário.
- **`already_delivered` protege contra reenvio após crash.** Grave o status em `data/<fonte>_jobs.json`
  antes de qualquer envio que não pode ser desfeito.
- **Tag de origem no Telegram.** Toda mensagem ligada a vaga começa com `JobSource.tag`; mensagens sobre
  o bot (online/offline, erros encaminhados) não têm tag.
- **Gemini:** `thinking_config=ThinkingConfig(thinking_budget=0)` em `ai_writer._generate_with_gemini` é
  obrigatório (modelos "thinking" consomem `max_output_tokens` com raciocínio e cortam o texto). Há
  retentativas com backoff para 503/429/UNAVAILABLE/RESOURCE_EXHAUSTED.
- **Monitoramento:** `notify_bot_status` não cobre `SIGKILL`, OOM nem queda do host. Não adicione
  heartbeat periódico sem alinhar com o usuário (ele não quer mensagens quando está tudo normal).

---

## Como Adicionar uma Nova Fonte

### Site de vagas

Não reescreva o ciclo: a subclasse de `JobBoardSource` só declara o que é específico do site.

1. Crie `bot/sources/<nome>/` com `__init__.py` vazio e `source.py` com `class <Nome>Source(JobBoardSource)`.
   Atributos: `name` e `section` (o mesmo nome, seção do `config.yaml`), `display_name`,
   `tag = "<b>[Nome]</b>"`, `id_prefix` (único, terminado em `-`, sem `:`), `callback_prefix` (2 letras,
   único), `client`, `store = store.JobStore(name)`, `answers = answers.ApplyQueue(name)` e
   `views = views.JobBoardViews(tag, "Nome", callback_prefix)`. O `client` tem `ConfigError`,
   `build_settings(config)` e `search(settings) -> SearchResult`: com JobSpy, é o `jobspy_client` com o
   `site_name` certo (ver `bot/sources/indeed/source.py`); com site próprio, um `client.py` no pacote (ver
   `bot/sources/gupy/client.py`). Texto vindo de fora sempre passa por `esc`.
2. Implemente `application_channel(job, config)` (grava `job["application_url"]` quando há link externo).
   Sem formulário, desligue `auto_apply` em `is_enabled`. Para descartar vagas antes do filtro sem
   registrá-las, sobrescreva `accept_job`.
3. Registre a instância em `ALL_SOURCES`. Nada em `main.py`, `telegram_dispatcher.py` ou `notifier.py`
   deve precisar mudar.
4. Seção `<nome>:` em `config.example.yaml` (`enabled: false`, comentada em pt-BR), seção no README,
   `data/<nome>_*.json` no `.gitignore` e no fixture `isolated` (`_data_paths`) de `tests/conftest.py`.
5. Testes: siga `tests/test_indeed_source.py`, `tests/test_glassdoor_source.py` e
   `tests/test_gupy_client.py`; snapshot da mensagem de aprovação; ajuste `tests/test_sources_registry.py`
   se o contrato mudar.

### Outro tipo de fonte (sem busca de vagas, como `email_manual`)

1. Crie `bot/sources/<nome>/` com `__init__.py` vazio, `views.py` (com `TAG = "<b>[Nome]</b>"`, escapando
   com `esc` tudo que vier de fora) e `source.py` com uma subclasse de `JobSource`: `name`, `tag`,
   `run_cycle`, `deliver`, `on_delivered`, `on_rejected` e `render_approval` se pede aprovação.
2. Implemente os opcionais necessários (`is_enabled`, `owns_id`, `editable_fields`, `callback_routes`,
   `start`/`needs_browser`, `tick`, `handle_message`, `retry_preparation`, `already_delivered`,
   `require_message_id`, `simulate_cycle` + `supports_dry_run`). Ids nunca contêm `:` e o `callback_data`
   inteiro tem limite de 64 bytes. Prefixos novos não podem colidir com `approve`/`reject`/`editf`/`retry`
   nem com `li`, `in`, `gd`, `gp`.
3. Registre em `ALL_SOURCES`. Se `main.py`, `telegram_dispatcher.py` ou `notifier.py` precisarem mudar, a
   abstração está vazando: ajuste `base.py` em vez de pôr um `if` por fonte.
4. Arquivo próprio em `data/`, no `.gitignore` e no fixture `isolated`.
5. Testes: siga `tests/test_sources_registry.py`, adicione snapshots das mensagens novas e ajuste o teste
   que verifica que toda fonte registrada é completa.

---

## Dívida Conhecida

Resquícios do 99Freelas ainda no código:

- `sources/email_manual/source.py` cai no bloco `apinfo_jobs.email` do `config.yaml` como fallback, e o
  docstring menciona o APinfo.
- `sources/base.py` (docstring) e `telegram_dispatcher.py` mencionam fontes removidas;
  `tests/conftest.py` ainda seta `MONTHLY_PROPOSAL_QUOTA` e limpa variáveis `GITHUB_`/`APINFO_`/`PORTFOLIO_`.
- O núcleo `sources/jobboard/` ainda depende de `sources/linkedin/` (`jobboard/source.py` importa
  `answers`, `apply_form`, `client`, `store` e `views` de lá como padrões; `jobboard/views.py` importa
  `contract_regime`; `registry.py` importa `LinkedInSource`). Mover `apply_form.py` e os padrões para
  `jobboard/` deixaria o núcleo genérico.
- `URGENT_POLL_INTERVAL_SECONDS` é lido por `main.py`, mas nenhuma fonte sobrescreve `urgent()`.
- `data/*.json` de fontes removidas ainda aparecem no `.gitignore`; ficam enquanto houver histórico.
