"""Produce allowlisted trial archive, never include runtime artifacts."""
import hashlib
import io
import tarfile
import argparse
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
VERSION='0.8.0'
FILES=['panel.py','accounts.py','router_actions.py','deploy/bootstrap.py','deploy/renew_tls.py','deploy/mk-gerencia-tls.service','deploy/mk-gerencia-tls.timer','deploy/DEBIAN.md','web/management.js','web/login.html','web/login.js','tests/test_panel.py','tests/test_router_actions.py','tests/test_bootstrap.py','server.py','topology.py','snapshot.py','live_sessions.py','network.py','operations.py','backup.py','simulator.py','demo.py','README.md','VALIDATION.md','RELEASE.md',
       'deploy/install.sh','deploy/mk-gerencia.service',
       'web/index.html','web/app.js','web/features.js','web/operations.js','web/style.css','web/corporate.css','web/mk-logo.png','web/login-background.png',
       'tests/test_server.py','tests/test_topology.py','tests/test_snapshot.py','tests/test_live_sessions.py','tests/test_http.py','tests/test_operations.py','tests/test_integration.py',
       'tests/ui.test.cjs','tests/browser-review.cjs','tools/package.py','domain_config.py','tests/test_domain.py','deploy/domain_setup.py','deploy/mk-gerencia-domain.path','deploy/mk-gerencia-domain.service','deploy/certbot-reload.sh','deploy/health.py','deploy/update.sh','deploy/rollback.sh','deploy/revert-domain.py','deploy/UPDATE.md','deploy/UBUNTU.md','LICENSE','CONTRIBUTING.md','SECURITY.md','docs/ROADMAP.md','docs/PUBLIC_RELEASE.md','docs/ARCHITECTURE.md','docs/GUIA_RAPIDO.md']

def package(target='debian-13', update=False):
    suffix = '-ubuntu-24.04' if target == 'ubuntu-24.04' else ''
    basename = f'mk-gerencia-{"update-" if update else ""}{VERSION}{suffix}'
    files = FILES.copy()
    if update: files=[name for name in files if name!='deploy/install.sh']
    out=ROOT/'dist'
    out.mkdir(exist_ok=True)
    archive=out/f'{basename}.tar.gz'
    contents={}
    for name in files:
        data=(ROOT/name).read_bytes()
        if not name.endswith('.png'):data=data.removeprefix(b'\xef\xbb\xbf').replace(b'\r\n',b'\n')
        contents[name]=data
    contents['MANIFEST.sha256']=''.join(hashlib.sha256(data).hexdigest()+'  '+name+'\n' for name,data in contents.items()).encode()
    with tarfile.open(archive,'w:gz') as tar:
        for name,data in contents.items():
            info=tarfile.TarInfo(f'{basename}/{name}')
            info.size=len(data);info.mode=0o755 if name.endswith('.sh') else 0o644
            info.mtime=0;info.uid=info.gid=0
            tar.addfile(info,io.BytesIO(data))
    checksum=hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix(archive.suffix+'.sha256').write_text(f'{checksum}  {archive.name}\n',encoding='ascii',newline='\n')
    with tarfile.open(archive) as tar:
        assert len(tar.getmembers())==len(contents)
        assert all(m.isfile() and m.name.startswith(f'{basename}/') and '..' not in Path(m.name).parts for m in tar)
    print(f'{archive}\nSHA256 {checksum}')

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--target', choices=['debian-13','ubuntu-24.04'], default='debian-13')
    parser.add_argument('--update',action='store_true')
    args=parser.parse_args()
    package(args.target,args.update)

