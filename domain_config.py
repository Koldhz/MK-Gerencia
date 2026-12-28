"""Strict domain validation shared by the unprivileged API and root helper."""
import ipaddress
import re
import socket


def domain_name(value):
    if not isinstance(value, str): raise ValueError('Informe somente o domínio, sem https ou caminho.')
    name = value.strip().lower()
    if len(name) > 253 or len(name.split('.')) < 2 or not all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', part) for part in name.split('.')) or not re.fullmatch('[a-z]{2,63}', name.split('.')[-1]):
        raise ValueError('Informe um domínio válido, sem https, porta ou caminho.')
    if name.endswith(('.localhost','.local','.internal','.test','.invalid','.example')):
        raise ValueError('Use um domínio público.')
    return name


def check_dns(domain, expected):
    address = ipaddress.ip_address(expected)
    if address.version != 4 or not address.is_global: raise ValueError('O IP de acesso da instalação precisa ser um IPv4 público para ativar o domínio.')
    try:
        records = {r[4][0] for r in socket.getaddrinfo(domain, 443, type=socket.SOCK_STREAM)}
    except socket.gaierror:
        raise ValueError('DNS não encontrado. Crie o registro A do domínio apontando para o IP público desta VM.') from None
    if records != {str(address)}:
        raise ValueError('DNS divergente. O registro A deve apontar somente para o IP público desta VM; remova AAAA ou proxy/CDN antes de configurar.')
    return str(address)
