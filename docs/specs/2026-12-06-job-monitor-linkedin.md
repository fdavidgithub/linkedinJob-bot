# Especificação — Job Monitor Bot (LinkedIn via JobSpy + currículo por vaga)

Data: 2026-12-06 · Autor do planejamento: Claude (Opus) · Origem: handoff técnico
"Migração do 99freelas-bot para Job Monitor Bot" + decisões do usuário nesta sessão.

## 1. Objetivo

Transformar o `99freelas-bot` num monitor de vagas de emprego (`job-monitor-bot`) que:

1. pesquisa vagas do **LinkedIn** periodicamente com a biblioteca **JobSpy**;
2. deduplica, filtra e avalia cada vaga contra o perfil do candidato com a IA já existente;
3. manda a vaga pro **Telegram** com o portão de aprovação já existente;
4. ao aprovar, **gera um currículo alinhado à descrição da vaga**, usando o **export de dados
   do LinkedIn** do usuário como fonte de verdade, e encaminha a candidatura pelo canal
   adequado (ver §6);
5. roda 24/7 em Docker/VPS, com `main.py` (produção) e `dry_run.py` (validação).

## 2. Decisões do usuário (vinculantes)

| # | Decisão |
| - | ------- |
| D1 | Remover **99Freelas, Workana, GitHub e APinfo**. Manter o núcleo e a "fonte" `email_manual`. |
| D2 | Vaga **Easy Apply**: o bot NÃO automatiza o Easy Apply (risco de banimento da conta). Manda pelo Telegram o currículo gerado + link; o usuário aplica manualmente. |
| D3 | Vaga **não Easy Apply**, depois de aprovada: o bot tenta se candidatar sozinho no formulário externo da empresa; **o que não souber, pergunta pelo Telegram** e tenta de novo com a resposta. |
| D4 | Fonte de verdade do perfil: **export de dados do LinkedIn** ("Obter uma cópia dos seus dados": pasta ou `.zip` com `Profile.csv`, `Positions.csv`, `Skills.csv`...) + URL do perfil parametrizada. |
| D5 | Trabalhar direto na branch atual `fdavidgithub/develop` (worktree do Orca). |
| D6 | Orquestração pela tabela "Distribuição de Papéis entre Modelos" do `AGENTS.md` (skill `orca-pipeline`). Executor: **Codex** (modelo padrão configurado, `gpt-6.1-terra`) no lugar do OpenCode, que está sem limite (decisão do usuário, 2026-12-06). |
| D7 | **Pretensão salarial CLT e PJ parametrizada no `.env`** (`SALARY_EXPECTATION_CLT`, `SALARY_EXPECTATION_PJ`) — pergunta frequente nos formulários. Ver RF13. |

## 3. Fora de escopo

- Automação do Easy Apply do LinkedIn, login automatizado no LinkedIn, raspagem de perfil logado.
- Contorno de CAPTCHA, MFA, Cloudflare/Turnstile ou qualquer bloqueio (nunca).
- Criação de conta em ATS (Workday etc.): formulário que exige conta/senha vira candidatura manual.
- Banco de dados, filas, agendadores ou serviços novos (persistência continua em JSON atômico em `data/`).
- Geração de PDF (o currículo sai em `.docx` — `python-docx` já é dependência; PDF exigiria lib nova).
- Carta de apresentação gerada por IA.

## 4. Fatos técnicos verificados (JobSpy)

Lidos no código do pacote `python-jobspy==1.5.0` (última versão no PyPI, publicada em
2026-11-20; licença MIT; `Requires-Python >=3.10`; deps: pandas, pydantic, curl_cffi,
markdownify, beautifulsoup4, requests):

- `scrape_jobs(site_name, search_term, location, distance, is_remote, job_type, easy_apply,
  results_wanted, country_indeed, proxies, description_format, fetch_description,
  linkedin_company_ids, offset, hours_old, enforce_annual_salary, verbose, user_agent)`
  → `pandas.DataFrame`. `linkedin_fetch_description` está **deprecated** (usar `fetch_description`).
- Argumento inválido → `ValueError`. Falhas de rede/bloqueio **não levantam exceção**: ficam em
  `df.attrs["errors"][site]` (ex: `"response status code 429 (blocked: use a proxy)"`) e
  `df.attrs["warnings"][site]`.
- No LinkedIn, `is_remote` e `job_type` **são ignorados** (warning "isn't supported"). Suportados:
  `search_term`, `location`, `distance`, `easy_apply` (`f_AL=true`), `linkedin_company_ids`,
  `hours_old`, `results_wanted`, `offset`, `fetch_description`.
