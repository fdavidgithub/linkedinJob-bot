# Spec — Chave única de IA (PROVIDER_API_KEY) e suporte ao OpenRouter

## Objetivo

1. Trocar as chaves por provedor (`ANTHROPIC_API_KEY`, `GEMINI_API_KEY`) por um único parâmetro,
   `PROVIDER_API_KEY`, no `.env.example` (e, por consequência, no `.env` do usuário).
2. Adicionar o OpenRouter como terceiro provedor de IA, reaproveitando a implementação do commit
   `15476ec` do repositório `fdavidgithub/99freelas-bot` (chamada direta ao `chat/completions` com
   `requests`, retry com backoff em 429/5xx, nunca levanta exceção).
3. O provedor é escolhido em `config.yaml` (`ai.provider`): `anthropic`, `gemini` ou `openrouter`.
   **Padrão: `gemini`** (tem cota gratuita na API).

## Comportamento

### Chave

- Todos os provedores leem a chave de `PROVIDER_API_KEY`.
- Compatibilidade: se `PROVIDER_API_KEY` estiver vazia/ausente, o provedor ainda aceita a variável
  antiga dele (`ANTHROPIC_API_KEY`, `GEMINI_API_KEY`), registrando um aviso de que ela está obsoleta
  e deve ser renomeada para `PROVIDER_API_KEY`. O OpenRouter não tem variável antiga (só
  `PROVIDER_API_KEY`). Assim um `.env` antigo não derruba o bot no deploy.
- Sem chave nenhuma: aviso `PROVIDER_API_KEY não configurada` e o provedor devolve `None`
  (comportamento atual de “sem chave”).

### Escolha do provedor (`resolve_provider(config)`)

| Situação | Resultado |
| --- | --- |
| `ai.provider` = `anthropic` / `gemini` / `openrouter` | esse provedor, modelo `ai.model` ou o padrão dele |
| seção `ai` sem `provider` (ou vazio) | `gemini` |
| sem seção `ai`, com `proposal.ia_provider` (legado) | o legado, como hoje |
| sem seção `ai` e sem legado | `gemini` |
| provedor desconhecido | `None`, com aviso listando os provedores válidos |

Modelos padrão: `anthropic` → `claude-sonnet-5`; `gemini` → `gemini-3.6-flash`;
`openrouter` → `openrouter/auto`. No OpenRouter, `ai.model` é o id do modelo no OpenRouter
(ex: `anthropic/claude-sonnet-5`, `google/gemini-3.6-flash`).

### OpenRouter

- `POST https://openrouter.ai/api/v1/chat/completions` via `requests` (já é dependência; sem SDK novo).
- Cabeçalhos: `Authorization: Bearer <PROVIDER_API_KEY>`, `Content-Type: application/json`,
  `X-Title: linkedinJob-bot` (nome genérico do app).
- Corpo: `{"model", "messages": [system, user], "max_tokens"}`.
- Timeout: `request_timeout_seconds()` (mesma configuração `AI_REQUEST_TIMEOUT_SECONDS` dos demais).
- Retry: esperas `[0, 3, 8, 15]` em 429, 5xx, timeout e erro de rede (mesma política do Gemini).
- Qualquer outra falha (4xx, JSON inválido, campo `error`, formato inesperado): aviso e `None`.
- `content` em lista de partes é concatenado; texto final com `strip()`.
- Nunca levanta exceção.

## Fora do escopo

- Leitura de anexos/imagens (`_describe_with_openrouter` do 99freelas-bot): este projeto não tem
  “describers”.
- Mudar prompts, limites de tokens das funções de vaga ou o formato JSON das respostas.
- Editar o `.env` real do usuário (não é versionado; o usuário renomeia a chave — ver handoff).
