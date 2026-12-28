# Instalação nova — Ubuntu Server 24.04 LTS

Use VM dedicada no Proxmox. Para instalação existente, siga UPDATE.md. O instalador recusa dados/configuração existentes e a porta 443 ocupada; não apaga outro site.

Copie o arquivo e o SHA256 para a mesma pasta na VM:

```bash
sha256sum -c mk-gerencia-0.8.0-ubuntu-24.04.tar.gz.sha256
tar -xzf mk-gerencia-0.8.0-ubuntu-24.04.tar.gz
cd mk-gerencia-0.8.0-ubuntu-24.04
sudo bash deploy/install.sh
```

Confirme o IP de acesso sugerido. Atrás de NAT, informe o IP público usado para acessar e encaminhe portas necessárias. O script instala dependências oficiais apt (Universe no Ubuntu), valida testes, cria serviço, contas e certificados e imprime o endereço de acesso. Não altera regras de firewall, NAT, SSH ou o MikroTik.

Primeiro acesso: admin / mkgerencia mais o código único exibido na instalação. A senha padrão sozinha não ativa a conta. Troque por senha de no mínimo 12 caracteres com maiúscula, minúscula, número e símbolo. O código é invalidado após essa troca e deixa de aparecer no login. Novos usuários também precisam trocar a senha temporária.

HTTPS por IP usa uma CA exclusiva. Copie somente mk-gerencia-ca.crt e confira a impressão digital exibida no console; importe essa CA confiável no dispositivo antes de entrar. Não ignore alertas TLS nem copie chaves privadas. O timer mk-gerencia-tls renova o certificado do IP; a CA privada deverá ser substituída antes de vencer.

Após entrar, use Configurações para gerar os comandos iniciais da API-SSL (ou use dados existentes), baixar a CA em Files do WinBox, testar e salvar. O teste é somente leitura. Ações administrativas exigem read/write/api; exibir senhas PPPoE exige sensitive. Escolha a interface de tráfego; opcionalmente configure domínio conforme UPDATE.md. Certbot fará HTTPS público após DNS/portas e emissão aprovados.

O serviço roda sem privilégios como mk-gerencia, atrás de nginx, com credenciais criptografadas em /var/lib/mk-gerencia/router.enc e chave em /etc/mk-gerencia/credentials.key. Contas usam hashes e SQLite. O serviço privilegiado de domínio aceita somente um domínio validado e executa comandos fixos, sem shell fornecido pelo navegador. Acesso root ou comprometimento do processo autorizado ainda dá acesso às credenciais utilizáveis; proteja a VM e os backups.

Diagnóstico: `systemctl status mk-gerencia nginx mk-gerencia-tls.timer certbot.timer mk-gerencia-domain.path` e `journalctl -u mk-gerencia`. Consulte UPDATE.md para backup, recuperação, domínio e roteiro de homologação. Não publique server.py: ele é apenas a prévia local.

A validação local está em VALIDATION.md. Emissão ACME, instalação/atualização via systemd e as novas leituras no RouterOS físico precisam ser homologadas na VM de destino.
