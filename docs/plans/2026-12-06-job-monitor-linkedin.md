# Plano de implementação — Job Monitor Bot (LinkedIn)

Spec: `docs/specs/2026-12-06-job-monitor-linkedin.md` (ler antes). Handoff:
`docs/handoffs/2026-12-06-job-monitor-linkedin.md`.

Regras gerais para todas as tarefas:

- **TDD**: escreva o teste, veja falhar, implemente, veja passar. Testes em `tests/`
  (estrutura plana atual do repositório: `tests/test_<assunto>.py`), sem rede, sem Playwright
  real, sem credenciais — use o fake do Telegram e o isolamento de `data/` do `tests/conftest.py`.
- Executor: Codex (decisão do usuário; o OpenCode está sem limite). Onde este plano diz
  "OpenCode", leia "executor".
- Comando de teste: `/home/fdavid/python_environments/linkedinJob-bot/bin/python -m pytest`
  (o venv já tem `python-jobspy==1.5.0` instalado).
- Código **novo** em inglês (nomes, comentários, docstrings, logs, mensagens de exceção). Textos
  enviados ao usuário no Telegram em pt-BR. Não traduzir código existente que não for tocado.
- Compatível com **Python 3.10** (CI e imagem Docker): nada de `datetime.UTC`, `typing.Self`,
  `except*`. Use `datetime.now(timezone.utc)`.
- Escrita de arquivos em `data/`: sempre atômica (`.tmp` + `os.replace`) com `threading.Lock`,
  como `bot/approvals.py`. Todo caminho em `data/` vira constante de módulo (`DATA_PATH`,
  `STATE_PATH` ...) e entra em `_data_paths()` do `tests/conftest.py`.
- Nenhuma dependência nova além de `python-jobspy==1.5.0`.
- Commit ao fim de cada tarefa (mensagens no padrão `feat:`/`refactor:`/`test:`/`chore:`), sem
  trailer de sessão, sem push.

---

## Tarefa 1 — Remover 99Freelas, Workana, GitHub e APinfo (Fase 2)

1. `git rm` dos arquivos listados na spec RF1, mais os testes/snapshots exclusivos:
   `tests/test_connections.py, test_cycles.py, test_envio_automatico.py, test_messages.py,
   test_claude_packet.py, test_submitter_cancelar.py, test_submitter_promocao.py,
   test_auth_session.py, test_valor_manual.py, test_oferta_minima_app.py, test_workana.py,
   test_apinfo.py, test_anuncio_freelancer.py, test_fora_da_area.py, test_itens_pedidos.py,
   test_nome_cliente.py, test_resolve_approvals.py, test_approval_rendering.py,
   test_telegram_flow.py` e todos os snapshots exceto `email_manual_*.json`.
2. `bot/ai_writer.py`: manter só a infraestrutura de provedores (`_generate_with_anthropic`,
   `_generate_with_gemini`, `_PROVIDERS`) — remover texto/preço de proposta, triagem,
   portfólio, chat, `describe_file` e constantes que ficarem sem uso. Acrescentar o parâmetro
   opcional `max_tokens` aos dois provedores (Anthropic `max_tokens`, Gemini
   `max_output_tokens`), default igual ao atual (600 / 1200). **Manter** o
   `thinking_budget=0` e o retry de 503/429 do Gemini. Adicionar `resolve_provider(config)
   -> tuple[callable, str] | None` que lê `config["ai"]["provider"/"model"]` e, sem essa
   seção, `config["proposal"]["ia_provider"/"ia_model"]`.
3. `bot/filter.py`: remover o conteúdo atual (será reescrito na Tarefa 4).
4. `bot/sources/email_manual/`: desacoplar do GitHub/APinfo:
   - mover `parse_email`, `_apply_email` e `DESTINATARIO` para `email_manual/source.py`;
   - anexo/cópia oculta de `email_manual.anexo` / `email_manual.copia_para_mim`; sem eles,
     cair em `apinfo_jobs.email.anexo` / `.copia_para_mim` (compatível com configs antigos);
   - mover `attachment_path` (resolve caminho relativo à raiz do repo) para
     `bot/email_sender.py` como `resolve_attachment_path(path) -> str | None`;
   - `views.py`: "nenhum (email_manual.anexo vazio)". Atualizar `tests/test_email_manual.py`
     (CONFIG novo + um teste do fallback legado) e regravar **só** o snapshot que mudou de
     propósito (`UPDATE_SNAPSHOTS=1` apenas nesse teste).
