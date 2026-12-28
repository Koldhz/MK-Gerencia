import io
import os
import unittest
from unittest.mock import patch
from server import RouterAPI, encode_length, test_connection

class FakeSocket:
    def __init__(self, data): self.buffer=io.BytesIO(data); self.sent=b''
    def recv(self,n): return self.buffer.read(min(n, 3))
    def settimeout(self,n): pass
    def sendall(self,data): self.sent+=data

def sentence(*words):
    return b''.join(encode_length(len(w.encode()))+w.encode() for w in words)+b'\0'

class ProtocolTests(unittest.TestCase):
    def test_trap_is_drained_before_next_command(self):
        sock=FakeSocket(sentence('!trap','=message=denied')+sentence('!done')+sentence('!re','=name=test')+sentence('!done'))
        api=RouterAPI(sock)
        with self.assertRaisesRegex(ValueError,'API recusou'):api.command('/log/print')
        self.assertEqual(api.command('/ppp/profile/print'),[{'name':'test'}])
    def test_fragmented_response(self):
        sock=FakeSocket(sentence('!re','=version=6.49','=board-name=CCR')+sentence('!done'))
        self.assertEqual(RouterAPI(sock).command('/system/resource/print'),[{'version':'6.49','board-name':'CCR'}])
    def test_word_boundaries(self):
        for n in (0,1,127,128,16383,16384,65536):
            self.assertEqual(len(RouterAPI(FakeSocket(encode_length(n)+b'x'*n)).word()),n)
    def test_oversized_word(self):
        with self.assertRaises(ValueError): RouterAPI(FakeSocket(encode_length(65537))).word()
    def test_trap_redacts_message(self):
        with self.assertRaisesRegex(ValueError,'API recusou'):
            RouterAPI(FakeSocket(sentence('!trap','=message=confidential')+sentence('!done'))).command('/login')
    def test_old_login_rejected(self):
        with self.assertRaisesRegex(ValueError,'legado'):
            RouterAPI(FakeSocket(sentence('!done','=ret=challenge'))).command('/login')
    def test_target_denied_before_network(self):
        with patch.dict(os.environ, {'MK_ALLOWED_TARGETS':''}), patch('socket.create_connection') as connect:
            with self.assertRaisesRegex(ValueError,'não autorizado'): test_connection({'host':'127.0.0.1','port':8729})
            connect.assert_not_called()
    def test_hostname_denied(self):
        with self.assertRaises(ValueError): test_connection({'host':'localhost'})
    def test_authorized_admin_still_cannot_target_local_services(self):
        for host in ['127.0.0.1','169.254.169.254','0.0.0.0','224.0.0.1','::1','::ffff:127.0.0.1']:
            with patch('socket.create_connection') as connect:
                with self.assertRaises(ValueError):test_connection({'host':host},authorized=True)
                connect.assert_not_called()

if __name__=='__main__': unittest.main()
