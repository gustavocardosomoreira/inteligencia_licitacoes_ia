# Auditoria de pendências da integração UX #172 — 2026-11-04

`status`: auditoria pontual concluída; #172 permanece aberta

Escopo: distinguir implementação ausente de validação pendente antes da
publicação de `codex/issue-172-ux-finalization`. Base `origin/main` em `4ca282e`;
implementação desta rodada em `ccfaac2`. Não é uma nova revisão cumulativa de
Spec/Standards nem substitui o aceite do usuário.

O auditor Newton (GPT-5.6 Web High, segunda tentativa) concluiu a leitura. Os
apontamentos foram confrontados com o contrato e o código pelo responsável da
integração. Não houve teste real de AGY/PNCP nem alteração de dados.

| Percurso | Evidência e situação real | Encaminhamento |
| --- | --- | --- |
| Itens referenciais de Preços | `WorkspaceResearchPanel` lê `entry-reference` da revisão ativa, com detalhes, exclusão explícita, loading/erro/retry e proteção contra resposta antiga. Não é editor nem filtro de candidatos. | Implementado nesta rodada. Validar conteúdo real/legibilidade no DEV; legados sem base não ganham itens inventados. |
| Abertura do chat | Removidos controles temporários no Workspace; mantida a preferência de Configurações e adaptação mobile. | Implementado. Smoke com conversa real e retorno às telas permanece pendente. |
| Aumentar a descoberta do Workspace | `setBrowserQuery` filtra o diretório local; não executa nova busca remota. | Implementação futura da #130, não um botão já disponível aguardando teste. Não ampliar #172 para implementar aquisição remota. |
| Revisão do Research Referential depois da criação | Existe infraestrutura de revisão e `confirm-successor` no backend, mas não uma jornada completa de revisão/confirmar sucessora no frontend. O painel novo é de leitura. | Fluxo UX ainda precisa ser definido em trilha própria; não tratar como simples validação. O plano mestre exclui explicitamente a UX rev-01 → rev-02 desta entrega. Classificação consultável/corrigível não equivale a um editor completo de revisão referencial. |
| Primeira troca de capacidade Preços/Benchmarking | O seletor muda `modo_operacao` via PATCH e conserva o Workspace. Não há a confirmação de itens na primeira entrada em Preços nem de objeto/contexto na primeira entrada em Benchmarking, exigidas pelo plano mestre. | **Implementação pendente da #172 (T10)**: confirmação e registro da primeira configuração por capacidade, sem repetir ao retornar. O teste da troca direta não comprova esse contrato. Não mascarar a falta com um modal sem estado persistente. |
| Começar em Benchmarking pela Início | Seleção de modo, interpretação/revisão e confirmação estão implementadas. Pergunta inicial pode ser ausente; não se inicia análise automaticamente. | Validar o percurso com provider real no DEV. Perguntas/respostas/evidências posteriores continuam dependentes da #100. |
| T17: abrir fonte/documento e retornar | Os links PNCP/arquivos disponíveis abrem em nova aba; a leitura original permanece no app. T17 limita-se a recursos existentes e não exige criar viewer. | Rejeitado o apontamento de que um novo leitor interno seria necessário para concluir T17. Validar retorno/posição nos recursos disponíveis; novos leitores não são implementação pendente desta integração. |
| T08 e demais efeitos | Usuário aprovou transições entre Início/Workspace/Configurações. Isso não aprova automaticamente cada microefeito, tempo, foco ou scroll. | T08 aceito; demais aceites e smoke Maestro real continuam individualizados no checklist. |

## Evidências e limites

- 407 testes frontend e 9 E2Es de Configurações/painel de itens passaram.
- E2Es em Normal/CleanPNCP, 1440/320 px, teclado e movimento reduzido, com APIs
  interceptadas. Não exercitam credenciais ou banco pessoal.
- Build/lint passaram, com avisos preexistentes de lint e tamanho de bundle.
- Esta rodada não muda backend, schema, dados, Maestro ou leitor compartilhado.
- Preservados protótipos e diffs dos outros worktrees. A publicação da branch não
  significa deploy, merge ou encerramento da #172.

## Essencial para o teste do usuário no Railway DEV

1. Em Workspace criado pela Início, abrir o painel de Preços e conferir os itens
   confirmados, detalhes e marcação de itens fora da pesquisa.
2. Escolher o layout do chat em Configurações, conversar no Maestro, navegar e
   retornar; verificar continuidade de mensagens, draft, foco e scroll.
3. Criar pela Início diretamente em Benchmarking, com e sem pergunta opcional;
   distinguir criação/navegação de análise/evidências ainda indisponíveis (#100).
4. Conferir responsividade e efeitos internos ainda não aprovados. Não exigir
   expansão remota (#130), revisão sucessora sem fluxo definido ou primeira
   configuração por capacidade (T10 ainda pendente) como se já estivessem prontas.
