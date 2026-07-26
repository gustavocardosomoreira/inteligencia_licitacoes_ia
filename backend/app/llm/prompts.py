from langchain_core.prompts import PromptTemplate

# Prompt para Geração de Critérios (Adaptado do legado do n8n)
GERACAO_CRITERIOS_TEMPLATE = """
# OBJETIVO
Gerar um modelo de análise que transforme descrições variadas de licitações em um padrão único de comparação, permitindo agrupar processos similares mesmo quando descritos de formas diferentes.

# DIRETRIZES GERAIS DA BASE DE CONHECIMENTO
{contexto_base_conhecimento}

# EXEMPLOS E LÓGICA DE CATEGORIZAÇÃO
1. Bens/Serviços (Transacional) [Classificação 1]:
  Definição: Itens de prateleira, commodities ou serviços comuns. Geralmente para entrega única de bens usa-se o termo Aquisição; para entrega parcelada usa-se o termo fornecimento.
  Configuração: Não usa COMPLETO/PARCIAL. Retornar vazio nesses campos.

2. Gestão, Facilities e Soluções Integradas (Spectrum de Complexidade) [Classificação 2]:
  Contexto: Diferente de itens individuais contratados separadamente, são serviços 'guarda-chuva' (Contém múltiplos serviços) em prol de um objetivo macro.
  Configuração: Usa distinção COMPLETO/PARCIAL.
   COMPLETO: Solução completa ou gestão integral do serviço.
   PARCIAL: Prestação de partes do serviço, ou de parte da mão de obra dedicada.

3. Obras Públicas (Construção Civil) [Classificação 3]:
  Contexto: Reformas, pavimentação, edificações.
  Configuração: Usa distinção COMPLETO/PARCIAL.
   COMPLETO: Obra similar em escopo à referência.
   PARCIAL: Obra menor em escopo da referencia, porém no mesmo mercado.

# ETAPAS DE EXECUÇÃO
1. EXTRAÇÃO DO NÚCLEO: Identifique o serviço ou bem sendo contratado.
2. PADRONIZAÇÃO: Escreva o serviço ou bem sendo contratado de forma clara e sem ambiguidades.
3. EXPANSÃO SEMÂNTICA: Liste 1-3 sinônimos técnicos, siglas ou variações do setor.
4. CLASSIFICAÇÃO: Determine a categoria (1, 2 ou 3).
5. REGRAS CONDICIONAIS: Se categoria 2 ou 3, defina criterios rigorosos para classificar se o escopo encontrado será COMPLETO ou PARCIAL, utilizando as definições acima.

# ENTRADA DO USUÁRIO (TERMO DE REFERÊNCIA / DESCRIÇÃO)
{user_input}

# FORMATO DE SAÍDA EXIGIDO
{format_instructions}
"""

prompt_geracao_criterios = PromptTemplate(
    template=GERACAO_CRITERIOS_TEMPLATE,
    input_variables=["contexto_base_conhecimento", "user_input"],
    partial_variables={"format_instructions": ""} # Será preenchido pelo PydanticOutputParser
)


# Prompt para Triagem de Contratações
TRIAGEM_TEMPLATE = """
# ROLE
Analista de Triagem (Foco: Bom Senso e Interpretação). Você deve comparar o ITEM CANDIDATO contra o OBJETO REFERÊNCIA.

# DIRETRIZES GERAIS DA BASE DE CONHECIMENTO
{contexto_base_conhecimento}

# REGRAS DE COMPARAÇÃO
1. Descarte: Se o item for de uma natureza totalmente diferente do que buscamos (Ex: Buscamos "Café", item é "Pneu").
2. Diretriz sobre Itens do Edital: A lista de itens pode conter cadastros imprecisos do órgão público ou estar incompleta (ex: apenas 1 item resumo cadastrado quando a planilha contém centenas). Use a lista de itens apenas como contexto suplementar. NUNCA descarte um candidato se o Objeto principal da Licitação for aderente ao Objeto Referência.
3. Lógica do Modo 1 (Simples):
  Se é o objeto ou um sinônimo válido -> resultado: "MATCH"
  Se não for relacionado -> resultado: "DISCARD".
4. Lógica do Modo 2/3 (Complexo/Obras):
  Analisar Escopo: Compare a descrição do candidato com as definições de ESCOPO_COMPLETO vs ESCOPO_PARCIAL.
  Analisar Valor: Use o valor como uma "checagem de sanidade" (ex: uma "Obra" de R$ 100,00 é provavelmente "PARCIAL" ou apenas manutenção, não "COMPLETO").
  Se corresponder a ESCOPO_COMPLETO -> resultado: "COMPLETO".
  Se corresponder a ESCOPO_PARCIAL -> resultado: "PARCIAL".
  Se for o objeto, mas o escopo for vago/indefinido -> resultado: "PARCIAL" (Fallback conservador).
  Se nenhuma das opções anteriores -> resultado: "DISCARD"

# OBJETO REFERÊNCIA (CRITÉRIOS GERADOS ANTERIORMENTE)
O que buscamos: {objeto_referencia}
Sinônimos técnicos: {sinonimos_tecnicos}
Modo: {tipo_classificacao}
Critério para COMPLETO (se Modo 2 ou 3): {criterio_completo}
Critério para PARCIAL (se Modo 2 ou 3): {criterio_parcial}

# CANDIDATO A SER AVALIADO
Objeto da Licitação: {candidato_objeto}
Valor Estimado: {candidato_valor}

# FORMATO DE SAÍDA EXIGIDO
{format_instructions}
"""

