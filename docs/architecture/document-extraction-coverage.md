# Cobertura da leitura e extração documental

As ferramentas retornam evidência da parte examinada, com limitações explícitas.
Um resultado vazio não demonstra ausência de preços no documento inteiro.

O extrator PDF preserva o texto de cada página, a quantidade total de páginas e
o limite aplicado. Atualmente, processa até 100 páginas. O leitor `ler_documento`
devolve trechos limitados a um orçamento de 100 mil caracteres. A extração de
preços trabalha com até 15 mil caracteres de fonte, incluindo rótulos de citação.

Para evitar perder tabelas após preâmbulos extensos, a extração prioriza trechos
com sinais monetários. Esse sinal apenas ordena a inclusão: outros trechos
continuam elegíveis, e todos os omitidos ficam registrados como pendentes. Linhas
não são divididas; cabeçalhos e referências de página e arquivo são preservados.

O campo `cobertura` informa páginas processadas, páginas não extraídas, trechos
pendentes, orçamento e se a cobertura textual é completa. OCR e arquivos
compactados podem não fornecer um mapa de páginas; essa ausência aparece como
limitação, sem inventar uma referência de página.

Cada `evidence_quote` deve conter texto literal, sem rótulos Markdown adicionados
pelo modelo. A verificação consulta a fonte disponível, preserva a verificação
existente e exige também correspondência literal, tolerando diferenças de espaço.
A página e o caminho do PDF são associados pelo texto da fonte. Uma citação
verificada não equivale, por si só, a uma avaliação de comparabilidade ou à
comprovação de cobertura integral.

Chamadas idênticas de extração dentro de um turno AGY reutilizam o resultado já
obtido. O cache termina com o turno e não nega a repetição mediante mensagem
técnica do SDK. O AGY continua responsável pela execução e pela resposta final.

Regressões permanentes: `backend/tests/test_wave2_document_tools.py` e
`backend/tests/test_railway_agy_runtime.py`. A aceitação com documentos reais e
citações deve complementar esses testes antes de declarar o fechamento.
