# Ticket: T-BMK-02 — UX/UI do Dashboard de Benchmarking Proativo
Date: 2026-08-05
Type: task

**Tipo**: `prototype` / `grilling`
**Status**: Closed (Resolved)

## Question

Como desenhar o layout de tela do **Modo Benchmarking** no frontend React para entregar inteligência empírica de forma "fluida", "não atritiva" e visualmente deslumbrante?

---

## Resolution

- **Layout do Modo Benchmarking (ETP)**:
  1. **Topo & Seletor de Memória**: Alternador de modo (Pesquisa de Preços vs Benchmarking) + chaveador `[ 🧠 Modo Memória ]` para expandir a busca do workspace ativo para o cluster histórico do PNCP.
  2. **Dossiê de Inteligência Empírica (Top Dashboard Grid)**: 3 cards sintéticos de alto nível (Garantias/SLAs, Qualificação Técnica Predominante e Modelo de Parcelamento).
  3. **Barra de Chips de Perguntas Proativas**: Chips horizontais de 1-clique derivados da análise do TR e riscos do PNCP.
  4. **Fila de Contratações (100vh)**: Listagem de editais com accordion de tabela de especificações extraídas e botão `🔬 Análise`.
  5. **Floating Command Bar + Botão ETP**: Pílula flutuante de comando fixada no rodapé central contendo a ação primária `[ 📄 Gerar Minuta de ETP ]`.