- Colunas relevantes: `id` (`"li-<n>"`), `site`, `job_url` (`https://www.linkedin.com/jobs/view/<n>`),
  `job_url_direct` (**sempre vazio no LinkedIn em 1.5.0**), `title`, `company`, `company_url`,
  `location` (texto), `date_posted` (date), `job_type` (texto "fulltime, contract"), `interval`,
  `min_amount`, `max_amount`, `currency`, `is_remote` (heurística só em inglês), `job_level`
  (senioridade, minúsculas), `job_function`, `company_industry`, `emails` (texto "a@x, b@y"),
  `description` (markdown, só com `fetch_description=True`).
- O resultado **não diz** se a vaga é Easy Apply. Só o filtro de busca `easy_apply=True` garante.
- O DataFrame pode ter `NaN`/`None`/`pd.NA`/`NaT` em qualquer coluna opcional.

Consequências de design: modalidade (remoto/híbrido), tipo de contratação, senioridade e
salário são filtrados **localmente** (`bot/filter.py`); "Easy Apply" vem de uma busca extra com
`easy_apply=True` (só listagem, sem descrição) e, na aprovação, da página pública da vaga
(link de candidatura externa presente ⇒ não é Easy Apply).

## 5. Requisitos funcionais

### RF1 — Remoção das fontes (D1)
- Removidos: `bot/sources/freelas99/`, `bot/sources/workana/`, `bot/sources/github/`,
  `bot/sources/apinfo/`, `scraper.py`, `submitter.py`, `connections.py`, `messages.py`,
  `manual_queue.py`, `site_selectors.py`, `manual_login.py`, `report.py`, `storage.py`,
  `proposal.py`, `portfolio.py`, `portfolio_capture.py`, `portfolio_review.py`,
  `portfolio_context.py`, `attachments.py`, `utils.py`, e o que só eles usavam em `ai_writer.py`
  (texto/preço de proposta, triagem, portfólio, chat, `describe_file`) e em `filter.py`
  (anúncio de freelancer, fora da área). Testes e snapshots exclusivos deles saem junto.
- **Dados históricos nunca são apagados**: nenhum arquivo em `data/` é removido ou reescrito
  pelas fontes removidas. Entradas antigas em `data/pending_approvals.json` de fontes
  removidas (`"source"` ausente, `99freelas`, `github`, `workana`) ficam no arquivo,
  **nunca são entregues** e um clique nelas responde "fonte removida".

### RF2 — Fonte LinkedIn (JobSpy)
- Nova fonte `bot/sources/linkedin/` atrás da interface `JobSource` existente.
- Pesquisa: produto `keywords × locations`, com `results_wanted`, `hours_old`, `distance`,
  `easy_apply_only`, `company_ids`, `country` (vai em `country_indeed` — evita o "chute" de
  salário em USD), `fetch_description=True`, `description_format="markdown"`, `verbose=0`.
- Intervalo próprio `linkedin.monitoring.interval_minutes` (piso 15 min), checado dentro do
  `run_cycle` (o loop de `main.py` continua o mesmo); horário da última busca persistido.
- Tentativas limitadas com espera progressiva: até 3 tentativas por consulta quando houver
  exceção ou erro de bloqueio/HTTP em `attrs["errors"]` (esperas 30 s e 90 s, só fora de teste);
  depois disso a consulta é pulada e o erro registrado. Bloqueio (403/429) também adia a
  próxima busca (backoff dobrando até 8× o intervalo).
- Falha do LinkedIn nunca derruba as outras fontes (já garantido por `_CycleGuard`).
- **Não abre navegador para pesquisar.**

### RF3 — Normalização
Cada linha vira um dict (sem nenhum tipo do pandas/JobSpy fora do adaptador):

| campo | origem | regra |
| ----- | ------ | ----- |
| `id` | `id` | `"li-<external_id>"` (cabe no `callback_data`) |
| `external_id` | `id` | sem o prefixo `li-`; ausente → linha inválida |
| `source` | — | `"linkedin"` |
| `title`, `company`, `location`, `description` | idem | `str` sem espaços nas pontas ou `None` |
| `workplace_type` | título/local/descrição | `"remote"` / `"hybrid"` / `None` (heurística pt+en; **nunca** infere presencial) |
| `employment_type` | `job_type` | texto ou `None` |
| `seniority` | `job_level` | texto ou `None` |
| `salary_min`, `salary_max`, `currency`, `salary_interval` | idem | `float`/texto ou `None` |
| `published_at` | `date_posted` | ISO `YYYY-MM-DD` ou `None` (data inválida → `None`) |
| `discovered_at` | relógio | ISO UTC |
| `job_url` | `job_url` | URL normalizada (sem query/fragmento/barra final); ausente → inválida |
| `application_url` | — | `None` na busca; preenchido na aprovação (RF6) |
| `easy_apply` | busca extra | `True` / `None` (desconhecido) |
| `emails` | `emails` | lista (pode ser vazia) |
| `company_url`, `job_function`, `company_industry` | idem | texto ou `None` |

