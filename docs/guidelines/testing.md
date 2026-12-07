# Diretrizes de Testes — Job Monitor Bot

## Fluxo de Desenvolvimento — TDD

Toda implementação neste projeto segue o ciclo **Red → Green → Refactor**:

1. **Red** — escreva o teste antes do código de produção. O teste deve falhar.
2. **Green** — escreva o mínimo de código necessário para o teste passar.
3. **Refactor** — melhore o código sem quebrar os testes.

Nunca escreva código de produção sem um teste que o justifique.

---

## Framework

- **pytest 8.3.3** (`requirements-dev.txt`). Não há pytest plugin de cobertura, linter nem build no projeto.
- Mocks: `monkeypatch` do próprio pytest. Não há biblioteca de mock externa.

---

## Estrutura de Testes

Os testes ficam numa pasta **flat**, `tests/`, sem subpastas de unidade, integração ou e2e. Um arquivo
por área do código, com nomes `test_<area>.py`:

```
tests/
├── __init__.py
├── conftest.py                 # infra comum: isola data/, troca o Telegram por um fake, neutraliza sleep
├── fakes.py                    # fonte fictícia (_FonteFake) usada pelo teste do registro
├── snapshots/                  # textos e teclados exatos das mensagens do Telegram (JSON)
├── test_ai_writer.py
├── test_auto_apply_limit.py    # limite diário de candidaturas automáticas (relógio injetado)
├── test_dry_run.py
├── test_email_manual.py
├── test_filter.py
├── test_hot_reload.py
├── test_import_cookies.py
├── test_imports.py
├── test_legacy_entries.py      # entradas antigas de pending_approvals.json (fontes removidas)
├── test_glassdoor_source.py    # ciclo da fonte Glassdoor (JobSpy falso)
├── test_gupy_apply.py          # fluxo da candidatura na Gupy (páginas falsas e fixtures do §5 da spec)
├── test_gupy_client.py         # página pública da Gupy (fixture HTML) e normalização
├── test_gupy_details.py        # leitura da página da vaga (fetch_job_details)
├── test_gupy_extract_questions.py  # JavaScript real de extração das perguntas, em Chromium headless local (set_content, sem rede; pula se o Chromium não existir)
├── test_gupy_source.py         # canal automático da Gupy, texto gerado e mensagens
├── test_gupy_texts.py          # validação do texto de apresentação e das respostas da IA
├── test_indeed_source.py       # ciclo da fonte Indeed (JobSpy falso)
├── test_jobboard_client.py     # adaptador JobSpy compartilhado
├── test_jobboard_deduplication.py  # deduplicação entre fontes
├── test_linkedin_apply.py      # formulário externo com objetos falsos de página
├── test_linkedin_client.py     # fachada do LinkedIn sobre o adaptador JobSpy (com scrape falso)
├── test_linkedin_source.py     # ciclo da fonte LinkedIn
├── test_logging_setup.py       # logs compartilhados entre os módulos
├── test_main_boot.py
├── test_multi_source_integration.py  # quatro fontes juntas: ciclo, dry run, vaga repetida entre fontes, bloqueio identificado
├── fixtures/                   # HTML salvo usado pelos testes (ex.: gupy_search.html, gupy_job_page.html e gupy_apply_*.html, inclusive gupy_apply_questions_empty.html e gupy_apply_questions_named_answered.html, a tela da SoftExpert com `name` igual ao texto da pergunta e campo `disabled`)
├── test_openrouter.py          # chamada ao OpenRouter com requests falso: payload, retry, erros e chave
├── test_profile.py
├── test_resume.py
├── test_salary_expectation.py
├── test_sources_registry.py    # registro e contrato JobSource (fonte fictícia de ponta a ponta)
└── test_telegram_flow.py       # cliques, respostas e roteamento do dispatcher
```

Não há as camadas de unidade, integração e e2e do modelo genérico. Os testes não conectam em nenhum
serviço real, e não há e2e contra o LinkedIn nem contra o Telegram.

---

## Isolamento (conftest.py)

- **`data/` isolado**: o fixture `isolated` (autouse) manda cada arquivo de `data/` pra um `tmp_path`
  (`_data_paths()`). Nenhum teste escreve no `data/` real.
