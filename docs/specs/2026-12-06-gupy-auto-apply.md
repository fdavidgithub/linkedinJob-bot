# Especificação — Candidatura automática na Gupy

Data: 2026-12-06 · Autor do planejamento: Claude (Opus) · Origem: pedido do usuário nesta
sessão, com a vaga de exemplo
`https://agriness.gupy.io/job/eyJqb2JJZCI6MTI4OTA2ODQsInNvdXJjZSI6Imd1cHlfcG9ydGFsIn0=`.

## 1. Objetivo

Hoje toda vaga da Gupy aprovada no Telegram cai no fluxo manual: o bot manda o currículo e o
link, e o usuário se candidata sozinho. Na Gupy, porém, o perfil do candidato é preenchido uma
vez e reaproveitado em todas as vagas. Candidatar-se se resume a, no máximo, algumas
perguntas da empresa e um texto de apresentação de até 1500 caracteres.

Com esta mudança, **o clique em ✅ na mensagem de aprovação passa a candidatar
automaticamente**. O bot usa a sessão do usuário na Gupy (cookies importados), gera o texto
de apresentação e as respostas com IA a partir do perfil e da vaga, e envia. Não há nenhuma
confirmação depois do ✅.

## 2. Decisões (vinculantes)

| #  | Decisão |
| -- | ------- |
| G1 | Com `gupy.application.auto_apply: true` e sessão importada, a vaga aprovada é candidatada automaticamente. **O ✅ é a única confirmação**: o texto e as respostas **não** passam por revisão no Telegram (decisão do usuário). |
| G2 | Sessão por **cookies exportados** (Cookie-Editor), como no LinkedIn: `python bot/import_cookies.py --site gupy` → `data/gupy_auth_state.json`. O bot **nunca** faz login com usuário e senha. Sessão ausente ou expirada → a vaga vai pro manual com o motivo, e o usuário é avisado para reimportar os cookies. |
| G3 | **Texto de apresentação**: gerado pela IA a partir do perfil e da vaga, no idioma da vaga, com **no máximo 1500 caracteres** (corte rígido). Só usa fatos do perfil, com a mesma regra de números do currículo. É gerado uma vez por vaga e guardado no item da fila, para que uma nova tentativa reaproveite o mesmo texto. |
| G4 | **Perguntas da empresa**: a ordem de preferência é (1) pretensão salarial pelas regras que já existem no `apply_form` (a IA nunca responde salário); (2) resposta já salva na base de respostas; (3) **resposta da IA** quando o perfil der base (decisão do usuário); (4) sem base → pergunta no Telegram (fluxo `<prefixo>qa` que já existe). A resposta digitada pelo usuário é **salva na base** (`data/linkedin_answers.json`, chave = rótulo normalizado) e reaproveitada automaticamente nas próximas vagas, de qualquer fonte. A resposta gerada pela IA **não** é salva (depende da vaga). |
| G5 | **Limite diário de candidaturas automáticas por plataforma**: `application.max_auto_per_day` em cada fonte de vagas (`linkedin`, `indeed`, `gupy`), **padrão 1**. O dia é contado no fuso `America/Sao_Paulo` e só entram candidaturas que chegaram ao clique de envio. Vaga aprovada acima do limite **fica na fila** e é enviada no próximo dia com vaga livre. O usuário recebe um aviso, uma vez por vaga. |
| G6 | **Dry run com navegador visível**: quando uma fonte ativa tem `auto_apply`, o `dry_run.py` abre o Chromium com `headless=False` (a opção `--headless` força headless). Em cada rodada e por fonte, a primeira vaga enviada ao Telegram cujo canal é automático percorre o formulário inteiro **sem clicar em enviar**. O bot manda `[DRY RUN]` com o texto de apresentação, as respostas e o que bloquearia. O `main.py` continua como está (`HEADLESS`, padrão `true`). |
| G7 | Antes de abrir o navegador, o bot lê a **página pública da vaga** (`__NEXT_DATA__` → `props.pageProps.job`): `status`, `registerEndDate`, `questionForm`, `jobSteps`. Vaga encerrada → manual com o motivo. As etapas depois do cadastro (testes, entrevistas) entram na mensagem de sucesso, para o usuário saber o que vem a seguir. |
| G8 | **Barreiras não são contornadas**: CAPTCHA, redirecionamento para login, upload obrigatório que não seja currículo ou pedido de completar o perfil → `blocked` → manual com o motivo. Página dizendo que o usuário **já se candidatou** → status `applied` com o detalhe "já inscrito". |
| G9 | Sem evasão: nada de stealth, troca de User-Agent, proxy, pausas aleatórias ou resolução de CAPTCHA. Contexto de navegador novo por candidatura, com o `storage_state` da Gupy. |
| G10 | Executor da implementação: **OpenCode**, orquestrado pela skill `orca-pipeline` (a sessão roda no Orca). |

