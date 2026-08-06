# Ticket: T-BMK-01 — Arquitetura do Banco de PDFs Híbrido & Domain Clustering
Date: 2026-08-05
Type: task

**Tipo**: `research` / `grilling`
**Status**: Closed (Resolved)

## Question

Como estruturar o **Banco de PDFs do PNCP Híbrido/Acumulativo por Similaridade** para que o aplicativo aproveite os PDFs baixados em workspaces anteriores sem causar *Context Overload* (estouro da janela de contexto de tokens do LLM)?

---

## Resolution

- **Cadernos por Cluster Temático (NotebookLM Pro)**: O sistema gerencia Cadernos no NotebookLM organizados por clusters de objetos (ex: `ti.software`, `veiculos.manutencao`), aproveitando a capacidade estendida do NotebookLM Pro (até 200 fontes por caderno).
- **Escopo por Workspace vs "Modo Memória"**:
  - *Modo Padrão*: As queries do NotebookLM utilizam o filtro de fontes (`selected_sources`) restrito aos arquivos baixados no workspace ativo, garantindo isolamento estrito.
  - *Modo Memória (Ativado via UI/IA)*: O usuário ou a IA podem expandir o escopo para incluir fontes históricas acumuladas no cluster temático de workspaces anteriores, ativando a inteligência empírica histórica.
- **Aproveitamento Duplo**: O mecanismo serve tanto para o **Modo Pesquisa de Preços** (ampliar amostras se o quórum de 3 preços secar) quanto para o **Modo Benchmarking ETP** (identificar cláusulas e padrões empíricos do mercado público).
