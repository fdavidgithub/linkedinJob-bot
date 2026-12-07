# Versão do Projeto

Este arquivo é a fonte de verdade da versão do projeto e deve ser mantido
atualizado pelo agente conforme a skill `application-version`.

## Versão Atual

```text
1.5.0
```

A versão começa em `0.0.1` quando este arquivo é criado. O histórico anterior
do repositório não é reprocessado: a contagem vale a partir da criação deste
arquivo.

Este arquivo apenas registra a versão: ele não gera tag nem release
automaticamente. Criar a tag ou a release correspondente no repositório é uma
operação manual, feita pelo usuário.

---

## Padrão

O projeto segue o [Semantic Versioning](https://semver.org/lang/pt-BR/)
(`MAJOR.MINOR.PATCH`):

| Componente | Quando incrementar                                                                 | Efeito nos demais        |
| ---------- | ---------------------------------------------------------------------------------- | ------------------------ |
| `MAJOR`    | Mudança incompatível com versões anteriores (API, contratos, esquema, comportamento) | Zera `MINOR` e `PATCH`   |
| `MINOR`    | Nova funcionalidade compatível com versões anteriores                              | Zera `PATCH`             |
| `PATCH`    | Todo merge de Pull Request ou commit direto na branch principal                     | —                        |

Regras:

- Cada merge de PR ou commit direto incrementa **exatamente um** componente.
- Se a alteração justificar `MINOR` ou `MAJOR`, incrementa-se esse componente
  em vez do `PATCH` (não os dois).
- Todo incremento de `MINOR` ou `MAJOR` deve ser registrado no histórico abaixo,
  com a justificativa.
- Incrementos de `PATCH` não precisam de registro no histórico.

---

## Histórico de MINOR e MAJOR

Registre do mais recente para o mais antigo.

| Versão  | Data       | Tipo  | Justificativa                |
| ------- | ---------- | ----- | ---------------------------- |
| 1.5.0   | 2026-12-07 | MINOR | Nova funcionalidade compatível: chave de IA única `PROVIDER_API_KEY` para todos os provedores e OpenRouter como terceiro provedor (`ai.provider: openrouter`, com `ai.model` como id do modelo no OpenRouter, padrão `openrouter/auto`), e `ai.effort` para o raciocínio do modelo no OpenRouter, padrão `low`). `GEMINI_API_KEY` e `ANTHROPIC_API_KEY` continuam aceitas quando `PROVIDER_API_KEY` falta, com aviso de obsoleta, então um `.env` atual não quebra no deploy. Sem `ai.provider`, o padrão é `gemini`. Nota: um config sem `ai.provider` (e sem `proposal.ia_provider`) agora usa o Gemini, em vez de deixar a IA desligada. |
| 1.4.0   | 2026-12-07 | MINOR | Nova funcionalidade compatível: candidatura automática na Gupy. Com `gupy.application.auto_apply: true` e a sessão importada (`python bot/import_cookies.py --site gupy`), o ✅ no Telegram candidata a vaga sozinho, com texto de apresentação e respostas geradas pela IA. Sem sessão ou com `auto_apply` desligado, a vaga segue manual. Novo limite `application.max_auto_per_day` (padrão 1, por fonte), que também vale para LinkedIn e Indeed com `auto_apply` ligado. O `dry_run.py` abre navegador quando alguma fonte tem candidatura automática. Um `config.yaml` atual continua válido sem as seções novas. |
| 1.3.0   | 2026-12-06 | MINOR | Nova funcionalidade compatível: lista global `global_filters.exclude_companies` no `config.yaml`, somada ao `exclude_companies` de cada fonte, para descartar em todas as fontes vagas de recrutadoras/outsourcing informadas. Opcional; sem a seção, nada muda. |
| 1.2.0   | 2026-12-06 | MINOR | Nova funcionalidade compatível: filtro `countries` no `config.yaml` (lista de países aceitos, ex.: `[Brasil]`, para todas as fontes), opcional e vazio por padrão, então um `config.yaml` atual continua válido e sem mudança de comportamento. Corrige também: siglas de estado brasileiro (ex.: `SP`) lidas como EUA nas buscas do JobSpy, datas de experiência do currículo localizadas para pt-BR com cargos atuais marcados, e aviso no log/Telegram quando o export do perfil do LinkedIn tem texto não latino. Essas correções são PATCH e ficam incluídas neste MINOR (um único componente incrementado). |
| 1.1.0   | 2026-12-06 | MINOR | Nova funcionalidade compatível: o bot passa a pesquisar vagas também no Indeed, no Glassdoor e na Gupy, além do LinkedIn. Cada fonte é ligada no `config.yaml` (seções `indeed`, `glassdoor` e `gupy`, desligadas no exemplo) e tem seu próprio registro, backoff e fila (`data/<fonte>_jobs.json`, `_state.json`, `_apply.json`). Vaga repetida entre fontes é avisada uma vez só. Um `config.yaml` atual continua válido sem as seções novas (fontes não ligadas não iniciam), e os dados em `data/linkedin_*` são mantidos. |
| 1.0.0   | 2026-12-06 | MAJOR | Mudança incompatível: o bot deixou de ser um monitor de projetos do 99Freelas e virou o Job Monitor Bot. Saíram as fontes 99Freelas, Workana, GitHub e APinfo (com seus módulos, o portfólio e o esquema de config.yaml) e entrou a fonte LinkedIn via JobSpy, com perfil do export do LinkedIn, currículo `.docx` por vaga e novos campos de `.env` (pretensão salarial CLT/PJ). Configuração e comportamento do bot mudam: o `config.yaml` e o `.env` antigos não servem mais ao bot sem ajuste. Os dados históricos em `data/` foram preservados. |
