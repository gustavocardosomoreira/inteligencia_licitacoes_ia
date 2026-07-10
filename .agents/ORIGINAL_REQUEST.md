# Original User Request

## Initial Request — 2026-07-10T14:01:08Z

# Teamwork Project Prompt — Draft

> Status: Launched
> Goal: Craft prompt → get user approval → delegate to teamwork_preview

Desenvolvimento de dois novos módulos fundamentais para a Inteligência de Licitações IA: um Roteador LLM resiliente e um fluxo de aprovação Human-in-the-Loop (HITL).

Working directory: c:\Users\gustavomoreira\Documents\Antigravity Projects\inteligencia-licitacoes-ia
Integrity mode: demo

## Requirements

### R1. Módulo Roteador LLM (LiteLLM)
Implementar uma interface de roteamento e fallback para modelos de linguagem. O módulo deve utilizar a biblioteca LiteLLM em Python para gerenciar nativamente múltiplas engines. Deve suportar configuração para priorizar provedores cloud gratuitos (como Google AI Studio e OpenRouter) e configurar um fallback automático para instâncias locais (Ollama) ou outros provedores pagos em caso de falha, timeout ou rate limit na prioridade 1.

### R2. Workflow Human-in-the-loop (LangGraph)
Implementar a estrutura base do sistema de validação humana utilizando LangGraph. O fluxo deve empregar nós e checkpoints (máquina de estado) de forma que a execução seja efetivamente pausada ao gerar os critérios de filtragem ou selecionar contratos. O sistema deve aguardar um input assíncrono (aprovação ou edição dos critérios/resultados pelo usuário) antes de resumir a execução.

## Acceptance Criteria

### Roteamento LLM
- [ ] Um script de teste (ex: `test_router.py`) deve instanciar o roteador configurado com dois provedores.
- [ ] Ao forçar a falha do primeiro provedor (ex: configurando uma chave de API inválida), o teste deve comprovar que o sistema realizou o fallback com sucesso, retornando uma resposta válida do segundo provedor (ex: uma instância local Ollama simulada or real).

### Validação HITL
- [ ] Um script de teste (ex: `test_hitl_workflow.py`) deve iniciar a execução do grafo LangGraph e demonstrar que o processo paralisou em um estado de espera (checkpoint) aguardando input humano.
- [ ] O script deve então injetar programaticamente uma aprovação/edição no estado do grafo e provar que o fluxo foi retomado corretamente e concluído incorporando as alterações inseridas.
