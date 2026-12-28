# Release 0.8.0

Gestão de DHCP com reservas e verificação de conflito; vários MikroTiks com nome e local; histórico de conexões coletado em segundo plano; diagnóstico individual com ping opcional; quedas coletivas e alertas com limites configuráveis e silêncio para manutenção; monitoramento de equipamentos e interfaces; relatórios em CSV; registro de ações; backup cifrado com agendamento e restauração guiada; demonstração local com dados fictícios.

Preserva contas, conexão, certificados e domínio da 0.5.2. Classificação: **homologação**. Testada com RouterOS simulado; RouterOS real, ACME e Debian 13 ainda não foram ensaiados. Detalhes em VALIDATION.md.

## Histórico: release 0.5.2

Login centralizado com imagem local de fibra óptica; tipografia ampliada; edição do nome do provedor em Configurações; busca de clientes na visão geral; Ver todos destacado; Detalhes maior e demais ações uniformes, com desconexão em vermelho.

Atualização inclui a imagem nas rotas públicas, manifesto e cópia de assets. Preserva contas, conexão, certificados e esquema de banco. Classificação: validação local concluída; aplicação e reversão em VM Linux ainda não ensaiadas nesta revisão.

## Histórico: release 0.5.1

Olho no login; ordenação simplificada; gerador V6/V7 com guarda de versão; comando restrito para atribuir grupo read/write/api/sensitive ao usuário dedicado da API existente. Resposta ausente/asteriscos agora explica por que a senha não foi revelada; não transforma asteriscos em uma senha recuperável.

Admin e técnico podem encerrar sessões PPPoE do cliente selecionado, com confirmação, sem remover secret. Backend resolve login e IDs, valida serviço/nome de todas as sessões antes da primeira remoção e não repete automaticamente em falhas. Permissões de excluir/editar secrets e consultar senhas continuam exclusivas do admin.

Pacote atualiza 0.4.0/0.5.0 preservando dados. A reversão para 0.5.0 mantém domínio; retorno para 0.4 exige desativação do domínio. Validação local; sem escrita executada na CCR real.

## Histórico: release 0.5.0

Reorganização compacta do painel e ações responsivas, remoção de PON/VLAN, ocultação de perfis internos default, logs por severidade e preferências persistidas. Senha PPPoE individual consultada somente pelo administrador; não é incluída em listagens, cache, banco ou logs.

Visão geral: seis cartões, atualização automática de 20 s e ícone manual; tráfego instantâneo RX/TX de interface selecionada. Clientes: tempo conectado nos detalhes e ordenação crescente/decrescente, offline ao final. Configurações substitui o nome Roteadores.

Gerador RouterOS: certificados, CA pública, grupo e usuário dedicado; escape de literais, origem /32, TLS 1.2, sem digest-algorithm rejeitado pelo RouterOS 6.49. Preserva API já ativa abortando a configuração inicial.

Domínio: DNS direto para VM dedicada, certificado público Certbot, /mkgerencia/, renovação automática, serviço privilegiado separado e comandos fixos, validação de domínio/DNS, backup e tentativa de reversão. IP continua disponível. Não automatiza DNS, firewall/NAT nem compartilhamento com site externo. Uma mudança posterior para outro domínio exige revisão operacional.

Instalação nova e atualização da versão 0.4.0 com backup privado, release separada, health check e reversão. Não reinstala contas, não altera versão do esquema SQLite e não gera dados demonstrativos no runtime.

Classificação: validação local concluída; **homologação 0.5.0 em Ubuntu/CCR/ACME pendente**. Detalhes em VALIDATION.md e deploy/UPDATE.md. Arquivos históricos 0.4.0 e tutorial 0.4.1 preservados.
