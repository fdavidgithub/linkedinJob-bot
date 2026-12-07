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
| G4 | **Perguntas da empresa**: a ordem de preferência é (1) pretensão salarial pelas regras que já existem no `apply_form` (a IA nunca responde salário); (2) resposta já salva na base de respostas; (3) **resposta da IA** quando o perfil der base (decisão do usuário); (4) sem base → pergunta no Telegram (fluxo `<prefixo>qa` que já existe). A resposta digitada pelo usuário é **salva na base** (`data/linkedin_answers.json`, chave = rótulo normalizado) e reaproveitada automaticamente nas próximas vagas, de qualquer fonte. A resposta gerada pela IA **não** é salva (depende da vaga). **Regras acrescentadas na revisão:** (a) perguntas sensíveis ou declaratórias (deficiência/PcD, raça/cor/etnia, gênero/identidade/orientação, idade/nascimento, estado civil/filhos, religião, antecedentes criminais, CPF/documentos, declaração/veracidade/consentimento; lista de termos normalizados em `texts.SENSITIVE_TERMS`) **nunca** vão para a IA: vão direto para o Telegram, e a resposta é salva e reutilizada; elas também **não** usam dados do perfil automaticamente (nem CPF/telefone): só a resposta salva pelo usuário, senão Telegram (obrigatória) ou em branco (opcional); (b) perguntas **não obrigatórias** não vão para a IA nem para o Telegram: só são preenchidas com resposta salva, senão ficam em branco; (c) resposta da IA que é exatamente uma das opções da pergunta não passa pela regra de números do perfil. |
| G5 | **Limite diário de candidaturas automáticas por plataforma**: `application.max_auto_per_day` em cada fonte de vagas (`linkedin`, `indeed`, `gupy`), **padrão 1**. O dia é contado no fuso `America/Sao_Paulo` e só entram candidaturas que chegaram ao clique de envio. Vaga aprovada acima do limite **fica na fila** e é enviada no próximo dia com vaga livre. O usuário recebe um aviso, uma vez por vaga. | O pacote `tzdata` foi adicionado ao `requirements.txt` por decisão do usuário, para garantir a base de fusos na imagem Docker.
| G6 | **Dry run com navegador visível**: quando uma fonte ativa tem `auto_apply`, o `dry_run.py` abre o Chromium com `headless=False` (a opção `--headless` força headless). Em cada rodada e por fonte, a primeira vaga enviada ao Telegram cujo canal é automático percorre o formulário inteiro **sem clicar em enviar**. O bot manda `[DRY RUN]` com o texto de apresentação, as respostas e o que bloquearia. O `main.py` continua como está (`HEADLESS`, padrão `true`). |
| G7 | Antes de abrir o navegador, o bot lê a **página pública da vaga** (`__NEXT_DATA__` → `props.pageProps.job`): `status`, `registerEndDate`, `questionForm`, `jobSteps`. Vaga encerrada → manual com o motivo. As etapas depois do cadastro (testes, entrevistas) entram na mensagem de sucesso, para o usuário saber o que vem a seguir. |
| G8 | **Barreiras não são contornadas**: CAPTCHA, redirecionamento para login, upload obrigatório que não seja currículo, pedido de completar o perfil ou passo desconhecido → `blocked` → manual com o motivo. A Gupy não mostra "já inscrito" (§5): a proteção contra duplicidade é a do próprio bot. |
| G9 | Sem evasão: nada de stealth, troca de User-Agent, proxy, pausas aleatórias ou resolução de CAPTCHA. Contexto de navegador novo por candidatura, com o `storage_state` da Gupy. |
| G10 | Executor da implementação: **Codex** (modelo `gpt-6.1-terra`), orquestrado pela skill `orca-pipeline` (a sessão roda no Orca). Decisão do usuário em 2026-12-06, no lugar do OpenCode (limite mensal do OpenCode esgotado). Esta decisão substitui, para esta tarefa, a linha "Implementação → OpenCode" do `AGENTS.md`. |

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

## 5. Descoberta com a sessão do usuário (Tarefa 0, 2026-12-06)

Feita com os cookies do usuário, navegador visível, nas vagas 12890684 e 7781687 (banco de
talentos) da Agriness, **sem clicar em "Finalizar candidatura"**.

**Sessão**
- O export do Cookie-Editor traz 7 cookies: 6 em `.gupy.io` (entre eles
  `candidate_secure_token` e `candidate_logged_in`) e 1 no subdomínio da empresa.
  `domain_suffix="gupy.io"` pega todos.
