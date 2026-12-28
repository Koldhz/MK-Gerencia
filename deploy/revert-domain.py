"""Operator-only return to IP access; preserve all accounts and certificates."""
import json
import os
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from domain_setup import CONFIG, LINK, SITE, atomic, run, health

if __name__=='__main__':
    if os.geteuid()!=0:raise SystemExit('Execute com sudo python3 deploy/revert-domain.py')
    settings=json.loads(CONFIG.read_text());metadata=CONFIG.stat()
    if not settings.get('domain'):raise SystemExit('A instalação já usa somente IP.')
    if not LINK.is_symlink() or LINK.resolve()!=SITE:raise SystemExit('Configuração nginx inesperada; preservada.')
    run(['/usr/bin/systemctl','stop','mk-gerencia-domain.path'])
    settings.pop('domain')
    atomic(CONFIG,json.dumps(settings).encode(),0o640,metadata.st_gid)
    LINK.unlink()
    run(['/usr/sbin/nginx','-t']);run(['/usr/bin/systemctl','reload','nginx']);run(['/usr/bin/systemctl','restart','mk-gerencia'])
    print('Acesso por IP restaurado: '+settings['origin'])
    print('Certificados e dados preservados. Não remova chaves ou o banco.')
