# Inteligência de Licitações IA 🏛️🤖

Este repositório contém um sistema inteligente projetado para modernizar, automatizar e agregar alto valor jurídico e de inteligência às compras públicas brasileiras. Nascido originalmente de uma prova de conceito em `n8n`, o sistema foi reescrito em uma arquitetura modular utilizando Python (Backend) e React (Frontend).

## 🎯 Objetivo Principal

O objetivo do software é automatizar o processo de **Pesquisa de Mercado** (Art. 23 da Lei 14.133) e **Benchmarking de Estudos Técnicos Preliminares (ETP)**. O sistema busca no Portal Nacional de Contratações Públicas (PNCP) contratações similares à necessidade do usuário, baixando, organizando e extraindo a inteligência dos editais de forma autônoma.

## 🛠️ Casos de Uso (Funcionalidades)

1. **Pesquisa de Mercado:**
   - O usuário fornece um descritivo (Ex: Termo de Referência).
   - O sistema usa a LLM para derivar as melhores palavras-chave e critérios de busca.
   - O sistema varre o PNCP, aplica Regex inteligente para resgatar apenas arquivos válidos (Editais e Anexos) descartando lixo burocrático.
   - O sistema realiza a **Triagem Semântica** avaliando quem deu `MATCH` perfeito ou `COMPLETO` em escopo, suportando modo individual e **Triagem em Lote de Prompts LLM (Batch Multiple Requests)** com fallback gracioso automático.
2. **Benchmarking para ETP:**
   - Similar à pesquisa de mercado, mas o sistema aceita também referências `PARCIAIS` para que o pregoeiro ou agente de contratação tenha base técnica de comparação na construção de seus estudos.
3. **Roteador Híbrido de LLMs (LLM Router):**
   - Roteamento inteligente de prompts via LiteLLM SDK com resiliência automática.
   - Detecção de limite de tokens de entrada para saltar modelos incompatíveis antes da chamada.
   - Redundância e fallback sequencial automático para provedores secundários (Cloud ou Ollama local).
   - Painel web para reordenação dinâmica de prioridade, cadastro de provedores e telemetria de consumo em tempo real.
4. **Workflow Human-in-the-Loop (HITL v2):**
   - Grafo LangGraph controlando a máquina de estados, com checkpoints no SQLite (`SqliteSaver`).
   - Pausa para aprovação humana na geração de critérios (Etapa 1) e na triagem de contratos (Etapa 2).
   - Canal de streaming SSE para notificações em tempo real.
   - Notificações nativas do navegador para alertar quando o processamento assíncrono terminar.

## 🧩 Arquitetura Tecnológica

* **Backend:** FastAPI (Python), SQLAlchemy, Pydantic, LangGraph (`SqliteSaver`).
* **Frontend:** React (Vite) + Vanilla CSS (Design System Premium Glassmorphism).
* **IA / LLM:** LiteLLM (roteamento e fallback resiliente) e LangChain.
* **Engenharia de Dados:** Utilitários em Python para extração de ZIPs, leitura inteligente de Regex e TTL Cache local no SQLite.
* **Backup:** Módulo autônomo de sincronização dupla com Google Drive para proteção On-Site dos bancos `sqlite.db` e cache físico de PDFs.

## 📚 Documentação Adicional

O sistema de documentação foi estruturado para suportar o crescimento do projeto. Veja o diretório `docs/`:

* `docs/architecture/architectural_intelligence_ideas.md`: Dossiê técnico e ideias para o futuro (Deep Document Understanding, FAISS, HelBERT).
* `docs/roadmap/planned_features.md`: Lista de funcionalidades planejadas e backlog.
* `docs/historical/`: Projetos e planos antigos já implementados (como `plano_router_hitl.md`).
* `docs/guides/INSTALL.md`: Guia de instalação e dependências.