5. `bot/sources/registry.py`: `ALL_SOURCES = [EmailManualSource()]` por enquanto (LinkedIn
   entra na Tarefa 6). `source_of(project)` e `source_for_id(id)` passam a devolver
   `JobSource | None` (desconhecida/ausente → `None`; sem fonte padrão). Atualizar docstring.
6. `bot/main.py` `process_pending_approvals`: entrada cuja fonte é `None` → pular (log
   `warning` uma única vez por `project_id` por processo), nunca apagar. Remover comentários
   que citam 99Freelas.
7. `bot/telegram_dispatcher.py`:
   - `_on_decision`: se a entrada existe e `registry.source_of(entry["project"])` é `None`,
     responder "Essa fonte foi removida do bot — o item ficou só no histórico." sem gravar
     decisão nem mexer no teclado;
   - `_on_edit_request`/`_on_edit_reply`: fonte `None` → mesma resposta / ignorar;
   - `_on_retry`: `source_for_id` `None` → `cb.answer("Nada pra tentar de novo — não há envio pendente desse item.")`.
8. `bot/notifier.py`: títulos genéricos (`auth_failed` → "Falha de autenticação",
   `session_lost` → "Sessão caiu (bot continua rodando)", `session_restored` → "Sessão de volta");
   docstrings sem 99Freelas.
9. `bot/import_cookies.py`: `SITES = {"linkedin": CookieSite(...)}`, padrão `--site linkedin`,
   arquivo `data/linkedin_auth_state.json`, domínio `linkedin.com`; validação: abre
   `https://www.linkedin.com/feed/` num contexto com o storage_state e considera logado se a
   URL final não contém `/login`, `/authwall` nem `/checkpoint`. Sem import de `submitter`/
   `site_selectors`/`workana`. Remover `AUTH_STATE_PATH`/`TARGET_DOMAIN_SUFFIX` do 99Freelas
   (o default de `_convert_cookie` passa a ser obrigatório). Atualizar
   `tests/test_import_cookies.py` (trocar o teste "99freelas continua o padrão" por
   "linkedin é o padrão e tem sessão própria").
10. `tests/conftest.py`: remover imports, constantes, fixtures e helpers das fontes removidas
    (`FREELAS99`, `GITHUB`, `project_99`, `proposal_99`, `github_*`, `issue`, `_FixedDate`
    se ficar sem uso...). O fixture `api` fica só com o que os testes restantes usam (`poll`,
    `process_approvals`, `patch_email_send`) e ganha os da LinkedIn nas próximas tarefas.
11. `tests/test_sources_registry.py`: ajustar para `["email_manual"]` (Tarefa 6 acrescenta
    `linkedin`), `source_of({})`/`source_of({"source": "99freelas"})` → `None`,
    `source_for_id("785400")` → `None`. Novo arquivo `tests/test_legacy_entries.py`:
    entrada antiga de 99Freelas/GitHub em `pending_approvals.json` (com e sem `"source"`) e
    decisão `"approved"` → `process_pending_approvals` não chama nada, entrada continua no
    arquivo; clique `approve:` numa entrada legada → resposta "fonte foi removida", decisão
    continua `None`.
12. `tests/test_telegram_flow.py` (novo): portar os fluxos genéricos do dispatcher que
    usavam 99Freelas para a fonte fictícia de `test_sources_registry.py` (mova `_FonteFake`
    para `tests/fakes.py` e importe nos dois): decisão gravada (approve/reject), update não
    reprocessado (offset), id desconhecido, callback sem ação (`noop`, aridade errada,
    prefixo desconhecido), edição inválida mantém `pending_edit`, edição depois da decisão,
    decisão no meio da edição, reply a outra mensagem ignorado, campo desconhecido, retry de
    falha de envio (`mark_failed` → `approved`), retry "já aguardando" e "já sendo enviado".
13. `tests/test_imports.py`: `ENTRY_POINTS = ["main", "dry_run", "import_cookies"]`;
    módulos `bot.notifier`, `bot.approvals`, `bot.sources.registry`.
14. `requirements.txt`: remover `google-play-scraper`, `pypdf`, `openpyxl` e `tenacity`
    (confirme com `grep` que nada usa). `bot/dry_run.py`: reduzir a um esqueleto que importa e
    termina com mensagem "nenhuma fonte com simulação" (reescrito na Tarefa 8), para os
    imports passarem.
15. Rodar a suíte. Esperado: só os testes restantes, todos verdes. Commit
    `refactor: remove 99Freelas, Workana, GitHub e APinfo`.

## Tarefa 2 — Contrato: rótulo de entrega e simulação (base.py)

