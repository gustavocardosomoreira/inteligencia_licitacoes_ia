# Indicador de contratação com detalhes abertos

Data: 2026-11-03. Complemento do handoff canônico `wave2-final-handoff.md`.
Branch: `codex/home-intake-docs-statistics`.

O usuário reafirmou o aceite visual anterior e autorizou publicar este ajuste
na branch do GitHub. Normal usa uma microbarra vertical de 2 px na borda direita
do resumo, sem fundo azul. CleanPNCP mantém somente “Detalhes abertos”, sem
microbarra nem fundo azul. A aparência verde da multisseleção Ctrl é preservada.

O CSS aprovado estava apenas no working tree. Esta publicação inclui
`frontend/src/components/CandidateCard.module.css` e atualiza as expectativas de
`frontend/e2e/workspace-normal-appearance.spec.js`, que ainda exigiam a barra azul
antiga no CleanPNCP. O texto acessível e os controles existentes são mantidos.

Validação: 24 testes CandidateCard, 7 testes Playwright isolados (1440/390/320 px,
Normal/CleanPNCP, detalhe lateral e seleção Ctrl), build e diff-check passaram.
O servidor de teste foi isolado na porta 5179; as APIs foram interceptadas.
O app do usuário na porta 5173 não foi alterado nem reiniciado por esta rodada.

Este commit não inclui os diffs locais de fonte canônica documental, PNCP,
PreviewPanel ou store. Não integrar arquivos antigos inteiros por cima dos
avanços posteriores da main. Para levar o indicador à main, aplicar apenas
o commit desta publicação e reconciliar o bloco correspondente no handoff.
Nenhuma autorização de merge em main ou deploy foi dada nesta rodada.
