# Especificação — Busca em várias fontes: Gupy, Indeed e Glassdoor (além do LinkedIn)

Data: 2026-12-06 · Autor do planejamento: Claude (Opus) · Origem: pedido do usuário nesta
sessão, depois do merge da PR #1 (Job Monitor Bot com LinkedIn).

## 1. Objetivo

Hoje o bot só busca vagas no LinkedIn (JobSpy). O IP do usuário foi bloqueado (HTTP 429) na
interface pública de vagas do LinkedIn, e boa parte das vagas que o usuário procura está na
**Gupy**. O bot passa a buscar em **quatro fontes**, cada uma ligada/desligada no
`config.yaml`:

| Fonte | Cliente | Prefixo de id | Tag no Telegram |
| ----- | ------- | ------------- | --------------- |
| LinkedIn (já existe) | JobSpy `site_name="linkedin"` | `li-` | `<b>[LinkedIn]</b>` |
| Indeed | JobSpy `site_name="indeed"`, `country_indeed` | `in-` | `<b>[Indeed]</b>` |
| Glassdoor | JobSpy `site_name="glassdoor"`, `country_indeed` | `gd-` | `<b>[Glassdoor]</b>` |
| Gupy | cliente próprio (página pública `portal.gupy.io/job-search`) | `gp-` | `<b>[Gupy]</b>` |

Todas reaproveitam o que já existe: filtros, avaliação por IA, currículo por vaga, portão de
aprovação no Telegram, registro/deduplicação, backoff por bloqueio e dry run.

## 2. Decisões (vinculantes)

| # | Decisão |
| - | ------- |
| M1 | Gupy é uma **fonte própria do bot** (`bot/sources/gupy/`), sem PR no JobSpy (decisão do usuário). |
| M2 | **Candidatura na Gupy é sempre manual**: currículo + link + "✅ Já me candidatei". A Gupy exige login na conta do candidato (regra do projeto: login/conta → manual; nunca automatizar a conta do usuário). |
| M3 | **Indeed**: vaga com link de candidatura externo (`job_url_direct` não nulo — o JobSpy só preenche quando o link não é do Indeed) segue o mesmo fluxo do LinkedIn para link externo (formulário automático se `application.auto_apply`, senão manual). Sem link externo ("Candidatura simplificada"/Indeed Apply) → **manual**, como o Easy Apply. |
| M4 | **Glassdoor**: sempre **manual** nesta versão (o JobSpy 1.5.0 não devolve link externo do Glassdoor). |
| M5 | A mesma vaga publicada em mais de uma fonte é avisada **uma vez só**: deduplicação entre fontes pela impressão `empresa+título` (a mesma `fingerprint` do LinkedIn) antes de chamar a IA. |
| M6 | **Bloqueio é por fonte**: cada fonte tem seu próprio `last_search`/`blocked_streak`; o LinkedIn bloqueado não atrasa as outras. Nunca proxy, troca de IP/User-Agent ou qualquer evasão. |
| M7 | Executor: **Codex** (modelo padrão configurado), escolhido pelo usuário na aprovação do plano (2026-12-06), no lugar do OpenCode. |

## 3. Fora de escopo

- Paginação da Gupy além da primeira página (ver RF-G3) e qualquer API não pública da Gupy.
- Login em qualquer site, cookies, candidatura automática na Gupy/Glassdoor/Indeed Apply.
- Google Jobs, Catho, Vagas.com, InfoJobs e outras fontes.
- Mudar o comportamento do LinkedIn (só refatoração sem mudança visível — snapshots do
  LinkedIn não mudam).
- Deploy (`deploy/*`, workflow).

## 4. Fatos verificados (2026-12-06)

**JobSpy 1.5.0 (instalado no venv):**
- `Site`: `linkedin, indeed, zip_recruiter, glassdoor, google, bayt, naukri, bdjobs, hellowork, seek`.
- Indeed: `country_indeed="brazil"` (código `BR`); devolve `description` completa, `job_type`,
  `is_remote`, salário (`min_amount`/`max_amount`/`interval`/`currency`) quando há;
  `job_url_direct` = link externo só quando **não** é `*.indeed.com`; filtro `easy_apply`
  (`indeedApplyScope`) e `hours_old` existem.
