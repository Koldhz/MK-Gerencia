# Guia rápido

## 1. Instalar

Você precisa de uma máquina virtual dedicada com Ubuntu Server 24.04 LTS ou Debian 13, conexão com a rede de gerenciamento do MikroTik e acesso administrativo à VM.

Quando o pacote estiver disponível em uma release revisada, baixe o arquivo de instalação e o arquivo SHA-256. Na versão atual, quem tem o código pode gerar os arquivos com:

```bash
python tools/package.py --target ubuntu-24.04
```

Os arquivos ficam na pasta dist. Copie os dois para a VM e execute:

```bash
sha256sum -c mk-gerencia-0.8.0-ubuntu-24.04.tar.gz.sha256
tar -xzf mk-gerencia-0.8.0-ubuntu-24.04.tar.gz
cd mk-gerencia-0.8.0-ubuntu-24.04
sudo bash deploy/install.sh
```

Se a verificação SHA-256 falhar, não prossiga. O script instala os componentes, configura o serviço e mostra o endereço do painel e o código de ativação.

1. Guarde o código de ativação em local seguro.
2. Importe a CA pública do painel, conferindo a impressão digital exibida no terminal. Não ignore alertas de certificado.
3. Abra o endereço HTTPS informado pelo instalador e entre com as credenciais iniciais exibidas.
4. Cadastre sua nova senha.

Não instale diretamente no servidor Proxmox. Mantenha o painel e a API-SSL na rede de gerenciamento ou VPN. Mais detalhes: [Ubuntu](../deploy/UBUNTU.md) e [Debian](../deploy/DEBIAN.md).

## 2. Conectar o MikroTik

1. Abra Configurações no painel.
2. Se já tem uma API-SSL configurada, informe IP, porta, usuário dedicado, senha e CA pública.
3. Caso contrário, use o assistente para gerar a configuração inicial e revise os comandos antes de executá-los no WinBox.
4. Clique em Testar conexão e depois em Salvar.
5. Confira os clientes e planos com o WinBox.

O teste não altera clientes. Não execute o gerador inicial novamente em um roteador já configurado.

Para adicionar outro MikroTik, repita o processo escolhendo **Um novo MikroTik** e dando um nome e um local.

O ping do diagnóstico precisa da permissão `test`. Se quiser usá-lo, abra WinBox → System → Users → Groups e marque **test** no grupo exclusivo da API.

## 3. Fazer backup

1. Abra **Backup** e defina a senha dos backups. **Sem essa senha não há como restaurar.** Guarde-a fora da VM.
2. Clique em **Criar backup agora** e baixe o arquivo.
3. Se quiser, use **Agendar** para criar cópias automáticas.

O arquivo é cifrado e contém contas, conexões, preferências, histórico e registro de ações. As cópias agendadas ficam na própria VM; baixe uma regularmente para outro lugar.

**Não entram no backup:** a configuração do MikroTik, o domínio e os certificados da VM. Faça o backup do equipamento separadamente. Um backup completo da VM pelo sistema de virtualização continua recomendado.

O atualizador também cria uma cópia privada em `/var/backups/mk-gerencia/` antes de trocar a versão.

## 4. Restaurar

1. Em **Backup**, use **Enviar arquivo** ou escolha um arquivo da lista.
2. Informe a senha e confira a data, a versão e o conteúdo mostrados.
3. Digite `RESTAURAR` para confirmar. O painel guarda antes uma cópia do estado atual.
4. Entre novamente com uma conta do backup e confira os MikroTiks.

Para mudar de servidor, instale o painel na nova VM, faça o primeiro acesso e restaure o arquivo. Não deixe as duas VMs ligadas ao mesmo tempo sem necessidade.

Se o problema aconteceu durante uma atualização, consulte [como reverter a versão](../deploy/UPDATE.md).

## 5. Atualizar

Use o pacote de atualização correspondente à versão e siga [Atualização](../deploy/UPDATE.md). Não execute o instalador de uma instalação nova sobre o painel existente.

## Se não funcionar

- Painel não abre: confira IP, rede e certificado.
- MikroTik não conecta: confira IP, porta API-SSL, usuário, senha, CA e firewall.
- Cliente não aparece: confira se há cadastro ou sessão no equipamento.

Ao pedir ajuda, nunca envie arquivos de backup, chaves privadas, senhas ou dados reais de assinantes.
