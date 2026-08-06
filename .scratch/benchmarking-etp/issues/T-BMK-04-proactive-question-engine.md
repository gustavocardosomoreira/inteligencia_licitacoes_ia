# Ticket: T-BMK-04 — Engine de Perguntas Proativas Baseadas no TR & Persona do Agente
Date: 2026-08-05
Type: task

**Tipo**: `grilling`
**Status**: Closed (Resolved)

## Question

Como o Agente Maestro analisa o Termo de Referência (TR) do órgão + a base de PDFs do PNCP + o histórico de conversa com o usuário para gerar **Chips de Perguntas Personalizadas** em tempo real no chat/dashboard?

---

## Resolution

- **Dinâmica de Cruzamento Tríplice**:
  1. *Análise do TR / Objeto*: A micro-skill `analisar_tr_orgao.md` (feature futura) extrai pontos críticos e riscos de clausulado do usuário.
  2. *Consulta ao Cluster do PNCP*: O Maestro consulta o NotebookLM do Cluster Temático identificando divergências e padrões frequentes nos órgãos públicos.
  3. *Chips Contextuais Dinâmicos*: O backend envia de 3 a 4 chips customizados por caso (ex: alertas de riscos de prazos, exigências de qualificação técnica e SLAs predominantes).
- **Persona do Agente (Consultor Especialista em Compras Públicas)**:
  - O agente adota a persona de um **Assessor Técnico-Jurídico sênior em Licitações**, respondendo de forma didática, pedagógica e fundamentada em dados empíricos do PNCP + doutrina/jurisprudência do TCU, sem usar "textão" desnecessário.
- **Execução One-Click**: O clique no chip dispara a pesquisa RAG no cluster e exibe as respostas com evidências e gráficos.
