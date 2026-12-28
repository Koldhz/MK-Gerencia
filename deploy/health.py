"""Loopback Unix-socket readiness; never connects to the MikroTik."""
import json
import socket
import time
from pathlib import Path
from urllib.parse import urlsplit

if __name__=='__main__':
    host=urlsplit(json.loads(Path('/etc/mk-gerencia/admin.json').read_text())['origin']).netloc
    for attempt in range(15):
        try:
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(3);sock.connect('/run/mk-gerencia/panel.sock')
                sock.sendall(('GET /login HTTP/1.0\r\nHost: '+host+'\r\n\r\n').encode())
                assert b'200 OK' in sock.recv(256)
            break
        except (OSError,AssertionError):
            if attempt==14:raise
            time.sleep(1)