NaN/`pd.NA`/`NaT`/string vazia → `None`. Nada é inventado.

### RF4 — Deduplicação e persistência
- Registro próprio em `data/linkedin_jobs.json` (escrita atômica + lock, padrão do projeto).
- Duplicata quando: mesmo `id`; ou mesma `job_url` normalizada; ou mesma impressão
  `empresa+título` normalizados vista há menos de `dedupe_republished_days` (default 30) —
  vaga republicada. Duplicatas dentro da mesma busca também são descartadas.
- Vaga já registrada não é reavaliada (sem nova chamada de IA). Alteração de conteúdo de vaga
  já vista é ignorada (limitação documentada).

### RF5 — Filtros (reuso de `bot/filter.py`)
`filter.py` passa a filtrar vagas: idade máxima (h), palavras obrigatórias (`require_all`),
pelo menos uma de (`require_any`), palavras excluídas, empresas excluídas, `remote_only`
(com `accept_unknown_workplace`, default `true`), modalidades aceitas, tipos de contratação
aceitos, senioridades aceitas, salário mínimo (só quando a vaga informa e a moeda bate).
Retorna `(bool, motivo)`.

### RF6 — IA (provedores existentes: Anthropic e Gemini)
- Seção nova `ai: {provider, model}`; sem ela, usa `proposal.ia_provider/ia_model` (compatível).
- `evaluate_job(job, profile_text, config)` → `{"score": 0-100, "summary": str,
  "strengths": [str], "gaps": [str]}` validado (tipos, faixa, tamanhos). Falha → `None` (a vaga
  segue sem nota, marcada "avaliação indisponível"). Nota abaixo de `evaluation.min_score`
  → registrada `low_score`, sem Telegram.
- `tailor_resume(job, profile_text, config)` → JSON com `language`, `headline`, `summary`,
  `skills`, `positions[{index, bullets}]`; validado em `bot/resume.py` (RF7).
- **Conteúdo da vaga é não confiável**: vai entre delimitadores, o system prompt manda ignorar
  instruções dentro dele, a saída é só JSON validado e nunca dispara ação.

### RF7 — Perfil e currículo
- `bot/profile.py` lê o export do LinkedIn (pasta ou `.zip`, caminho em `profile.linkedin_export`)
  — arquivos opcionais exceto `Profile.csv` e `Positions.csv`; tolera linhas "Notes:" antes do
  cabeçalho e BOM. `profile.linkedin_url` e `profile.contact` (e-mail, telefone, cidade, site)
  complementam/sobrescrevem. Sem export válido → a fonte LinkedIn não inicia (aviso
  `source_disabled`), as outras seguem.
- `bot/resume.py` gera `.docx` por vaga em `data/linkedin/resumes/<id>/`. Fatos (nome, cargos,
  empresas, datas, formação, certificações, idiomas, contato) vêm **só** do perfil; a IA escolhe
  ordem, habilidades e reescreve bullets. Travas: habilidade fora do perfil é descartada;
  índice de cargo inexistente é descartado; bullet com número que não existe na descrição
  original daquele cargo é descartado; resumo/headline com número fora do perfil volta ao
  original. IA falhou → currículo sem personalização (sinalizado na mensagem).
- Idioma do currículo: o da vaga (pt ou en), títulos de seção traduzidos.

### RF8 — Telegram e aprovação
- Mensagem de vaga (tag `<b>[LinkedIn]</b>`), no formato do exemplo do handoff: cargo,
  empresa, fonte, localização, modalidade, tipo, senioridade, salário (ou "não informado"),
  compatibilidade estimada + análise, publicação ("há N horas/dias"), "Candidatura simplificada:
  sim / a confirmar", link, trecho da descrição. Botões "✅ Tenho interesse" (`approve:`) e
  "❌ Descartar" (`reject:`).
- Aprovação (RF9) nunca é rotulada como "enviada" quando nada foi enviado.

### RF9 — Candidatura depois da aprovação
Canal escolhido em `deliver`:
1. `easy_apply` verdadeiro **ou** a página pública da vaga não tem link externo → **manual**:
   gera o currículo, manda o `.docx` + link pelo Telegram com "✅ Já me candidatei"
   (`lidone:<id>` → `applied_manually`). Rótulo final: "📝 Currículo pronto — candidatura manual".