## 3. Fora de escopo

- Login automático com usuário e senha, MFA e renovação automática da sessão.
- Responder testes da Gupy (perfil, lógica, gamificados) e etapas depois do cadastro.
- Revisar ou editar o texto e as respostas no Telegram antes do envio (descartado em G1).
- Easy Apply do LinkedIn, Indeed Apply e Glassdoor (continuam manuais).
- Atualizar o perfil ou o currículo dentro da Gupy.
- Deploy (`deploy/*`, workflow).

## 4. Fatos verificados (2026-12-06, sem login)

- A página pública `https://<empresa>.gupy.io/job/<token>` devolve HTTP 200 com
  `<script id="__NEXT_DATA__">`. Em `props.pageProps.job` estão: `id` (12890684), `name`,
  `status` (`published`), `registerEndDate` (`2027-01-12`), `expiresAt`, `quickApply` (`false`),
  `questionForm` (`null` nesta vaga), `requiredFields` (`null`), `jobType`, `workplaceType` e
  `jobSteps` (lista de `{id, name, order, type, category}`; aqui: Cadastro/`registration`,
  Entrevista People/`interview`, Entrevista Técnica/`interview`, Contratação/`hiring`).
- O botão "Candidatar-se" aponta para `/candidates/jobs/<id>/apply?jobBoardSource=gupy_portal`
  no mesmo subdomínio (`https://agriness.gupy.io/candidates/jobs/12890684/apply`).
- O cabeçalho oferece "Fazer login como candidato(a)", portanto o fluxo de candidatura exige
  sessão.

## 5. Fatos a verificar (descoberta com a sessão do usuário — Tarefa 2 do plano)

Sem a sessão do usuário estes pontos não podem ser vistos. Eles **precisam ser registrados
antes da Tarefa 4**, com fixtures HTML anonimizadas em `tests/fixtures/`:

1. O domínio dos cookies de sessão (`.gupy.io`? `login.gupy.io`?) e uma URL que diferencie
   "logado" de "deslogado", para validar a importação.
2. O fluxo depois do `/apply`: quantos passos, como aparecem o campo do texto de apresentação
   (rótulo, `maxlength`), as perguntas da empresa (tipos: texto, seleção, rádio, checkbox) e o
   botão final de envio.
3. O texto ou elemento que confirma a candidatura e o que aparece quando o usuário já se
   candidatou.
4. Como a Gupy mostra o pedido de completar o perfil ou de enviar documentos.
5. Se `questionForm` na página pública traz as perguntas da empresa (o que permitiria
   gerar as respostas antes de abrir o navegador).

## 6. Requisitos funcionais

### RF1 — Importação da sessão da Gupy

- `bot/import_cookies.py`: nova entrada `"gupy"` em `SITES` (`domain_suffix="gupy.io"`,
  `auth_state_path=data/gupy_auth_state.json`, validador próprio com a URL da descoberta).
- `data/gupy_auth_state.json` entra no `.gitignore` e no fixture `isolated`.

### RF2 — Leitura da página da vaga (`bot/sources/gupy/client.py`)

- `fetch_job_details(job_url, http_get=requests.get) -> dict | None`: uma requisição (timeout
  30 s, User-Agent padrão do `requests`), parsing do `__NEXT_DATA__` e retorno de
  `{"job_id", "apply_url", "open", "question_form", "steps"}`. `open` é falso quando
  `status != "published"` ou quando `registerEndDate` já passou. `apply_url` =
  `https://<host da vaga>/candidates/jobs/<id>/apply`. Qualquer erro → `None` (com log).

### RF3 — Canal de candidatura da Gupy (`GupySource`)

- `is_enabled`: deixa de forçar `auto_apply` falso. `needs_browser` = `auto_apply` ligado.
- `start(browser)`: além do que o `JobBoardSource` já faz, com `auto_apply` ligado avisa
  (WARNING, uma vez) se `data/gupy_auth_state.json` não existe. **Não** falha o start: as vagas
  vão pro manual.
