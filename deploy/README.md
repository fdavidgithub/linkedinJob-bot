# Deploy automático na Oracle

A cada push/merge na `master`, o GitHub Actions (`.github/workflows/deploy.yml`) roda os
testes e, se passarem, faz `git push` pro repositório do bot no servidor. O hook
`post-receive` aplica a atualização:

- só código → o hot reload do bot reinicia ele sozinho em alguns segundos;
- `requirements.txt`, `Dockerfile`, `docker-compose.yml` ou `.dockerignore` → rebuild da imagem.

`.env`, `config.yaml` e `data/` não estão no git e nunca são tocados pelo deploy.

## Configuração (uma vez)

1. Mande estes arquivos pro servidor (`git push oracle master` do PC) e rode lá:

   ```bash
   cd ~/99freelas-bot && bash deploy/setup-servidor.sh 64.181.179.118
   ```

2. Em **GitHub → repositório → Settings → Secrets and variables → Actions → New repository
   secret**, crie os 3 secrets com o que o script imprimiu:
   `ORACLE_SSH_KEY`, `ORACLE_HOST` e `ORACLE_KNOWN_HOSTS`.

3. Teste em **Actions → Deploy na Oracle → Run workflow**.

A chave do GitHub Actions só consegue fazer `git push` no repositório do bot
(`deploy/ci-deploy-gate`): sem shell, sem cópia de arquivos, sem túnel. Pra revogar, apague a
linha `github-actions-deploy` de `~/.ssh/authorized_keys` no servidor.

## Raspberry Pi (systemd)

Produção alternativa, sem Docker: o bot roda num venv e é iniciado pelo systemd no boot.

```bash
git clone https://github.com/fdavidgithub/linkedinJob-bot.git ~/linkedinJob-bot
cd ~/linkedinJob-bot
python3 -m venv venv && venv/bin/pip install -r requirements.txt
# copie .env, config.yaml e data/ para ~/linkedinJob-bot
sudo install -m 644 deploy/linkedinjobs-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now linkedinjobs-bot
```

Operação:

```bash
systemctl status linkedinjobs-bot          # ver se está rodando
sudo systemctl restart linkedinjobs-bot    # reiniciar
sudo systemctl stop linkedinjobs-bot       # parar de verdade
journalctl -u linkedinjobs-bot -f          # log ao vivo (stdout/stderr)
tail -f ~/linkedinJob-bot/logs/bot.log     # log do bot (rotativo)
```

Atualizar o código: `git pull` na pasta do bot. O hot reload reinicia o processo sozinho; mudança em
`requirements.txt` exige `venv/bin/pip install -r requirements.txt` e `sudo systemctl restart linkedinjobs-bot`.
