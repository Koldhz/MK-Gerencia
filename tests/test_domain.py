import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from domain_config import domain_name, check_dns
from deploy import domain_setup

class DomainTests(unittest.TestCase):
    def test_domain_validation_blocks_config_and_shell_injection(self):
        for value in ['https://site.com','site.com/mkgerencia','site.com;id','site.com\nserver{}','127.0.0.1','-site.com','foo.local','foo..com','*.site.com']:
            with self.assertRaises(ValueError):domain_name(value)
        self.assertEqual(domain_name('EXAMPLE.COM'),'example.com')

    def test_dns_requires_only_the_expected_public_ipv4(self):
        with patch('domain_config.socket.getaddrinfo',return_value=[(2,1,6,'',('8.8.8.8',443))]):
            self.assertEqual(check_dns('example.com','8.8.8.8'),'8.8.8.8')
            with self.assertRaises(ValueError):check_dns('example.com','1.1.1.1')
            with self.assertRaises(ValueError):check_dns('example.com','10.0.0.1')
        with patch('domain_config.socket.getaddrinfo',return_value=[(10,1,6,'',('::1',443))]):
            with self.assertRaises(ValueError):check_dns('example.com','8.8.8.8')

    def test_nginx_subpath_and_tls_are_fixed(self):
        config=domain_setup.nginx_site('example.com',True).decode()
        self.assertIn('location /mkgerencia/',config)
        self.assertIn('panel.sock:/',config)
        self.assertIn('ssl_protocols TLSv1.2 TLSv1.3',config)
        self.assertNotIn('ssl_certificate',domain_setup.nginx_site('example.com').decode())

    def test_failed_certificate_rolls_back_config_and_site(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);config=root/'admin.json';config.write_text('{"origin":"https://8.8.8.8"}')
            site=root/'site';site.write_bytes(b'old nginx');link=root/'link';link.write_bytes(b'link placeholder')
            original=config.read_bytes();commands=[]
            def run(args,timeout=40):
                commands.append(args)
                if 'certbot' in args[0]:raise RuntimeError('simulated issuance failure')
            def atomic(path,data,mode=0o640,gid=None):path.write_bytes(data)
            with patch.multiple(domain_setup,CONFIG=config,SITE=site,LINK=link,STATE=root),patch.object(domain_setup,'run',side_effect=run),patch.object(domain_setup,'atomic',side_effect=atomic):
                with self.assertRaises(RuntimeError):domain_setup.apply_domain('example.com',{'origin':'https://8.8.8.8'})
            self.assertEqual(config.read_bytes(),original)
            self.assertEqual(site.read_bytes(),b'old nginx')
            self.assertIn(['/usr/bin/systemctl','restart','mk-gerencia'],commands)

    def test_success_preserves_ip_and_enables_only_validated_domain(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);config=root/'admin.json';config.write_text('{"origin":"https://8.8.8.8"}')
            site=root/'site';site.write_bytes(b'old nginx');link=root/'link';link.write_bytes(b'placeholder')
            def atomic(path,data,mode=0o640,gid=None):path.write_bytes(data)
            with patch.multiple(domain_setup,CONFIG=config,SITE=site,LINK=link,STATE=root),patch.object(domain_setup,'run') as run,patch.object(domain_setup,'health') as health,patch.object(domain_setup,'atomic',side_effect=atomic):
                domain_setup.apply_domain('example.com',{'origin':'https://8.8.8.8'})
            settings=json.loads(config.read_text())
            self.assertEqual(settings,{'origin':'https://8.8.8.8','domain':'example.com'})
            health.assert_called_once_with('example.com')
            self.assertIn(b'location /mkgerencia/',site.read_bytes())
            args=next(call.args[0] for call in run.call_args_list if 'certbot' in call.args[0][0])
            self.assertEqual(args[-2:],['example.com','--keep-until-expiring'])
