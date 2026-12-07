# Job Monitor Bot

Bot em Python que pesquisa vagas de emprego no **LinkedIn**, no **Indeed**, no **Glassdoor** e na
**Gupy** periodicamente, descarta as que não combinam com o seu perfil, avalia cada vaga com IA
(nota de compatibilidade) e manda as boas pro **Telegram**. Nada é candidatado sem o seu "✅ Tenho interesse": ao aprovar, o bot
gera um currículo `.docx` alinhado à descrição da vaga e encaminha a candidatura pelo canal
adequado (ver [Fluxo de candidatura](#fluxo-de-candidatura)).

Roda 24/7 (pensado para Docker numa VPS) e também tem um modo de simulação que não candidata
nem envia nada.

> Base: este projeto nasceu como uma adaptação do
> [99freelas-bot](https://github.com/pedroforadori/99freelas-bot), de Pedro Foradori, que
> monitorava projetos freelance no 99Freelas. A estrutura de fontes, o portão de aprovação
> pelo Telegram e o controle de envios vêm dele.

## O que faz

1. **Pesquisa** vagas em cada fonte ligada no `config.yaml` (LinkedIn, Indeed e Glassdoor pela
   biblioteca [JobSpy](https://github.com/Bunsly/JobSpy), `python-jobspy==1.5.0`; Gupy pela página
   pública de busca). A busca não abre navegador.
2. **Normaliza e deduplica**: a mesma vaga não entra duas vezes (mesmo id, mesmo link ou mesma
   empresa+cargo vista nos últimos `dedupe_republished_days` dias). A mesma empresa+cargo vista
   por **outra fonte** nesse período também é descartada (motivo `duplicate:<fonte>`), para você
   não receber a mesma vaga duas vezes.
3. **Filtra** por regras do seu `config.yaml` (idade da vaga, palavras, empresas, modalidade,
   contratação, senioridade, salário mínimo). Sem IA nesta etapa.
4. **Avalia** cada vaga que passou com a IA (nota de 0 a 100, pontos fortes e lacunas) contra o
   seu perfil. Vaga abaixo de `evaluation.min_score` é registrada e não vai pro Telegram.
5. **Manda pro Telegram** com a tag da fonte (`[LinkedIn]`, `[Indeed]`, `[Glassdoor]` ou `[Gupy]`),
   a nota e a descrição, com botões "✅ Tenho interesse" e "❌ Descartar".
6. **Candidata** (só depois do seu clique) pelo canal adequado à vaga.

Também existe a fonte **E-mail manual**: você escreve no chat do bot
`Nome, Assunto, email@empresa.com` (ex: `Roberta, Vaga Front End Sr., roberta@empresa.com.br`)
e o bot manda uma prévia com "✅ Enviar" / "❌ Cancelar". Nada sai sem o clique. Ela não pesquisa
vagas. Só o chat configurado em `TELEGRAM_CHAT_ID` pode pedir esse e-mail; antes de enviar dá para
trocar o destinatário e o assunto pelos botões da prévia, e um envio que falhou volta com
"🔄 Tentar de novo".

## Fontes de vagas

Cada fonte é ligada ou desligada pelo `enabled` da sua seção no `config.yaml`. Todas passam pelas
mesmas etapas (deduplicação, filtros, avaliação por IA, aprovação no Telegram); o que muda é como
a busca é feita e como a candidatura é feita.

| Fonte | Como busca | Seção no `config.yaml` | Tag no Telegram | Candidatura |
| ----- | ---------- | ---------------------- | --------------- | ----------- |
| LinkedIn | JobSpy (`site_name=linkedin`) | `linkedin` | `[LinkedIn]` | Pela [tabela de candidatura](#fluxo-de-candidatura) |
| Indeed | JobSpy (`site_name=indeed`, `country_indeed`) | `indeed` | `[Indeed]` | Link externo: mesmo fluxo do LinkedIn. "Candidatura simplificada" (sem link externo): manual |
| Glassdoor | JobSpy (`site_name=glassdoor`, `country_indeed`) | `glassdoor` | `[Glassdoor]` | Sempre manual |
| Gupy | Página pública de busca `portal.gupy.io/job-search` (sem JobSpy e sem login) | `gupy` | `[Gupy]` | Sempre manual |

- **Indeed:** o link externo vem direto da busca (só quando não é do próprio Indeed); o bot não
  lê a página da vaga, como faz no LinkedIn. Com `apply_by_email: true` e e-mail na vaga, a
  candidatura é por e-mail, como no LinkedIn. O JobSpy não distingue o salário informado pelo
  empregador da estimativa do Indeed, então o filtro `min_salary` pode usar a estimativa quando a
  vaga não informa salário.
- **Glassdoor:** o salário que o Glassdoor **estima** (sem a vaga informar) aparece na mensagem
  como "(estimativa do Glassdoor)" e não é usado no filtro `min_salary`. Os campos
  `easy_apply_only` e `detect_easy_apply` não se aplicam (ficam desligados). Local que o Glassdoor
  não reconhece vira erro da busca, sem bloquear a fonte e sem nova tentativa; por isso
  `search.locations` é obrigatório no Glassdoor (lista vazia é erro de configuração).
- **Gupy:** consulta a página pública de busca da Gupy, que não é uma API oficial e pode mudar.
  Usa o User-Agent padrão do `requests`, sem login. Tem as limitações abaixo.
  - Só a **primeira página** de cada termo, com até 12 vagas. Para ver mais vagas, adicione
    termos em `search.keywords`.
  - Descartadas sem registro: vaga de **banco de talentos** (a não ser com
    `search.include_talent_pool: true`) e vaga com **prazo de candidatura vencido**.
  - `filters.locations`: a vaga passa se um dos trechos da lista (sem acento e sem diferença de
    maiúsculas) aparecer em "cidade, estado". Vaga **remota sempre passa**. Se a lista não está
    vazia, vaga sem local informado não passa.
  - Só a Gupy informa a modalidade **presencial** (`onsite`) e o regime CLT/PJ (pelo tipo da vaga).
  - Se a página mudar de formato, o erro é registrado e aparece no log (que vai para o Telegram).

**Local:** o JobSpy lê qualquer "Cidade, UF" como estado americano ("Campinas, SP, USA"). Em busca
brasileira (`search.country: brazil` ou local `Brasil`), o bot troca para "Campinas, SP, Brazil" quando a sigla é
de um estado brasileiro; "New York, NY, USA" não muda. A correção também reclassifica como Brasil os códigos
ambíguos (PA, AL, MA, MS, MT, SC, PR) em buscas brasileiras: uma vaga americana como "Boston, MA" nos resultados
brasileiros seria mostrada como Brasil (raro).

**País:** `filters.countries` (todas as fontes; lista vazia = sem filtro) compara, sem acento e sem
diferença de maiúsculas, o país da vaga (último trecho de `location`, com `Brasil`/`Brazil` e
`USA`/`United States`/`Estados Unidos`/`EUA` equivalentes) com a lista. Vaga sem país identificável
("Campinas, SP") passa, e vaga **remota não é exceção**: remota nos EUA é descartada com `[Brasil]`.

**Modalidade:** `remote` vem do JobSpy (`is_remote`) ou do texto da vaga; `hybrid` só pelo texto.
Em `filters.workplace_types`, vaga com modalidade desconhecida passa se `accept_unknown_workplace`
for `true`. Os filtros são os mesmos para todas as fontes.

**Bloqueio por fonte:** se a busca de uma fonte for bloqueada (403/429), só essa fonte espera mais
antes da próxima tentativa; as outras seguem no mesmo ciclo.

## Perfil e currículo

O perfil é lido do **export de dados do LinkedIn**, que é a fonte de verdade: fatos como
nome, cargos, empresas, datas, formação, certificações e idiomas vêm só daí. A IA escolhe a
ordem, as habilidades e reescreve os bullets para a vaga, mas não pode inventar fatos.

### Como obter o export

1. No LinkedIn, vá em **Configurações → Privacidade dos dados → Obter uma cópia dos seus dados**.
2. Quando o arquivo chegar, extraia-o (ou use o `.zip` direto).
3. Coloque a pasta (ou o `.zip`) no caminho configurado em `profile.linkedin_export`
   (default: `data/linkedin_export`, relativo à raiz do projeto). A pasta `data/` não vai pro git.

Arquivos lidos do export:

- **Obrigatórios:** `Profile.csv` e `Positions.csv`. Sem eles, as fontes de vagas (LinkedIn, Indeed,
  Glassdoor e Gupy) não iniciam (aviso no Telegram).
- **Opcionais:** `Skills.csv`, `Education.csv`, `Languages.csv`, `Certifications.csv`,
  `Projects.csv`, `Email Addresses.csv` e `PhoneNumbers.csv` (ou `Phone Numbers.csv`).

Linhas de "Notes:" antes do cabeçalho e BOM são tolerados. Os campos `profile.linkedin_url` e
`profile.contact` (e-mail, telefone, cidade, site) complementam ou sobrescrevem o que veio do
export — útil pro contato que aparece no currículo. Texto fora do alfabeto latino no export (ex.:
cirílico) gera um aviso no log/Telegram com o arquivo, a coluna e as linhas.

### Currículo por vaga

Quando você aprova uma vaga, o bot gera `data/linkedin/resumes/<id>/<Nome> - <Empresa>.docx`
(a pasta é a mesma para todas as fontes):

- idioma do currículo = idioma da vaga (pt ou en), com títulos de seção traduzidos; na dúvida, pt;
- datas das experiências no idioma do currículo (`jan 2022 – atual` / `Jan 2022 – Present`);
- habilidade fora do perfil é descartada; cargo com índice inexistente é descartado;
- número (anos, percentuais, quantidades) que não existe no perfil é descartado;
- se a IA falhar, o currículo sai **sem personalização** e a mensagem avisa isso.

Só `.docx` (sem PDF). Esse mesmo arquivo é anexado no e-mail ou enviado pra você no Telegram,
conforme o canal da vaga.

## Fluxo de candidatura

Depois do "✅ Tenho interesse", o canal depende da fonte e da vaga. A tabela abaixo é a do LinkedIn;
o Indeed segue a mesma tabela (a linha "Candidatura simplificada" é o Indeed Apply). Glassdoor e Gupy
são sempre manuais (ver [Fontes de vagas](#fontes-de-vagas)).

| Situação da vaga (LinkedIn) | Canal | O que acontece |
| --------------------------- | ----- | -------------- |
| Candidatura simplificada (Easy Apply) | **Manual** | O bot manda o `.docx` + link pelo Telegram, com o botão "✅ Já me candidatei". Você aplica no LinkedIn. |
| Link de candidatura externo e `application.auto_apply: true` | **Formulário automático** | O bot preenche o formulário da empresa (num navegador limpo, sem cookies), anexa o currículo e envia. |
| Sem link externo, `application.apply_by_email: true` e a vaga tem e-mail | **E-mail** | Envia por SMTP com o currículo anexo. |
| Qualquer outro caso (inclusive erro ao ler o link) | **Manual** | Mesmo fluxo do Easy Apply, com o motivo na mensagem. |

No **formulário automático**:

- campos comuns (nome, e-mail, telefone, LinkedIn, cidade, site, cargo e empresa atuais) vêm do perfil;
- pretensão salarial vem de `SALARY_EXPECTATION_CLT` / `SALARY_EXPECTATION_PJ` (ver abaixo);
- campo que o bot não sabe responder vira pergunta no Telegram (botões para seleção, ou resposta
  por reply para texto livre; com mais de 20 opções a pergunta vira texto livre listando as
  primeiras 30 e aceita a opção digitada, sem diferenciar maiúsculas). A resposta fica salva em `data/linkedin_answers.json` e é
  reaproveitada em outras vagas, de qualquer fonte que use formulário. São no máximo 3 rodadas de perguntas; depois disso, a vaga
  cai no fluxo manual;
- CAPTCHA, tela de login/senha, criação de conta, upload que não seja o currículo ou formulário
  não encontrado → bloqueado, cai no fluxo manual com o motivo;
- o sucesso só é declarado com uma mensagem de confirmação na página. Clicou em enviar sem
  confirmação, ou erro depois do clique → "envio sem confirmação; confira no site" (nunca cai no
  fluxo manual, para não candidatar duas vezes). Erro de validação → falha com
  "🔄 Tentar de novo", que refaz a candidatura automática. Se o currículo manual também não
  puder ser entregue no Telegram, a vaga fica em falha com "🔄 Tentar de novo" (reenvia o pacote).

### Pretensão salarial

Muitos formulários perguntam a pretensão. Configure no `.env` (valor **mensal bruto em R$**,
só número):

```env
SALARY_EXPECTATION_CLT=15000
SALARY_EXPECTATION_PJ=20000
```

Aceita `15000`, `15.000` ou `15000,00`. Vazio = não informado; valor inválido gera aviso na
inicialização e é tratado como não informado. O valor **nunca** é gravado em `data/` nem em
log. Ele é usado para responder campos de pretensão de acordo com o regime (CLT ou PJ) que o
formulário ou a vaga indicam. Quando não dá pra saber o regime, campo de texto recebe os dois
valores informados, e campo numérico ou de seleção é perguntado no Telegram. Também
aparece na mensagem da vaga ("Sua pretensão (CLT): R$ ...") quando a vaga informa salário.
Se você responder a pretensão no Telegram, a resposta fica só em memória até a candidatura
terminar (nunca em `data/`); se o bot reiniciar nesse meio tempo, a pergunta é feita de novo.

## Requisitos

- Python 3.10+ (o container usa a imagem `mcr.microsoft.com/playwright/python:v1.47.0-jammy`).
- Um bot do Telegram (`TELEGRAM_BOT_TOKEN`) e o seu chat (`TELEGRAM_CHAT_ID`).
- Uma chave de IA: `GEMINI_API_KEY` ou `ANTHROPIC_API_KEY`, conforme a seção `ai` do config.
- Para o envio por e-mail: `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD` (e opcionalmente `SMTP_PORT`,
  `EMAIL_FROM`, `EMAIL_FROM_NAME`).

> Chave de IA vazada: se o Google marcar a `GEMINI_API_KEY` como "reported as leaked" (já
> aconteceu), revogue e crie outra em https://aistudio.google.com/apikey — a antiga não volta a
> funcionar.

## Instalação

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env                 # preencha Telegram, IA, SMTP e pretensão salarial
cp config.example.yaml config.yaml   # preencha a busca, os filtros e o caminho do export
```

Só se você ligar `application.auto_apply` (formulário automático) é preciso o Chromium local:

```bash
playwright install chromium
```

## Configuração

O `config.yaml` (fora do git) tem estas seções:

- **`ai`**: `provider` (`gemini` ou `anthropic`) e `model`. Sem a seção, usa `proposal.ia_provider`
  / `proposal.ia_model` (compatibilidade).
- **`profile`**: `linkedin_export` (pasta ou `.zip`), `linkedin_url` e `contact`.
- **`global_filters`**: `exclude_companies`, lista de empresas (ex.: recrutadoras e outsourcing)
  descartadas em todas as fontes de vagas, somada ao `filters.exclude_companies` de cada uma. O
  termo é procurado dentro do nome da empresa, sem diferenciar maiúsculas.
- **`linkedin`**, **`indeed`**, **`glassdoor`** e **`gupy`**: cada fonte tem `enabled` (default
  `false` no `config.example.yaml`). Abaixo, a seção `linkedin`; as diferenças das outras estão
  depois da lista.
  - `search`: `keywords` e `locations` (o bot pesquisa o produto das duas listas), `distance`,
    `results_wanted`, `hours_old`, `easy_apply_only`, `detect_easy_apply` (faz uma busca extra
    só pra descobrir quais vagas são Easy Apply), `company_ids` e `country` (vai em
    `country_indeed`);
  - `monitoring`: `interval_minutes` (mínimo efetivo de 15) e `dedupe_republished_days`;
  - `filters`: `max_age_hours`, `require_all`, `require_any`, `exclude_keywords`,
    `exclude_companies`, `countries`, `remote_only`, `accept_unknown_workplace`, `workplace_types`,
    `employment_types`, `seniority`, `min_salary` (valor mensal; salários anuais/por hora/dia/semana
    são convertidos) e `min_salary_currency`. `max_age_hours` compara dias inteiros (a data de
    publicação não tem hora): vaga de hoje ou de ontem nunca é descartada por um limite de 24h;
  - `evaluation`: `enabled` e `min_score`;
  - `max_per_cycle`: quantas vagas viram pedido de aprovação por varredura. As que passam do
    limite não são registradas, então aparecem de novo na próxima busca;
  - `application`: `auto_apply`, `apply_by_email` e `email_texto`.
- **`indeed`** e **`glassdoor`**: mesmo formato de `linkedin` (`search`, `monitoring`, `filters`,
  `evaluation`, `max_per_cycle`, `application`; veja `config.example.yaml`). `search.country`
  (default `brazil`) vai em `country_indeed`. No Glassdoor, `search.locations` é obrigatório e `search.easy_apply_only` e
  `search.detect_easy_apply` ficam desligados, e `application` não tem efeito (candidatura
  sempre manual). No Indeed, `application` funciona como no LinkedIn.
- **`gupy`**: `search` (`keywords`, a lista de termos; `include_talent_pool`, default `false`),
  `monitoring`, `filters` (os mesmos do LinkedIn, mais `locations`), `evaluation` e
  `max_per_cycle`. Não tem `application`: a candidatura é sempre manual.
- **`resume`**: `tailor` (liga/desliga a personalização por IA).
- **`email_manual`**: `texto` (aceita `{recrutador}`, `{assunto}` e `{nome}`), `anexo` e `copia_para_mim`.
  Esta seção só vale para o e-mail manual; o e-mail de uma vaga leva o próprio currículo como anexo.

Cada fonte tem o seu bloqueio e o seu intervalo: se a busca de uma fonte for bloqueada (403/429),
ela espera mais antes da próxima tentativa, dobrando a espera a cada bloqueio seguido (até 8×
o intervalo). Uma falha de fonte nunca derruba as outras.

### Arquivos em `data/` por fonte

Cada fonte de vagas tem o seu registro, estado e fila:

| Arquivo | Conteúdo |
| ------- | -------- |
| `linkedin_jobs.json`, `linkedin_state.json`, `linkedin_apply.json` | LinkedIn (nomes mantidos da versão anterior). |
| `indeed_jobs.json`, `indeed_state.json`, `indeed_apply.json` | Indeed. |
| `glassdoor_jobs.json`, `glassdoor_state.json`, `glassdoor_apply.json` | Glassdoor. |
| `gupy_jobs.json`, `gupy_state.json`, `gupy_apply.json` | Gupy. |
| `linkedin_answers.json` | Respostas reaproveitadas em formulários, **compartilhadas** por todas as fontes (nome mantido). |
| `pending_approvals.json` | Decisões pendentes de todas as fontes. |
| `dry_run_seen.json` | Vagas já vistas pela simulação, separadas do registro real. |

`*_jobs.json` guarda uma entrada por vaga (status, avaliação); `*_state.json` guarda a última busca
e os bloqueios seguidos; `*_apply.json` guarda a fila das candidaturas automáticas.

### Variáveis de ambiente usadas pelo código

| Variável | Uso |
| -------- | --- |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Bot e chat do Telegram. |
| `GEMINI_API_KEY`, `ANTHROPIC_API_KEY` | Chave do provedor de IA escolhido em `ai`. |
| `SMTP_HOST`, `SMTP_PORT` (default 587), `SMTP_USER`, `SMTP_PASSWORD` | Envio de e-mail. |
| `EMAIL_FROM`, `EMAIL_FROM_NAME` | Remetente do e-mail. `EMAIL_FROM_NAME` também preenche `{nome}` no texto do e-mail manual. |
| `SALARY_EXPECTATION_CLT`, `SALARY_EXPECTATION_PJ` | Pretensão salarial mensal bruta (seção acima). |
| `HEADLESS` | Default `true`. Só afeta o navegador, que só é aberto se `application.auto_apply` estiver ligado. |
| `CHECK_INTERVAL_MIN_SECONDS`, `CHECK_INTERVAL_MAX_SECONDS` | Intervalo sorteado entre varreduras (default 180 e 420). |
| `APPROVAL_POLL_INTERVAL_SECONDS` | Cadência de checagem dos cliques no Telegram (default 20). |
| `ACTIVITY_LOG_TELEGRAM` | `false` desliga o log de atividade no Telegram. |
| `HOT_RELOAD`, `HOT_RELOAD_DEBOUNCE_SECONDS` | Reinício automático quando um `.py`, o `config.yaml` ou o `.env` mudam (default `true` e 5). |

## Uso

### Simulação (`dry_run.py`)

```bash
python bot/dry_run.py            # roda em loop, com o mesmo intervalo do bot
python bot/dry_run.py --once     # uma única rodada e sai
python bot/dry_run.py --no-resume  # não gera o currículo de exemplo
```

**Real na simulação:** em cada fonte ligada, a busca, a normalização, a deduplicação (inclusive
entre fontes), os filtros, a avaliação por IA e as mensagens no Telegram.

**Resumo e avisos:** a simulação manda **um resumo por fonte** ligada, com a tag da fonte. O resumo
traz buscas feitas, vagas retornadas, já vistas/duplicadas, filtradas, nota baixa e enviadas. Se a
busca de uma fonte for bloqueada (429/403), ou falhar sem retornar vagas, a simulação avisa no
Telegram por essa fonte, em vez de ficar em silêncio. Os logs da simulação vão para o console e
`logs/bot.log`.

**Simulado:** as mensagens saem com o prefixo `[DRY RUN]` e **sem botões**. Nada é candidatado
nem enviado por e-mail, e nada é gravado em `data/<fonte>_jobs.json` nem em
`data/pending_approvals.json`. O que já foi visto fica em `data/dry_run_seen.json`, separado do
registro real. Dois detalhes: a simulação não respeita `monitoring.interval_minutes` (usa só o
intervalo de `CHECK_INTERVAL_*`), e gera no máximo um currículo `.docx` por fonte em cada rodada, em
`data/linkedin/resumes/` (`--no-resume` desliga).

### Bot de verdade (`main.py`)

```bash
python bot/main.py   # a partir da raiz do repositório
```

Rode primeiro com `HEADLESS=false` no `.env` se for testar o formulário automático, pra ver o
navegador. Ctrl+C ou `SIGTERM` (ex.: `docker stop`) param o bot de forma limpa, com aviso no Telegram.

**Não rode o bot no PC e no servidor ao mesmo tempo**: os dois usariam o mesmo bot do Telegram e
disputariam os cliques.

### Docker

```bash
docker compose up -d --build
docker compose logs -f
```

O container se chama `job-monitor-bot`. `config.yaml`, `data/` e `logs/` ficam montados do host,
e `./bot` também (somente leitura), então mudanças de código entram pelo hot reload. Dependência
nova em `requirements.txt` exige `--build`. O container antes se chamava `99freelas-bot`; o nome muda
no próximo `docker compose up -d`.

### Deploy em produção

O bot roda numa VPS Always Free da Oracle. Push ou merge na `master` dispara
`.github/workflows/deploy.yml`, que roda os testes e, se passarem, envia o código para o repositório do
servidor. O hook `deploy/post-receive` refaz a imagem só quando mudam `Dockerfile`, `docker-compose.yml`,
`.dockerignore` ou `requirements.txt`; no resto, o hot reload aplica a mudança. `.env`, `config.yaml` e
`data/` do servidor ficam fora do git e nunca são tocados pelo deploy. Configuração inicial em
[`deploy/README.md`](deploy/README.md).

### Avisos no Telegram e recuperação

- **Estado do bot:** o bot avisa só nas mudanças: iniciou, parou (limpo ou por erro), recarregado,
  erro de ciclo de uma fonte e a recuperação, fonte desligada (não iniciou) e fonte religada. Uma fonte
  que não inicia é tentada de novo a cada varredura, sem derrubar as outras. Não há heartbeat: quando
  está tudo normal, o bot fica em silêncio.
- **Erros:** todo WARNING ou ERROR do log vira mensagem, sem repetir o mesmo aviso dentro de 60 s. O
  log completo fica em `logs/bot.log` (rotativo, com os tokens do Telegram removidos).
- **Limite:** não há aviso quando o processo é morto à força (`SIGKILL`, falta de memória) ou o
  servidor cai de repente.
- **Queda no meio de uma decisão:** a aprovação é gravada no momento do clique, então o que foi
  aprovado antes de uma queda é retomado quando o bot volta. Uma candidatura já enviada não é enviada
  de novo. Uma falha de envio volta com "🔄 Tentar de novo", sem pedir a aprovação de novo; falhas sem
  ação são descartadas depois de 7 dias.
- **IA fora do ar:** a vaga segue para o Telegram como "avaliação indisponível". Se o Telegram falhar
  depois da avaliação, a vaga é reenviada na próxima varredura sem chamar a IA de novo.
- **Hot reload:** se o código ou o `config.yaml` novos não passarem na validação, o bot avisa e continua
  com a versão anterior.
- **Fontes removidas** (99Freelas, Workana, GitHub, APinfo): os dados antigos em `data/` nunca são
  apagados, e uma aprovação pendente dessas fontes só responde "fonte removida".

### Sessão do LinkedIn (`import_cookies.py`)

```bash
python bot/import_cookies.py --site linkedin caminho/para/cookies.json
```

Ou cole o export do Cookie-Editor direto em `data/linkedin_auth_state.json` e rode sem argumento.
A busca é pública e **não usa essa sessão**, e o formulário automático roda sem cookies. O comando
existe pra recursos futuros que precisem de login.

## Testes

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Os testes não tocam a rede, o Playwright real nem o `data/` real. `tests/conftest.py` isola o
`data/` num diretório temporário e troca o Telegram por um fake. Os textos das mensagens
ficam em `tests/snapshots/`: se um snapshot mudar, é mudança visível no Telegram. Regrave só quando a
mudança for intencional (`UPDATE_SNAPSHOTS=1 python -m pytest`), nunca para "consertar" um refactor.
Rode os testes antes de reiniciar o bot. Regras de desenvolvimento (arquitetura, padrões, testes,
persistência e como adicionar uma fonte) estão em [`docs/guidelines/`](docs/guidelines/).

## Limitações

- **Easy Apply não é automatizado, por decisão.** Automatizar o Easy Apply do LinkedIn arrisca a
  conta; por isso essas vagas são sempre manuais.
- **Nenhum contorno de bloqueio.** CAPTCHA, login, MFA ou Cloudflare/Turnstile fazem a vaga cair no
  fluxo manual. O bot não resolve nem contorna isso.
- **Formulários externos variam muito.** Os seletores do formulário automático estão em
  `bot/sources/linkedin/apply_form.py` e ainda não foram validados contra sites reais; por isso,
  na dúvida, a vaga vai pro fluxo manual.
- **Só `.docx`**, sem PDF.
- **JobSpy (LinkedIn, Indeed e Glassdoor)**: a busca depende de dados públicos desses sites, que podem
  bloquear ou mudar. O JobSpy não lança exceção nessas falhas; elas ficam em `errors`. Erro comum
  (não bloqueio) é tentado de novo com espera de 15 s e 30 s, no máximo 3 tentativas e 60 s de
  espera por busca. Bloqueio (403/429) para a busca daquela fonte na hora, sem espera. Além disso,
  no LinkedIn, o JobSpy não informa se a vaga é Easy Apply (o bot descobre com uma busca extra),
  não traz o link de candidatura externo (o bot lê a página pública da vaga) e ignora os filtros de
  modalidade e tipo de contrato (o bot filtra localmente). A descrição só vem com
  `fetch_description`, que o bot pede na busca principal.
- **Gupy**: não é API oficial. Só a primeira página de cada termo (até 12 vagas) e sem paginação.
  Bloqueio (403/429) para a busca da Gupy; outros erros de rede ou de formato ficam registrados e o
  ciclo segue.
- **Duplicidade entre fontes**: a comparação é por empresa+cargo. Vagas diferentes com o mesmo cargo
  na mesma empresa, dentro de `dedupe_republished_days`, podem ser descartadas como repetidas.
- **Vaga já vista não é reavaliada.** Se o LinkedIn alterar o conteúdo de uma vaga depois que o bot
  a registrou, a mudança é ignorada.
- **Não há banco de dados.** O estado fica em arquivos JSON em `data/`, gravados de forma atômica.
- **Não testado ao vivo.** A extração do formulário externo e o envio real de candidaturas
  automáticas ainda não foram validados contra vagas reais.
