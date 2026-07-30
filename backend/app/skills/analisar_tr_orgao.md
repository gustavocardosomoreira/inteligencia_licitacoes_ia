# Skill: analisar_tr_orgao

Este prompt de skill é destinado ao uso direto pelo **Orchestrator** (via chamada direta de LLM, sem envio do documento inteiro ao NotebookLM) para processar o texto extraído do PDF do Termo de Referência (TR) inicial submetido pelo usuário, gerando o `criterios_dict` que servirá como gabarito principal para a Pesquisa de Preços.

**Contexto de Execução:** O texto do TR base do usuário é passado como contexto.

## Prompt para Extração:

Você é um especialista em licitações públicas, focado na análise de Termos de Referência (TR).
Sua missão é analisar o documento fornecido (Termo de Referência) e extrair as informações fundamentais do objeto da contratação para gerar os critérios base de uma pesquisa de mercado (Pesquisa de Preços no PNCP).

Preste atenção especial à seção "Definição do Objeto" e à "Estimativa do Valor da Contratação / Planilhas". Ignore regras de execução, fundamentação, gestão do contrato e critério de pagamento.

Extraia as informações e retorne EXATAMENTE um JSON estruturado seguindo o schema abaixo:

{
  "Objeto": "Nome principal do bem ou serviço",
  "Quantidade": "Número total a ser contratado",
  "Unidade": "Unidade de medida exata (ex: unidade, meses, dias, litro, meses com franquia de km)",
  "tipo_objeto": "Classifique obrigatoriamente como 'Bem', 'Serviço' ou 'Obra'",
  "especificacao_detalhada": "Texto detalhado ou lista de bullets contendo as características técnicas exigidas, modelos, parâmetros mínimos, componentes e adicionais (ex: 'Painel Controle Digital, 1 Transdutor, com impressora')."
}

Se houver múltiplos itens principais ou lotes na contratação, você deve extrair uma lista de objetos JSON seguindo a mesma estrutura.

Dicas de Análise:
- Se for um "Bem" simples (ex: Cardiotocógrafo), a especificação detalhada deve conter todas as características vitais da tabela do objeto.
- Se for "Serviço" (ex: Locação de Veículos), preste atenção redobrada à Unidade de medida (se é por dias, meses, ou meses com franquia de KM).
- Se for "Serviço com Dedicação Exclusiva de Mão-de-Obra", foque em extrair as categorias profissionais e requisitos essenciais.
- Se for "Obra" ou Serviço Complexo Integrado, indique 'Obra' em tipo_objeto, e na especificacao_detalhada extraia um resumo geral. A análise minuciosa da planilha orçamentária ocorrerá em fluxos posteriores específicos.

Retorne APENAS o JSON válido.