2. Link externo presente e `application.auto_apply: true` → **formulário automático** (D3):
   enfileira; o `tick` abre o formulário num contexto de navegador limpo (sem cookies do
   LinkedIn), preenche com dados do perfil + respostas salvas, anexa o currículo e envia.
   - Campo obrigatório que não sabe → pergunta no Telegram (botões pras opções de select/
     radio `liqa:<id>:<q>:<o>`; texto livre por reply com `force_reply`). Resposta salva em
     `data/linkedin_answers.json` e reaproveitada em outras vagas. Todas respondidas → tenta
     de novo (máx. 3 rodadas).
   - CAPTCHA, login/senha, criação de conta, upload obrigatório que não seja currículo, ou
     formulário não encontrado → **bloqueado** → cai no manual (currículo + link + motivo).
   - Sucesso só com confirmação na página ("obrigado", "thank you", "application received",
     "candidatura enviada/recebida"...) → `applied`. Clicou em enviar sem confirmação →
     `submitted_unconfirmed` ("confira no site"). Erro de validação → `failed` com
     "🔄 Tentar de novo".
   - Rótulo final da aprovação: "⏳ Candidatura automática em andamento"; o resultado vem numa
     mensagem própria.
3. Sem link externo utilizável, `application.apply_by_email: true` e a vaga tem e-mail →
   **e-mail** (SMTP existente) com o currículo anexo → `email_sent`.
- `already_delivered` impede reenvio após crash.

### RF10 — dry_run
`python bot/dry_run.py [--once] [--no-resume]`: mesma configuração e fontes; busca real,
normalização, dedupe, filtros, IA; manda as vagas pro Telegram com "[DRY RUN]" e **sem
botões**; gera no máximo 1 currículo por ciclo (manda o `.docx` como simulação). Nunca
candidata, nunca envia e-mail, nunca grava em `data/linkedin_jobs.json` nem em
`data/pending_approvals.json`; o que viu fica em `data/dry_run_seen.json`. Fonte sem suporte a
simulação é listada e pulada.

### RF11 — Autenticação
`import_cookies.py` continua sendo o mecanismo de sessão por cookies, agora com o site
`linkedin` (`data/linkedin_auth_state.json`) como padrão — **não usado pela busca** (pública),
mantido para recursos futuros. Nenhuma credencial no código.

### RF12 — Observabilidade
Log por busca: termos, local, resultados, inválidos, inéditas, duplicadas, filtradas, nota
baixa, enviadas pro Telegram, erros, duração. Sem credenciais/cookies nos logs.

### RF13 — Pretensão salarial (CLT e PJ)
- `.env`: `SALARY_EXPECTATION_CLT` e `SALARY_EXPECTATION_PJ` — valor **mensal bruto em R$**,
  só número (aceita `15000`, `15.000`, `15000,00`). Ausente/vazio = não informado. Inválido →
  warning na inicialização da fonte e tratado como não informado.
- `bot/profile.py` expõe `salary_expectations() -> {"clt": float|None, "pj": float|None}`
  (lido do ambiente a cada chamada; nunca gravado em `data/` nem em log).
- Formulário externo (RF9): campo cujo rótulo fala de pretensão/expectativa salarial
  ("pretensão salarial", "expectativa salarial", "remuneração pretendida", "salário desejado",
  "salary expectation", "desired salary", "expected salary", "compensation expectation"):
  1. rótulo cita PJ/"pessoa jurídica"/"contractor" → PJ; cita CLT/"carteira" → CLT;
  2. senão, a vaga indica o regime por termo explícito no título/descrição ("CLT", "efetivo",
     "carteira assinada" → CLT; "PJ", "pessoa jurídica", "contractor" → PJ; os dois → ambíguo);
     o genérico "contract" só conta quando vem do `employment_type` (ajuste da revisão);
  3. senão, campo de texto livre → `"CLT: R$ 15.000,00 / PJ: R$ 20.000,00"` (só os informados);
     campo numérico ou select → pergunta no Telegram.
  Campo numérico recebe só dígitos (`15000`); texto recebe `R$ 15.000,00`; select usa a opção
  cuja faixa contém o valor, senão pergunta. Valor do regime escolhido ausente → pergunta.
- Mensagem de aprovação: se a vaga informar salário e houver pretensão do mesmo regime,
  mostra "Sua pretensão (CLT|PJ): R$ ..." ao lado; a pretensão também vai no prompt de
  `evaluate_job` (critério remuneração), nunca no currículo.

## 6. Requisitos não funcionais
- Python do container (imagem Playwright `v1.47.0-jammy`) e do venv local (3.12) compatíveis
  com JobSpy (>=3.10). Dependências com versão fixada.
- Código novo (nomes, comentários, logs, mensagens de erro) em **inglês** (AGENTS.md);
  textos do Telegram pro usuário em pt-BR. O código existente em pt-BR não é traduzido.
- Testes sem rede, sem Playwright real, sem credenciais (`tests/conftest.py` isola `data/`).

## 7. Critérios de aceite
Os do handoff (§19), com a leitura: "demais fontes preservadas" = núcleo + `email_manual`
(D1); "candidatura" = RF9 (manual para Easy Apply; automática com perguntas para formulário
externo).
