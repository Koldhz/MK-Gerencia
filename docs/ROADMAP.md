# Roadmap

Objetivo: gerenciar usuários e planos PPPoE/DHCP com facilidade, diretamente no MikroTik. O painel não será ERP, não terá faturamento e não integrará MK-Auth.

As etapas são propostas de desenvolvimento, não funcionalidades já disponíveis.

## 0.6 — Gestão rápida

- [ ] Gerenciamento DHCP: listar leases, IP, MAC, hostname, servidor, validade e reservas, começando em modo somente leitura.
- [ ] Reservar/editar IP individualmente após validar conflitos e permissões.
- [ ] Pesquisa unificada PPPoE/DHCP, sem deduzir identidade apenas por IP/MAC.
- [ ] Manter criação de usuário, troca de plano e desconexão em poucos cliques.
- [ ] Múltiplos MikroTiks: identificar cada roteador pelo nome e local/POP, testar conexão, selecionar concentrador ou pesquisar em todos.
- [ ] Registrar ações: operador, horário, equipamento, alvo, operação e resultado. Não armazenar senhas. Administrador pode consultar e filtrar.

## 0.7 — Diagnóstico e histórico

- [ ] Histórico de sessões PPPoE: conexão/desconexão observadas, duração, IP e concentrador. Mostrar mudanças DHCP separadamente, sem confundi-las com sessões.
- [ ] Coleta em segundo plano, mesmo com o navegador fechado; configuração de retenção e intervalo. Indicar dados antigos ou períodos sem coleta. Quedas mais curtas do que o intervalo podem passar despercebidas.
- [ ] Tela de diagnóstico individual: estado observado, login/IP/MAC disponível, perfil, uptime, última atividade observada, desconexões, roteador, interface/servidor DHCP quando informado, logs relevantes e teste de alcance por ping autorizado.
- [ ] Exibir limite de velocidade do plano ou queue associada quando identificada com segurança; não prometer velocidade real do cliente. Falha no ping não prova que o cliente está offline.
- [ ] Identificar quedas coletivas: agrupar ocorrências contemporâneas por MikroTik/POP, interface ou servidor DHCP quando houver associação confiável. Mostrar número de afetados, início observado, recuperação e possíveis pontos em comum. Não afirmar causa física sem evidência.
- [ ] Diferenciar concentrador inacessível/API falhou de clientes comprovadamente sem sessão. Agrupar alertas e permitir silenciar manutenção.

## 0.8 — Monitoramento e operação

- [ ] MikroTiks: disponibilidade da coleta, uptime, CPU e memória.
- [ ] Interfaces selecionadas: link, tráfego RX/TX, erros/drops e saturação mediante capacidade configurada/conhecida.
- [ ] Capacidade do DHCP: leases, pools e endereços disponíveis quando aferíveis.
- [ ] Alertas opcionais de queda coletiva, concentrador inacessível ou capacidade crítica, com limites configuráveis.
- [ ] Relatórios simples, na tela e CSV: acessos online/offline por concentrador, clientes com mais desconexões no período, incidentes coletivos e registro de operações.
- [ ] Instalação por pacote com um comando e assistente de configuração; atualização com backup automático e possibilidade de reverter.
- [ ] Backup próprio do painel em arquivo protegido, com integridade, data e versão. Restauração guiada com verificação de compatibilidade, confirmação explícita e cópia do estado atual.
- [ ] Retenção e agendamento de backups; testar recuperação em VM isolada.
- [ ] Modo demonstração isolado para portfólio e treinamento, sem dados reais.

## Futuro

OLT/ONU, sinal óptico e topologia mais detalhada ficam para uma etapa futura, somente quando houver integração suportada.

## Limites

Não transformar o produto em CRM, ERP, sistema de cobrança, faturamento ou ferramenta de comandos arbitrários. Monitorar apenas os dados necessários para operação de rede. Nenhuma alteração em massa automática. RouterOS é a fonte do estado observado; nem ausência de lease nem falha de coleta comprovam queda de cliente.