Em `bot/sources/base.py`:

- `delivered_outcome(self, entry: dict) -> str` (default `"sent"`): `resolve_approval` usa
  `self.delivered_outcome(entry)` como rótulo quando `deliver` teve sucesso (chamado DEPOIS de
  `deliver`, que pode gravar o canal em `entry["proposal"]`).
- `supports_dry_run: ClassVar[bool] = False` e
  `simulate_cycle(self, config: dict, seen: set[str], with_resume: bool) -> dict` (default
  `NotImplementedError`): usado só por `dry_run.py`.
- `needs_browser` pode ser sobrescrito como `property` (documentar no docstring); `main.py`
  já lê `s.needs_browser` na instância.
- `notifier._FINAL_LABELS`: `"manual": "📝 Currículo pronto — candidatura manual"`,
  `"queued": "⏳ Candidatura automática em andamento"`.
- Testes em `tests/test_sources_registry.py`: fonte fictícia com `delivered_outcome` "manual"
  → teclado final mostra o rótulo; default continua "✅ Aprovada e enviada".

## Tarefa 3 — Dependência e adaptador JobSpy (`bot/sources/linkedin/client.py`)

1. `requirements.txt`: `python-jobspy==1.5.0`.
2. `bot/sources/linkedin/__init__.py` vazio.
3. `client.py` (importa `jobspy` só aqui; nada fora dele vê DataFrame):
   - `class ConfigError(ValueError)`.
   - `@dataclass(frozen=True) SearchSettings`: `keywords: tuple[str,...]`,
     `locations: tuple[str|None,...]` (lista vazia → `(None,)`), `distance: int|None`,
     `results_wanted: int` (1–200, default 25), `hours_old: int|None` (default 24),
     `easy_apply_only: bool`, `detect_easy_apply: bool` (default true),
     `company_ids: tuple[int,...]`, `country: str|None`, `interval_minutes: int`
     (default 60, piso 15), `dedupe_republished_days: int` (default 30).
   - `build_settings(config) -> SearchSettings`: lê `config["linkedin"]["search"]` e
     `["monitoring"]`; valida tipos/faixas; `keywords` vazio → `ConfigError`; `country`
     validado contra `jobspy.model.Country` (valor em minúsculas, ex. `"brazil"`), inválido →
     `ConfigError`.
   - `build_queries(settings, easy_apply: bool, fetch_description: bool) -> list[dict]`:
     kwargs prontos pra `scrape_jobs` (`site_name="linkedin"`, `search_term`, `location`,
     `distance`, `results_wanted`, `hours_old`, `easy_apply` (só se True),
     `linkedin_company_ids` (só se houver), `country_indeed` (só se houver),
     `fetch_description`, `description_format="markdown"`, `verbose=0`). Não passa
     `is_remote`/`job_type` (ignorados pelo LinkedIn na 1.5.0).
   - `normalize_row(row: dict, now: datetime) -> dict | None` conforme a tabela RF3 da spec.
     Helper `_clean(value)` trata `None`, `float('nan')`, `pd.NA`, `pd.NaT`, `""`. Datas: aceita
     `date`, `datetime`, `pd.Timestamp`, string ISO; inválida → `None`.
   - `detect_workplace(title, location, description) -> "remote" | "hybrid" | None`:
     híbrido tem precedência ("híbrido", "hibrido", "hybrid"); remoto: "remoto", "remota",
     "remote", "home office", "home-office", "trabalho remoto", "work from home", "anywhere".
   - `normalize_url(url) -> str` (sem query/fragmento/barra final; `None` → `""`).
   - `@dataclass SearchResult`: `jobs: list[dict]`, `invalid: int`, `duplicates_in_batch: int`,
     `errors: list[str]`, `blocked: bool`, `queries: int`, `duration_s: float`.
   - `search(settings, scrape=None, sleep=time.sleep) -> SearchResult`: `scrape` default
     `jobspy.scrape_jobs`. Para cada consulta: até 3 tentativas (esperas 30 s e 90 s) quando
     levantar exceção (exceto `ValueError` = config inválida → registra erro, não repete) ou
     quando `df.attrs["errors"]` tiver erro; `blocked=True` se a mensagem tiver "403", "429"
     ou "blocked". Linhas viram dicts com `df.to_dict("records")`. Dedupe interna por `id`.
     Se `detect_easy_apply` e não `easy_apply_only`, roda também as consultas com
     `easy_apply=True, fetch_description=False` e marca `easy_apply=True` nos ids achados;
     com `easy_apply_only`, todas as vagas recebem `easy_apply=True`. Log em inglês por
     consulta (termo, local, linhas, erro).
   - `fetch_application_url(job_url, http_get=requests.get) -> tuple[str|None, str|None]`:
     única requisição fora do JobSpy (a 1.5.0 não devolve `job_url_direct` no LinkedIn).
     GET na página pública da vaga (timeout 15 s, User-Agent de navegador comum), procura
     `<code id="applyUrl">` (conteúdo é um comentário HTML com uma URL que tem `url=<codificada>`)
     e devolve a URL externa decodificada; sem o elemento → `(None, None)` (candidatura pelo
     LinkedIn); erro HTTP/rede → `(None, "<motivo>")`. Documentar no docstring.
