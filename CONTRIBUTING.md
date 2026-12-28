# Contribuindo

1. Descreva a necessidade operacional (atendimento, NOC ou instalação) em uma issue, com dados sintéticos.
2. Crie uma branch de trabalho e faça mudanças pequenas; não inclua backups, credenciais, arquivos de clientes, prints reais ou certificados privados.
3. Execute os testes Python e JavaScript descritos em [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Traga testes para regressões, permissões, validação de entrada e falhas da integração.
4. Abra PR com descrição, riscos, evidência de testes e instruções de rollback quando alterar implantação ou persistência.

## Diretrizes

- Português brasileiro na interface e documentação; mantenha o projeto simples, sem dependências desnecessárias.
- RouterOS é fonte das sessões atuais. A gestão é direta no RouterOS; mantenha-a focada em usuários, planos e operação de rede, sem ERP ou faturamento.
- Não grave senhas em logs, navegador, fixtures ou repositório. Use TLS verificado, destinos autorizados e autorização server-side.
- Não execute comandos ou testes contra roteadores reais sem autorização explícita de seu operador.
- Escritas devem ter alvo validado e confirmação; nunca implemente alterações em massa por padrão.
- Atualize documentação e testes sem prometer suporte a versões/plataformas que não foram homologadas.

