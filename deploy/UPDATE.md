# Atualizar para MK Gerência 0.8.0

Para instalação existente 0.4.0 a 0.5.2, inclusive com patch de tutorial 0.4.1, em Ubuntu Server 24.04 LTS ou Debian 13. O atualizador não redefine senha, não executa bootstrap, não modifica cadastros do MikroTik e não remove a conexão. Não execute install.sh para atualizar.

Copie **os dois arquivos abaixo** por SFTP/SCP para a mesma pasta na VM. Se `ls` não mostrar ambos, transfira antes de executar.

```bash
sha256sum -c mk-gerencia-update-0.8.0-ubuntu-24.04.tar.gz.sha256
tar -xzf mk-gerencia-update-0.8.0-ubuntu-24.04.tar.gz
cd mk-gerencia-update-0.8.0-ubuntu-24.04
sudo bash deploy/update.sh
```

O processo confere hashes internos, executa testes locais, instala Certbot do apt oficial, copia o runtime para uma nova release e pausa o serviço brevemente. Faz backup privado em `/var/backups/mk-gerencia/DATA-ID`, preservando `/etc/mk-gerencia`, `/var/lib/mk-gerencia` e nginx; então troca o link current e verifica a resposta do login por socket Unix. O banco de contas não muda de esquema. A 0.8.0 cria `operations.db` para histórico, alertas e registro de ações, e o MikroTik já conectado continua funcionando. A CA privada, credenciais criptografadas e contas permanecem nos diretórios originais.

Se a nova versão não responder, o script tenta restaurar o link anterior e reiniciar o serviço. Não remove automaticamente uma release parcialmente copiada para tentar novamente: confira o journal e o backup antes de repetir. Após sucesso, entre novamente e use Ctrl+F5. Confirme nome do provedor, clientes, permissões e atualização automática.

## O que muda na 0.8.0

- Novas telas: DHCP, Monitoramento, Alertas, Histórico, Relatórios, Registro de ações e Backup.
- O MikroTik atual aparece como "MikroTik principal". Mude o nome e o local em Configurações.
- O histórico começa a contar a partir da atualização. O painel passa a consultar o MikroTik em segundo plano a cada 60 segundos; o intervalo pode ser alterado.
- Reservas DHCP usam a permissão write. O ping do diagnóstico precisa de **test** no grupo exclusivo da API.
- Ao reverter para 0.5.2, o MikroTik principal continua conectado. Os demais e o histórico ficam guardados, mas só aparecem na 0.8.0.

## Configurações úteis

1. Em Configurações → Tráfego atual, escolha a WAN/uplink e salve. Compare RX/TX com WinBox → Interfaces. Download = RX, upload = TX na interface escolhida; outra topologia pode inverter o significado em relação ao cliente.
2. Para Mostrar senha PPPoE, em WinBox → System → Users → Groups, adicione **sensitive** ao grupo exclusivo da API, mantendo read/write/api. Não altere grupos compartilhados sem revisar os usuários. A senha só é consultada ao clicar, para administrador.
3. O gerador é para configuração inicial de outro roteador. **Não execute novamente na CCR que já funciona.** Ele aborta se API-SSL já está ativa ou o usuário já existe. Não usa digest-algorithm, incompatível com o RouterOS 6.49 observado. Cria CA, certificado de servidor, grupo e usuário exclusivo, restringindo origem /32. O .rsc contém a senha informada: apague esse arquivo da CCR e do computador após usar. Baixe e envie somente o .crt da CA no formulário.
4. Em Configurações → Acesso pelo domínio, preencha somente o domínio e aceite os termos para emitir o certificado. Exemplo de URL final: `https://seu-dominio.com.br/mkgerencia/`.

## Domínio

Requer registro A público apontando diretamente para o IP informado na instalação, sem outro destino A/AAAA ou proxy/CDN. O assistente não altera o DNS da empresa. TCP 80 e 443 devem chegar à VM. A porta 80 é usada para o desafio HTTP-01 e deve ficar disponível para renovação; outras URLs HTTP redirecionam para HTTPS. Não altera firewall ou NAT automaticamente.

A emissão pode levar até cinco minutos. O reinício do serviço pode pedir novo login; entre pelo IP, abra Configurações e consulte o andamento. O acesso por IP é mantido com sua CA atual; no domínio o certificado é público. Só o caminho `/mkgerencia/` atende o painel no domínio. O assistente usa nginx próprio e recusa outros sites habilitados além do default da distribuição e do MK Gerência. Alterar um domínio já ativado para outro exige revisão manual.

