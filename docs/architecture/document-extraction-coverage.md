# Cobertura documental e referências duráveis de fonte

`status`: **CONTRATO APROVADO — IMPLEMENTAÇÃO E TESTES EM CURSO**

`updated`: 2026-11-12

Contrato de leitura da [ADR-008](../adr/ADR-008-ler-documento-strategy-dispatch.md)
e de admissão da [ADR-005](../adr/ADR-005-deep-module-extraction-evidence-verification.md).
O [handoff](../handoffs/wave2-final-handoff.md) registra execução e aceite.

## Fonte preservada

Procurement preserva o arquivo materializado e a extração publicada em snapshots
imutáveis dentro do armazenamento de downloads existente. Metadados de candidato,
documento e entidade vêm dos registros canônicos.

`source_hash` identifica os bytes da prova documental. `source_ref` identifica
o snapshot lido, incluindo Workspace, candidato, documento e cobertura extraída.
A publicação confere o hash entre extração e arquivo. Uma ampliação de cobertura
pode gerar nova `source_ref` para o mesmo `source_hash`; a referência anterior
continua íntegra.

Retomada depois de reinício ou compactação depende da retenção desse armazenamento,
e não do histórico da conversa.

## Seleção e continuação

`ler_documento` não chama LLM. O resultado devolve texto limitado,
`source_ref`, `source_hash`, passagens identificadas, cobertura e
`next_cursor`.

Páginas (`paginas`), cursor e busca literal (`busca_literal`) são seletores
mutuamente exclusivos. O cursor pertence à fonte/versão e à seleção que o gerou.
A busca literal examina somente texto já extraído. Zero correspondências não prova
ausência em páginas ainda não processadas.

Sem seletor, a leitura é sequencial e limitada a até 100 mil caracteres por
resposta. A extração PDF pode avançar por faixas de até 100 páginas por operação,
inclusive por OCR, preservando números físicos de página quando conhecidos. Se a
continuação ampliar a cobertura, ela devolve a nova `source_ref` e
`previous_source_ref`; novos trechos e cursor devem ser usados com a nova
referência.

Referências de outro Workspace, documento, snapshot, cursor ou passagem não são
aceitas como suporte intercambiável. Fonte ilegível ou extração parcial é limitação
de aquisição/leitura; não demonstra ausência de preço.

## Cobertura

O campo `cobertura` separa:

- `extracao`: páginas processadas, páginas pendentes e qualidade do mapa de páginas;
- `leitura`: seleção, caracteres disponíveis/lidos e conclusão daquela seleção;
- limitações gerais: corte de contexto, páginas sem texto ou desconhecidas e
  restrições do formato.

`cobertura.completa` exige extração completa e leitura integral da seleção
padrão. Concluir uma busca literal ou uma lista de páginas não declara o documento
inteiro examinado. `next_cursor` nulo também não prova extração integral quando o
formato não permite continuação.

ZIP/RAR/7z podem preservar nome de membro sem fornecer mapa de páginas completo.
Essa limitação é exposta; não se inventa uma página global.

## Da leitura à observação

Maestro ou um filho AGY interpreta uma ou mais Source Passages e propõe uma
observação por vez. O servidor resolve as passagens contra a `source_ref`,
materializa a citação e prova documental, revalida o vínculo atual do candidato ao
Workspace e aplica a interface compartilhada de verificação antes da admissão.

Campos desconhecidos permanecem nulos. Uma proposta sem unidade ou sem preço
unitário/global suficiente retorna `needs_more_evidence`; observações válidas já
admitidas da mesma fonte permanecem preservadas. Recuperar um cabeçalho ou página
adicional e reapresentar a proposta constitui continuação com nova informação.
Repetir fonte, fatos e suporte idênticos devolve o mesmo ID de observação.

Fonte, hash e passagens garantem vínculo documental e de versão. Eles não provam a
correção semântica da associação entre cifra, unidade, coluna ou base comercial.
O verificador compartilhado permanece permissivo enquanto #167 mede alternativas;
#165 mantém os evals contínuos da qualidade do fluxo.

## Evidência histórica e aceite pendente

Na implementação investigada em 2026-11-12, o extrator LLM anterior selecionava até
15 mil caracteres priorizando sinais monetários. No caso 5347/`contrato__4`, o
OCR preservado tinha 1.914 caracteres e a seleção reconstruída não omitia o
conteúdo relevante; o orçamento de texto não explica aquela falha. A resposta
bruta que produziu `unidade: null` não foi preservada, então sua causa semântica
específica permanece não isolada.

Testes locais cobrem integridade/escopo, persistência, idempotência, seletores,
paginação e páginas pendentes. A validação completa por frontend DEV continua um
critério separado de aceite e não é inferida desses testes.