- Glassdoor: domínio `www.glassdoor.com.br` para `brazil`; o local é resolvido por autocomplete
  (local não encontrado → erro da busca, não exceção); `fetch_description=True` busca a
  descrição; salário pode vir com `salary_source="estimated"`; `is_remote` pelo
  `WORK_FROM_HOME`; sem `job_url_direct`.
- Erros do JobSpy vêm em `df.attrs["errors"]` (mesmo padrão já tratado no LinkedIn).

**Gupy (sem login, uma requisição):**
- `GET https://portal.gupy.io/job-search/term=<termo>` → HTML do Next.js com
  `<script id="__NEXT_DATA__">`; as vagas ficam em `props.pageProps.initialJobList.data` e a
  paginação em `...initialJobList.pagination` (`total`, `limit=12`, `offset`).
- Campos por vaga: `id`, `name`, `careerPageName`, `careerPageUrl`, `description`
  (~2.400 caracteres na amostra), `city`, `state`, `workplaceType` (`remote`/`hybrid`/
  `on-site`), `type` (`vacancy_type_effective`, `vacancy_legal_entity`,
  `vacancy_type_talent_pool`, ...), `publishedDate`, `applicationDeadline`, `jobUrl`
  (`https://<empresa>.gupy.io/job/<token>`), `badges`, `disabilities`.
- `&offset=12` na URL **não** pagina (a página devolve `offset: 0`); `total` chega a 100.
- Amostra recortada salva em `tests/fixtures/gupy_search.html` (4 vagas, descrições
  truncadas em 600 caracteres) para os testes.

## 5. Requisitos funcionais

### RF1 — Núcleo comum das fontes de vagas (refatoração)

O código de `bot/sources/linkedin/` que não é específico do LinkedIn passa para um pacote
comum `bot/sources/jobboard/`:
- `source.py`: `JobBoardSource(JobSource)` com `run_cycle`, `simulate_cycle`,
  `render_approval`, `deliver`, `tick`, retry, perguntas, `already_delivered` etc., hoje em
  `LinkedInSource`. Cada fonte concreta é uma subclasse fina que define: `name`, `tag`,
  `id_prefix`, prefixo de callback, nome da seção do `config.yaml`, o arquivo de registro,
  como buscar (`search(settings) -> SearchResult`) e o canal de candidatura
  (`application_channel(job, config) -> "external_form" | "email" | "manual"`).
- `store.py`: o registro por vaga parametrizado pelo nome da fonte
  (`data/<fonte>_jobs.json`, `data/<fonte>_state.json`). O LinkedIn **mantém**
  `data/linkedin_jobs.json` e `data/linkedin_state.json`.
- `jobspy_client.py`: `build_settings`, `build_queries`, `search`, `normalize_row`,
  `detect_workplace` parametrizados por `site_name` (o que hoje está em
  `linkedin/client.py`). `fetch_application_url` e a checagem de host público continuam
  disponíveis (usados pelo LinkedIn).
- `views.py`: os textos recebem a `tag` da fonte; **o texto do LinkedIn não muda** (os
  snapshots existentes do LinkedIn não podem mudar).
- A fila de candidatura continua **por fonte** (`data/<fonte>_apply.json`;
  `linkedin_apply.json` mantido). A base de respostas reaproveitadas é **compartilhada**
  por todas as fontes e continua em `data/linkedin_answers.json` (nome mantido para não
  migrar dado; documentar).
- Callbacks: cada fonte tem os seus prefixos (`lidone/liqa/limanual` do LinkedIn mantidos;
  `indone/inqa/inmanual`, `gddone/gdqa/gdmanual`, `gpdone/gpqa/gpmanual`), sem colidir com
  `approve/reject/editf/retry`. Ids nunca com `:`; `callback_data` ≤ 64 bytes.
- `bot/sources/linkedin/` continua existindo como a fonte LinkedIn (subclasse) — imports e
  testes atuais seguem funcionando ou são ajustados sem perder cobertura.
