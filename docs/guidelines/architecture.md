# Arquitetura do Sistema Job Monitor Bot

## Visão Geral

Bot em Python que monitora vagas de emprego em quatro sites (LinkedIn, Indeed e Glassdoor pela JobSpy,
sem navegador; Gupy pela página pública de busca), deduplica entre as fontes, filtra e avalia cada vaga
com IA contra o perfil do usuário (export de dados do LinkedIn) e manda as vagas pro Telegram para
aprovação humana. Depois da aprovação, gera um currículo `.docx` por vaga e encaminha a candidatura pelo
canal adequado: manual (Easy Apply, Indeed Apply, Glassdoor, Gupy), formulário externo automático com
perguntas no Telegram, ou e-mail. Roda 24/7 em Docker numa VPS. Detalhes de uso em
`README.md`; regras de desenvolvimento em `CLAUDE.md`.

---

## Módulos Principais

```
bot/
├── main.py                 # Ponto de entrada: loop de varreduras + loop interno (Telegram, aprovações, ticks)
├── dry_run.py              # Modo simulação: mesmo modelo de fontes, sem candidatura nem envio
├── telegram_api.py         # Transporte puro da Bot API (sem regra de negócio)
├── telegram_dispatcher.py  # Short-poll do Telegram e roteamento de cliques/respostas
├── notifier.py             # Notificações comuns (atividade, ciclo de vida, aprovação)
├── approvals.py            # Fila de decisões pendentes (data/pending_approvals.json)
├── profile.py              # Lê o export do LinkedIn e os valores de pretensão salarial
├── resume.py               # Gera o currículo .docx por vaga (fatos só do perfil)
├── ai_writer.py            # Chamadas à IA: avaliação da vaga e personalização do currículo
├── filter.py               # Filtros locais das vagas (sem IA)
├── email_sender.py         # Envio SMTP com anexo
├── import_cookies.py       # Importa cookies exportados (sessão do LinkedIn, opcional)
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
    └── gupy/               # Fonte Gupy (página pública, sem JobSpy): GupySource (prefixo gp-), sempre manual
        ├── client.py       #   busca na página pública, parsing do __NEXT_DATA__, normalização
        └── source.py       #   GupySource: descarta banco de talentos e prazo vencido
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
  │                canal: manual (Telegram) | formulário (apply_form, fila + tick) | e-mail (SMTP)
  │                → store.update_status → approvals.resolve (ou mark_failed → "🔄 Tentar de novo")
  └─ tick de cada fonte: candidatura automática em andamento, perguntas ao usuário, mensagens
```

---

## Camadas Arquiteturais

O projeto não tem camadas de API ou banco. Ele se organiza em três níveis:

1. **Núcleo** (`main.py`, `telegram_dispatcher.py`, `approvals.py`, `notifier.py`, `telegram_api.py`):
   conhece o ciclo de vida genérico (varredura → pedido de aprovação → decisão → entrega) e nunca
   pergunta qual fonte é a dona de um item. Só o `main.py` abre o navegador (Playwright); as fontes
   recebem o `browser` em `start` e só o usam se precisarem (`needs_browser`).
2. **Fontes** (`sources/<fonte>/`): tudo que é específico de um site ou canal. Implementam `JobSource`
   e são registradas em `sources/registry.py`. Só as fontes LinkedIn e Indeed usam o navegador, e só
   para o formulário externo (quando `auto_apply` está ligado).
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
  testes e, se passarem, `git push --force` para o repositório do servidor. Ver `deploy/README.md`.
- **Serviços externos:** LinkedIn, Indeed e Glassdoor (dados públicos, via JobSpy), Gupy (página pública de
  busca, via `requests`), Telegram Bot API (só `getUpdates`
  com `timeout=0`, sem long-poll), Gemini ou Anthropic (IA), servidor SMTP (e-mail).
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
  nem candidata ou envia.
- **Segredos só no ambiente.** Credenciais, chaves de IA e pretensão salarial vêm do `.env`. Nada disso
  é gravado em `data/` nem em log.
