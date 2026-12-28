"""Renew the private-CA panel certificate before expiration, preserving its SAN."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization


def certificate_expiry(cert):
    # Ubuntu 24.04 ships cryptography 41, before the timezone-aware properties.
    if hasattr(cert, 'not_valid_after_utc'):
        return cert.not_valid_after_utc
    return cert.not_valid_after.replace(tzinfo=timezone.utc)


def renewed_certificate(cert, ca, ca_key, now):
    return (x509.CertificateBuilder().subject_name(cert.subject).issuer_name(ca.subject)
            .public_key(cert.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-timedelta(minutes=5)).not_valid_after(now+timedelta(days=365))
            .add_extension(cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value,critical=False)
            .add_extension(cert.extensions.get_extension_for_class(x509.BasicConstraints).value,critical=True)
            .add_extension(cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value,critical=False)
            .sign(ca_key,hashes.SHA256()))


def main():
    tls=Path('/etc/mk-gerencia/tls');path=tls/'panel.crt'
    old=path.read_bytes();cert=x509.load_pem_x509_certificate(old);now=datetime.now(timezone.utc)
    if certificate_expiry(cert)-now>timedelta(days=60): return
    ca=x509.load_pem_x509_certificate((tls/'panel-ca.crt').read_bytes())
    if certificate_expiry(ca)-now<timedelta(days=366): raise ValueError('Renove a CA e redistribua a confiança aos administradores.')
    key=serialization.load_pem_private_key((tls/'ca.key').read_bytes(),password=None)
    replacement=renewed_certificate(cert,ca,key,now).public_bytes(serialization.Encoding.PEM)
    temp=tls/'panel.crt.new';temp.write_bytes(replacement);temp.replace(path)
    try:
        subprocess.run(['/usr/sbin/nginx','-t'],check=True,timeout=15)
        subprocess.run(['/usr/bin/systemctl','reload','nginx'],check=True,timeout=30)
    except Exception:
        temp.write_bytes(old);temp.replace(path)
        raise


if __name__=='__main__':main()