- Nada em `main.py`, `telegram_dispatcher.py` ou `notifier.py` muda por causa das novas
  fontes (regra do `CLAUDE.md`). Ajuste em `base.py` só se for genérico.

### RF2 — Deduplicação entre fontes

Antes de filtrar/avaliar, a vaga é descartada se `fingerprint(empresa, título)` já estiver
em qualquer registro de fonte de vagas dentro de `dedupe_republished_days` da fonte atual.
O motivo do descarte cita a outra fonte (ex.: `duplicate:linkedin`). A lista de fontes vem
do próprio registro (`ALL_SOURCES`) ou de uma lista do pacote `jobboard` — nunca de um `if`
por fonte no núcleo. Dentro da mesma rodada, a primeira fonte a ver a vaga fica com ela.

### RF3 — Indeed

- Seção `indeed:` no `config.yaml` com o mesmo formato da `linkedin:` (`enabled`, `search`
  com `keywords`, `locations`, `results_wanted`, `hours_old`, `country`, `detect_easy_apply`,
  `distance`; `monitoring`; `filters`; `evaluation`; `max_per_cycle`; `application`).
  `enabled: false` no exemplo.
- Busca via JobSpy `site_name="indeed"`, `country_indeed=<country>`, descrição incluída.
  `detect_easy_apply` faz a passada extra com `easy_apply=True` (como no LinkedIn) só para
  marcar "Candidatura simplificada".
- `workplace_type`: `remote` quando `is_remote` é verdadeiro, senão `detect_workplace` pelo
  texto (nunca inferir presencial). `employment_type` pelo `job_type` do JobSpy.
- Canal (M3): `job_url_direct` externo e público → mesmo fluxo de link externo do LinkedIn
  (formulário automático se `auto_apply`; senão manual com o link externo); sem link
  externo → manual com o link do Indeed; `apply_by_email` igual ao LinkedIn.

### RF4 — Glassdoor

- Seção `glassdoor:` igual à do Indeed (`enabled: false` no exemplo).
- JobSpy `site_name="glassdoor"`, `country_indeed=<country>`, `fetch_description=True`.
  Sem passada de Easy Apply.
- Salário com `salary_source == "estimated"`: **não** é usado no filtro `min_salary` e
  aparece na mensagem como "estimativa do Glassdoor".
- Local não encontrado pelo Glassdoor → erro da busca registrado, sem derrubar o ciclo;
  aparece no resumo do dry run.
- Canal (M4): sempre manual.

### RF5 — Gupy

- **RF-G1 Configuração:** seção `gupy:` com `enabled` (false no exemplo), `search.keywords`
  (lista de termos), `search.include_talent_pool` (default `false`), `monitoring`
  (`interval_minutes`, `dedupe_republished_days`), `filters` (os mesmos do LinkedIn, mais
  `locations`: lista de cidades/estados aceitos — comparação sem acento e sem caixa contra
  `city`/`state`; vaga `remote` sempre passa; lista vazia = não filtra), `evaluation`,
  `max_per_cycle`.
- **RF-G2 Cliente** (`bot/sources/gupy/client.py`): uma requisição por termo
  (`https://portal.gupy.io/job-search/term=<termo url-encoded>`), `requests` com timeout,
  User-Agent padrão do `requests` (sem disfarçar de navegador). Lê o `__NEXT_DATA__`, pega
  `initialJobList.data`. HTML sem `__NEXT_DATA__` ou JSON fora do formato → erro de parsing
  registrado (não exceção) e aviso no log (WARNING → Telegram pelo notifier). 403/429 →
  `blocked` (para a busca da Gupy na hora; backoff igual ao LinkedIn).
- **RF-G3 Paginação:** só a primeira página por termo (até 12 vagas). Limitação documentada
  no README; mais vagas = mais termos.
