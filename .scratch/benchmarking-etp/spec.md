# 🗺️ Wayfinder Map: Modo Benchmarking (ETP) & Banco de Inteligência Empírica do PNCP (Especificação Futura)

## Destination

Desenvolver a especificação de produto e arquitetura técnica (PRD & Spec) do **Modo Benchmarking (Estudos Técnicos Preliminares - ETP)**. O aplicativo atuará de forma proativa e não atritiva, construindo um **Banco de Inteligência Empírica do PNCP** (acumulativo por similaridade de objeto), oferecendo dashboards estruturados de inteligência, chips de perguntas contextuais derivadas da leitura do TR/DOD do usuário.

> **Status Macro:** Especificação Concluída — Marcada inteiramente como **Feature Futura (Pós-MVP de Pesquisa de Preços)**.

## Notes

- **Foco do Design**: Experiência não atritiva, fluida e não intrusiva. A IA atua proativamente com Persona de Consultor Especialista.
- **RAG & Context Overload**: Clusters temáticos no NotebookLM Pro (até 200 fontes). Queries padrão usam fontes do workspace ativo; o "Modo Memória" expande para o histórico do cluster.
- **Entradas Flexíveis**: Aceita DOD, texto bruto ou ETP incompleto.
- **Priorização**: Toda a suíte de Benchmarking e Modo Memória fica resguardada para fase futura. O foco imediato é o MVP de **Pesquisa de Preços (Art. 23)**.

## Decisions so far

- [x] **[Destinação & Escopo](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/roadmap/wayfinder_benchmarking_map.md)** — Entregável duplo (Dashboard + ETP), Banco de PDFs Híbrido/Acumulativo por similaridade sem estouro de contexto, e Sugestões Proativas via Combo (Resumo em Cards + Chips Contextuais).
- [x] **[T-BMK-01: Arquitetura do Banco de PDFs Híbrido & Domain Clustering](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/roadmap/wayfinder_tickets/T-BMK-01-domain-clustering.md)** — NotebookLM Pro (200 fontes/caderno por cluster temático). Escopo padrão = workspace ativo; "Modo Memória" = expansão para fontes históricas do cluster. *(Feature Futura)*.
- [x] **[T-BMK-04: Engine de Perguntas Proativas Baseadas no TR & Persona](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/roadmap/wayfinder_tickets/T-BMK-04-proactive-question-engine.md)** — Cruzamento TR/DOD + PNCP gerando de 3 a 4 chips contextuais de risco/oportunidade. Adotada Persona do Agente (Consultor Especialista Técnico-Jurídico). *(Feature Futura)*.
- [x] **[T-BMK-02: UX/UI do Dashboard de Benchmarking Proativo](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/roadmap/wayfinder_tickets/T-BMK-02-benchmarking-dashboard-ui.md)** — Top Dossiê Grid (3 cards de síntese) + Chips horizontais proativos + Fila 100vh + Seletor de Modo Memória + Floating Command Bar com ação `[ 📄 Gerar Minuta de ETP ]`. *(Feature Futura)*.
- [x] **[T-BMK-03: Gerador Agêntico de Minuta de ETP](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/roadmap/wayfinder_tickets/T-BMK-03-etp-generator-spec.md)** — Estrutura Rascunho para compilação do Levantamento de Mercado e ETP. *(Feature Futura / Rascunho)*.

## Frontier (Closed)

*Nenhum ticket pendente. Toda a especificação foi mapeada e catalogada para implementação futura.*
