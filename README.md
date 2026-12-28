# MK Gerência

**Gerencie usuários, planos PPPoE e, futuramente, DHCP no MikroTik sem complicação.**

Painel web gratuito, independente e auto-hospedado para pequenos provedores de internet. Não exige MK-Auth, não é ERP e não inclui faturamento.

Versão 0.5.2 — Community Edition, em homologação.

## O que já funciona

- Consultar, pesquisar e gerenciar clientes PPPoE e planos locais.
- Ver quem está conectado, IP, tempo de conexão e tráfego do concentrador.
- Desconectar uma sessão individual com confirmação.
- Usar contas de administrador e técnico, com permissões e conexão segura.

**Próximos recursos:** DHCP, histórico, múltiplos MikroTiks, diagnóstico, alertas de quedas coletivas e registro de ações. Veja o [planejamento](docs/ROADMAP.md).

## Como instalar

A instalação indicada é em uma máquina virtual dedicada com Ubuntu Server 24.04 LTS ou Debian 13. O painel é acessado pelo navegador.

[Guia rápido de instalação, backup e restauração](docs/GUIA_RAPIDO.md).

Para conhecer a interface em seu computador, com Python 3.12 ou superior:

```bash
python server.py
```

Acesse http://127.0.0.1:8086. A prévia é somente local e começa vazia. Não a exponha à rede. Para consultar um roteador, é necessário configurar `MK_ALLOWED_TARGETS` e a CA confiável (`MK_CA_FILE`, quando necessária).

## Documentação

| Preciso de ajuda com… | Guia |
| --- | --- |
| Instalar, conectar o MikroTik, fazer backup ou recuperar | [Guia rápido](docs/GUIA_RAPIDO.md) |
| Atualizar uma instalação existente | [Atualização](deploy/UPDATE.md) |
| Saber o que vamos desenvolver | [Roadmap](docs/ROADMAP.md) |
| Desenvolver e testar | [Arquitetura](docs/ARCHITECTURE.md) |
| Contribuir ou reportar uma falha | [Contribuir](CONTRIBUTING.md) / [Segurança](SECURITY.md) |
| Publicar o projeto | [Checklist](docs/PUBLIC_RELEASE.md) |

O RouterOS é a fonte dos dados. Clientes autenticados externamente sem secret local só aparecem quando possuem sessão observada. O painel não controla cadastro financeiro nem integra ERPs.

RouterOS 6.49 e 7 são os alvos de compatibilidade. A versão está em homologação; instalação Linux, atualização, recuperação e RouterOS real precisam ser testados antes do uso em produção. [Evidências](VALIDATION.md) e [histórico](RELEASE.md).

Licença MIT proposta, sujeita à confirmação dos direitos do código e dos assets visuais antes da publicação. Projeto independente, sem afiliação à MikroTik.

## English

Self-hosted operational panel for small ISPs using MikroTik RouterOS. Local PPPoE management is implemented; DHCP, multi-router support, connection history and outage detection are planned. No ERP or billing integration.
