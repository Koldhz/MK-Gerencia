# Política de segurança

A base comunitária 0.5.2 é uma prévia em homologação; não há SLA de suporte ou programa de recompensa.

## Reportar vulnerabilidades

Não abra issues públicas com credenciais, dados pessoais ou passos exploráveis. Assim que o repositório for publicado, habilite Private Vulnerability Reporting em Security > Advisories. Se não estiver disponível, procure o mantenedor por um canal privado previamente confirmado; não publique informações sensíveis enquanto aguarda resposta.

## Operar com segurança

- A prévia `server.py` permanece em loopback, sem autenticação de produção. Não faça port-forward para ela.
- Na implantação, restrinja o acesso à VM e à API-SSL por VPN/rede de gestão. Habilite somente os privilégios necessários; `write` e `sensitive` são destinados aos recursos administrativos que os exigem.
- Não desabilite a validação TLS. Confira a CA e identidade do roteador; preserve a chave de cifragem fora do Git.
- Proteja o estado do servidor e backups, inclusive arquivos de contas e de credenciais. Mantenha logs e exports sanitizados.
- Dados indisponíveis ou desatualizados não significam cliente offline ou inadimplente. Não automatize bloqueio financeiro com base na sessão do RouterOS.
- Antes da produção, homologue permissões, recovery, dependências atualizadas e regras de rede; habilite autenticação adicional quando disponível.

## Escopo pendente

Revisão independente, homologação Linux/RouterOS, ACME, análise de dependências e limites de capacidade em ambiente real não foram concluídas nesta edição pública.

