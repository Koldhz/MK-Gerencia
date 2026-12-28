"""Root-only domain worker. Fixed paths/commands, untrusted JSON data only."""
import json
import os
import re
import socket
import stat
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from domain_config import domain_name, check_dns

CONFIG=Path('/etc/mk-gerencia/admin.json')
REQUEST=Path('/var/lib/mk-gerencia/domain-request.json')
STATE=Path('/var/lib/mk-gerencia-domain')
SITE=Path('/etc/nginx/sites-available/mk-gerencia-domain')
LINK=Path('/etc/nginx/sites-enabled/mk-gerencia-domain')
WEBROOT='/var/www/mk-gerencia-acme'


def run(args, timeout=40):
    # Never expose subprocess output through the web API.
    subprocess.run(args, check=True, timeout=timeout, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def atomic(path, data, mode=0o640, gid=None):
    temporary=path.with_name(path.name+'.new')
    # Parent directories are root-owned, never taken from request fields.
    with temporary.open('wb') as stream:
        os.fchmod(stream.fileno(), mode)
        if gid is not None: os.fchown(stream.fileno(),0,gid)
        stream.write(data);stream.flush();os.fsync(stream.fileno())
    temporary.replace(path)


def nginx_site(domain, tls=False):
    # domain is validated before interpolation, all other directives are constants.
    text=f'''server {{
    listen 80;
    server_name {domain};
    access_log off;
    location ^~ /.well-known/acme-challenge/ {{ root {WEBROOT}; }}
    location / {{ return 301 https://{domain}/mkgerencia/; }}
}}
'''
    if tls:
        text+=f'''server {{
    listen 443 ssl;
    server_name {domain};
    ssl_certificate /etc/letsencrypt/live/{domain}/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/{domain}/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    client_max_body_size 24k;
    client_body_timeout 10s;
    access_log off;
    location = / {{ return 302 /mkgerencia/; }}
    location = /mkgerencia {{ return 301 /mkgerencia/; }}
    location /mkgerencia/ {{
        proxy_pass http://unix:/run/mk-gerencia/panel.sock:/;
        proxy_set_header Host $http_host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_read_timeout 35s;
    }}
    location / {{ return 404; }}
}}
'''
    return text.encode()


def health(domain):
    for attempt in range(15):
        try:
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(3);sock.connect('/run/mk-gerencia/panel.sock')
                sock.sendall(('GET /login HTTP/1.0\r\nHost: '+domain+'\r\n\r\n').encode())
                if b'200 OK' in sock.recv(256):return
        except OSError:pass
        time.sleep(1)
    raise RuntimeError('health')


def apply_domain(domain, settings):
    previous=SITE.read_bytes() if SITE.exists() else None
    previous_config=CONFIG.read_bytes();metadata=CONFIG.stat()
    backup=STATE/('backup-'+str(time.time_ns()));backup.mkdir(mode=0o700)
    (backup/'admin.json').write_bytes(previous_config)
    if previous is not None:(backup/'nginx.conf').write_bytes(previous)
    try:
        atomic(SITE,nginx_site(domain),0o644)
        if not LINK.exists():LINK.symlink_to(SITE)
        run(['/usr/sbin/nginx','-t']);run(['/usr/bin/systemctl','reload','nginx'])
        run(['/usr/bin/certbot','certonly','--webroot','-w',WEBROOT,'--non-interactive','--agree-tos','--register-unsafely-without-email','--cert-name',domain,'-d',domain,'--keep-until-expiring'],timeout=240)
        atomic(SITE,nginx_site(domain,True),0o644)
        run(['/usr/sbin/nginx','-t'])
        settings['domain']=domain
        atomic(CONFIG,json.dumps(settings).encode(),stat.S_IMODE(metadata.st_mode),metadata.st_gid)
        run(['/usr/bin/systemctl','restart','mk-gerencia'])
        health(domain)
        run(['/usr/bin/systemctl','reload','nginx'])
    except Exception:
        atomic(CONFIG,previous_config,stat.S_IMODE(metadata.st_mode),metadata.st_gid)
        if previous is None:
            LINK.unlink(missing_ok=True);SITE.unlink(missing_ok=True)
        else:atomic(SITE,previous,0o644)
        run(['/usr/sbin/nginx','-t']);run(['/usr/bin/systemctl','reload','nginx']);run(['/usr/bin/systemctl','restart','mk-gerencia'])
        raise


def main():
    import grp
    os.umask(0o077)
    gid=grp.getgrnam('mk-gerencia').gr_gid
    def status(state,message,url=''):
        atomic(STATE/'status.json',json.dumps({'state':state,'message':message,'url':url,'time':time.time()}).encode(),0o640,gid)
    try:
        fd=os.open(REQUEST,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as stream:
            metadata=os.fstat(stream.fileno())
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_size>4096:raise ValueError('Pedido inválido.')
            data=json.loads(stream.read(4097))
        REQUEST.unlink(missing_ok=True)
        last=STATE/'last-attempt'
        if last.exists() and time.time()-float(last.read_text())<300:raise ValueError('Aguarde cinco minutos antes de tentar novamente.')
        if not isinstance(data,dict) or data.get('agree') is not True:raise ValueError('Confirme os termos do certificado.')
        domain=domain_name(data.get('domain'))
        settings=json.loads(CONFIG.read_text())
        if settings.get('domain') and settings['domain']!=domain:raise ValueError('Já existe domínio configurado. Mudança de domínio exige revisão pelo administrador da VM.')
        expected=urlsplit(settings['origin']).hostname
        check_dns(domain,expected)
        allowed={'default','mk-gerencia','mk-gerencia-domain'}
        if any(p.name not in allowed for p in LINK.parent.iterdir()):raise ValueError('Existem outros sites no nginx. Revise a VM antes de ativar o domínio.')
        if LINK.is_symlink() and LINK.resolve()!=SITE:raise ValueError('Configuração nginx divergente.')
        if SITE.is_symlink():raise ValueError('Configuração nginx divergente.')
        last.write_text(str(time.time()))
        status('running','Emitindo certificado e configurando HTTPS. Aguarde até cinco minutos.')
        apply_domain(domain,settings)
        status('complete','Domínio configurado. Entre novamente no novo endereço.','https://'+domain+'/mkgerencia/')
    except ValueError as exc:status('error',str(exc))
    except Exception:status('error','Não foi possível ativar o domínio. O acesso pelo IP foi preservado. Confira DNS, portas 80/443 e /var/log/letsencrypt/letsencrypt.log na VM.')
    finally:REQUEST.unlink(missing_ok=True)

if __name__=='__main__':main()
