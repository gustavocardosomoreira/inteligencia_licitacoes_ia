# Inteligência de Licitações IA 🏛️🤖

Este repositório contém um sistema inteligente projetado para modernizar, automatizar e agregar alto valor jurídico e de inteligência às compras públicas brasileiras. Nascido originalmente de uma prova de conceito em `n8n`, o sistema foi reescrito em uma arquitetura modular utilizando Python (Backend) e React (Frontend).

## 🎯 Objetivo Principal

O objetivo do software é automatizar o processo de **Pesquisa de Mercado** (Art. 23 da Lei 14.133) e **Benchmarking de Estudos Técnicos Preliminares (ETP)**. O sistema busca no Portal Nacional de Contratações Públicas (PNCP) contratações similares à necessidade do usuário, baixando, organizando e extraindo a inteligência dos editais de forma autônoma.

## 🛠️ Casos de Uso (Funcionalidades)

1. **Pesquisa de Mercado:**
   - O usuário fornece um descritivo (Ex: Termo de Referência).
   - O sistema usa a LLM para derivar as melhores palavras-chave e critérios de busca.
   - O sistema varre o PNCP, aplica Regex inteligente para resgatar apenas arquivos válidos (Editais e Anexos) descartando lixo burocrático.
   - O sistema realiza uma "Triagem Semântica" avaliando quem deu `MATCH` perfeito ou `COMPLETO` em escopo.
2. **Benchmarking para ETP:**
   - Similar à pesquisa de mercado, mas o sistema aceita também referências `PARCIAIS` para que o pregoeiro ou agente de contratação tenha base técnica de comparação na construção de seus estudos.

## 🧩 Arquitetura Tecnológica

* **Backend:** FastAPI (Python), SQLAlchemy, Pydantic.
* **Frontend:** React (Vite) + Vanilla CSS (Design System Premium Glassmorphism).
* **IA / LLM:** LangChain com suporte a RAG (Recuperação de Manuais Locais).
* **Engenharia de Dados:** Utilitários em Python para extração de ZIPs, leitura inteligente de Regex e TTL Cache local no SQLite.
* **Backup:** Módulo autônomo de sincronização dupla com Google Drive para proteção On-Site dos bancos `sqlite.db` e cache físico de PDFs.

## 🚀 Visão Futura (Próximos Passos de P&D)

Este software está em constante evolução. Para os próximos ciclos de desenvolvimento em Inteligência Artificial, os focos arquiteturais são:

1. **Roteador Híbrido de LLMs (LLM Router):**
   - Transição do LangChain padrão para um Módulo de Roteamento (como `LiteLLM`).
   - O sistema deve priorizar inferências em LLMs Cloud Gratuitas (Google AI Studio, OpenRouter, Qwen, ChatGPT free tier).
   - Deve possuir forte resiliência (**Redundância/Fallback**) lidando nativamente com Timeouts (característicos de APIs gratuitas), saltando automaticamente para outro provedor livre, para modelos locais (llama.cpp/Ollama) ou para APIs pagas em último caso.

2. **Human-in-the-Loop (HITL):**
   - Inserção de bloqueios iterativos onde o agente humano aprova ou edita:
     * A geração inicial de critérios estruturados.
     * A calibração da triagem (IA avalia 1-2 contratos iniciais, humano corrige/confirma o viés do "Match", e só então a IA continua no lote completo).

## 📚 Documentação Adicional

Dentro da pasta `/docs` encontram-se os artefatos técnicos de planejamento histórico:
* `implementation_plan.md`: Reflete a progressão histórica da migração do n8n para a arquitetura Python/React atual.
* `task.md`: O roadmap de features implementadas até o momento da construção inicial.
