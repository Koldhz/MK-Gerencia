#!/usr/bin/env bash
set -euo pipefail
[[ ${EUID} -eq 0 && $# -eq 1 ]] || { echo 'Uso: sudo bash deploy/rollback.sh /var/backups/mk-gerencia/BACKUP'; exit 1; }
backup_dir="$(realpath -e -- "$1")"
[[ "$(dirname "$backup_dir")" == /var/backups/mk-gerencia ]] || { echo 'Backup fora do diretório esperado.'; exit 1; }
read -r previous < "$backup_dir/previous-release"
[[ "$(dirname "$previous")" == /opt/mk-gerencia/releases && -f "$previous/panel.py" ]] || exit 1
# Only releases before 0.5 support IP access alone.
if [[ ! -f "$previous/domain_config.py" ]]; then
  python3 -c 'import json; assert not json.load(open("/etc/mk-gerencia/admin.json")).get("domain"), "Reverta o domínio antes de voltar para 0.4.0; veja deploy/UPDATE.md"'
fi
systemctl stop mk-gerencia-domain.path
systemctl stop mk-gerencia
ln -sfn "$previous" /opt/mk-gerencia/current.restore
mv -Tf /opt/mk-gerencia/current.restore /opt/mk-gerencia/current
systemctl restart mk-gerencia
python3 -B "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/health.py" || { echo 'A versão anterior não respondeu. Confira: journalctl -u mk-gerencia'; exit 1; }
systemctl start mk-gerencia-tls.timer
if [[ -f "$previous/domain_config.py" ]]; then systemctl start mk-gerencia-domain.path; fi
echo 'Código anterior restaurado. Dados e credenciais atuais preservados.'
