# 🏗️ Visão Macro & Especificação Técnica: Sistema Agêntico Maestro (SDK Agent Loop)

`effort-slug`: `maestro-sdk-loop`
`status`: `RESOLVED / PROD-READY`

---

## 1. Filosofia de Design e Dinâmica do App

```text
"O agente Maestro orquestra a pesquisa de mercado autonomamente via SDK google.antigravity, o dashboard sincroniza via client tools em tempo real, o humano intervém sem travar a aplicação."
```

O aplicativo combina a inteligência agêntica do Maestro com um dashboard interativo não intrusivo. A pesquisa de mercado analisa candidatos sequencialmente perseguindo autonomamente o quórum de **5 preços válidos** ($\text{score} \ge 80\%$) conforme o Art. 23 da Lei 14.133/2021.

---

## 2. Arquitetura Macro do Fluxo Agêntico

```mermaid
flowchart TB
    subgraph FASE_INICIAL ["Fase 1: Ingestão & Pré-filtragem"]
        U["Usuário insere TR ou Texto no Workspace"] --> O["Extração de critérios e ingesta PNCP"]
        O --> L["Fila de Contratações (100vh) no Dashboard"]
    end

    subgraph FASE_PROFUNDA ["Fase 2: Análise Profunda Agêntica (SDK google.antigravity)"]
        L -->|"Pesquisa Completa / Chat"| M["🎯 MAESTRO (google.antigravity SDK Agent)<br/>stream_run() + SQLiteSession"]
        
        M -->|Extração Factual| EX["extrair_especificacoes(alvo, arquivo)"]
        M -->|Qualitative Q&A| LD["ler_documento(candidate_id, pergunta, estrategia)"]
        M -->|CoT Component Grade| CP["comparar_itens(candidate_id)"]
        M -->|Persistence| SV["salvar_analise(candidate_id, analise_dict)"]
        
        CP --> EVAL{"Avaliação de Score & Quórum Art. 23"}
        EVAL -->|Valid Count >= 5| RPT["gerar_relatorio_art23()"]
        EVAL -->|Exaustão de Candidatos / Dúvida Recorrente| HITL["solicitar_decisao_usuario()<br/>HitlCheckpointInterrupt"]
        
        SV --> SSE["📡 Streaming Generic AgentEvents<br/>(thought, tool_call, tool_result, checkpoint, message, artifact)"]
        HITL --> SSE
    end
```

---

## 3. Dinâmica HITL (Stateless Suspension), Auto-Aprovação e Conservação de Dados

1. **Auto-Aprovação Silenciosa ($\ge 0.80$ / MATCH 100%)**:
   Contratações avaliadas com similaridade $\ge 80\%$ são aprovadas e salvas via `salvar_analise`. O sistema extrai a tabela de especificações técnicas/preços e atualiza o card accordion no dashboard em tempo real.
2. **Arquitetura Stateless Suspension (HITL Protocol)**:
   Quando o Maestro chama `solicitar_decisao_usuario`, a ferramenta dispara a exceção `HitlCheckpointInterrupt`. O serviço serializa o estado (`HitlState`) na coluna `hitl_state_json` do workspace e encerra a requisição HTTP. A retomada ocorre via `POST /api/workspace/{id}/deep_analysis/resume`, injetando uma mensagem do tipo `Tool Return` na memória do agente.
3. **Quórum Art. 23 de 5 Preços Válidos**:
   O relatório final estatístico (Média, Mediana, P25, P75) é gerado via `gerar_relatorio_art23` assim que atingida a amostra válida de 5 candidatos.
4. **Client Tool Calls (UI Side-Effects)**:
   Interações visuais (`destacar_candidato`, `filtrar_lista`, `rolar_para_card`) são emitidas como `tool_call` / `tool_result` e capturadas pelos hooks do React para animações do DOM.

---

## 4. O Frontend em Ação (`@assistant-ui/react` & MaestroRuntimeAdapter)

- **`AgentChatWindow.jsx`**: Desenvolvido sobre `@assistant-ui/react` consumindo `useExternalStoreRuntime`. Raciocínio agêntico exibido em bloco recolhível `<Reasoning>`.
- **`CandidateQueue.jsx`**: Listagem em altura total (100vh) com suporte a layout Floating Command Bar e Modal Glassmorphic.
- **`CandidateCard.jsx` & `DeepAnalysisView.jsx`**: Exibe o accordion de itens/especificações extraídos por IA em formato Markdown.

---

## 5. Soluções Implementadas & Arquitetura Atualizada (Agosto 2026)

- **Unificação no SDK `google.antigravity`**: `MaestroAgentService` instanciado via SDK nativo com `AgentProtocol` (`stream_run` e `build_resume_history`).
- **Catalog de 10 Ferramentas de Domínio**: `backend/app/domain/tools.py` expõe `extrair_especificacoes`, `ler_documento`, `comparar_itens`, `salvar_analise`, `gerar_relatorio_art23`, `solicitar_decisao_usuario`, `destacar_candidato`, `buscar_pncp`, `obter_detalhes_candidato`, `listar_candidatos`.
- **Etiquetagem AI de Documentos**: `FiltragemArquivosService` marca arquivos com `[RECOMENDADO_LEITURA]` ou `[RUIDO_BUROCRATICO]`.