A renovação pública usa `certbot.timer` e um deploy hook fixo que valida/recarrega nginx. Confira `systemctl status certbot.timer mk-gerencia-domain.path` e, após emissão, faça `sudo certbot renew --dry-run` em sua homologação. Diagnóstico: `journalctl -u mk-gerencia-domain` e `/var/log/letsencrypt/letsencrypt.log`. Falha na emissão/configuração tenta restaurar nginx e admin.json; o acesso por IP permanece como alternativa. Certificados emitidos não são apagados na reversão.

## Reverter

Se ainda não ativou domínio, use o caminho de backup exibido pelo atualizador:

```bash
sudo bash deploy/rollback.sh /var/backups/mk-gerencia/DATA-ID
```

Se ativou domínio, volte primeiro ao acesso IP e só então reverta o código:

```bash
sudo python3 deploy/revert-domain.py
sudo bash deploy/rollback.sh /var/backups/mk-gerencia/DATA-ID
```

A reversão do código preserva dados atuais, pois não há migração destrutiva. Para recuperação completa, pare mk-gerencia e restaure **config e state do mesmo backup** com donos e permissões originais; isso descarta alterações de contas/preferências posteriores ao backup. Antes, guarde uma cópia privada do estado atual. Não restaure somente router.enc sem credentials.key. Teste restauração em VM isolada, com saída para o MikroTik bloqueada.

## Aceite na VM

- Login, ausência do código de ativação após primeiro acesso, nome persistente e restrições do técnico.
- Atualização de 20 s e ícone manual, filtros, ordenação e senha individual somente admin.
- Planos default ocultos; tráfego da interface comparado com WinBox.
- Reinício da VM sem perder usuários, conexão e preferências.
- Domínio, login em /mkgerencia/, certificado confiável, renovação simulada e retorno ao IP.
- Escritas PPPoE/plano somente em cadastros descartáveis autorizados. Não há ensaio de escrita nova em CCR real nesta entrega.

Pacote para homologação; testes locais não comprovam execução de systemd/nginx/Certbot na sua VM. Não há garantia absoluta de segurança.

## Ajustes 0.5.2

Login centralizado com fundo de fibra óptica, fontes maiores, nome do provedor em Configurações, busca acima do card de clientes e ações padronizadas. Detalhes ocupa a linha; Derrubar conexão tem fundo vermelho. Após atualizar, use Ctrl+F5 e confira esses fluxos no celular. Reversão para 0.5.1 mantém domínio e dados usando o backup do atualizador. Sem migração de banco.

## Histórico: ajustes 0.5.1

- Olho no login para mostrar/ocultar a senha digitada (oculta por padrão).
- Ordenação única por conexões recentes, além de mais tempo conectado.
- Gerador com escolha explícita V6 (6.49) ou V7; o script aborta antes de alterar a CCR se a versão não corresponder. A API usada pelo painel é a API nativa TLS em ambas.
- Derrubar conexão disponível para admin e técnico. Confirmação obrigatória; remove somente sessões PPPoE ativas do login selecionado, inclusive sessões sem secret local. Não apaga nem bloqueia o cadastro. O equipamento pode reconectar imediatamente. Sem sessão ativa, não há escrita. Se o transporte falhar, confira a lista antes de repetir: pode ter ocorrido desconexão parcial.
- Resposta de senha ausente ou formada só por asteriscos deixa de ser exibida como senha real. O administrador recebe orientação de permissão. A senha real só pode ser exibida quando o MikroTik a fornece.

### Liberar a senha PPPoE na CCR já conectada

Abra Configurações → Já tenho a API configurada → Gerar ajuste de permissões. Informe o **usuário dedicado da API** e V6/V7, copie o bloco e execute no WinBox com administrador. O script cria um grupo exclusivo read/write/api/sensitive e o atribui somente a esse usuário; não altera certificado, senha, porta ou IP permitido. Por proteção, recusa usuário admin e contas cujo grupo atual não comece com mk-. Nesses casos confira manualmente em System → Users → Groups e marque sensitive somente no grupo apropriado. Não execute o gerador de instalação inicial na API que já funciona.

Consulte Mostrar senha PPPoE novamente. Se a senha verdadeira for composta apenas por asteriscos, o painel não consegue distingui-la de uma resposta ocultada: confira no WinBox. Contas técnicas continuam sem acesso à consulta de senha.

Reversão de 0.5.1 para 0.5.0 preserva o domínio. Para voltar a 0.4.0, primeiro reverta o domínio conforme explicado acima.
