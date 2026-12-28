#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ ${EUID} -eq 0 ]] || { echo 'Execute: sudo bash deploy/install.sh'; exit 1; }
source /etc/os-release
case "$ID:$VERSION_ID" in
  debian:13|ubuntu:24.04) ;;
  *) echo 'Requer Debian 13 ou Ubuntu Server 24.04 LTS com systemd.'; exit 1 ;;
esac
command -v systemctl >/dev/null
package_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
release_dir='/opt/mk-gerencia/releases/0.8.0'
for target in "$release_dir" /etc/mk-gerencia /var/lib/mk-gerencia /etc/nginx/sites-enabled/mk-gerencia /etc/nginx/sites-available/mk-gerencia; do
  [[ ! -e "$target" ]] || { echo "Já existe: $target. Instalação interrompida para preservar os dados."; exit 1; }
done
if ss -ltnH '( sport = :443 )' | grep -q .; then
  echo 'A porta 443 está ocupada. Use uma VM dedicada ou revise a configuração existente.'; exit 1
fi
(cd "$package_dir" && sha256sum -c MANIFEST.sha256)
echo "Instalando dependências dos repositórios assinados de ${PRETTY_NAME}..."
apt-get update
if [[ "$ID" == ubuntu ]]; then
  # Gunicorn is in Universe. Enable the official component on minimal images.
  apt-get install -y --no-install-recommends software-properties-common
  add-apt-repository -y universe
  apt-get update
fi
apt-get install -y --no-install-recommends python3 python3-flask python3-cryptography gunicorn nginx openssl ca-certificates certbot
detected_ip="$(ip -4 route get 1.1.1.1 | awk '{for(i=1;i<=NF;i++)if($i=="src"){print $(i+1);exit}}')"
read -r -p "IP para acessar o painel [${detected_ip}]: " panel_ip </dev/tty
panel_ip="${panel_ip:-$detected_ip}"
python3 -c 'import ipaddress,sys; a=ipaddress.ip_address(sys.argv[1]); assert a.version==4 and not (a.is_loopback or a.is_link_local or a.is_multicast or a.is_unspecified or a.is_reserved)' "$panel_ip"
(cd "$package_dir" && python3 -B -m unittest discover -s tests -v)
getent passwd mk-gerencia >/dev/null || useradd --system --user-group --home-dir /var/lib/mk-gerencia --shell /usr/sbin/nologin mk-gerencia
install -d -m 0755 /opt/mk-gerencia/releases "$release_dir" "$release_dir/web" "$release_dir/deploy"
for file in server.py panel.py accounts.py router_actions.py domain_config.py topology.py snapshot.py live_sessions.py network.py operations.py backup.py; do
  install -m 0644 "$package_dir/$file" "$release_dir/$file"
done
for asset in index.html login.html app.js features.js operations.js management.js login.js style.css corporate.css mk-logo.png login-background.png; do
  install -m 0644 "$package_dir/web/$asset" "$release_dir/web/$asset"
done
install -m 0644 "$package_dir/deploy/bootstrap.py" "$release_dir/deploy/bootstrap.py"
install -m 0644 "$package_dir/deploy/renew_tls.py" "$release_dir/deploy/renew_tls.py"
install -m 0644 "$package_dir/deploy/domain_setup.py" "$release_dir/deploy/domain_setup.py"
python3 -B "$release_dir/deploy/bootstrap.py" "$panel_ip"
chown root:mk-gerencia /etc/mk-gerencia /etc/mk-gerencia/admin.json /etc/mk-gerencia/credentials.key
chmod 0750 /etc/mk-gerencia
chmod 0640 /etc/mk-gerencia/admin.json /etc/mk-gerencia/credentials.key
chown -R mk-gerencia:mk-gerencia /var/lib/mk-gerencia
chmod 0700 /var/lib/mk-gerencia
if [[ -e /opt/mk-gerencia/current && ! -L /opt/mk-gerencia/current ]]; then
  echo '/opt/mk-gerencia/current não é link; preservado. Interrompido.'; exit 1
fi
ln -sfn "$release_dir" /opt/mk-gerencia/current
install -m 0644 "$package_dir/deploy/mk-gerencia.service" /etc/systemd/system/mk-gerencia.service
install -m 0644 "$package_dir/deploy/mk-gerencia-tls.service" "$package_dir/deploy/mk-gerencia-tls.timer" /etc/systemd/system/
cat > /etc/nginx/sites-available/mk-gerencia <<EOF
server {
    listen 443 ssl;
    server_name ${panel_ip};
    ssl_certificate /etc/mk-gerencia/tls/panel.crt;
    ssl_certificate_key /etc/mk-gerencia/tls/panel.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    client_max_body_size 24k;
    client_body_timeout 10s;
    access_log off;
    location / {
        proxy_pass http://unix:/run/mk-gerencia/panel.sock;
        proxy_set_header Host \$http_host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_read_timeout 35s;
    }
}
EOF
ln -s /etc/nginx/sites-available/mk-gerencia /etc/nginx/sites-enabled/mk-gerencia
nginx -t
install -d -o root -g mk-gerencia -m 0750 /var/lib/mk-gerencia-domain
install -d -m 0755 /var/www/mk-gerencia-acme /etc/letsencrypt/renewal-hooks/deploy /var/lib/letsencrypt /var/log/letsencrypt
install -m 0755 "$package_dir/deploy/certbot-reload.sh" /etc/letsencrypt/renewal-hooks/deploy/mk-gerencia
install -m 0644 "$package_dir/deploy/mk-gerencia-domain.service" "$package_dir/deploy/mk-gerencia-domain.path" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now mk-gerencia-domain.path certbot.timer
systemctl enable --now mk-gerencia
systemctl enable --now mk-gerencia-tls.timer
systemctl enable nginx
systemctl restart nginx
systemctl is-active --quiet mk-gerencia
python3 - "$panel_ip" <<'PY'
import socket,sys,time
for attempt in range(10):
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(3);sock.connect('/run/mk-gerencia/panel.sock')
            sock.sendall(('GET /login HTTP/1.0\r\nHost: '+sys.argv[1]+'\r\n\r\n').encode())
            assert b'200 OK' in sock.recv(256)
        break
    except (OSError,AssertionError):
        if attempt==9: raise
        time.sleep(1)
PY
install -m 0644 /etc/mk-gerencia/tls/panel-ca.crt "$package_dir/mk-gerencia-ca.crt"
echo
echo "Painel instalado: https://${panel_ip}"
echo 'Usuário inicial: admin | Senha inicial: mkgerencia'
echo 'Código único de ativação (junto com a senha no primeiro acesso):'
cat /etc/mk-gerencia/activation.txt
echo 'Copie mk-gerencia-ca.crt para seu computador e importe a CA confiável antes de entrar.'
openssl x509 -in /etc/mk-gerencia/tls/panel-ca.crt -noout -fingerprint -sha256
echo 'Confira a impressão digital; não ignore alertas TLS. Renovação automática do certificado habilitada.'
echo 'Se houver firewall/NAT externo, permita HTTPS/TCP 443 para a VM. Regras existentes não são alteradas.'
