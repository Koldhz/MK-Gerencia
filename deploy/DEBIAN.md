# Debian 13

O mesmo instalador da versão 0.5.2 aceita Debian 13 com systemd. Use uma VM dedicada; nunca o host Proxmox. Os procedimentos, segurança e recursos são os mesmos de UBUNTU.md, com dependências apt oficiais do Debian. O arquivo com sufixo ubuntu-24.04 também contém o instalador comum e pode ser usado no Debian 13; a verificação de distribuição é explícita.

Instalação nova: `sudo bash deploy/install.sh`. Atualização de 0.4.0: `sudo bash deploy/update.sh`, conforme UPDATE.md. Não use install.sh sobre uma instalação existente.
