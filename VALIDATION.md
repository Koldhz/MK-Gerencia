# Validação 0.8.0 — 2026-12-28

| O que foi verificado | Como | Resultado |
|---|---|---|
| Backend | 118 testes Python em Windows e Ubuntu 24.04 | Aprovados. Também aprovados com Flask 3.1.3 e cryptography 51.0.1 |
| Interface | 19 testes JavaScript | Aprovados |
| Protocolo RouterOS | API sobre TLS real contra um RouterOS simulado; 300 clientes | Coleta completa, certificado não confiável recusado, erro de permissão tratado |
| Telas novas | Demonstração no navegador, 1360 px e 375 px | Navegação, reserva DHCP, conflito de IP, diagnóstico, alerta de queda e criação de backup conferidos |
| Instalação nova | CI, Ubuntu 24.04 com systemd e nginx reais | Instalar, ativar a conta, fazer backup e restaurar |
| Atualização e reversão | CI: 0.5.2 para 0.8.0 e volta | Conta e preferências preservadas nos dois sentidos |
| Segredos | gitleaks na árvore e no histórico | Nenhum encontrado |

## O que ainda não foi testado

- **RouterOS real**, 6.49 ou 7. O simulador reproduz o protocolo e os campos usados, mas não substitui um equipamento de laboratório.
- Emissão de certificado público (ACME) com domínio real.
- Instalação em Debian 13.
- Capacidade com muitos clientes por longos períodos.
- Revisão independente de segurança.

Nenhum MikroTik real foi acessado durante o desenvolvimento.

## Histórico: validação 0.5.2 — 2026-10-23

| Critério | Evidência | Resultado e limite |
|---|---|---|
| Backend | `.venv/Scripts/python.exe -m unittest discover -s tests -v` | 86 testes passaram em Windows, sem RouterOS real |
| Interface | `node artifacts/ui-refresh/verify.cjs` | Login, imagem, busca, foco após atualização, botões e Configurações passaram em 320/390/1440 px com fixture isolada |
| Segurança do asset | Flask test client | Imagem pública 200/image/png; app.js permanece protegido antes do login |
| Código e desempenho | Revisão das alterações | Sem mudança de schema/dependências ou consultas adicionais ao RouterOS; filtro local, sem nova meta de desempenho |
| JavaScript e scripts Linux | `node --test tests/ui.test.cjs`; `bash -n` install/update/rollback | 19 testes passaram; sintaxe Bash aprovada, sem executar scripts |
| Pacote | Manifesto SHA256 e comparação com fontes | Verificação realizada antes da entrega; inclui imagem no pacote e nos scripts de cópia |
| Operação e recuperação | deploy/UPDATE.md, update.sh, rollback.sh | Backup privado e reversão existentes preservados; execução systemd/apt/nginx e rollback Linux não ensaiados. Responsável pelo aceite: operador da VM |

Evidências visuais locais em artifacts/ui-refresh. Não houve publicação nem intervenção em produção. Após atualizar em homologação, conferir login, imagem, busca mobile, edição do provedor em Configurações e reconexão/polling. Nenhuma escrita na CCR é necessária para validar as mudanças visuais.

## Histórico: validação 0.5.1

- 86 testes Python passaram no ambiente local com Flask/cryptography compatíveis com Ubuntu 24.04. Novos casos: senha mascarada, confirmação obrigatória, sessão de outro login/serviço rejeitada, usuário offline, sessão sem secret, falha de transporte sem retry e autorização técnica sem acesso à senha/exclusão.
- 19 testes JavaScript passaram: duas opções de ordem, V6/V7 e guarda antes de alterações, integridade de literais de senha e comando de permissão restrito sem alterar credenciais/serviços.
- Edge headless HTTPS loopback: olho do login (type/aria), login e troca obrigatória, técnico sem exclusão, cancelar desconexão sem chamada API, confirmar uma chamada, desktop/mobile, geradores V7 e permissão, persistência e demais fluxos passaram. Fixture sintética, não CCR real.
- Mudanças preservam coleta única e número de comandos constante por sessão encerrada; não adicionam consultas ao polling de 20 s. Sem nova meta de desempenho ou dependência.
- Revisão de segurança: confirmação também no backend, vocabulário fixo de comandos, validação dos IDs antes de escrever, sessão alvo conferida pelo login/serviço, sem permissão policy concedida à conta da API. Mostrar senha continua admin-only e no-store.
- Pendente: habilitar sensitive na CCR existente pelo operador e conferir a senha; importar comandos de cada versão e testar desconexão em login de homologação autorizado. Asteriscos sozinhos não permitem recuperar a senha no painel. A senha real composta somente de asteriscos é ambígua e exige conferência no WinBox.
- Pacotes serão verificados contra manifesto e fontes; scripts Linux com sintaxe Bash verificada. Não foi executada instalação em Linux nesta revisão.
- Fonte oficial para sensitive: https://help.mikrotik.com/docs/spaces/ROS/pages/8978504/User ; PPP: https://help.mikrotik.com/docs/spaces/ROS/pages/132350049/PPP+AAA .

## Histórico: validação da versão 0.5.0 — 2026-10-23

