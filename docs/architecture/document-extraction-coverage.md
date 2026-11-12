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
pelo modelo. Conforme a ADR-005 e o runtime atual, a verificação passa pela
interface compartilhada, cujo adapter é deliberadamente permissivo: aceita todas
as citações enquanto a #167 mede a necessidade de verificação real. A localização
exata normalizada é somente best effort para recuperar página; a falta de match
não bloqueia a citação atualmente. Portanto, `verified=true` não comprova que
ela foi localizada, não estabelece comparabilidade e não demonstra cobertura
integral. A descrição anterior de correspondência literal obrigatória estava
desatualizada; esta correção documental não modifica o verificador.

Chamadas idênticas de extração dentro de um turno AGY reutilizam o resultado já
obtido. O cache termina com o turno e não nega a repetição mediante mensagem
técnica do SDK. O AGY continua responsável pela execução e pela resposta final.

Regressões permanentes: `backend/tests/test_wave2_document_tools.py` e
`backend/tests/test_railway_agy_runtime.py`. A aceitação com documentos reais e
citações deve complementar esses testes antes de declarar o fechamento.
