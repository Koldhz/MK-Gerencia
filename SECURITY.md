# Política de segurança

A versão 0.8.0 é uma prévia em homologação; não há SLA de suporte ou programa de recompensa.

## Reportar vulnerabilidades

Não abra issues públicas com credenciais, dados pessoais ou passos exploráveis. Use **Security → Report a vulnerability** neste repositório. Se não estiver disponível, procure o mantenedor por um canal privado previamente confirmado; não publique informações sensíveis enquanto aguarda resposta.

## Operar com segurança

- A prévia `server.py` permanece em loopback, sem autenticação de produção. Não faça port-forward para ela.
- Na implantação, restrinja o acesso à VM e à API-SSL por VPN/rede de gestão. Habilite somente os privilégios necessários; `write` e `sensitive` são destinados aos recursos administrativos que os exigem.
- Não desabilite a validação TLS. Confira a CA e identidade do roteador; preserve a chave de cifragem fora do Git.
- Mantenha a VM atualizada. A instalação usa Flask, Werkzeug e cryptography dos pacotes apt, corrigidos pela distribuição. Não os troque pelas mesmas versões do PyPI (3.0.2, 3.0.1 e 41.0.7), que têm vulnerabilidades conhecidas.
- Proteja o estado do servidor e backups, inclusive arquivos de contas e de credenciais. Mantenha logs e exports sanitizados.
- O backup do painel é cifrado com a senha definida pelo administrador. Use uma senha longa e guarde-a separada do arquivo.
- O registro de ações não guarda senhas. Quem tem root na VM pode alterá-lo; ele não substitui um log externo.
- Dados indisponíveis ou desatualizados não significam cliente offline ou inadimplente. Não automatize bloqueio financeiro com base na sessão do RouterOS.
- Antes da produção, homologue permissões, recovery, dependências atualizadas e regras de rede; habilite autenticação adicional quando disponível.

## Escopo pendente

Revisão independente, homologação em RouterOS real, ACME, análise de dependências e limites de capacidade em ambiente real não foram concluídas nesta edição pública.

