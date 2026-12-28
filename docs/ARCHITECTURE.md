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
    Collector[Coleta em segundo plano] --> Router
    Collector --> History[(SQLite: histórico, alertas e registro)]
```

A implantação autenticada usa um worker Gunicorn com quatro threads. O cache e as sessões de autenticação ficam em memória; reiniciar o processo encerra os logins. O histórico, os alertas e o registro de ações ficam em `operations.db`. A coleta em segundo plano roda dentro desse worker: não aumente workers sem revisar a concorrência.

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
| `network.py` | Normaliza DHCP, pools, interfaces, saúde do equipamento e sessões. |
| `operations.py` | Histórico, alertas, monitoramento, relatórios e registro de ações em SQLite. |
| `backup.py` | Arquivo de backup cifrado do painel e restauração. |
| `simulator.py`, `demo.py` | RouterOS simulado em memória e demonstração local. Não são instalados na VM. |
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

RouterOS é a fonte do estado observado. O código não consulta cadastro financeiro nem histórico de autenticações RADIUS. O projeto não integra ERPs; a coleta de rede e o histórico observado precisam indicar sua origem e validade.

## Como a coleta interpreta a rede

- Uma falha de coleta nunca vira desconexão. O período fica marcado como sem coleta.
- Mudanças percebidas depois de um período sem coleta são gravadas com horário aproximado e não geram alerta de queda coletiva.
- A queda coletiva é agrupada por interface somente quando a associação é inequívoca. O painel não afirma a causa física.
- Cada MikroTik tem identificadores próprios (`rN:`), credencial cifrada e trava de escrita. Uma ação alcança apenas o equipamento do item escolhido.
- Um valor que o equipamento não informou aparece como desconhecido, nunca como zero.

## Pontos de evolução técnica

- Autorização mais granular que administrador e técnico.
- Lista explícita de destinos permitidos em produção, além do firewall. Hoje o administrador configura os destinos e o backend valida endereço e TLS.

Não há promessa de capacidade ou certificação de segurança. Consulte [SECURITY.md](../SECURITY.md), [VALIDATION.md](../VALIDATION.md) e [PUBLIC_RELEASE.md](PUBLIC_RELEASE.md).

## Testes locais (desenvolvimento)

Use Python 3.12+ com Flask e cryptography para os testes da implantação. No Ubuntu 24.04, as dependências estão nos pacotes oficiais `python3-flask` e `python3-cryptography`. Os testes web usam Node.js 20+.

```bash
python -m unittest discover -s tests -v
node --check web/app.js
node --check web/features.js
node --check web/management.js
node --check web/operations.js
node --check web/login.js
node --test tests/ui.test.cjs
```

A CI também instala, atualiza, restaura e reverte o painel em uma máquina descartável (`tests/deploy_check.py`). Não rode esse roteiro em uma instalação em uso.

`tests/browser-review.cjs` é um roteiro manual antigo, fora da CI, e precisa de ajustes antes de ser usado.

Os dados de teste são sintéticos. Não execute testes contra roteadores de produção.
