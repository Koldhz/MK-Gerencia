#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ ${EUID} -eq 0 ]] || { echo 'Execute: sudo bash deploy/update.sh'; exit 1; }
source /etc/os-release
case "$ID:$VERSION_ID" in debian:13|ubuntu:24.04) ;; *) echo 'Requer Debian 13 ou Ubuntu 24.04 LTS.'; exit 1;; esac
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
release_dir='/opt/mk-gerencia/releases/0.8.0'
[[ -L /opt/mk-gerencia/current ]] || { echo 'Instalação existente não encontrada.'; exit 1; }
previous="$(readlink -f /opt/mk-gerencia/current)"
[[ "$(dirname "$previous")" == /opt/mk-gerencia/releases && -f "$previous/panel.py" ]] || { echo 'Layout inesperado; nada alterado.'; exit 1; }
[[ ! -e "$release_dir" ]] || { echo 'Release 0.8.0 já existe; confira a instalação antes de repetir.'; exit 1; }
for path in /etc/mk-gerencia/admin.json /etc/mk-gerencia/credentials.key /var/lib/mk-gerencia/accounts.db; do
  [[ -f "$path" ]] || { echo "Ausente: $path"; exit 1; }
done
(cd "$package_dir" && sha256sum -c MANIFEST.sha256)
echo 'Verificando o pacote em ambiente local, sem conectar ao MikroTik...'
(cd "$package_dir" && python3 -B -m unittest discover -s tests -v)
if systemctl is-active --quiet mk-gerencia-domain.service; then
  echo 'Configuração de domínio em andamento. Aguarde antes de atualizar.'; exit 1
fi
apt-get update
apt-get install -y --no-install-recommends certbot
install -d -m 0755 "$release_dir" "$release_dir/web" "$release_dir/deploy"
for file in server.py panel.py accounts.py router_actions.py domain_config.py topology.py snapshot.py live_sessions.py network.py operations.py backup.py; do
  install -m 0644 "$package_dir/$file" "$release_dir/$file"
done
for asset in index.html login.html app.js features.js operations.js management.js login.js style.css corporate.css mk-logo.png login-background.png; do
  install -m 0644 "$package_dir/web/$asset" "$release_dir/web/$asset"
done
for file in bootstrap.py renew_tls.py domain_setup.py; do
  install -m 0644 "$package_dir/deploy/$file" "$release_dir/deploy/$file"
done
backup_dir="/var/backups/mk-gerencia/$(date -u +%Y%m%dT%H%M%SZ)-$$"
install -d -m 0700 /var/backups/mk-gerencia "$backup_dir"
printf '%s\n' "$previous" > "$backup_dir/previous-release"
rollback_on_error() {
  trap - ERR INT TERM
  echo 'Atualização falhou. Restaurando a versão anterior...'
  ln -sfn "$previous" /opt/mk-gerencia/current.restore
  mv -Tf /opt/mk-gerencia/current.restore /opt/mk-gerencia/current
  if [[ -f "$previous/domain_config.py" ]]; then systemctl start mk-gerencia-domain.path || true; else systemctl stop mk-gerencia-domain.path || true; fi
  systemctl restart mk-gerencia || true
  systemctl start mk-gerencia-tls.timer || true
  echo "Backup: $backup_dir. Confira journalctl -u mk-gerencia."
  exit 1
}
systemctl stop mk-gerencia-domain.path 2>/dev/null || true
if systemctl is-active --quiet mk-gerencia-domain.service; then
  systemctl start mk-gerencia-domain.path
  echo 'Configuração de domínio em andamento. Aguarde antes de atualizar.'; exit 1
fi
trap rollback_on_error ERR INT TERM
systemctl stop mk-gerencia
# Stop renewal while copying certificate/key configuration consistently.
systemctl stop mk-gerencia-tls.timer
systemctl stop mk-gerencia-tls.service
cp -a /etc/mk-gerencia "$backup_dir/config"
cp -a /var/lib/mk-gerencia "$backup_dir/state"
cp -a /etc/nginx/sites-available/mk-gerencia "$backup_dir/nginx.conf"
install -d -o root -g mk-gerencia -m 0750 /var/lib/mk-gerencia-domain
install -d -m 0755 /var/www/mk-gerencia-acme /etc/letsencrypt/renewal-hooks/deploy /var/lib/letsencrypt /var/log/letsencrypt
install -m 0755 "$package_dir/deploy/certbot-reload.sh" /etc/letsencrypt/renewal-hooks/deploy/mk-gerencia
install -m 0644 "$package_dir/deploy/mk-gerencia-domain.service" "$package_dir/deploy/mk-gerencia-domain.path" /etc/systemd/system/
ln -sfn "$release_dir" /opt/mk-gerencia/current.new
mv -Tf /opt/mk-gerencia/current.new /opt/mk-gerencia/current
systemctl daemon-reload
systemctl restart mk-gerencia
python3 -B "$package_dir/deploy/health.py"
systemctl enable --now mk-gerencia-domain.path certbot.timer mk-gerencia-tls.timer
trap - ERR INT TERM
echo "Atualização 0.8.0 concluída. Backup privado: $backup_dir"
python3 -c 'import json; print("Acesse: "+json.load(open("/etc/mk-gerencia/admin.json"))["origin"])'
echo 'Contas, senha, conexão e certificados preservados. Entre novamente e use Ctrl+F5.'
echo "Para reverter o código: sudo bash deploy/rollback.sh $backup_dir"