- `application_channel(job, config)`:
  - sem `auto_apply` → `manual` (como hoje);
  - sessão ausente → `manual`, motivo "Sessão da Gupy não importada";
  - `fetch_job_details` falhou → `manual` com o motivo; vaga fechada → `manual`,
    "Inscrições encerradas";
  - senão grava `job["application_url"] = apply_url` e `job["gupy_steps"]` → canal
    `auto_form`.

### RF4 — Generalização do canal automático no `JobBoardSource`

- O `deliver` enfileira quando `channel == self.auto_channel and auto_apply`. O atributo de
  classe `auto_channel` vale `"external_form"` por padrão e `"auto_form"` na Gupy, então o
  comportamento do LinkedIn e do Indeed não muda.
- Nova função `run_auto_application(item, facts, answers, on_submit, dry_run=False)` no
  `JobBoardSource`: o padrão chama `apply_form.run_application` (o mesmo que o `tick` faz
  hoje), e a `GupySource` sobrescreve para chamar `gupy/apply.py`.
- `_mark_submitting` grava também `item["submitted_at"]` (ISO, UTC) antes do clique.

### RF5 — Limite diário (G5)

- `application.max_auto_per_day` (inteiro ≥ 0, padrão 1; 0 = nunca envia automaticamente,
  tudo fica na fila). Valor inválido → `ConfigError` no `build_settings` ou validação no
  `is_enabled`/`start` com log, seguindo o padrão da fonte.
- No `tick`, antes de processar um item `queued`/`ready`, o bot conta os itens da fila da
  própria fonte com `submitted_at` no dia de hoje em `America/Sao_Paulo` (`zoneinfo`). Se a
  conta já atingiu o limite, o item continua `queued`. Se `item["limit_notified"]` não estiver
  marcado, o bot manda `"<tag> ⏳ Limite diário de candidaturas automáticas atingido
  (N/dia). <título> fica na fila e é enviada amanhã."` e marca o item.
- Itens `waiting_answers` não contam e não são bloqueados (perguntar não envia nada).

### RF6 — Texto de apresentação e respostas por IA (`bot/ai_writer.py`)

- `write_cover_letter(job, profile_text, config) -> str | None`: JSON
  `{"language": "pt"|"en", "text": string}` com `text` ≤ 1500 caracteres. O prompt segue o
  padrão de `_job_response` (vaga entre `<job_posting>` escapado, instrução de ignorar
  ordens dentro dela, usar só fatos do perfil).
- `answer_questions(job, profile_text, questions, config) -> dict[qid, str | None]`: JSON
  `{"answers": [{"qid": string, "answer": string | null}]}`. Para pergunta com opções, a
  resposta precisa ser exatamente uma das opções; senão vira `None`. `None` quando o perfil
  não dá base. A pergunta também vai delimitada e marcada como não confiável.
- A validação fica num módulo novo `bot/sources/gupy/texts.py` ou junto do `resume.py`,
  reaproveitando `_NUMBERS`/`profile_text`: texto com número que não aparece no perfil →
  descartado. Resposta de texto livre com mais de 1000 caracteres ou vazia → `None`.
- Texto de apresentação descartado ou IA indisponível: uma nova tentativa. Na segunda
  falha → candidatura vai pro manual com o motivo "Texto de apresentação indisponível".
  (Se a descoberta mostrar que o campo é opcional, o envio segue sem texto, com aviso na
  mensagem de sucesso.)

### RF7 — Fluxo no navegador (`bot/sources/gupy/apply.py`)

- `run_application(browser, item, facts, answers, ai, salaries, on_submit, dry_run=False) ->
  apply_form.Outcome`: abre `browser.new_context(storage_state=GUPY_AUTH_PATH)`, vai para
  `item["application_url"]` e segue os passos descobertos na Tarefa 2 (máx. 5).
  - Redirecionamento para login, campo de senha ou CAPTCHA (`apply_form.detect_blockers`) →
    `blocked` ("Sessão da Gupy expirada ou login exigido"). Nesse caso o bot também avisa no
    Telegram para reimportar os cookies, uma vez por dia.
  - "Já se candidatou" → `applied` com detalhe "já inscrito".
  - Campos: `apply_form.JS_EXTRACT`/`plan` para dados do perfil, salário e respostas salvas.
    O que sobrar vai para `answer_questions`. Ainda sobrou → `needs_answers`, e esse grupo
    contém só as perguntas sem resposta.
  - Campo do texto de apresentação reconhecido pelos seletores da descoberta. Ele recebe
    `item["cover_letter"]`.
  - `on_submit()` antes do clique final. Sucesso só com o sinal de confirmação da descoberta
    que não existia antes do clique. Erro depois do clique → `submitted_unconfirmed`.
  - `dry_run=True`: preenche tudo, não clica em enviar e devolve
    `Outcome("submitted_unconfirmed", "Simulation only")` com as respostas usadas (campo novo
    opcional `filled` no `Outcome`, lista de `{label, value}`).
  - Os seletores e textos específicos da Gupy ficam em constantes no topo do módulo.