- **RF-G4 Normalização** para o mesmo dicionário de vaga do LinkedIn: `id = "gp-<id>"`,
  `title = name`, `company = careerPageName`, `location = "city, state"` (o que houver),
  `job_url = jobUrl` (URL normalizada; host precisa terminar em `.gupy.io`, senão descarta),
  `description` (texto; HTML removido se vier), `published_at` = data de `publishedDate`,
  `workplace_type`: `remote`→`remote`, `hybrid`→`hybrid`, `on-site`→`onsite`,
  `employment_type`: `vacancy_type_effective`→`clt`, `vacancy_legal_entity`→`pj`,
  `vacancy_type_internship`→`internship`, `vacancy_type_talent_pool`→`talent_pool`,
  outros → o valor sem o prefixo `vacancy_type_`/`vacancy_`. `application_deadline` guardado.
  Vaga de banco de talentos descartada se `include_talent_pool` for falso. Vaga com
  `applicationDeadline` no passado descartada.
- **RF-G5 Mensagem:** mesma ficha das outras fontes com tag `[Gupy]`; mostra regime
  (CLT/PJ) quando vem do `type`, e a pretensão do regime certo (RF13 da spec do LinkedIn).
- **RF-G6 Candidatura** (M2): sempre manual — currículo `.docx` + link + "✅ Já me
  candidatei" (mesma mensagem do Easy Apply, com a tag da Gupy).
- `contract_regime` passa a reconhecer `employment_type` `clt`/`pj` vindo da Gupy (hoje
  reconhece palavras e `contract`).

### RF6 — Filtros

- `workplace_types` aceita também `onsite` (só a Gupy informa presencial; nas outras fontes o
  modelo presencial continua desconhecido).
- `min_salary` ignora salário estimado (RF4).
- Nenhuma outra mudança de semântica.

### RF7 — Dry run

`simulate_cycle` funciona para as quatro fontes (é da classe comum). Cada fonte manda seu
próprio resumo/aviso de bloqueio com a sua tag. O dry run não grava nos registros reais.

### RF8 — Configuração e documentação

- `config.example.yaml` ganha as seções `indeed`, `glassdoor` e `gupy` (desligadas),
  comentadas em pt-BR.
- `.gitignore`: `data/indeed_*.json`, `data/glassdoor_*.json`, `data/gupy_*.json`.
- `tests/conftest.py`: os arquivos novos de `data/` isolados (`_data_paths`).
- README e CLAUDE.md (etapa de documentação): fontes, canais por fonte, limitações (Gupy só
  1ª página; Glassdoor sempre manual; salário estimado), nomes dos arquivos de `data/`.
- Versão: **1.1.0** (funcionalidade nova, compatível).

## 6. Requisitos não funcionais

- Python 3.10; código novo em inglês; Telegram em pt-BR; textos externos escapados (`esc`).
- Testes sem rede (JobSpy e `requests` substituídos por fakes; Gupy pelo fixture HTML).
- Snapshots do LinkedIn **inalterados**; snapshots novos para as mensagens com as tags novas.
- Conteúdo de vaga continua não confiável (`<job_posting>`); IA só devolve JSON validado.
- Nenhum dado histórico em `data/` é apagado ou renomeado.

## 7. Critérios de aceite

1. Com só `linkedin.enabled: true`, o comportamento e as mensagens são os de hoje (suíte e
   snapshots do LinkedIn passam sem regravar).
2. Com as quatro fontes ligadas, um ciclo chama a busca de cada fonte, e uma vaga com a mesma
   empresa+título em duas fontes gera uma única avaliação de IA e uma única mensagem.
3. LinkedIn bloqueado (429) não impede Indeed/Glassdoor/Gupy de buscar no mesmo ciclo; cada
   fonte tem seu backoff.
4. Gupy: o fixture produz vagas normalizadas corretas (id, empresa, local, modelo, regime);
   talent pool e prazo vencido descartados; aprovar uma vaga Gupy manda currículo + link,
   nunca abre navegador.
5. Indeed com `job_url_direct` externo + `auto_apply` entra na fila de formulário; sem link
   externo vai pro manual. Glassdoor sempre manual.
6. Salário estimado do Glassdoor não reprova no `min_salary` e aparece como estimativa.
7. Dry run com as quatro fontes manda um resumo por fonte, com a tag certa.
8. Suíte completa sem falhas (`python -m pytest`).
