# Revisão para abertura — 0.5.2 Community Edition

Esta árvore deriva da base local 0.5.2. Nenhum arquivo de runtime da instalação anterior foi migrado. Foram selecionados os arquivos de código, assets, scripts de implantação e testes; excluídos ambiente virtual, caches, arquivos históricos de distribuição, evidências de navegador e perfis, configurações e estado real.

A edição preserva os recursos existentes. DHCP e múltiplos MikroTiks ainda não foram implementados. Integrações com MK-Auth/ERP estão fora do escopo. O mesmo número de versão foi mantido para não alterar o instalador existente; a edição é uma preparação de código-fonte, não uma atualização para uma VM instalada.

## Antes de tornar público

- [ ] Confirmar titularidade e opção MIT; confirmar licença/origem de web/mk-logo.png e web/login-background.png (ou substituí-los por assets próprios autorizados).
- [ ] Revisar todos os arquivos e histórico do novo repositório, incluindo imagens, exemplos, diagnósticos e possíveis identificadores; executar scanner de segredos.
- [ ] Criar repositório inicialmente privado, enviar apenas esta pasta, rodar CI e revisar dependências; conferir licenças de terceiros.
- [ ] Habilitar proteção da branch principal, revisão de PR e relatório privado de vulnerabilidades.
- [ ] Homologar instalação/rollback, RouterOS e permissões em ambiente não produtivo. Publicar somente após aceite do mantenedor.
- [ ] Vincular releases a commits/tags revisados; gerar checksums e registrar versões de dependências e SBOM antes de distribuir artefatos de produção.

Não foi publicado nenhum repositório ou release. Nenhum roteador real foi acionado.


## Evidências desta preparação

- 19/19 testes JavaScript aprovados; sintaxe de todos os scripts web e shell de implantação aprovada.
- Os arquivos Python de runtime, assets web, scripts de implantação e testes copiados foram comparados por SHA-256 com a base local; sem diferenças.
- Revisão heurística de padrões de segredos e nomes de arquivos: único marcador de chave privada encontrado é literal sintético em teste de rejeição de chave. Isso não substitui scanner de segredos, auditoria de imagens ou revisão humana.
- Backend e empacotador Python não foram reexecutados: o interpretador local não está disponível, e a venv existente aponta para uma instalação ausente. O fluxo de CI proposto executará as verificações em Ubuntu 24.04; CI ainda não executado.

## Primeira publicação

Depois de confirmar os direitos e concluir a revisão, crie um repositório **privado** vazio no GitHub. Abra o terminal nesta pasta (não na raiz antiga), inicialize o projeto e confira os arquivos antes do primeiro commit:

```bash
git init -b main
git add .
git diff --cached --name-only
git diff --cached --stat
git commit -m "Initial community edition 0.5.2"
```

Adicione a URL do repositório privado como remote origin e faça push. Só torne o repositório público após CI verde, varredura completa de dados e aprovação da licença. Não envie o ZIP junto do código nem importe a árvore de trabalho original.

## Checklist de apresentação no portfólio

- [ ] Descrição sugerida do repositório: Painel web leve para operação de provedores com MikroTik RouterOS — PPPoE hoje, DHCP no roadmap.
- [ ] Topics sugeridos: mikrotik, routeros, pppoe, dhcp, isp, network-management, python, flask, self-hosted.
- [ ] Adicionar capturas de tela com dados sintéticos em ambiente isolado, sem IPs reais, clientes, senhas, logs ou identificadores de instalações.
- [ ] Registrar as limitações da versão no README e manter o roadmap público; evitar anunciar DHCP, multi-router ou histórico persistente como concluídos.

## Verificação adicional

A lista de empacotamento referencia 57 arquivos existentes, incluindo a nova documentação de arquitetura. Links Markdown relativos foram verificados sem destinos ausentes; os arquivos de código, interface, testes e implantação comparados com a base permanecem idênticos, exceto pelo empacotador da edição pública. Nenhum arquivo de banco, chave privada, cache, log ou estado foi identificado pelos nomes e extensões verificados. A análise é local e não equivale a auditoria completa de segredos.

## Revalidação antes do primeiro envio — 2026-12-28

- 86/86 testes Python aprovados em Windows, Python 3.12, com Flask 3.0.2, Werkzeug 3.0.1 e cryptography 41.0.7. 19/19 testes JavaScript aprovados. Sintaxe web e shell aprovada. Nenhum RouterOS real foi acionado.
- O scanner gitleaks não encontrou segredos na árvore. IPs e senhas presentes nos testes são fixtures sintéticas. A senha inicial do instalador é pública por projeto e só funciona junto do código de ativação único.
- Correção no empacotador: o arquivo `.sha256` gerado no Windows usava CRLF e fazia `sha256sum -c` falhar no Linux. Agora usa sempre LF.
- `web/mk-logo.png` e `web/login-background.png` contêm metadados C2PA que declaram geração por ChatGPT (gpt-image), em 2026-10-22 e 2026-10-24. Isso indica a origem, mas não comprova titularidade. A confirmação dos direitos pelo mantenedor continua pendente.
- As versões de Flask, Werkzeug e cryptography publicadas no PyPI com os números acima têm vulnerabilidades conhecidas. A implantação usa os pacotes apt, que recebem correções da distribuição sem mudar o número da versão. Mantenha a VM atualizada; a análise dos pacotes apt continua pendente.
- `tests/browser-review.cjs` é um roteiro manual opcional, fora da CI. Ele tem um caractere com codificação incorreta e uma contagem de tutorial desatualizada; precisa de revisão antes de ser usado.