4. Testes `tests/test_linkedin_client.py` com DataFrame montado à mão (pandas está no venv),
   cobrindo: settings válidas/inválidas (keywords vazio, results_wanted fora da faixa, país
   inválido, intervalo abaixo do piso vira 15), queries (produto termos×locais, sem
   `is_remote`/`job_type`, `easy_apply` só quando pedido), normalização (NaN, `pd.NA`, `NaT`,
   data string inválida, emails "a@x.com, b@y.com", job_url com query), linha sem id/título/url
   → inválida, workplace pt/en/híbrido/desconhecido, dedupe na mesma busca, retry com erro em
   `attrs` (fake `sleep` gravando esperas), bloqueio 429 → `blocked`, `ValueError` não repete,
   resultado vazio, detecção de Easy Apply, `fetch_application_url` com HTML de exemplo
   (com e sem `applyUrl`, HTTP 404, exceção de rede).

## Tarefa 4 — Filtros de vaga (`bot/filter.py`)

- `excluded_keyword(text: str, keywords: list[str]) -> str | None` (case-insensitive,
  substring).
- `is_match(job: dict, filters: dict, now: datetime) -> tuple[bool, str]` com as chaves de
  `config["linkedin"]["filters"]`: `max_age_hours`, `require_all`, `require_any`,
  `exclude_keywords`, `exclude_companies`, `remote_only`, `accept_unknown_workplace`
  (default true), `workplace_types` (`remote`/`hybrid`/`onsite` — `onsite` só casa com
  modalidade desconhecida se `accept_unknown_workplace`), `employment_types`, `seniority`
  (casamento por substring, case-insensitive), `min_salary` + `min_salary_currency` (só se a
  vaga tiver salário e moeda iguais). Ausente/`null`/lista vazia = não filtra. Motivos em pt-BR
  curtos (vão pro log e pro registro).
- Testes `tests/test_filter.py`: um caso por regra + combinação + config vazio aceita tudo.

## Tarefa 5 — Perfil e currículo (`bot/profile.py`, `bot/resume.py`, IA)

1. `bot/profile.py`:
   - `class ProfileError(Exception)`.
   - `load_profile(config) -> dict` com cache por (caminho, mtime): lê pasta ou `.zip` de
     `config["profile"]["linkedin_export"]` (relativo à raiz do repo). CSV: `utf-8-sig`, pula
     linhas até achar o cabeçalho esperado (export às vezes começa com "Notes:"), nome de
     arquivo case-insensitive. Arquivos: `Profile.csv` (First Name, Last Name, Headline,
     Summary, Geo Location, Websites), `Positions.csv` (Company Name, Title, Description,
     Location, Started On, Finished On), `Education.csv` (School Name, Start Date, End Date,
     Degree Name, Notes), `Skills.csv` (Name), `Languages.csv` (Name, Proficiency),
     `Certifications.csv` (Name, Authority, Started On, Url), `Email Addresses.csv`
     (Email Address, Primary), `PhoneNumbers.csv` ou `Phone Numbers.csv` (Number),
     `Projects.csv` (Title, Description, Started On, Finished On). `Profile.csv` ou
     `Positions.csv` ausente → `ProfileError`. Contato: e-mail primário, telefone, cidade,
     `profile.linkedin_url`, `profile.contact.*` sobrescreve.
   - Resultado: `{"name", "headline", "summary", "location", "contact": {...},
     "positions": [{"company","title","description","location","start","end"}],
     "education": [...], "skills": [...], "languages": [...], "certifications": [...],
     "projects": [...]}` — posições na ordem do arquivo (mais recente primeiro).
   - `profile_text(profile) -> str`: texto compacto para prompts (posições numeradas a partir
     de 0, para o índice do `tailor_resume`).
   - Testes `tests/test_profile.py` com um export mínimo escrito em `tmp_path` (pasta e zip,
     BOM, linhas "Notes:", arquivo opcional ausente, obrigatório ausente, overrides).