- **Telegram falso**: o fixture `telegram` troca `requests.post` por `FakeTelegram`, que grava cada
  chamada. Os métodos `of(method)`, `last(method)`, `push_callback`, `push_message` e `push_update`
  simulam o lado do usuário.
- **Ambiente controlado**: o `isolated` remove variáveis `SMTP_`, `EMAIL_`, `TELEGRAM_`, `SALARY_` e as
  de fontes removidas, e define `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` e `ACTIVITY_LOG_TELEGRAM`.
- **Tempo**: `time.sleep` vira no-op. `FIXED_TODAY` está definido no conftest, mas nenhum teste o usa hoje;
  um teste que dependa da data atual deve fixá-la explicitamente.
- **Logs**: `logger_setup.get_logger` é trocado por `logging.getLogger` (nada vai pro `logs/` real).

---

## Padrão de Carregamento de Módulo

Os testes não importam caminhos de arquivo direto. O fixture `api` é o único ponto que conhece onde
cada função mora:

```python
def test_exemplo(api, telegram):
    api.poll(config)                    # TelegramDispatcher(...).poll()
    api.process_approvals(config)       # main.process_pending_approvals()
    api.patch_email_send(fake_send)     # troca email_sender.send
```

Se um refactor mover uma função de módulo, só o `api` muda. Os testes e os snapshots continuam iguais.

---

## Snapshots

- `snapshot(nome, valor)` compara o valor (serializável em JSON) com `tests/snapshots/<nome>.json`.
- Um snapshot quebrado é mudança visível pro usuário no Telegram. Regrave só quando a mudança for
  intencional: `UPDATE_SNAPSHOTS=1 python -m pytest`. Nunca regrave pra "consertar" um refactor.
- Snapshots existentes: `email_manual_previa`, `email_manual_enviado`, `email_manual_falha`,
  `linkedin_aprovacao`, `linkedin_aprovacao_avaliada`. Da Gupy: `gupy_candidatura_enviada`, `gupy_candidatura_manual`,
  `gupy_dry_run_candidatura`, `gupy_dry_run_nao_simulada`, `gupy_sessao_expirada`.

---

## Chromium local

`test_gupy_extract_questions.py` é o único teste que abre um navegador: roda o JavaScript de extração e de contagem
sobre as fixtures das perguntas (Agriness, vazia e SoftExpert) com `page.set_content`, sem rede. Se o Chromium do Playwright não estiver instalado, o
teste é **pulado** com `pytest.skip` e o motivo (não falha). Não há marcadores customizados no `pytest.ini`.

---

## Cobertura

- Toda nova lógica implementada deve ter testes correspondentes antes do merge.
- Não há ferramenta de cobertura configurada. A verificação é feita pela revisão.
- Arquivos de configuração de infraestrutura (Dockerfile, compose, workflow) não têm teste.

---

## Testes E2E

Não existem testes e2e neste projeto. Não há ambiente de teste provisionado: o único ambiente real é o
do usuário (Telegram e LinkedIn). A validação com o site real é manual, com `python bot/dry_run.py --once`
ou `HEADLESS=false` (ver `README.md`).

---

## Execução

```bash
pip install -r requirements-dev.txt
python -m pytest                              # suíte completa (pytest.ini: testpaths = tests, addopts = -q)
UPDATE_SNAPSHOTS=1 python -m pytest           # regrava snapshots (só com mudança intencional)
```

Rode os testes antes de reiniciar o bot. O `deploy.yml` roda a mesma suíte antes de cada deploy.

---

## Proibições

- Proibido conectar em serviços externos reais durante os testes (rede, LinkedIn, Indeed, Glassdoor, Gupy, Telegram, IA, SMTP).
- Proibido usar `time.sleep` em testes. O conftest já o substitui; não remova essa troca.
- Proibido ler ou escrever em `data/` real. Use o `isolated` / `tmp_path`.
- Proibido usar variáveis de ambiente reais. Use `monkeypatch.setenv` / `delenv`.
- Proibido criar snapshot novo pra "fazer o teste passar" sem revisar o texto que ele grava.
