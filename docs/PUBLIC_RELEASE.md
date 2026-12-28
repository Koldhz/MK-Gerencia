# Checklist de publicação

## Antes de cada versão

- [ ] CI verde, incluindo a instalação em máquina descartável.
- [ ] Varredura de segredos na árvore e no histórico.
- [ ] README, roadmap e VALIDATION descrevem apenas o que existe e foi testado.
- [ ] Nenhum dado de cliente, IP real, credencial, banco, chave ou captura de tela de ambiente real.
- [ ] Artefatos gerados a partir de um commit revisado, com SHA-256. Enquanto houver homologação pendente, publicar somente como pré-lançamento.

## Origem do código e das imagens

O código deriva da base local 0.5.2, sem arquivos de instalações anteriores. O logo e o fundo do login foram gerados pelo mantenedor no ChatGPT, com confirmação dele em 2026-12-28; os metadados C2PA dos arquivos indicam a mesma origem.

## Revalidação antes do primeiro envio — 2026-12-28

- 86/86 testes Python aprovados em Windows, Python 3.12, com Flask 3.0.2, Werkzeug 3.0.1 e cryptography 41.0.7. 19/19 testes JavaScript aprovados. Sintaxe web e shell aprovada. Nenhum RouterOS real foi acionado.
- O scanner gitleaks não encontrou segredos na árvore. IPs e senhas presentes nos testes são fixtures sintéticas. A senha inicial do instalador é pública por projeto e só funciona junto do código de ativação único.
- Correção no empacotador: o arquivo `.sha256` gerado no Windows usava CRLF e fazia `sha256sum -c` falhar no Linux. Agora usa sempre LF.
- `web/mk-logo.png` e `web/login-background.png` contêm metadados C2PA que declaram geração por ChatGPT (gpt-image), em 2026-10-22 e 2026-10-24. O mantenedor confirmou que gerou as duas imagens.
- As versões de Flask, Werkzeug e cryptography publicadas no PyPI com os números acima têm vulnerabilidades conhecidas. A implantação usa os pacotes apt, que recebem correções da distribuição sem mudar o número da versão. Mantenha a VM atualizada; a análise dos pacotes apt continua pendente.
- `tests/browser-review.cjs` é um roteiro manual opcional, fora da CI. Ele tem um caractere com codificação incorreta e uma contagem de tutorial desatualizada; precisa de revisão antes de ser usado.