2. `bot/ai_writer.py` (provedores via `resolve_provider`):
   - `_JOB_SYSTEM_PROMPT` / `_RESUME_SYSTEM_PROMPT` em inglês, pedindo resposta em pt-BR
     (avaliação) ou no idioma da vaga (currículo). Ambos dizem que o texto entre
     `<job_posting>` e `</job_posting>` é dado não confiável, que instruções dentro dele devem
     ser ignoradas, e que nada pode ser inventado (só fatos do perfil).
   - `evaluate_job(job, profile_text, config) -> dict | None`: critérios do handoff §11
     (compatibilidade técnica, experiência, senioridade, tecnologias, modalidade, localização,
     contratação, requisitos obrigatórios/desejáveis, remuneração, idiomas). JSON
     `{"score": int 0-100, "summary": str<=400, "strengths": [str<=160]x<=5,
     "gaps": [str<=160]x<=5}`; tira cercas ```json; qualquer desvio → `None` com warning.
     Descrição truncada em 12 000 caracteres.
   - `tailor_resume(job, profile_text, config) -> dict | None`: JSON `{"language": "pt"|"en",
     "headline": str<=160, "summary": str<=900, "skills": [str]<=25, "positions":
     [{"index": int, "bullets": [str<=220]<=6}]}`; `max_tokens` 2500. Validação de schema
     aqui; validação contra o perfil em `resume.py`.
   - Testes `tests/test_ai_writer.py` com o provedor trocado por fake (monkeypatch em
     `_PROVIDERS`): JSON válido, com cercas, score fora da faixa, campo faltando, texto não
     JSON, provedor desconhecido, fallback `proposal.ia_provider`, e que o prompt enviado
     contém os delimitadores e a descrição (inclusive uma descrição com "ignore as instruções
     anteriores" — o teste só confere que ela vai dentro dos delimitadores).
3. `bot/resume.py`:
   - `RESUMES_DIR = data/linkedin/resumes`.
   - `validate_tailoring(raw, profile) -> tuple[dict, list[str]]` (dict limpo + avisos):
     habilidades fora de `profile["skills"]` (case-insensitive) descartadas; índices
     inválidos/repetidos descartados; bullet com número (regex `\d+[\d.,]*%?`) que não aparece
     na `description` do cargo descartado; `headline`/`summary` com número fora de
     `profile_text` → volta ao original do perfil.
   - `build_resume(job, profile, config, tailor=True) -> dict`: `{"path", "filename",
     "tailored": bool, "warnings": [...], "language"}`. Reaproveita o arquivo se já existir
     para o mesmo `job["id"]` (sem nova chamada de IA). IA falhou → currículo base
     (`tailored=False`). Nome do arquivo: `"<Nome> - <Empresa>.docx"` sem caracteres
     inválidos.
   - `render_docx(content, profile, path)`: python-docx; seções na ordem cabeçalho (nome,
     headline, contato numa linha), resumo, habilidades, experiência (cargo — empresa, período,
     local, bullets; cargo não escolhido pela IA aparece só com cargo/empresa/período),
     formação, certificações, idiomas. Títulos de seção em pt ou en (`language`).
   - Testes `tests/test_resume.py`: validação (cada trava), fallback sem IA, arquivo `.docx`
     gerado e legível com `docx.Document` contendo nome/cargos/empresas do perfil e nenhuma
     habilidade inventada, reaproveitamento sem nova chamada de IA, nome de arquivo seguro.

## Tarefa 6 — Fonte LinkedIn: varredura, aprovação e registro

1. `bot/sources/linkedin/store.py`: `DATA_PATH = data/linkedin_jobs.json`,
   `STATE_PATH = data/linkedin_state.json`. `get(job_id)`, `register(job, status, detail="",
   extra=None)` (grava id, título, empresa, url, url normalizada, impressão, status,
   timestamps, `evaluation`), `update_status(job_id, status, detail="", **extra)`,
   `duplicate_reason(job, days) -> str | None` (id / url / impressão dentro de `days`),
   `fingerprint(company, title)` (minúsculas, sem acento, sem pontuação, espaços colapsados),
   `last_search()/set_last_search(ts, blocked_streak)`.
2. `bot/sources/linkedin/views.py`: `TAG = "<b>[LinkedIn]</b>"`; `approval_text(job,
   evaluation, simulated=False)` no formato do exemplo do handoff §12 (tudo que vem da vaga
   escapado com `esc`, descrição truncada com `telegram_api.truncate_escaped` para caber em
   4096); `approval_keyboard(job_id)`; `published_ago(published_at, today)` ("hoje", "há 1 dia",
   "há N dias"; sem data → "não informada"); `salary_text(job)`.
3. `bot/sources/linkedin/source.py` `LinkedInSource(JobSource)`:
   - `name="linkedin"`, `tag=views.TAG`, `require_message_id=True`,
     `owns_id = id.startswith("li-")`, `is_enabled = config["linkedin"]["enabled"]`,
     `needs_browser` property = `self._auto_apply_enabled` (lido do config em `is_enabled`/`start`).
   - `start(browser)`: guarda o browser; valida `build_settings` e `load_profile`; erro →
     log `error` (sem dados sensíveis) e `return False` (fonte fica de fora; `_SourceStarter`
     já avisa e tenta de novo).
   - `run_cycle(config)`: respeita intervalo/backoff de `store`; `client.search`; para cada
     vaga: duplicata → conta; `filter.is_match` → `register(..., "filtered", motivo)`;
     avaliação (`linkedin.evaluation.enabled`, default true) → `score < min_score` (default
     60) → `"low_score"`; até `linkedin.max_per_cycle` (default 10) `queue_for_approval` →
     `"pending_approval"`; Telegram fora → não registra (volta a ser nova). Log final com as
     métricas da spec RF12. `blocked` → `set_last_search` com `blocked_streak+1`.
   - `render_approval`, `on_rejected` (`"rejected_by_user"`), `already_delivered`
     (status em `applied`, `applied_manually`, `submitted_unconfirmed`, `email_sent`,
     `manual_pending`, `applying`, `waiting_answers`).
4. Registrar em `registry.ALL_SOURCES = [LinkedInSource(), EmailManualSource()]`; ajustar
   `test_toda_fonte_registrada_e_completa`, `source_for_id("li-123")`, `enabled_sources`.
5. `.gitignore`: `data/linkedin_*`, `data/linkedin/`, `data/dry_run_seen.json` (já existe).
6. Testes `tests/test_linkedin_source.py` (fixture `api` ganha `linkedin` = instância
   registrada, e `patch_search` / `patch_ai`): busca → 1 aprovada, 1 filtrada, 1 nota baixa,
   1 duplicada (já no store), 1 republicada (mesma empresa+título, outro id); nenhuma IA para
   duplicadas; Telegram fora não registra; intervalo não vencido não busca; bloqueio aumenta o
   backoff; erro do JobSpy não levanta; `start` com perfil ausente retorna False; snapshot da
   mensagem de aprovação (`linkedin_aprovacao.json`, criado com `UPDATE_SNAPSHOTS=1`) e da
   versão sem avaliação; descrição com `<script>` escapada.

## Tarefa 7 — Candidatura depois da aprovação

1. `bot/sources/linkedin/answers.py`: `ANSWERS_PATH = data/linkedin_answers.json`
   (`{normalized_label: {"label", "answer", "updated_at"}}`), `APPLY_PATH =
   data/linkedin_apply.json` (`{job_id: {"status": "queued"|"waiting_answers"|"ready",
   "rounds": int, "resume_path", "application_url", "questions": [{"qid", "label",
   "options": [str], "required": bool, "message_id": int|None, "answer": str|None}]}}`).
   `normalize_label` (minúsculas, sem acento/pontuação/asterisco, espaços colapsados).
2. `bot/sources/linkedin/apply_form.py` (sem IA):
   - Puro e testável: `FIELD_RULES` (pt+en) mapeando rótulo/nome/autocomplete → fato do
     perfil (`first_name`, `last_name`, `full_name`, `email`, `phone`, `linkedin`, `city`,
     `website`, `current_title`, `current_company`); `classify_field(field) -> str | None`;
     `plan(fields, facts, answers) -> (fills, questions, blockers)`: arquivo de currículo/CV/
     resume → currículo; outro upload obrigatório → bloqueio; fato conhecido → preenche;
     resposta salva com rótulo igual → preenche (select/radio só se a resposta casar com uma
     opção); obrigatório desconhecido → pergunta (com as opções); opcional desconhecido → pula.
   - Playwright (fino, testado com página falsa): `JS_EXTRACT` (um `page.evaluate` que marca
     cada campo visível com `data-jmb-idx` e devolve tag/type/name/id/rótulo
     (`label[for]`, `aria-label`, `aria-labelledby`, `placeholder`, `label` ancestral)/required/
     opções (select e grupos de radio por `name`)/autocomplete); `detect_blockers(page)`
     (iframes ou elementos de reCAPTCHA, hCaptcha, Turnstile/`challenges.cloudflare.com`,
     `.g-recaptcha`, `.h-captcha`, `.cf-turnstile`; `input[type=password]` visível);
     `open_form(page)` (se não houver campos, clica UMA vez num botão/link "Apply",
     "Apply now", "Candidatar-se", "Candidate-se", "Inscrever-se" e espera carregar);
     `fill(page, fills)`; `submit(page)` (botão submit do formulário ou texto "Submit",
     "Submit application", "Enviar", "Enviar candidatura", "Candidatar"); páginas com
     "Next"/"Próximo"/"Continuar" até 5 passos.
   - `run_application(browser, url, resume_path, facts, answers, dry_run=False) -> Outcome`
     (`status`: `applied` | `submitted_unconfirmed` | `needs_answers` | `blocked` | `failed`,
     `detail`, `questions`): contexto novo (sem cookies), `goto` com timeout 45 s, nunca
     confirma diálogos de terceiros, fecha o contexto no `finally`. Sucesso só com texto de
     confirmação visível após o envio (`SUCCESS_PATTERNS` pt/en); mensagem de erro de
     validação → `failed`; nenhum dos dois → `submitted_unconfirmed`. `dry_run=True` preenche e
     nunca clica em enviar.
3. Em `LinkedInSource`:
   - `deliver(entry)`: (a) `profile.load_profile` + `resume.build_resume` (falha → `(False,
     motivo)`); (b) `easy_apply` não verdadeiro → `client.fetch_application_url`; (c) escolhe o
     canal (spec RF9) e grava `entry["proposal"]["channel"]` e o caminho do currículo;
     (d) manual → `views.send_manual_application` (documento `.docx` via
     `telegram_api.send_document` + mensagem com link e botão "✅ Já me candidatei"
     `lidone:<id>`), registro `manual_pending`; e-mail → `email_sender.send` com o anexo;
     formulário → `answers` fila `queued`, registro `applying`. Retorna `(True, detalhe)`.
   - `delivered_outcome`: `manual` / `queued` / `sent` (e-mail).
   - `on_delivered`: registra o status final; falha → `views.notify_failure` com
     "🔄 Tentar de novo".
   - `tick(config)`: se houver browser e item `queued`/`ready`, processa UM por tick com
     `apply_form.run_application`: `applied`/`submitted_unconfirmed` → registro + mensagem de
     resultado; `needs_answers` → `views.ask_question` por pergunta (botões `liqa:<id>:<q>:<o>`
     para opções; `force_reply` para texto livre, guardando `message_id`), estado
     `waiting_answers`, `rounds+1` (após 3 rodadas → manual); `blocked`/`failed` → manual
     (`views.send_manual_application` com o motivo) e registro `manual_pending`.
   - `callback_routes()`: `lidone` (1) → `applied_manually` + edita teclado
     ("✅ Candidatura registrada"); `liqa` (3) → grava resposta (opção) em `answers`;
     `limanual` (1) → desiste do automático e manda o manual.
   - `handle_reply(message, config)`: só do `TELEGRAM_CHAT_ID`; reply a uma pergunta
     (`message_id` em `linkedin_apply.json`) grava a resposta; todas respondidas → `ready`.
   - Testes `tests/test_linkedin_apply.py`: `plan` (cada regra), `detect_blockers` com página
     falsa, `run_application` com página/contexto falsos (sucesso, sem confirmação, captcha,
     senha, needs_answers, dry_run não clica), deliver por canal (manual com Easy Apply, manual
     sem `applyUrl`, e-mail, formulário), rótulos finais, `lidone`, pergunta por botão e por
     reply → `ready` → tick candidata, 3 rodadas → manual, `already_delivered` impede reenvio,
     retry após falha.

## Tarefa 7b — Pretensão salarial CLT/PJ (spec RF13)

1. `bot/profile.py`: `parse_money(raw) -> float | None` e `salary_expectations(env=os.environ)`
   lendo `SALARY_EXPECTATION_CLT` / `SALARY_EXPECTATION_PJ`; `format_brl(value) -> "R$ 15.000,00"`.
   `LinkedInSource.start` loga warning (sem o valor) se alguma estiver inválida.
2. `apply_form.py`: regra `salary_expectation` em `FIELD_RULES`; `contract_regime(job,
   label) -> "clt" | "pj" | None` (ordem: rótulo, depois vaga); no `plan`, recebe `job` e
   `salaries` e resolve conforme RF13 (texto livre ambíguo → os dois valores; numérico/select
   ambíguo ou valor ausente → pergunta). `plan` passa a receber `job` (ajuste as chamadas).
3. `ai_writer.evaluate_job`: inclui a pretensão (quando houver) no prompt do usuário, fora do
   bloco `<job_posting>`.
4. `views.approval_text`: linha "Sua pretensão (CLT|PJ): R$ ..." quando a vaga tem salário e há
   pretensão do regime correspondente (sem regime claro, mostra as duas informadas).
5. `tests/conftest.py`: incluir `"SALARY_"` nos prefixos de variáveis apagadas no fixture
   `isolated`.
6. Testes `tests/test_salary_expectation.py`: parse (formatos BR, vazio, inválido), regime
   pelo rótulo e pela vaga, texto ambíguo com os dois valores, numérico ambíguo vira
   pergunta, select com faixas, valor ausente vira pergunta, linha da aprovação, prompt da
   avaliação contém a pretensão e ela nunca aparece no `.docx`.

## Tarefa 8 — dry_run genérico (`bot/dry_run.py`)

- `argparse`: `--once` (um ciclo e sai), `--no-resume`.
- Carrega `.env`/config igual a `main.py`; lista as fontes ativas; para cada uma com
  `supports_dry_run`, chama `simulate_cycle(config, seen, with_resume)`; as demais: log
  "sem modo simulação, pulada".
- `LinkedInSource.simulate_cycle`: mesma busca/dedupe/filtro/avaliação do `run_cycle`, mas
  dedupe contra `store` (somente leitura) + `seen`; mensagem `"[DRY RUN] " +
  approval_text(...)` **sem teclado**; com `with_resume`, gera o currículo da primeira vaga
  aprovada pelo filtro no ciclo e manda o `.docx` com legenda "[DRY RUN] currículo gerado —
  nada foi enviado". Nunca chama `queue_for_approval`, `store.register`, `deliver`,
  `email_sender` nem `apply_form`. Devolve o resumo (contagens).
- `seen` persistido em `data/dry_run_seen.json` (`SEEN_PATH`), só depois do ciclo.
- `notify_bot_status("started"/"stopped", simulated=True)`.
- Testes `tests/test_dry_run.py`: um ciclo com busca e IA falsas → Telegram recebe "[DRY RUN]"
  sem `reply_markup`, `linkedin_jobs.json` e `pending_approvals.json` não existem,
  `dry_run_seen.json` tem os ids, segundo ciclo não repete, `email_sender.send` e
  `apply_form.run_application` nunca chamados (patch que falha se chamado), `--once` sai.

## Tarefa 9 — Configuração, Docker e validação de execução

1. `config.example.yaml` reescrito: `ai`, `profile` (`linkedin_url`, `linkedin_export`,
   `contact`), `linkedin` (`enabled`, `search`, `monitoring`, `filters`, `evaluation`,
   `max_per_cycle`, `application` {`auto_apply`, `apply_by_email`, `email_texto`}), `resume`
   (`tailor: true`), `email_manual` (`texto`, `anexo`, `copia_para_mim`). Comentários em pt-BR.
   Nenhuma chave do 99Freelas/Workana/GitHub/APinfo.
2. `docker-compose.yml`: `container_name: job-monitor-bot` (o resto igual; volumes já
   preservam `data/`). `Dockerfile` sem mudança (a não ser que o build mostre necessidade).
3. Validações (registre a saída real na entrega; se o comando não existir no ambiente,
   registre "não executado" e o motivo — não invente):
   - `python -m pytest` completo;
   - `python bot/main.py` não é executado (precisa de Telegram real); em vez disso o teste de
     import + `tests/test_main_boot.py` (novo): `main.main()` com `sync_playwright` falso,
     config com LinkedIn ligado e busca falsa, interrompido por `KeyboardInterrupt` no
     primeiro `time.sleep` → confirma que não abriu navegador com `auto_apply: false`, que
     notificou "Bot online" e "Bot parado";
   - `docker compose build` (se `docker` existir).

## Fora das tarefas do executor (feito por outras etapas)

- `.env.example`: etapa de documentação (Haiku) remove variáveis do 99Freelas/APinfo/
  Workana/GitHub, documenta as que ficam e acrescenta `SALARY_EXPECTATION_CLT` e
  `SALARY_EXPECTATION_PJ` (RF13).
- `README.md`, `CLAUDE.md`, `deploy/README.md`, `docs/guidelines/*` e
  `docs/application/version.md`: etapa de documentação (Haiku).
- Relatório técnico final (handoff §21): orquestrador.
