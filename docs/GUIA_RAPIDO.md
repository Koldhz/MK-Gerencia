# Guia rápido

## 1. Instalar

Você precisa de uma máquina virtual dedicada com Ubuntu Server 24.04 LTS ou Debian 13, conexão com a rede de gerenciamento do MikroTik e acesso administrativo à VM.

Quando o pacote estiver disponível em uma release revisada, baixe o arquivo de instalação e o arquivo SHA-256. Na versão atual, quem tem o código pode gerar os arquivos com:

```bash
python tools/package.py --target ubuntu-24.04
```

Os arquivos ficam na pasta dist. Copie os dois para a VM e execute:

```bash
sha256sum -c mk-gerencia-0.5.2-ubuntu-24.04.tar.gz.sha256
tar -xzf mk-gerencia-0.5.2-ubuntu-24.04.tar.gz
cd mk-gerencia-0.5.2-ubuntu-24.04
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

## 3. Fazer backup

**Método mais simples disponível hoje:** faça um backup completo da VM dedicada pelo seu sistema de virtualização (por exemplo, Proxmox, se utilizado).

- Use um destino de backup privado, separado da VM, com espaço suficiente.
- Agende backups regulares e guarde ao menos uma cópia independente.
- Para obter uma cópia consistente, prefira backup da VM desligada numa janela de manutenção, ou um método de backup consistente homologado pelo operador.
- O backup contém contas do painel, conexão cifrada, chave de cifragem, configurações e certificados. Proteja-o como informação confidencial.

O atualizador também cria um backup privado em `/var/backups/mk-gerencia/` antes de trocar a versão. Esse backup fica no servidor e não substitui uma cópia fora dele.

**Importante:** o backup do painel não contém necessariamente a configuração completa nem os cadastros do MikroTik. O backup do equipamento deve ser feito separadamente.

## 4. Restaurar

1. Identifique o backup da VM e a data desejada.
2. Antes de substituir uma VM em uso, faça uma cópia dela para permitir voltar atrás.
3. Restaure inicialmente como outra VM, com a rede de produção isolada para evitar conflito de IP e acesso ao MikroTik.
4. Verifique se o painel abre, se as contas funcionam e se as configurações foram recuperadas.
5. Só então substitua a VM antiga, evitando executar ambas simultaneamente na mesma rede.

Se o problema aconteceu durante uma atualização do painel, consulte [como reverter a versão](../deploy/UPDATE.md). A recuperação manual de arquivos precisa manter a chave e os dados cifrados do mesmo backup.

Ainda não existe um botão ou assistente próprio de backup/restauração no MK Gerência. É uma melhoria planejada; o método atual mais simples é o backup integral da VM. Os procedimentos precisam ser homologados em ambiente isolado.

## 5. Atualizar

Use o pacote de atualização correspondente à versão e siga [Atualização](../deploy/UPDATE.md). Não execute o instalador de uma instalação nova sobre o painel existente.

## Se não funcionar

- Painel não abre: confira IP, rede e certificado.
- MikroTik não conecta: confira IP, porta API-SSL, usuário, senha, CA e firewall.
- Cliente não aparece: confira se há cadastro ou sessão no equipamento.

Ao pedir ajuda, nunca envie arquivos de backup, chaves privadas, senhas ou dados reais de assinantes.