- Ao abrir `https://<empresa>.gupy.io/candidates/jobs/<id>/apply`, a página passa por
  `/candidates/auth` (SSO) e volta sozinha. Em ~5 s chega em
  `/candidates/applications/<applicationId>/steps/<stepId>/curriculum`. **Logado** = a URL final
  contém `/candidates/applications/`. Se a URL parar em `/candidates/auth`, em `login` ou
  mostrar campo de senha, a sessão expirou. Esse também é o validador do `import_cookies`,
  usando uma vaga qualquer: aceitar uma URL de vaga como argumento opcional, ou validar só
  pela ausência de redirecionamento para login em `https://portal.gupy.io/`. Escolha do
  executor, documentada no código.
- **Abrir o `/apply` cria a candidatura em rascunho** (`applicationId` novo). Por isso o dry
  run também cria um rascunho, e a mensagem `[DRY RUN]` precisa avisar isso.

**Passos observados** (todos no mesmo path `.../curriculum`, a URL não muda entre eles)
1. Boas-vindas: "Olá <nome>, vamos continuar sua candidatura?" → botão **"Continuar"**.
   Aparece toda vez que o `/apply` é aberto, mesmo com o rascunho já salvo.
2. **"Dados adicionais"**: rádios fixos da Gupy `name="radioGroupIsIndicatedTitle"`
   ("Alguém que trabalha nesta empresa indicou você para esta vaga?") e
   `name="radioGroupIsCompanyEmployeeTitle"` ("Você trabalha na empresa <empresa>?"), com
   Sim/Não, mais o texto opcional `name="howDidYouHearAboutUs"`. Botão **"Salvar e
   continuar"**. Regra: os dois rádios recebem **"Não"** quando não estão marcados. Se o
   usuário precisar de outro valor, isso fica para depois. `howDidYouHearAboutUs` fica vazio.
3. **"Perguntas criadas pela empresa"** (nem toda vaga tem): tela de introdução com o aviso
   "as respostas não poderão ser editadas depois" → botão **"Responder agora"** → formulário
   com `textarea[name^="additional-question-textarea-"]` e
   `input[type=radio][name^="additional-question-input-"]` (rótulo do enunciado no texto
   "N. <pergunta> *"; as opções são os rótulos dos rádios) → **"Salvar e continuar"**.
   - **O markup das perguntas varia por empresa (observado em 2026-12-07, vaga gp-12966996 da
     SoftExpert):** lá o `name`/`id` do campo é o próprio texto da pergunta (ex.:
     `name="Qual sua pretensão salarial?"`), o enunciado é um `<h3>N. <pergunta> *</h3>` irmão anterior
     do bloco do campo, e a pergunta já respondida vem `disabled`. Por isso as perguntas são
     identificadas pela **estrutura** da tela (dentro de `<main>`: enunciado que começa com "N. "
     seguido dos campos do bloco), nunca pelo prefixo do `name`. Fixture:
     `tests/fixtures/gupy_apply_questions_named_answered.html`.
   - **Perguntas já respondidas antes**, no mesmo formulário da empresa, vêm **preenchidas e
     `disabled`**. Campo `disabled` é ignorado: não é preenchido nem perguntado.
   - O `apply_form.JS_EXTRACT` usa o rótulo da 1ª opção ("Sim", "People e Culture") como
     rótulo do grupo de rádio. A Gupy precisa de extração própria do enunciado: o texto do
     bloco da pergunta, que começa com "N. ". O `JS_EXTRACT` também não ignora `disabled`.
   - **Tela de perguntas vazia (observado no dry run de 2026-12-07, vaga 12890684 da Agriness):**
     depois de "Responder agora" a tela mostra o título "Perguntas criadas pela empresa Agriness" e
     só o botão "Salvar e continuar", sem nenhum campo; a API
     `private-api.gupy.io/question-forms/candidates/applications/<id>/steps/<id>/forms` devolve 404.
     Comportamento: a tela é reconhecida pelo título + botão; se nenhum campo (habilitado ou
     desabilitado) aparecer em ~10 s, o resultado é `blocked` com "Perguntas da empresa não
     carregaram na Gupy" e o bot **não** clica em "Salvar e continuar" (as respostas não podem ser
     editadas depois). Se existirem campos mas todos `disabled` (já respondidos), salvar e seguir é
     correto. Fixture: `tests/fixtures/gupy_apply_questions_empty.html`.
   - `questionForm` da página pública vem `null` mesmo quando a vaga tem perguntas. Ele **não**
     serve para prever as perguntas.
4. Modal **"Apresente-se!" (Opcional)** com **"Personalizar candidatura"** e **"Finalizar
   candidatura"**.
