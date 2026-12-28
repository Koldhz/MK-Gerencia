# Roadmap

Objetivo: gerenciar usuários e planos PPPoE/DHCP com facilidade, diretamente no MikroTik. O painel não será ERP, não terá faturamento e não integrará MK-Auth.

Os itens marcados estão na versão 0.8.0 e foram testados com um RouterOS simulado. Falta homologar em equipamento real.

## 0.6 — Gestão rápida

- [x] Gerenciamento DHCP: listar leases, IP, MAC, hostname, servidor, validade e reservas, começando em modo somente leitura.
- [x] Reservar/editar IP individualmente após validar conflitos e permissões.
- [x] Pesquisa unificada PPPoE/DHCP, sem deduzir identidade apenas por IP/MAC.
- [x] Manter criação de usuário, troca de plano e desconexão em poucos cliques.
- [x] Múltiplos MikroTiks: identificar cada roteador pelo nome e local/POP, testar conexão, selecionar concentrador ou pesquisar em todos.
- [x] Registrar ações: operador, horário, equipamento, alvo, operação e resultado. Não armazenar senhas. Administrador pode consultar e filtrar.

## 0.7 — Diagnóstico e histórico

- [x] Histórico de sessões PPPoE: conexão/desconexão observadas, duração, IP e concentrador. Mostrar mudanças DHCP separadamente, sem confundi-las com sessões.
- [x] Coleta em segundo plano, mesmo com o navegador fechado; configuração de retenção e intervalo. Indicar dados antigos ou períodos sem coleta. Quedas mais curtas do que o intervalo podem passar despercebidas.
- [x] Tela de diagnóstico individual: estado observado, login/IP/MAC disponível, perfil, uptime, última atividade observada, desconexões, roteador, interface/servidor DHCP quando informado, logs relevantes e teste de alcance por ping autorizado.
- [x] Exibir limite de velocidade do plano ou queue associada quando identificada com segurança; não prometer velocidade real do cliente. Falha no ping não prova que o cliente está offline.
- [x] Identificar quedas coletivas: agrupar ocorrências contemporâneas por MikroTik/POP, interface ou servidor DHCP quando houver associação confiável. Mostrar número de afetados, início observado, recuperação e possíveis pontos em comum. Não afirmar causa física sem evidência.
- [x] Diferenciar concentrador inacessível/API falhou de clientes comprovadamente sem sessão. Agrupar alertas e permitir silenciar manutenção.

## 0.8 — Monitoramento e operação

- [x] MikroTiks: disponibilidade da coleta, uptime, CPU e memória.
- [x] Interfaces selecionadas: link, tráfego RX/TX, erros/drops e saturação mediante capacidade configurada/conhecida.
- [x] Capacidade do DHCP: leases, pools e endereços disponíveis quando aferíveis.
- [x] Alertas opcionais de queda coletiva, concentrador inacessível ou capacidade crítica, com limites configuráveis.
- [x] Relatórios simples, na tela e CSV: acessos online/offline por concentrador, clientes com mais desconexões no período, incidentes coletivos e registro de operações.
- [x] Instalação por pacote com um comando e assistente de configuração; atualização com backup automático e possibilidade de reverter.
- [x] Backup próprio do painel em arquivo protegido, com integridade, data e versão. Restauração guiada com verificação de compatibilidade, confirmação explícita e cópia do estado atual.
- [x] Retenção e agendamento de backups; testar recuperação em VM isolada.
- [x] Modo demonstração isolado para portfólio e treinamento, sem dados reais.

## Próximo passo: homologação

- [ ] Conferir coleta, DHCP, diagnóstico e ping em RouterOS 6.49 e 7 de laboratório.
- [ ] Emitir certificado público (ACME) com um domínio de teste.
- [ ] Testar instalação e atualização em Debian 13.
- [ ] Medir o comportamento com muitos clientes e vários MikroTiks reais.

## Limites conhecidos da 0.8.0

- Os alertas aparecem no painel. Não há envio por e-mail, Telegram ou SMS.
- Quedas mais curtas que o intervalo de coleta podem não aparecer.
- O ping precisa da permissão `test` no grupo da API. Sem ela, o restante do diagnóstico funciona.
- O backup do painel não inclui a configuração do MikroTik, o domínio nem os certificados da VM.

## Futuro

OLT/ONU, sinal óptico e topologia mais detalhada ficam para uma etapa futura, somente quando houver integração suportada.

## Limites

Não transformar o produto em CRM, ERP, sistema de cobrança, faturamento ou ferramenta de comandos arbitrários. Monitorar apenas os dados necessários para operação de rede. Nenhuma alteração em massa automática. RouterOS é a fonte do estado observado; nem ausência de lease nem falha de coleta comprovam queda de cliente.
