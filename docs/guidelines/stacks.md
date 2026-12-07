# Stack Tecnológica do Projeto

## Visão Geral

Job Monitor Bot: monitor de vagas (LinkedIn, Indeed, Glassdoor e Gupy) com aprovação pelo Telegram e candidatura assistida.
Um processo Python de longa duração, sem banco de dados, implantado em Docker numa VPS. Ver
`architecture.md` para o desenho e `README.md` para o uso.

---

## Linguagem e Runtime

- Python 3.10+ (runtime da aplicação). O container usa a imagem Playwright `v1.47.0-jammy` (Python 3.10).
  O workflow de testes do CI roda em Python 3.10; o ambiente local de desenvolvimento usa 3.12.
- Ambiente de testes: `pytest==8.3.3`, rodado com `python -m pytest` no mesmo Python do desenvolvimento.

---

## Infraestrutura como Código

- Docker e Docker Compose (`Dockerfile`, `docker-compose.yml`, `.dockerignore`).
- GitHub Actions para testes e deploy (`.github/workflows/deploy.yml`). Não há Terraform, Pulumi ou
  equivalente.

---

## Serviços Oracle Cloud Utilizados

- VPS (máquina virtual) própria, sem serviço gerenciado. Roda o Docker e o hook de deploy
  (`deploy/post-receive`). Ver `deploy/README.md`.

---

## Integrações Externas

| Serviço | Uso | Como é acessado |
| ------- | --- | --------------- |
| LinkedIn, Indeed e Glassdoor | Busca de vagas (dados públicos) e, no LinkedIn, leitura da página pública da vaga (link de candidatura externa) | JobSpy (`python-jobspy`) e `requests` |
| Gupy | Busca de vagas na página pública `portal.gupy.io/job-search` (sem login, não é API oficial) e leitura da página da vaga | `requests` e `beautifulsoup4` (`bot/sources/gupy/client.py`) |
| Telegram Bot API | Pedidos de aprovação, respostas, teclados e documentos | HTTP direto (`bot/telegram_api.py`), só `getUpdates` com `timeout=0` |
| Google Gemini | Avaliação da vaga, personalização do currículo e perguntas de formulário | `google-genai` (padrão: `gemini-3.6-flash`) |
| Anthropic | Mesma função do Gemini, provedor alternativo | `anthropic` (padrão: `claude-sonnet-5`) |
| OpenRouter | Mesma função do Gemini, provedor alternativo (modelos de vários fornecedores) | `requests` direto em `chat/completions` (padrão: `openrouter/auto`) |
| Servidor SMTP | Envio de candidatura e e-mail manual, com anexo | `smtplib` da stdlib (`bot/email_sender.py`) |
| Sites de formulário externo | Preenchimento automático de candidatura | Playwright (Chromium), contexto novo sem cookies |
| Gupy (candidatura) | Preenchimento e envio da candidatura com a sessão importada (cookies exportados, sem login automático) | Playwright (Chromium), `storage_state` de `data/gupy_auth_state.json` (`bot/sources/gupy/apply.py`) |

---

## Bibliotecas Permitidas

### Runtime da Aplicação

Fixadas em `requirements.txt`:

- `playwright==1.47.0`: navegador do formulário externo (só abre se `application.auto_apply` estiver ligado em LinkedIn, Indeed ou Gupy; também usado pelo `dry_run.py` e pelo `import_cookies.py`).
- `python-jobspy==1.5.0`: busca de vagas no LinkedIn, Indeed e Glassdoor. Traz `pandas`, `pydantic`, `curl_cffi`, `markdownify`,
  `beautifulsoup4` e `requests` como dependências transitivas.
- `pyyaml==6.0.2`: leitura do `config.yaml`.
- `python-dotenv==1.0.1`: leitura do `.env`.
- `anthropic==0.40.0`: provedor de IA Anthropic.
- `google-genai==2.23.0`: provedor de IA Gemini.
- `requests==2.34.2`: chamadas HTTP (Telegram, leitura da página da vaga no LinkedIn e na Gupy, e busca na página pública da Gupy).
- `beautifulsoup4==4.12.3`: leitura da página pública da vaga (`applyUrl`) e do formulário.
- `python-docx==1.2.0`: geração do currículo `.docx`.
- `tzdata==2025.2`: base de fusos horários para o `zoneinfo` (`America/Sao_Paulo`, usado no limite diário de candidaturas automáticas); a imagem Docker não garante a base de fusos do sistema.

### Infraestrutura (IaC)

- Nenhuma biblioteca. A infraestrutura é Dockerfile e Compose.

### Testes

Em `requirements-dev.txt`:

- `pytest==8.3.3`.

Não há biblioteca de mock: `monkeypatch` do próprio pytest é usado.

---

## Bibliotecas Proibidas

Não há lista explícita de bibliotecas proibidas. Estas regras valem pelo escopo do projeto:

- Não introduzir banco de dados, fila, agendador ou serviço novo (fora de escopo; a persistência é JSON em `data/`).
- Não introduzir biblioteca de geração de PDF (o currículo sai em `.docx`).
- Não introduzir biblioteca de resolução de CAPTCHA, de stealth ou de contorno de bloqueio.

---

## Estrutura de Módulos

Ver a árvore completa em `architecture.md` (seção "Módulos Principais").

---

## Adicionando Novas Dependências

Para adicionar uma biblioteca:

1. Verifique se o caso de uso não é coberto pelas bibliotecas existentes.
2. Adicione ao arquivo de dependências com a versão fixada (`requirements.txt` para runtime,
   `requirements-dev.txt` para testes).
3. Se a nova dependência mudar a imagem Docker, rode `docker compose up -d --build` no servidor (o hot
   reload não reinstala pacotes).
4. Atualize este arquivo.