5. Tela de personalização (depois de "Personalizar candidatura"):
   `textarea#personalization-step-text-area` (`maxlength="1500"`, contador "N / 1.500
   caracteres"; pode vir **preenchido com um texto anterior do usuário**, que é
   substituído pelo texto gerado) e "Habilidades destacadas"
   (`button[data-testid="candidate-highlighted-skill"]`, até 3, vindas do currículo da
   Gupy). As habilidades ficam como a Gupy deixar, fora de escopo. Botão final
   **"Finalizar candidatura"**.

**Envio final**: o botão é **"Finalizar candidatura"** (o mesmo texto no modal e na tela de
personalização). O fluxo do bot é sempre: "Personalizar candidatura" → preencher o texto →
"Finalizar candidatura" da tela de personalização.

**Confirmação** (envio real autorizado pelo usuário no banco de talentos 7781687): em até 2 s
depois de "Finalizar candidatura", a mesma URL mostra **"Candidatura finalizada!"** e os
botões **"Acompanhar candidatura"** e **"Revisar meu currículo"**. Sucesso = esse título
presente e ausente antes do clique. Ele fica numa constante.

**"Já inscrito" não existe na tela.** Reabrir o `/apply` de uma vaga já finalizada mostra o
mesmo fluxo ("vamos continuar sua candidatura?" → "Dados adicionais" ...). A API
`private-api.gupy.io/selection-process/candidate/application/<id>/step` devolve
`registrationComplete: true`, `status: "in_process"` e `currentStepId` igual à etapa Cadastro
**tanto no rascunho quanto na finalizada**, então não serve para diferenciar. Consequência:
- G8 muda: não há detecção de "já inscrito". A proteção contra envio duplicado é só a do
  próprio bot: `already_delivered`, status gravado antes do clique, e `submitting` que vira
  `submitted_unconfirmed` sem nova tentativa.
- Vaga em que o usuário se candidatou fora do bot pode ser finalizada de novo. É aceito: o
  efeito observado é só a tela de confirmação. Documentar no README.

**Não apareceu nas duas vagas**: pedido de completar o perfil ou de enviar documentos. A
API `curriculum-management/candidate/curriculum/<id>/completion-status` devolve
`personalInfoCompleted`/`experiencesCompleted`/`formationsCompleted`, mas fica fora de
escopo. Qualquer tela fora dos passos conhecidos (nenhum botão esperado visível) → `blocked`
com "Passo desconhecido na Gupy" → manual.

**Fixtures** (anonimizadas: nome trocado, ids pessoais trocados por `1000`, texto de
apresentação fictício, sem `<script>`/estilos): `tests/fixtures/gupy_job_page.html` (página
pública mínima com `__NEXT_DATA__`) e `tests/fixtures/gupy_apply_{welcome,additional_data,
questions_intro,questions,personalize_modal,personalization,finished}.html`. Em
`gupy_apply_questions.html` as perguntas foram **habilitadas e esvaziadas** de propósito
(na captura estavam `disabled`, já respondidas); o teste de "campo `disabled` é ignorado"
adiciona o atributo na própria fixture carregada.

## 6. Requisitos funcionais

### RF1 — Importação da sessão da Gupy

- `bot/import_cookies.py`: nova entrada `"gupy"` em `SITES` (`domain_suffix="gupy.io"`,
  `auth_state_path=data/gupy_auth_state.json`, validador próprio).
  Revisão: o portal carrega igual logado ou deslogado, então não valida nada. A conferência
  offline exige o cookie `candidate_secure_token` em `gupy.io`, não expirado. A validação real é
  opcional, com `--check-url <vaga da Gupy>`: abre o `/apply` e só aceita se terminar em
  `/candidates/applications/` (aguarda o SSO). Isso cria um rascunho na vaga. Sem `--check-url`,
  o importador não diz "login confirmado".
- `data/gupy_auth_state.json` entra no `.gitignore` e no fixture `isolated`.

### RF2 — Leitura da página da vaga (`bot/sources/gupy/client.py`)

- `fetch_job_details(job_url, http_get=requests.get) -> dict | None`: uma requisição (timeout
  30 s, User-Agent padrão do `requests`), parsing do `__NEXT_DATA__` e retorno de
  `{"job_id", "apply_url", "open", "steps"}` (`questionForm` não é usado; ver §5). `open` é falso quando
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
  não dá base. As perguntas vão
  num bloco próprio `<company_questions>` (JSON sem escape HTML, com `</` neutralizado), depois
  da descrição já truncada em 12000 caracteres (revisão: antes elas se perdiam em vagas longas),
  e o bloco também é marcado como não confiável. A comparação com as opções aceita a resposta
  com `html.unescape`.
