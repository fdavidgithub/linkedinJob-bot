# Plano — Busca em várias fontes (Gupy, Indeed, Glassdoor)

Spec: `docs/specs/2026-12-06-multi-source-job-search.md`
Handoff: `docs/handoffs/2026-12-06-multi-source-job-search.md`

Regras gerais para todas as tarefas:
- TDD (`docs/guidelines/testing.md`), estrutura plana de `tests/`, sem rede.
- Um commit por tarefa (mensagem convencional, sem trailer).
- Rodar a suíte inteira ao fim de cada tarefa: `/home/fdavid/python_environments/linkedinJob-bot/bin/python -m pytest`.
- **Snapshots existentes não podem mudar.** `UPDATE_SNAPSHOTS=1` só para snapshots novos
  (confira com `git status tests/snapshots` que nenhum arquivo existente foi alterado).
- Código novo em inglês; textos do Telegram em pt-BR; Python 3.10.

## Tarefa 1 — Extrair o núcleo comum para `bot/sources/jobboard/` (sem mudar comportamento)

Spec RF1. Refatoração pura: ao fim, a suíte passa sem mudar asserções de comportamento.

1. Criar `bot/sources/jobboard/` (`__init__.py` vazio) com:
   - `jobspy_client.py`: o conteúdo genérico de `linkedin/client.py` (`ConfigError`,
     `SearchSettings` + campo `site_name`, `build_settings(config, section, site_name)`,
     `build_queries`, `search`, `normalize_row(row, now, id_prefix)`, `detect_workplace`,
     `normalize_url`, `_public_host`, `fetch_application_url`, `SearchResult`).
     `normalize_row` usa `is_remote` verdadeiro → `remote` antes de `detect_workplace`
     (no LinkedIn o JobSpy não preenche, então não muda nada lá).
   - `store.py`: `JobStore(name)` com os métodos de hoje (`get`, `register`, `update_status`,
     `by_status`, `duplicate_reason`, `last_search`, `set_last_search`, `fingerprint`
     como função de módulo), arquivos `data/<name>_jobs.json` e `data/<name>_state.json`,
     escrita atômica + `RLock` por arquivo.
   - `answers.py`: base de respostas compartilhada (arquivo `data/linkedin_answers.json`,
     nome mantido) e `ApplyQueue(name)` com `data/<name>_apply.json`.
   - `views.py`: as funções de `linkedin/views.py` recebendo `tag` (e prefixos de callback).
   - `source.py`: `JobBoardSource(JobSource)` com toda a lógica de `LinkedInSource`,
     parametrizada por atributos de classe: `name`, `tag`, `id_prefix`, `section`,
     `callback_prefix` (ex.: `"li"` → `lidone`/`liqa`/`limanual`), e métodos
     `search(settings)` e `application_channel(job, config)`.
2. `bot/sources/linkedin/`: `client.py`, `store.py`, `answers.py`, `views.py` viram finos
   (reexportam/instanciam o comum com os valores do LinkedIn) para os imports e
   monkeypatches atuais dos testes continuarem válidos; `source.py` vira
   `class LinkedInSource(JobBoardSource)`. `apply_form.py` fica onde está (é usado por
   qualquer fonte com link externo) ou vai para `jobboard/` com reexport no lugar antigo.
3. Se um teste precisar mudar só por causa do lugar das funções, ajuste o fixture `api` do
   `conftest.py` (único ponto que sabe onde cada função mora) em vez de espalhar caminhos.
4. Critério: suíte inteira passa; nenhum snapshot alterado; `git diff --stat tests/` só
   mostra ajustes de import/fixture.

## Tarefa 2 — Deduplicação entre fontes

Spec RF2.

1. Teste primeiro: vaga com mesma empresa+título registrada em `linkedin_jobs.json` é
   descartada na fonte Indeed fictícia com motivo `duplicate:linkedin`, sem chamar a IA
   (IA fake conta chamadas). Vaga antiga (fora de `dedupe_republished_days`) não é descartada.
2. Implementar em `jobboard/store.py` uma consulta às impressões de todas as fontes de vagas
   registradas (lista obtida do registro de fontes: as instâncias de `JobBoardSource` em
   `ALL_SOURCES`, import tardio para não criar ciclo), chamada no `run_cycle` e no
   `simulate_cycle` antes do filtro.
3. Mesma rodada: o registro da vaga (`pending_approval`, `filtered`, `low_score`...) já
   acontece antes da próxima fonte rodar, então a segunda fonte a vê como duplicata. Teste
   com duas fontes fictícias na mesma varredura.

## Tarefa 3 — Fonte Indeed

Spec RF3.

1. `bot/sources/indeed/` (`__init__.py`, `source.py`): `IndeedSource(JobBoardSource)` com
   `name="indeed"`, `tag="<b>[Indeed]</b>"`, `id_prefix="in-"`, `section="indeed"`,
   `callback_prefix="in"`. `search` usa `jobspy_client.search` com `site_name="indeed"` e
   `country_indeed` do config (default `brazil`).
2. Atenção ao id: o JobSpy do Indeed já devolve `id="in-<key>"`; normalizar sem duplicar o
   prefixo (mesma lógica do `removeprefix("li-")`).