Classificação: **validação local concluída; homologação da release na VM/CCR e ACME real pendente**. A conexão real foi confirmada pelo usuário na versão anterior; não extrapolar essa evidência às funções novas. Não foram feitas alterações na CCR ou VM real por esta execução.

| Critério | Evidência / comando | Ambiente e resultado | Limite |
|---|---|---|---|
| Backend, permissões e persistência | `python -m unittest discover -s tests -q` | Windows Python 3.12, 79 testes passaram antes da revisão final; compatibilidade Flask 3.0.2/cryptography 41.0.7: 80 testes passaram na revisão final | Mocks; não comprova RouterOS real |
| Frontend e comandos gerados | `node --check` em app/features/management/login; `node --test tests/ui.test.cjs` | Sintaxe válida, 16 testes passaram | Comando completo não importado em CCR nesta execução |
| Login e técnico | `tests/auth-browser.cjs` | Edge headless HTTPS loopback; login, troca obrigatória, teste/salvar, usuários e bloqueios passaram | Fixture isolada; credenciais temporárias geradas em memória |
| Interface desktop/mobile | `tests/release-browser.cjs` | 1440×1000 e 390×844; nome persistente, ativação oculta, seis cartões, atualização manual, ordenação, detalhes, consulta de senha, interfaces e gerador passaram; telas sem overflow horizontal | Screenshots em artifacts/release-050-*; dados só de fixture |
| Atualização automática | Consulta de fetchedAt no navegador antes/depois de 22 segundos | Visão geral recebeu nova coleta sem clique | Navegador aberto, rede local simulada |
| Formulários | Inspeção e teste HTTP | Formulários POST; login desabilitado até inicialização JS; senhas não caem em URL quando JS não carrega | Corrigido um envio GET observado na primeira execução do teste |
| Domínio /mkgerencia | Tests DomainTests e PanelTests | Domínio inválido/DNS divergente/AAAA recusados; origem por host, cookies por caminho, base CSP, emissão simulada e rollback simulados passaram | nginx, Certbot e emissão Let's Encrypt reais NÃO executados |
| Scripts Linux | Git Bash `bash -n` em install/update/rollback | Sintaxe aprovada | Execução systemd/apt/nginx na VM NÃO ensaiada localmente |
| Backup e recuperação | `tools/verify_restore_performance.py` | Cópia/restauração de banco, chave e conexão cifrada; login e preferências preservados | Cópia isolada Windows; não representa restauração completa Linux |
| Volume de 900 clientes | Mesmo script: 900 secrets + 900 sessões + 500 logs, 10 aquecimentos, 100 execuções seriais | Mediana 4,82 ms; p95 4,91 ms; máximo 7,91 ms; snapshot 362.483 bytes | Só normalização CPU; sem rede/TLS/carga da CCR ou múltiplos navegadores. Não é benchmark de produção nem comparação antes/depois |
| Segurança do runtime | Revisão manual das rotas, comandos e serviço de domínio | TLS e destino restritos; autorização no servidor; senha PPPoE admin, consulta individual/no-store/sem cache; senha da API nunca retorna; root helper valida dados e usa argv fixo; sem shell arbitrário | Não substitui auditoria externa ou hardening da VM |
| Pacotes | Manifesto por arquivo + SHA256 externo e inspeção allowlist | Gerados a partir dos arquivos revisados; sem bancos, chaves, conexão real, venv ou fixture de servidor | Hash protege integridade após transferência; não é assinatura pública |

## Homologação pendente — responsável: operador da VM

1. Atualizar em janela de manutenção; conferir backup, login, retorno da conexão e reinício.
2. Comparar clientes/planos, senha individual e RX/TX com WinBox, com a interface correta.
3. Exercitar permissões admin/técnico e CRUD somente em cadastros descartáveis autorizados.
4. Apontar DNS, abrir 80/443, emitir certificado real, entrar por /mkgerencia/, executar `certbot renew --dry-run` e conferir acesso por IP.
5. Medir latência real com até 900 clientes e a carga da CCR. Nenhum ensaio de carga foi feito em produção.
6. Ensaiar recuperação/reversão em VM isolada; observar que voltar ao código 0.4.0 exige primeiro desativar a configuração do domínio.

## Fontes técnicas

- MikroTik: https://help.mikrotik.com/docs/spaces/ROS/pages/139526175/Interface+stats+and+monitor-traffic — RX/TX e monitor de interface.
- MikroTik: https://help.mikrotik.com/docs/spaces/ROS/pages/8978504/User — políticas de usuário, incluindo sensitive.
- Certbot: https://eff-certbot.readthedocs.io/en/stable/using.html — webroot, renovação e deploy hook.
- Let's Encrypt: https://letsencrypt.org/docs/allow-port-80/ — HTTP-01 e disponibilidade da porta 80.

Feedback de procedimento: o gerador anterior incluía propriedade não aceita pela CCR 6.49. A correção mantém uma verificação automatizada contra esse argumento. Uma futura atualização da skill de rede deve distinguir comandos efetivamente executados em cada versão de sintaxe apenas documentada; nenhuma skill global foi alterada nesta entrega.
