# Persistência — Job Monitor Bot

## Tecnologia

Não há banco de dados. O estado fica em arquivos JSON na pasta `data/`, na raiz do projeto. Cada
módulo que persiste dono do seu arquivo: ninguém mais lê ou grava o arquivo de outro. Não há
migrações, esquema formal nem conexão externa. Os arquivos ficam fora do git (ver `.gitignore`).

---

## Convenção de Nomenclatura

- Chaves dos JSON em `snake_case` (ex: `normalized_url`, `telegram_message_id`, `created_at`).
- Identificadores de registro são strings estáveis: `li-<id externo>` (LinkedIn), `in-` (Indeed), `gd-`
  (Glassdoor), `gp-` (Gupy) e `me-<epoch ms>` para e-mails manuais. Nunca contêm `:` (vai no `callback_data`
  do Telegram).
- Datas em ISO 8601 com fuso (UTC) gravadas pela máquina (`datetime.now(timezone.utc).isoformat()`).

---

## Arquivos e Estrutura

| Arquivo | Dono (módulo) | Formato | Conteúdo |
| ------- | ------------- | ------- | -------- |
| `data/pending_approvals.json` | `bot/approvals.py` | objeto por `project id` | `project`, `proposal`, `telegram_message_id`, `decision` (`approved`/`rejected`/`failed`/`null`), `queued_at`, `decided_at`, `pending_edit` |
| `data/telegram_offset.json` | `bot/telegram_api.py` | número | Próximo `update_id` do `getUpdates`, para não reprocessar updates após reinício |
| `data/<fonte>_jobs.json` (`linkedin`, `indeed`, `glassdoor`, `gupy`) | `bot/sources/jobboard/store.py` (`JobStore(name)`) | objeto por `id` da vaga | `id`, `title`, `company`, `url`, `normalized_url`, `fingerprint`, `status`, `detail`, `created_at`, `updated_at` e campos extras (ex: `evaluation`) |
| `data/<fonte>_state.json` | `bot/sources/jobboard/store.py` | objeto | `last_search` (ISO), `blocked_streak` (bloqueios seguidos, para o backoff) |
| `data/linkedin_answers.json` | `bot/sources/jobboard/answers.py` | objeto por rótulo normalizado | `label`, `answer`, `updated_at`: respostas reaproveitadas em formulários, **compartilhadas** por todas as fontes (nome mantido) |
| `data/<fonte>_apply.json` | `bot/sources/jobboard/answers.py` (`ApplyQueue`) | objeto por `job id` | Fila e estado da candidatura automática: `status`, `rounds`, `resume_path`, `application_url`, `questions`, `job`, `submitted_at` (ISO, gravado antes do clique; conta o limite diário), `limit_notified` (aviso de limite já enviado) e `cover_letter` (Gupy: texto gerado uma vez; `null` se não saiu) |
| `data/dry_run_seen.json` | `bot/dry_run.py` | lista de ids | Vagas já vistas pela simulação. Separado do registro real |
| `data/linkedin_export/` (ou `.zip`) | entrada do usuário | CSV do export do LinkedIn | `Profile.csv`, `Positions.csv` e demais; só leitura |
| `data/linkedin/resumes/<id>/*.docx` | `bot/resume.py` | `.docx` | Currículo gerado por vaga. Metadados (`tailored`, `warnings`, `language`) ficam em `core_properties.comments` como JSON |
| `data/linkedin_auth_state.json` | `bot/import_cookies.py` | `storage_state` do Playwright | Cookies de sessão do LinkedIn. **Sensível**: nunca commitar nem logar |
| `data/gupy_auth_state.json` | `bot/import_cookies.py --site gupy` (caminho em `GUPY_AUTH_PATH`, `bot/sources/gupy/client.py`) | `storage_state` do Playwright | Cookies de sessão da Gupy. **Sensível**: nunca commitar nem logar |
| `logs/bot.log` | `bot/logger_setup.py` | texto rotativo | Log de execução (fora de `data/`). Tokens do Telegram são redigidos |

---

## Padrões de Acesso

- **Leitura e escrita sob lock por módulo** (`threading.RLock`), no mesmo módulo que é dono do arquivo.
  Cada operação de leitura-modificação-escrita fica inteira dentro do lock.
- **Escrita atômica**: grava em `<arquivo>.tmp` e troca com `os.replace`. Um crash no meio não corrompe
  o arquivo anterior.
- **Arquivo ausente = estado vazio**: a leitura de um arquivo que não existe devolve o estado vazio do módulo
  (ex: `{}` em `jobboard/store.py`), sem erro.
- **Idempotência nas decisões**: gravar a mesma decisão de aprovação duas vezes (duplo clique, redelivery
  do Telegram) é um no-op seguro (`approvals.record_decision`).
- **Decisão antes de ação**: a aprovação é gravada no disco antes de qualquer envio. Um envio já feito
  fica registrado (`store.update_status`) antes do `resolve`, e `already_delivered` impede reenvio.
- **Entrada órfã**: entradas de fontes removidas ficam no arquivo e não são entregues (ver `approvals.py`).
  Entradas `failed` com mais de 7 dias são descartadas.
- **Deduplicação por leitura do registro**: `store.duplicate_reason` lê o `data/<fonte>_jobs.json` da própria
  fonte a cada vaga (id, URL normalizada e impressão `empresa+cargo` dentro de `dedupe_republished_days`).
  `cross_source_duplicate_reason` lê os arquivos `_jobs.json` das outras fontes de vagas, pela mesma impressão.

---

## Regras de Infraestrutura

- Os arquivos ficam em `data/` na raiz do projeto. No Docker, `data/` é um volume montado do host.
- `data/` e `logs/` não vão pro git. O `.gitignore` lista os arquivos conhecidos. Qualquer arquivo novo
  em `data/` precisa entrar nele (ver `architecture.md`, "Como Adicionar uma Nova Fonte").
- **Dados históricos nunca são apagados.** Nenhum arquivo de `data/` é removido ou reescrito por causa de
  fontes removidas; entradas antigas de `pending_approvals.json` só respondem "fonte removida".
- **Pretensão salarial nunca em `data/`.** A resposta digitada no Telegram fica só em memória
  (`JobBoardSource._salary_answers`); a pergunta persistida só recebe `answered`.
- Não há backup automático. Se o arquivo de registro se perder, as vagas já vistas podem ser avaliadas
  de novo, e candidaturas já feitas não são detectadas.
- Os testes isolam `data/` num diretório temporário (`tests/conftest.py`, fixture `isolated`). Nenhum
  teste escreve no `data/` real.
