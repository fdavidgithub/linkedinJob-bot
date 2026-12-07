# Plano — Chave única de IA (PROVIDER_API_KEY) e suporte ao OpenRouter

Spec: `docs/specs/2026-12-07-provider-api-key-openrouter.md`
Handoff: `docs/handoffs/2026-12-07-provider-api-key-openrouter.md`

TDD em todas as tarefas: teste falhando primeiro, depois o código. Testes sem rede
(`requests.post` trocado por fake via `monkeypatch`; `time.sleep` já é neutralizado no
`tests/conftest.py`, confira).

## Tarefa 1 — Leitura da chave (`bot/ai_writer.py`)

1. Criar `_api_key(legacy_var: str | None, provider_label: str) -> str | None`:
   - devolve `PROVIDER_API_KEY` (sem espaços nas pontas) se não vazia;
   - senão, se `legacy_var` tiver valor, registra aviso
     `"<legacy_var> está obsoleta; renomeie para PROVIDER_API_KEY no .env."` e devolve o valor;
   - senão registra `"PROVIDER_API_KEY não configurada — não é possível usar a IA via <provider_label>."`
     e devolve `None`.
2. `_generate_with_anthropic` usa `_api_key("ANTHROPIC_API_KEY", "Anthropic")`;
   `_generate_with_gemini` usa `_api_key("GEMINI_API_KEY", "Gemini")`.
3. Testes em `tests/test_ai_writer.py`:
   - Gemini e Anthropic recebem a chave de `PROVIDER_API_KEY` (fakes já existentes passam a usar
     `PROVIDER_API_KEY`);
   - variável antiga funciona quando `PROVIDER_API_KEY` está ausente, com aviso (`caplog`);
   - `PROVIDER_API_KEY` tem precedência sobre a antiga;
   - sem chave nenhuma → `None` sem chamar o cliente.

## Tarefa 2 — Provedor OpenRouter (`bot/ai_writer.py`)

Portar do commit `15476ec` de `fdavidgithub/99freelas-bot` (`_openrouter_chat` e
`_generate_with_openrouter`), adaptando:

- chave via `_api_key(None, "OpenRouter")`;
- timeout via `request_timeout_seconds()` (não constante fixa);
- `X-Title: linkedinJob-bot`;
- assinatura igual aos demais provedores:
  `_generate_with_openrouter(user_prompt, model, system_prompt="", max_tokens=1200)`, repassando
  `max_tokens` recebido;
- timeout/erro de rede (`requests.RequestException`) entra no retry; 429/5xx também;
- registrar em `_PROVIDERS`: `"openrouter": (_generate_with_openrouter, "openrouter/auto")`.

Testes novos em `tests/test_openrouter.py` (pode se basear no `tests/test_openrouter.py` do commit
de referência):
- payload e cabeçalhos corretos (URL, Bearer, model, messages system+user, max_tokens, timeout);
- resposta 200 → texto com `strip()`; `content` em lista de partes é concatenado;
- 429 e 503 → nova tentativa e sucesso na seguinte; esgota as 4 tentativas → `None`;
- exceção de rede → nova tentativa;
- 400 / campo `error` / JSON inválido / formato inesperado → `None` sem nova tentativa;
- sem chave → `None` sem chamar `requests.post`;
- `evaluate_job` com `{"ai": {"provider": "openrouter"}}` passa pelo OpenRouter (integração com o
  fake de `requests.post`).

## Tarefa 3 — Escolha do provedor com padrão Gemini (`resolve_provider`)

- Seção `ai` presente sem `provider` (ou vazio/None) → `gemini`.
- Sem seção `ai` e sem `proposal.ia_provider` → `gemini`.
- Legado `proposal.ia_provider` continua funcionando como hoje.
- Provedor desconhecido → aviso `"ai.provider '<x>' desconhecido (use 'anthropic', 'gemini', 'openrouter')."`
  e `None`.
- Testes: cada linha da tabela da spec.
- Revisar testes existentes que dependiam de “sem config → None” (ex.: `test_ai_writer.py`) e
  ajustar só se o comportamento novo for o especificado.

## Tarefa 4 — Configuração de exemplo

- `.env.example`: substituir `ANTHROPIC_API_KEY`/`GEMINI_API_KEY` por um único `PROVIDER_API_KEY=`
  com comentário: chave do provedor escolhido em `ai.provider` do `config.yaml`; links para obter
  (Gemini, gratuito: https://aistudio.google.com/apikey; Anthropic: https://console.anthropic.com/;
  OpenRouter: https://openrouter.ai/keys). Não mexer nas outras variáveis.
- `config.example.yaml`: comentário da seção `ai` listando `anthropic | gemini | openrouter`,
  padrão `gemini`, e exemplo de id de modelo do OpenRouter.

## Tarefa 5 — Documentação e versão (etapa da Haiku, não do executor)

- `README.md` (requisitos, seção `ai`, tabela de variáveis, aviso de chave vazada que cita
  `GEMINI_API_KEY`), `docs/guidelines/coding-standards.md` e `docs/guidelines/architecture.md`:
  `PROVIDER_API_KEY`, OpenRouter, padrão Gemini e a compatibilidade com as variáveis antigas.
- Versão: MINOR (nova funcionalidade compatível) → `1.5.0`.

## Verificação

`/home/fdavid/python_environments/linkedinJob-bot/bin/python -m pytest -o addopts= -q -p no:cacheprovider`
— linha de base 525 passaram, 1 pulado; nenhuma falha nova.