3. `application_channel`: `job_url_direct` presente e host público (`_public_host`) →
   mesmo canal de link externo do LinkedIn; senão manual. `apply_by_email` igual.
4. Registrar em `ALL_SOURCES` (`bot/sources/registry.py`).
5. Testes (fake `scrape`): normalização (remoto pelo `is_remote`, `employment_type`,
   salário), passada de Easy Apply marcando `easy_apply`, canal externo vs manual,
   bloqueio 429 → backoff próprio, snapshot da mensagem de aprovação `[Indeed]`.
6. `config.example.yaml`: seção `indeed` (desligada) comentada em pt-BR. `.gitignore` e
   `conftest._data_paths` com `data/indeed_*.json`.

## Tarefa 4 — Fonte Glassdoor

Spec RF4.

1. `bot/sources/glassdoor/`: `GlassdoorSource(JobBoardSource)` (`gd-`, tag `[Glassdoor]`,
   `callback_prefix="gd"`), `site_name="glassdoor"`, `fetch_description=True`, sem passada
   de Easy Apply. `application_channel` → sempre manual.
2. `normalize_row` guarda `salary_estimated = (salary_source == "estimated")`.
3. `filter.py`: `min_salary` não reprova vaga com `salary_estimated` (teste).
4. `views`: salário estimado aparece como "(estimativa do Glassdoor)" — snapshot novo.
5. Local não encontrado (erro em `df.attrs["errors"]`) → erro registrado, ciclo segue, sem
   `blocked` (teste).
6. Registro em `ALL_SOURCES`, `config.example.yaml`, `.gitignore`, `conftest`.

## Tarefa 5 — Fonte Gupy

Spec RF5.

1. `bot/sources/gupy/client.py`:
   - `build_settings(config)` (valida `keywords` não vazia, `include_talent_pool` bool,
     `monitoring`, `max_per_cycle`; `ConfigError`).
   - `search(settings, http_get=requests.get) -> SearchResult`: uma requisição por termo
     (`https://portal.gupy.io/job-search/term=<quote(termo)>`, timeout 30 s, User-Agent
     padrão do `requests`); 403/429 → `blocked` e para; outro status/erro de rede → erro
     registrado e segue para o próximo termo (sem retry com espera longa; no máximo 1
     nova tentativa com 15 s).
   - `parse_page(html) -> list[dict]`: extrai o `__NEXT_DATA__` com regex ancorada no
     `id="__NEXT_DATA__"`, `json.loads`, `props.pageProps.initialJobList.data`. Formato
     inesperado → `[]` + erro registrado.
   - `normalize_job(raw, now) -> dict | None` conforme RF-G4 (id `gp-<id>`, host de
     `jobUrl` terminando em `.gupy.io`, remoção de HTML da descrição se houver,
     mapeamentos de `workplaceType` e `type`, `published_at`, `application_deadline`).
2. `bot/sources/gupy/source.py`: `GupySource(JobBoardSource)` (`gp-`, `[Gupy]`,
   `callback_prefix="gp"`, `section="gupy"`), `application_channel` → sempre manual;
   descarta talent pool (se `include_talent_pool` falso) e prazo vencido antes do filtro.
3. `filter.py`: `locations` (só usado pela Gupy, mas genérico: compara sem acento/caixa com
   o campo `location`; `remote` sempre passa; vazio = não filtra) e `workplace_types`
   aceitando `onsite`.
4. `apply_form.contract_regime`: `employment_type` `clt`/`pj` reconhecido (teste).
5. Testes com `tests/fixtures/gupy_search.html` (já no repositório): parsing das 4 vagas,
   normalização (CLT/PJ, remote/hybrid/onsite), HTML sem `__NEXT_DATA__`, JSON quebrado,
   429 → blocked, talent pool, prazo vencido, host fora de `gupy.io`, aprovação → mensagem
   manual com currículo e link (snapshot `[Gupy]`), nunca `needs_browser`.
6. Registro em `ALL_SOURCES`, `config.example.yaml` (seção `gupy` desligada, comentada),
   `.gitignore`, `conftest`.

## Tarefa 6 — Dry run, fontes juntas e validação

Spec RF7 e critérios de aceite 1–3 e 7.

1. Teste de ponta a ponta com as quatro fontes ligadas (buscas fake): uma rodada do
   `main` (via as funções de ciclo já testadas em `test_main_boot`/`test_sources_registry`)
   e uma do dry run; LinkedIn bloqueado não impede as outras; vaga repetida entre fontes
   gera uma avaliação e uma mensagem; um resumo de dry run por fonte com a tag certa.
2. Atualizar o teste que garante que toda fonte registrada é completa
   (`tests/test_sources_registry.py`) e o de prefixos de callback únicos.
3. `python -c "import yaml; yaml.safe_load(open('config.example.yaml'))"` e
   `build_settings` de cada fonte com o `config.example.yaml` (com as fontes ligadas num
   dict em memória) sem erro.
4. Suíte inteira.

## Fora das tarefas do executor (outras etapas)

- README, CLAUDE.md, `docs/guidelines/*` e versão 1.1.0 (`docs/application/version.md`) —
  etapa de documentação (Haiku).
- Teste ao vivo de cada fonte (dry run real) — feito com o usuário depois do merge.
