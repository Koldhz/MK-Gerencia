"""Fresh installation only; root invokes this before exposing the service."""
import ipaddress
import json
import os
import secrets
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from cryptography import x509
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from accounts import Accounts


def bootstrap(host, config=Path('/etc/mk-gerencia'), state=Path('/var/lib/mk-gerencia')):
    address = ipaddress.ip_address(host)
    if address.version != 4 or address.is_loopback or address.is_link_local or address.is_multicast or address.is_unspecified or address.is_reserved:
        raise ValueError('Use o IP IPv4 de acesso à VM.')
    os.umask(0o077)
    config.mkdir(mode=0o750)
    state.mkdir(mode=0o700)
    (config/'credentials.key').write_bytes(Fernet.generate_key())
    (config/'admin.json').write_text(json.dumps({'origin': 'https://'+str(address)}))
    activation = secrets.token_urlsafe(24)
    Accounts(state/'accounts.db').bootstrap(activation)
    tls = config/'tls'; tls.mkdir(mode=0o700)
    now = datetime.now(timezone.utc)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'MK Gerencia local CA '+secrets.token_hex(4))])
    ca = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(ca_key.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=5)).not_valid_after(now+timedelta(days=3650))
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
          .add_extension(x509.KeyUsage(False,False,False,False,False,True,True,False,False),critical=True)
          .sign(ca_key,hashes.SHA256()))
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    cert = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,str(address))]))
            .issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-timedelta(minutes=5)).not_valid_after(now+timedelta(days=365))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(address)]),critical=False)
            .add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),critical=False)
            .sign(ca_key,hashes.SHA256()))
    for filename, private_key in [('panel.key',key),('ca.key',ca_key)]:
        (tls/filename).write_bytes(private_key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    (tls/'panel.crt').write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (tls/'panel-ca.crt').write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    (config/'activation.txt').write_text(activation+'\n')
    print('HTTPS preparado para https://'+str(address))
    print('CA SHA256: '+ca.fingerprint(hashes.SHA256()).hex(':'))


if __name__ == '__main__': bootstrap(sys.argv[1])
