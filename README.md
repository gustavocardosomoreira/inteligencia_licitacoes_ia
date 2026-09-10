# Inteligência de Licitações IA 🏛️🤖

Este repositório contém uma plataforma de Inteligência Agêntica projetada para modernizar, automatizar e agregar alto valor jurídico às compras públicas brasileiras. O sistema executa de forma autônoma e guiada por humano a **Pesquisa de Mercado (Art. 23 da Lei 14.133/2021)** e o **Benchmarking de Estudos Técnicos Preliminares (ETP)** a partir de dados do Portal Nacional de Contratações Públicas (PNCP) e Atas de Registro de Preços.

---

## 🎯 Objetivo & Visão Híbrida

O objetivo do software é expandir e potencializar a atuação do comprador público/pregoeiro, em vez de substituí-lo. A IA atua de forma transparente como um assistente especialista:
- **Pesquisa de Mercado Autónoma & HITL**: Busca contratações públicas similares, extrai especificações técnicas e tabelas de preços, e compõe a amostragem legal do Art. 23.
- **Redesign Híbrido Ideia 4**: Interface moderna com Fila de Contratações em altura total (100vh), Barra de Comando Flutuante (`Floating Command Bar` no rodapé central estilo Raycast/Cursor) e Modal Glassmorphic para momentos de decisão (Human-in-the-Loop).
- **Aprovação Automática Silenciosa**: Candidatos com alta similaridade ($\ge 80\%$, incluindo $100\%$ / MATCH idêntico) são aprovados automaticamente para a amostragem, salvando a tabela de itens no card. O usuário só é consultado via Checkpoint quando há dúvida em itens parciais ($<80\%$) ou escassez de dados.

---

## 🛠️ Casos de Uso & Funcionalidades

1. **Pesquisa de Mercado (Art. 23 da Lei 14.133/2021)**:
   - Ingestão via upload de PDF de Termo de Referência (TR) ou texto descritivo.
   - Derivação automática de 3 queries abrangentes (sinônimos e correlatos) para varredura no PNCP e em Atas de Registro de Preços.
   - Descoberta com ordem natural PNCP e quick viability determinística e consultiva. A remoção dos caminhos legados de pré-triagem SLM está especificada na [ADR-014](docs/adr/ADR-014-modular-backend-and-incremental-extraction.md).
   - Análise profunda sequencial com extração de especificações e cálculo estatístico (média, mediana, P25, P75, desvio padrão).
   - Exportação do relatório consolidado em Excel (3 abas), PDF e JSON.

2. **Harness Agêntico Nativo `google-antigravity` SDK & RouterLLM**:
   - Backend orquestrado via `google.antigravity` SDK nativo no `MaestroAgentService`, com rastreamento de pensamentos (`thoughts`), acionamento de ferramentas (`tool_calls`), compactação automática de contexto (50k tokens) e retomada de sessão (`sdk_conversation_id`).
   - Roteamento de LLM via `RouterLLM` com separação por tiers (`maestro` para Gemini Pro, `worker` para Gemini Flash), circuit breaker e telemetria.

3. **Chat Agêntico Unificado (`assistant-ui`)**:
   - Desenvolvido sobre a biblioteca open-source `@assistant-ui/react` em Modo Completo.
   - Histórico de conversa mantido e sincronizado por workspace na tabela `workspace_chats` (`GET/PUT /api/workspaces/{id}/chat`).
   - Passo de raciocínio da IA recolhido em accordion (`<Reasoning>`), respostas em Markdown limpo sem JSONs brutos e cartões HITL inline.

4. **Ferramentas Cliente Unidirecionais (Client Tool Calls)**:
   - A IA aciona dinamicamente efeitos na interface sem travar a execução (Fire-and-Forget): destaque de cards (`destacar_candidato`), filtragem dinâmica ao vivo (`filtrar_lista`) e scroll automático (`rolar_para_card`).

5. **Engine Primária de Documentos (NotebookLM) & Fallback Local**:
   - Extração e RAG de documentos PDF/ZIP via Google NotebookLM (`NotebookLMDeepAnalysisTool`).
   - Fallback automático e transparente para `LocalDeepAnalysisTool` (PyPDF + subagentes locais Gemini Flash) em caso de falha da API externa.

6. **Análise Profunda Sob Demanda**:
   - Botão individual (`🔬 Análise`) em cada card de candidato para forçar a avaliação profunda imediata daquela contratação.

---

## 🧩 Arquitetura Tecnológica

* **Backend:** FastAPI (Python), SQLAlchemy, Pydantic, SDK nativo `google.antigravity`, `RouterLLM` (LiteLLM), PyPDF.
* **Frontend:** React (Vite), `@assistant-ui/react`, `@assistant-ui/react-markdown`, Vanilla CSS (Design System Glassmorphism).
* **Engenharia de Dados & RAG:** Integration com Google NotebookLM API, descompactação recursiva (.zip, .7z, .rar) e TTL Cache em SQLite.
* **Persistência:** SQLite (`sqlite.db`) com modelos `Workspace`, `WorkspaceChat` e retenção de estado do SDK.

---

## 📚 Documentação do Repositório

Consulte o diretório `docs/` para obter especificações detalhadas:

* `PROJECT.md`: Visão geral da arquitetura agêntica, roteamento e milestones.
* `docs/architecture/assistant_ui_architecture.md`: Especificação de integração do `@assistant-ui/react` e unificação do Agente Maestro.
* `docs/architecture/ui_layout_redesign_spec.md`: Detalhamento da Ideia 4 (Floating Command Bar + Modal Glassmorphic) e preservação da Ideia 1 (Drawer).
* `docs/architecture/hybrid_agent_ui_spec.md`: Especificação funcional completa do app híbrido e regras de domínio.
* `docs/roadmap/analise_profunda_feature.md`: Visão macro do fluxo de análise profunda de contratações.
* `docs/roadmap/planned_features.md`: Backlog histórico; consulte a auditoria vinculada no próprio arquivo para o destino atual de cada ideia.
* `docs/roadmap/procurement_product_notebook.md`: Caderno vivo de conhecimento prático, ideias, hipóteses e decisões pendentes do domínio de licitações.
* `docs/guides/INSTALL.md`: Guia de instalação do ambiente backend (venv) e frontend (npm).