### RF8 — Mensagens no Telegram (`JobBoardViews`)

- Sucesso na Gupy: `"<tag> ✅ Candidatura enviada: <título> — <empresa>"`, seguido de
  `"Próximas etapas: <nomes de jobSteps depois do cadastro, sem 'Contratação'>"` quando há.
  Todo texto externo passa por `esc`.
- Sessão expirada: `"<tag> 🔑 Sessão da Gupy expirada. Reimporte os cookies (python
  bot/import_cookies.py --site gupy). Vaga enviada pro manual."`
- Dry run: `"[DRY RUN] <tag> Simulação de candidatura: <título>"`, o texto de apresentação
  (truncado em 1500), as respostas (`rótulo: valor`, salário mascarado como "pretensão
  configurada"), e o bloqueio quando houver. Nada é enviado.
- Snapshots novos para as três mensagens.

### RF9 — Dry run com navegador (`bot/dry_run.py`, `JobBoardSource.simulate_cycle`)

- `dry_run.py`: se alguma fonte ativa com `supports_dry_run` tiver `needs_browser`, abre o
  `sync_playwright` e o Chromium com `headless=args.headless` (padrão `False`) e chama
  `source.start(browser)` dessas fontes. Se o Chromium falhar ao abrir (servidor sem
  display), loga WARNING e segue sem navegador, sem simulação de candidatura. Continua sem
  saber de fonte: só usa `needs_browser`/`start`.
- `simulate_cycle`: depois de enviar a mensagem `[DRY RUN]` da vaga, se a fonte tem
  navegador, `auto_apply` ligado, o canal da vaga é `auto_channel` e ainda não simulou
  nesta rodada, gera o texto, roda `run_auto_application(..., dry_run=True)` e manda a
  mensagem de simulação. Pergunta sem resposta aparece como "(seria perguntado no
  Telegram)" e não é enviada como pergunta. Nada é gravado em `data/` além do que o dry run
  já grava.

### RF10 — Configuração e documentação

- `config.example.yaml`: seção `application` em `gupy` (`auto_apply: false`,
  `max_auto_per_day: 1`, comentada em pt-BR, com o passo do `import_cookies --site gupy`) e
  `max_auto_per_day: 1` em `linkedin.application` e `indeed.application`.
- README: linha da Gupy na tabela de fontes ("Automático com sessão importada; senão
  manual"), passo a passo da importação dos cookies, limite diário e dry run com
  navegador.
- `docs/guidelines/architecture.md`: atualizar as regras "Gupy: sempre manual", o canal
  `auto_form`, o `dry_run` que abre navegador e o `gupy/apply.py`.

## 7. Requisitos não funcionais

- Testes sem rede e sem navegador real: Playwright por página falsa (o padrão de
  `tests/test_linkedin_apply.py`) e IA falsa. A página pública vem de uma fixture.
- Nenhum dado pessoal nas fixtures (nome, e-mail, telefone e CPF trocados por valores
  fictícios).
- Python 3.10. Código em inglês, textos do Telegram em pt-BR.
- Snapshots existentes não mudam.
- `already_delivered` e a ordem "grava antes de enviar" continuam valendo.

## 8. Critérios de aceite

1. Com `auto_apply` desligado, nada muda (snapshots e testes atuais passam).
2. Vaga da Gupy aprovada com sessão válida: o bot gera o texto, preenche, envia e manda
   "✅ Candidatura enviada" com as próximas etapas. O status fica `applied`.
3. Pergunta sem base no perfil → pergunta no Telegram. A resposta é salva e, numa segunda
   vaga com a mesma pergunta, usada sem perguntar.
4. Segunda vaga aprovada no mesmo dia, com `max_auto_per_day: 1` → fica na fila com um único
   aviso e é enviada no dia seguinte.
5. Sessão expirada → manual + aviso de reimportação. Vaga encerrada → manual.
6. `python bot/dry_run.py --once` com `auto_apply` abre o navegador visível, preenche uma
   vaga sem enviar e manda a simulação no Telegram.
7. Suíte inteira passando.
