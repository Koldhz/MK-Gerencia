import os
import io
from contextlib import redirect_stdout
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from deploy.bootstrap import bootstrap
from deploy.renew_tls import renewed_certificate, certificate_expiry
from types import SimpleNamespace


class BootstrapTests(unittest.TestCase):
    def test_expiry_supports_cryptography_41_without_local_timezone_conversion(self):
        legacy = SimpleNamespace(not_valid_after=datetime(2027,1,2,3,4,5))
        self.assertEqual(certificate_expiry(legacy),datetime(2027,1,2,3,4,5,tzinfo=timezone.utc))

    def test_expiry_prefers_timezone_aware_property(self):
        aware = datetime(2027,1,2,3,4,5,tzinfo=timezone.utc)
        self.assertEqual(certificate_expiry(SimpleNamespace(not_valid_after_utc=aware)),aware)

    def test_certificate_matches_ip_and_renewal_keeps_identity(self):
        old_umask=os.umask(0o077)
        try:
            with tempfile.TemporaryDirectory() as directory:
                root=Path(directory)
                with redirect_stdout(io.StringIO()):
                    bootstrap('10.80.0.1',root/'config',root/'state')
                tls=root/'config'/'tls'
                cert=x509.load_pem_x509_certificate((tls/'panel.crt').read_bytes())
                ca=x509.load_pem_x509_certificate((tls/'panel-ca.crt').read_bytes())
                key=serialization.load_pem_private_key((tls/'ca.key').read_bytes(),None)
                self.assertEqual(str(cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.IPAddress)[0]),'10.80.0.1')
                cert.verify_directly_issued_by(ca)
                renewed=renewed_certificate(cert,ca,key,datetime.now(timezone.utc))
                renewed.verify_directly_issued_by(ca)
                self.assertEqual(renewed.subject,cert.subject)
                self.assertNotEqual(renewed.serial_number,cert.serial_number)
        finally:os.umask(old_umask)