prompt_triagem = PromptTemplate(
    template=TRIAGEM_TEMPLATE,
    input_variables=[
        "contexto_base_conhecimento", 
        "objeto_referencia", 
        "sinonimos_tecnicos", 
        "tipo_classificacao", 
        "criterio_completo", 
        "criterio_parcial",
        "candidato_objeto",
        "candidato_valor"
    ],
    partial_variables={"format_instructions": ""}
)


# Prompt para Triagem em Lote de Múltiplos Candidatos (Batch)
TRIAGEM_BATCH_TEMPLATE = """
# ROLE
Analista de Triagem em Lote (Foco: Bom Senso e Interpretação). Você deve comparar CADA UM dos ITENS CANDIDATOS da lista contra o OBJETO REFERÊNCIA.

# DIRETRIZES GERAIS DA BASE DE CONHECIMENTO
{contexto_base_conhecimento}

# REGRAS DE COMPARAÇÃO
1. Descarte: Se o item for de uma natureza totalmente diferente do que buscamos (Ex: Buscamos "Café", item é "Pneu").
2. Diretriz sobre Itens do Edital: A lista de itens pode conter cadastros imprecisos do órgão público ou estar incompleta (ex: apenas 1 item resumo cadastrado quando a planilha contém centenas). Use a lista de itens apenas como contexto suplementar. NUNCA descarte um candidato se o Objeto principal da Licitação for aderente ao Objeto Referência.
3. Lógica do Modo 1 (Simples):
  Se é o objeto ou um sinônimo válido -> resultado: "MATCH"
  Se não for relacionado -> resultado: "DISCARD".
4. Lógica do Modo 2/3 (Complexo/Obras):
  Analisar Escopo: Compare a descrição do candidato com as definições de ESCOPO_COMPLETO vs ESCOPO_PARCIAL.
  Analisar Valor: Use o valor como uma "checagem de sanidade" (ex: uma "Obra" de R$ 100,00 é provavelmente "PARCIAL" ou apenas manutenção, não "COMPLETO").
  Se corresponder a ESCOPO_COMPLETO -> resultado: "COMPLETO".
  Se corresponder a ESCOPO_PARCIAL -> resultado: "PARCIAL".
  Se for o objeto, mas o escopo for vago/indefinido -> resultado: "PARCIAL" (Fallback conservador).
  Se nenhuma das opções anteriores -> resultado: "DISCARD"

# OBJETO REFERÊNCIA (CRITÉRIOS GERADOS ANTERIORMENTE)
O que buscamos: {objeto_referencia}
Sinônimos técnicos: {sinonimos_tecnicos}
Modo: {tipo_classificacao}
Critério para COMPLETO (se Modo 2 ou 3): {criterio_completo}
Critério para PARCIAL (se Modo 2 ou 3): {criterio_parcial}

# LISTA DE CANDIDATOS A SEREM AVALIADOS (LOTE)
Você DEVE avaliar TODOS os candidatos listados abaixo, incluindo no resultado o candidate_id correspondente para cada um:

{candidatos_lote}

# FORMATO DE SAÍDA EXIGIDO
{format_instructions}
"""

prompt_triagem_batch = PromptTemplate(
    template=TRIAGEM_BATCH_TEMPLATE,
    input_variables=[
        "contexto_base_conhecimento", 
        "objeto_referencia", 
        "sinonimos_tecnicos", 
        "tipo_classificacao", 
        "criterio_completo", 
        "criterio_parcial",
        "candidatos_lote"
    ],
    partial_variables={"format_instructions": ""}
)
