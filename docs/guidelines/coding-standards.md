# Padrões de Código — Job Monitor Bot

## Linguagem

Código novo (nomes, comentários, logs e mensagens de erro) deve ser escrito em **inglês**, conforme
`AGENTS.md`. Duas exceções existem por decisão do projeto:

- **Textos para o usuário no Telegram são em pt-BR**, assim como a documentação (README, `docs/guidelines/`).
- **Código existente em pt-BR não é traduzido** só por ser tocado. A tradução é feita quando o trecho for
  reescrito por completo, não como mudança isolada.

---

## Convenções de Nomenclatura

| Elemento                      | Padrão                              |
|-------------------------------|-------------------------------------|
| Classes                       | PascalCase                          |
| Funções / métodos             | snake_case                          |
| Variáveis                     | snake_case                          |
| Constantes                    | UPPER_CASE                          |
| Arquivos                      | snake_case                          |
| Chaves de JSON (em `data/`)   | snake_case                          |
| Callbacks do Telegram (prefixo) | minúsculas curtas, sem `:` (ex: `approve`, `lidone`, `liqa`) |

As linhas de banco de dados do padrão original (tabelas, PK, FK, índices) não se aplicam: o projeto não
usa banco (ver `database.md`).

---

## Estrutura do Handler / Ponto de Entrada

Há dois pontos de entrada, e ambos seguem o mesmo padrão: um laço que chama a fonte e nunca deixa uma
exceção escapar.

- `bot/main.py` — loop de varreduras e loop interno. Cada fonte roda dentro de `_CycleGuard` / `_protegido`.
- Handler de clique do Telegram: a fonte declara o prefixo e a aridade em `callback_routes()`, e o
  dispatcher chama o handler com um objeto `Callback`:

```python
def callback_routes(self):
    return {"lidone": CallbackRoute(1, self._done), "liqa": CallbackRoute(3, self._option)}

def _done(self, cb):
    job_id, = cb.args
    store.update_status(job_id, "applied_manually")
    cb.answer("Candidatura registrada")
```

Argumentos fora da aridade declarada, prefixo desconhecido ou `noop` só respondem o clique, sem ação.

---

## Variáveis de Ambiente

- Todas as configurações de ambiente são lidas via variáveis de ambiente (`.env`) ou pelo `config.yaml`.
- Nunca hardcode URLs, credenciais ou configurações sensíveis no código.
- Variáveis que o código lê (lista completa no `README.md`):

**Obrigatórias para o bot rodar:**

- `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID`: sem elas não há aprovação nem notificação.
- `PROVIDER_API_KEY`, a chave do provedor de IA escolhido em `ai.provider` (`gemini` por padrão,
  `anthropic` ou `openrouter`): sem chave, a avaliação não roda e a vaga segue como "avaliação
  indisponível". `GEMINI_API_KEY` e `ANTHROPIC_API_KEY` ainda são aceitas como fallback, com aviso de
  obsoleta.

**Opcionais:**

- `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD` (e-mail), `SALARY_EXPECTATION_CLT`, `SALARY_EXPECTATION_PJ`.
- Intervalos e chaves de comportamento: `CHECK_INTERVAL_MIN_SECONDS`, `CHECK_INTERVAL_MAX_SECONDS`,
  `APPROVAL_POLL_INTERVAL_SECONDS`, `HEADLESS`, `HOT_RELOAD`, `ACTIVITY_LOG_TELEGRAM`.

---

## Tratamento de Erros

Não há API HTTP, então as regras de código de status não se aplicam. O equivalente no projeto:

- Erro operacional de uma fonte (falha de busca, de formulário, de envio): o resultado vai pro registro
  da vaga (`status`, `detail`) e, quando há ação do usuário, pro Telegram com "🔄 Tentar de novo".
- Erro inesperado num ciclo: `_CycleGuard` loga, conta a falha e notifica só na 1ª falha e na recuperação.
- Falha de notificação, de IA ou de SMTP não derruba o ciclo: `notifier`, `ai_writer` e `email_sender`
  retornam `None` ou `(False, motivo)`, nunca levantam exceção.
- Configuração inválida na inicialização de uma fonte: a fonte não inicia (aviso `source_disabled`); as outras seguem.

---

## Proibições

- Não modificar arquivos gerados ou artefatos locais (ex: `logs/`, `data/`, `.pytest_cache/`).
- Não introduzir bibliotecas não listadas em `docs/guidelines/stacks.md`.
- Não enviar nada (candidatura, e-mail, proposta) sem passar pela aprovação do Telegram.
- Não contornar CAPTCHA, login, MFA ou qualquer bloqueio do site (nem resolvedor, nem stealth).
- Não gravar segredos (tokens, chaves, cookies, pretensão salarial) em `data/` nem em log.
- Não usar `print` para logs; use `logger_setup.get_logger(__name__)`. Nunca `logging.getLogger` direto,
  senão INFO e o arquivo somem (`tests/test_logging_setup.py` cobre).
- Não usar `page.click()` para testar presença de elemento (pode ter efeito colateral); use `query_selector`.
- Seletores do formulário externo ficam só em `bot/sources/linkedin/apply_form.py`. Não recriar
  `site_selectors.py` nem criar `selectors.py` (colide com o módulo `selectors` da stdlib quando roda
  `python bot/algo.py`).
- Texto vindo de fora (vaga, site, usuário) que vai pro Telegram sempre passa por `telegram_api.esc`.
- Não renomear `telegram_api.py` para `telegram.py` (colide com pacote de terceiros quando roda `python bot/x.py`).
