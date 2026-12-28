# Arquitetura e organização do código

## Visão geral

```mermaid
flowchart LR
    Browser[Navegador HTML/CSS/JS] -->|HTTPS| Proxy[nginx]
    Proxy -->|socket Unix| Panel[Flask / Gunicorn]
    Panel --> Accounts[(SQLite: contas e preferências)]
    Panel --> Credentials[Credenciais cifradas]
    Panel -->|API-SSL: TLS validado| Router[MikroTik RouterOS]
    Panel --> Snapshot[Normalização + cache de consulta]
```

A implantação autenticada usa um worker Gunicorn com quatro threads. O cache e as sessões de autenticação ficam em memória; reiniciar o processo pode invalidar sessões e apagar observações que não tenham sido persistidas. Não aumente workers sem substituir esse armazenamento e revisar a concorrência.

A prévia local segue um caminho distinto: navegador → `server.py` (HTTP de loopback) → RouterOS autorizado. Ela não usa a implantação autenticada nem habilita escritas. Não deve ser publicada na rede.

## Diretórios e componentes

| Caminho | Responsabilidade |
| --- | --- |
| `server.py` | Implementação do protocolo RouterOS API, conexão TLS, coleta e servidor local de prévia. |
| `panel.py` | Flask: autenticação, autorização, rotas, cache de consultas, configuração e ações. |
| `accounts.py` | Contas, hashes de senha e preferências em SQLite. |
| `router_actions.py` | Operações permitidas no RouterOS e leitura de tráfego. |
| `snapshot.py` | Normaliza secrets, sessões PPPoE, perfis e logs; registra transições observadas no cache. |
| `live_sessions.py`, `topology.py` | Sessões da prévia e funções de associação de observações. |
| `domain_config.py` | Validação de domínio. |
| `web/` | Interface HTML, CSS e JavaScript, sem processo de build. |
| `deploy/` | Instalação, serviços systemd, certificados, atualização, saúde e rollback. |
| `tests/` | Testes Python e JavaScript com dados sintéticos. |
| `tools/package.py` | Empacotamento por lista explícita de arquivos e SHA-256. |

## Fluxo atual de dados

1. O administrador informa IP, porta, usuário, senha e CA do RouterOS.
2. A implantação autenticada testa login e consultas através da API-SSL. A prévia também exige destino presente na allowlist do ambiente.
3. Na implantação, o administrador confirma salvar a conexão; as credenciais ficam cifradas no servidor.
4. O backend consulta secrets, sessões PPPoE, perfis, recursos do roteador e logs. A interface de tráfego é opcional.
5. A interface recebe um snapshot normalizado; ações administrativas percorrem rotas autenticadas e comandos específicos, não um terminal livre.

RouterOS é a fonte do estado observado. O código atual não consulta leases DHCP, cadastro financeiro ou histórico completo de autenticações RADIUS. O projeto não integra ERPs; a coleta de rede e o histórico observado precisam indicar sua origem e validade.

## Pontos de evolução técnica

- Extrair coletores por tecnologia, começando por DHCP somente leitura, sem alterar o fluxo PPPoE existente.
- Modelar identidade como assinante, acesso e dispositivo; usar identificadores por roteador, e não simplesmente IP ou MAC.
- Persistir eventos de observação sem transformar falhas de coleta em eventos de desconexão.
- Adotar autorização granular, auditoria durável e restrição de saída da VM para as redes/portas de gerenciamento. Na implantação atual o administrador pode configurar destinos e o backend aplica validações de endereço/TLS; uma allowlist explícita de produção é um endurecimento recomendado, além do firewall.
- Separar armazenamento e coleta agendada quando o histórico e múltiplos MikroTiks forem implementados.

Não há promessa de capacidade ou certificação de segurança. Consulte [SECURITY.md](../SECURITY.md), [VALIDATION.md](../VALIDATION.md) e [PUBLIC_RELEASE.md](PUBLIC_RELEASE.md).

## Testes locais (desenvolvimento)

Use Python 3.12+ com Flask e cryptography para os testes da implantação. No Ubuntu 24.04, as dependências estão nos pacotes oficiais `python3-flask` e `python3-cryptography`. Os testes web usam Node.js 20+.

```bash
python -m unittest discover -s tests -v
node --check web/app.js
node --check web/features.js
node --check web/management.js
node --check web/login.js
node --test tests/ui.test.cjs
```

Os dados de teste são sintéticos. Não execute testes contra roteadores de produção.