- A validação fica num módulo novo `bot/sources/gupy/texts.py` ou junto do `resume.py`,
  reaproveitando `_NUMBERS`/`profile_text`: texto com número que não aparece no perfil →
  descartado. Resposta de texto livre com mais de 1000 caracteres ou vazia → `None`.
- Texto de apresentação descartado ou IA indisponível: uma nova tentativa. Na segunda
  falha, **o envio segue sem texto gerado**, porque a descoberta (§5) mostrou que o campo é
  opcional ("etapa opcional"). O `textarea` fica como a Gupy o mostrar (vazio ou com o texto
  anterior do próprio usuário) e a mensagem de sucesso avisa: "Enviada sem texto de
  apresentação gerado". `item["cover_letter"] = None` fica gravado, então uma nova tentativa
  não chama a IA de novo. **Não** vai pro manual. (Decisão do orquestrador em 2026-12-06,
  resolvendo o conflito com a Tarefa 5 do plano.)

### RF7 — Fluxo no navegador (`bot/sources/gupy/apply.py`)

- `run_application(browser, item, facts, answers, ai, salaries, on_submit, dry_run=False) ->
  apply_form.Outcome`: abre `browser.new_context(storage_state=GUPY_AUTH_PATH)`, vai para
  `item["application_url"]` e segue os passos descobertos na Tarefa 2 (máx. 5).
  - Depois do `goto`, espera até ~15 s o SSO terminar (URL deixa `/candidates/auth`). Logado =
    URL com `/candidates/applications/`. Redirecionamento para `/candidates/signin`, `/login`,
    `/candidates/auth` (após o tempo) ou campo de senha →
    `blocked` ("Sessão da Gupy expirada ou login exigido"). CAPTCHA (`apply_form.has_captcha`) →
    `blocked` com motivo próprio ("CAPTCHA na Gupy"), **sem** o aviso de cookies (revisão). Nesse caso o bot também avisa no
    Telegram para reimportar os cookies, uma vez por dia.
  - Passos (§5): "Continuar" → "Dados adicionais" (rádios fixos marcados "Não" se vazios)
    → "Salvar e continuar" → [se aparecer "Responder agora": perguntas da empresa] → modal
    → "Personalizar candidatura" → texto → "Finalizar candidatura". O passo atual é reconhecido
    pelos botões e campos visíveis, não pela URL (que não muda).
  - Perguntas da empresa: extração própria (enunciado "N. <texto>", sem o `*`; opções dos
    rádios; `disabled` ignorado; obrigatória quando o enunciado termina em `*`). Ordem do G4:
    salário (`apply_form.classify_field`/`_salary_value`) → respostas salvas →
    `answer_questions` → sobrou → `needs_answers` **antes** de clicar em "Salvar e continuar"
    (as respostas não podem ser editadas depois).
  - `textarea#personalization-step-text-area` recebe `item["cover_letter"]`, apagando o que
    estiver lá. As habilidades destacadas não são mexidas.
  - Depois de cada clique de avanço, espera a tela mudar (cabeçalhos e botões visíveis; até
    ~15 s). Sem mudança → `blocked` ("A Gupy não avançou de passo"), sem repetir o passo. A IA
    das perguntas roda no máximo uma vez por execução (revisão).
  - `on_submit()` antes do clique final. Sucesso = "Candidatura finalizada!" (`wait_for` até
    ~15 s) e ausente antes do clique. Erro depois do clique ou título ausente →
    `submitted_unconfirmed`.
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
  configurada"), e o bloqueio quando houver. Nada é enviado. A mensagem avisa que **a Gupy
  cria um rascunho de candidatura ao abrir a vaga** (§5) e que as perguntas da empresa
  **não** são salvas no dry run: o dry run para antes do "Salvar e continuar" delas, porque
  essas respostas não podem ser editadas depois. Exceção: se todos os campos da tela estão
  desabilitados (já respondidos, nada novo seria gravado), o dry run salva e continua até a
  personalização, onde para antes de "Finalizar candidatura".
- Snapshots novos para as três mensagens.

### RF9 — Dry run com navegador (`bot/dry_run.py`, `JobBoardSource.simulate_cycle`)

- Revisão: vaga sem canal automático (sessão ausente, encerrada, falha ao ler a página) gera a
  mensagem `[DRY RUN] <tag> Candidatura não simulada: <motivo>`, uma vez por rodada.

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
