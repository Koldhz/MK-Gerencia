# MK Gerência

**Gerencie clientes PPPoE, planos e DHCP no MikroTik sem complicação.**

Painel web gratuito, independente e auto-hospedado para pequenos provedores de internet. Não exige MK-Auth, não é ERP e não inclui faturamento.

Versão 0.8.0 — Community Edition, em homologação.

![Visão geral do painel com dados fictícios](docs/painel.jpg)

## O que ele faz

- **Clientes e planos PPPoE:** criar, editar, trocar plano, bloquear e desconectar com confirmação.
- **DHCP:** ver equipamentos, reservas e uso dos pools; reservar ou editar um IP com verificação de conflito.
- **Vários MikroTiks:** cada um com nome e local, juntos na mesma tela ou filtrados.
- **Histórico:** conexões, desconexões e mudanças de DHCP, coletadas mesmo com o navegador fechado.
- **Diagnóstico do cliente:** situação, interface, limite do plano, desconexões, logs e ping.
- **Alertas:** quedas coletivas, MikroTik sem resposta, interface parada ou saturada, CPU, memória e pool cheio.
- **Relatórios e registro de ações:** na tela e em CSV, com quem fez, o quê e quando.
- **Backup do painel:** arquivo cifrado, agendamento e restauração guiada.
- **Contas de administrador e técnico**, com permissões diferentes.

## Experimentar sem MikroTik

A demonstração usa dois MikroTiks simulados e dados fictícios. Ela só abre no seu computador e apaga tudo ao fechar.

```bash
python -m pip install flask cryptography
python demo.py
```

Abra http://127.0.0.1:8087 e entre com a senha mostrada no terminal.

## Como instalar

A instalação indicada é em uma máquina virtual dedicada com Ubuntu Server 24.04 LTS ou Debian 13. O painel é acessado pelo navegador.

[Guia rápido de instalação, backup e restauração](docs/GUIA_RAPIDO.md).

Também existe uma prévia somente leitura, sem dependências além do Python 3.12 ou superior:

```bash
python server.py
```

Acesse http://127.0.0.1:8086. A prévia é somente local e começa vazia. Não a exponha à rede. Para consultar um roteador, é necessário configurar `MK_ALLOWED_TARGETS` e a CA confiável (`MK_CA_FILE`, quando necessária).

## Documentação

| Preciso de ajuda com… | Guia |
| --- | --- |
| Instalar, conectar o MikroTik, fazer backup ou recuperar | [Guia rápido](docs/GUIA_RAPIDO.md) |
| Atualizar uma instalação existente | [Atualização](deploy/UPDATE.md) |
| Ver o que já foi feito e o que falta | [Roadmap](docs/ROADMAP.md) |
| Desenvolver e testar | [Arquitetura](docs/ARCHITECTURE.md) |
| Contribuir ou reportar uma falha | [Contribuir](CONTRIBUTING.md) / [Segurança](SECURITY.md) |
| Publicar o projeto | [Checklist](docs/PUBLIC_RELEASE.md) |

O RouterOS é a fonte dos dados. Clientes autenticados externamente sem secret local só aparecem quando possuem sessão observada. O painel não controla cadastro financeiro nem integra ERPs.

RouterOS 6.49 e 7 são os alvos de compatibilidade. A versão está em homologação. Os recursos foram testados com um RouterOS simulado; teste em um equipamento real de laboratório antes de usar em produção. [Evidências](VALIDATION.md) e [histórico](RELEASE.md).

[Licença MIT](LICENSE). Projeto independente, sem afiliação à MikroTik.

## English

Self-hosted operational panel for small ISPs using MikroTik RouterOS. PPPoE and DHCP management, multiple routers, connection history, diagnostics, outage alerts, reports and encrypted panel backups. Run `python demo.py` to try it with synthetic data. Tested against a simulated RouterOS only; validate on lab hardware before production. No ERP or billing integration.
