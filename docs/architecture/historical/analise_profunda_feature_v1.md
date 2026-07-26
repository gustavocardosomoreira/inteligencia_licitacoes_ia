# 🏗️ Visão Macro: Sistema Agêntico de Análise Profunda de Contratações

> Documento consolidado a partir do grill-me interativo. Define a arquitetura macro antes de qualquer implementação micro.

---

## 1. Filosofia de Design

```
"O agente conduz, o dashboard exibe, o humano direciona."
```

| Princípio | Decisão |
|---|---|
| **Paradigma de interação** | Híbrido — Agente Maestro orquestra, resultados materializam no dashboard em tempo real |
| **Âncora visual** | Lista de contratações continua como interface principal (o que o usuário já conhece) |
| **Momento do HITL** | Checkpoints intermediários + grill-me sob demanda (agente nunca força) |
| **Profundidade de análise** | 2 fases: varredura rápida de todos → análise profunda seletiva com expansão controlada |
| **Evolução vs. ruptura** | Gradual — triagem atual (CriteriosBusca) coexiste; agente complementa e pode corrigir |
| **Custo** | Agentes leves onde viável (Flash/modelos baratos), Pro só onde necessário (orquestração, síntese) |
| **Deliverable** | Ambos — dados estruturados nos candidatos (granular) + relatório de síntese (macro) |
| **Módulo prioritário** | Pesquisa de Mercado primeiro (concreto, mensurável) |

---

## 2. Arquitetura Macro do Fluxo Agêntico

```mermaid
flowchart TB
    subgraph HOJE ["Fluxo Atual (mantido)"]
        U["Usuário descreve necessidade"] --> C["LLM gera CriteriosBusca"]
        C --> B["Busca PNCP<br/>(multi-termo + sinônimos)"]
        B --> E["Embeddings + Blended Rank"]
        E --> T["Triagem SLM<br/>(MATCH/COMPLETO/PARCIAL/DISCARD)"]
        T --> L["Lista de Contratações<br/>no Dashboard"]
    end

    subgraph NOVO ["Camada Agêntica (nova)"]
        L -->|"Usuário aciona<br/>Análise Profunda"| M["🎯 MAESTRO<br/>(Agente Orquestrador)"]
        
        M -->|"Se precisa clarificar"| GM["💬 Grill-Me<br/>sob demanda"]
        GM -->|"Respostas do usuário"| M
        
        M --> F1["📋 FASE 1: Varredura Rápida<br/>(todos os aprovados)"]
        F1 -->|"Classifica potencial<br/>de aprofundamento"| CP1["🔔 CHECKPOINT 1<br/>Apresenta panorama"]
        
        CP1 -->|"Usuário: Expandir / Redirecionar / Parar"| M
        
        M --> F2["🔬 FASE 2: Análise Profunda<br/>(amostra inteligente)"]
        F2 -->|"Invoca micro-skills"| SK["⚡ MICRO-SKILLS<br/>extrair_precos<br/>analisar_escopo<br/>comparar_specs<br/>..."]
        SK --> R["📊 Resultados no Dashboard<br/>(progressivo, tempo real)"]
        
        R --> CP2["🔔 CHECKPOINT N<br/>A cada ~10 analisados"]
        CP2 -->|"Expandir / Redirecionar / Parar"| M
        
        M -->|"Quando parar"| REL["📄 Relatório de Síntese<br/>(consolidado)"]
    end

    style HOJE fill:#1a1a2e,stroke:#16213e,color:#e0e0e0
    style NOVO fill:#0f3460,stroke:#533483,color:#e0e0e0
    style M fill:#e94560,stroke:#533483,color:#fff
```

---

## 3. As Duas Fases da Análise

### Fase 1 — Varredura Rápida (Cobertura Total, Custo Baixo)

| Aspecto | Detalhe |
|---|---|
| **Input** | Todos os candidatos aprovados na triagem (~30-50) |
| **O que analisa** | Metadados já disponíveis + **nomes dos arquivos** (o [FiltragemArquivosService](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/app/services/files.py) já faz scoring por nome) |
| **Não faz** | Download nem leitura de PDFs |
| **Output** | Classificação de "potencial de aprofundamento": `ALTO` (tem TR + planilha), `MÉDIO` (só edital), `BAIXO` (arquivos pobres) |
| **Custo estimado** | ~$0.01/contratação (usa modelo leve, só metadados) |
| **Modelo sugerido** | Gemini Flash / modelo barato via RouterLLM |
| **HITL** | Checkpoint 1 — apresenta panorama e pergunta direção |

**Resultado para o usuário**: Visão panorâmica tipo:
> "Dos 42 aprovados, 18 têm documentação técnica rica (TR + orçamento), 15 têm apenas edital, 9 têm arquivos fracos. Recomendo começar pelos 18 ricos, priorizando diversidade de UF e valor. Posso prosseguir?"

---

### Fase 2 — Análise Profunda Seletiva (Aprofundamento Adaptativo)

| Aspecto | Detalhe |
|---|---|
| **Input** | Amostra inteligente (~8-12 contratações com diversidade de UF, órgão, valor, data) |
| **O que analisa** | Texto completo dos PDFs (download → extração de texto → prompt de análise) |
| **Output** | Dados estruturados por candidato (Pydantic) + citações com referência de página |
| **Custo estimado** | ~$0.03-0.06/PDF (Gemini Flash 2.0, ~15-30 páginas típicas) |
| **Modelo sugerido** | Gemini Flash 2.0 (1M contexto) para análise individual; Pro para síntese |
| **HITL** | Checkpoint a cada ~10 analisados |

**Expansão controlada pelo usuário**:
- ✅ **"Expandir"** — agente analisa mais candidatos na mesma direção
- 🔀 **"Redirecionar"** — "quero mais contratações de SP" ou "foque em empreitada global"
- ⏹️ **"Parar"** — dados suficientes, gerar relatório

**Custo total estimado por workspace**:
| Cenário | Contratações Analisadas (profundo) | Custo Fase 1 | Custo Fase 2 | Total |
|---|---|---|---|---|
| Mínimo | 8-10 | ~$0.40 | ~$0.40 | **~$0.80** |
| Típico | 15-20 | ~$0.40 | ~$0.90 | **~$1.30** |
| Exaustivo | 40-50 | ~$0.40 | ~$2.50 | **~$2.90** |

---

## 4. Arquitetura de Skills (Micro-Skills Modulares)

O agente Maestro orquestra **micro-skills** especializadas. Cada micro-skill é uma unidade atômica de capacidade.

```mermaid
flowchart LR
    subgraph MAESTRO ["Agente Maestro (Pro)"]
        O["Orquestração<br/>Decisões<br/>Síntese"]
    end

    subgraph SKILLS ["Micro-Skills (Flash/Barato)"]
        S1["📄 extrair_texto_pdf<br/>pdfplumber + OCR fallback"]
        S2["💰 extrair_precos<br/>Valores, quantitativos,<br/>regime de execução"]
        S3["🔍 analisar_escopo<br/>Delimitação do perímetro,<br/>inclusões/exclusões"]
        S4["⚖️ comparar_specs<br/>Comparação técnica<br/>com objeto referência"]
        S5["📊 avaliar_compatibilidade<br/>ALTA/MÉDIA/BAIXA<br/>com justificativa"]
        S6["📝 gerar_relatorio<br/>Síntese consolidada"]
    end

    subgraph MODOS ["Skills de Modo"]
        PM["🔵 pesquisa_mercado<br/>Orquestra: S1→S2→S3→S4→S5"]
        BM["🟢 benchmarking<br/>Orquestra: S1→S3→(normas,<br/>SLAs, riscos, boas práticas)"]
    end

    O --> PM
    O --> BM
    PM --> S1
    PM --> S2
    PM --> S3
    PM --> S4
    PM --> S5
    BM --> S1
    BM --> S3
    O --> S6

    style MAESTRO fill:#e94560,stroke:#533483,color:#fff
    style SKILLS fill:#1a1a2e,stroke:#16213e,color:#e0e0e0
    style MODOS fill:#0f3460,stroke:#533483,color:#e0e0e0
```

> [!NOTE]
> A skill `extrair_texto_pdf` é puramente programática (sem LLM), rodando localmente. As demais invocam LLM.

> [!IMPORTANT]
> As micro-skills são **compatíveis com Antigravity SDK**: cada uma é um conjunto de instruções em markdown que um agente pode seguir. O Maestro pode ser implementado como um agente Antigravity que invoca subagentes para cada skill.

---

## 5. UX — Como os Resultados Aparecem no Dashboard

### Pesquisa de Mercado — View expandida no card

```
┌─────────────────────────────────────────────────────────────┐
│  📋 Contratação #14 — Pref. Municipal de Campinas           │
│  "Manutenção preventiva e corretiva de ar condicionado"      │
│  MATCH │ Valor: R$ 340.000,00 │ Campinas/SP │ 2025          │
│─────────────────────────────────────────────────────────────│
│  ▼ Análise Profunda                                         │
│  ┌───────────────────────────────────────────────────────┐   │
│  │ Compatibilidade: 🟢 ALTA                              │   │
│  │                                                        │   │
│  │ Escopo: Manutenção preventiva mensal + corretiva       │   │
│  │ sob demanda de 47 aparelhos split [¹]                  │   │
│  │                                                        │   │
│  │ Especificações:                                        │   │
│  │ • Equipe: 2 técnicos + 1 supervisor [²]               │   │
│  │ • SLA corretiva: 24h úteis [²]                         │   │
│  │ • Inclui peças até R$ 500/und [³]                      │   │
│  │                                                        │   │
│  │ Valores extraídos:                                     │   │
│  │ ┌────────────────────┬───────┬──────────┬──────────┐   │   │
│  │ │ Item               │ Qtd   │ V.Unit   │ V.Total  │   │   │
│  │ ├────────────────────┼───────┼──────────┼──────────┤   │   │
│  │ │ Manut. preventiva  │ 12/mês│ R$18.500 │R$222.000 │   │   │
│  │ │ Manut. corretiva   │ est.  │    —     │R$ 80.000 │   │   │
│  │ │ Peças/materiais    │ est.  │    —     │R$ 38.000 │   │   │
│  │ └────────────────────┴───────┴──────────┴──────────┘   │   │
│  │                                                        │   │
│  │ [¹] TR, item 3.1  [²] TR, item 5.2  [³] TR, item 7.4 │   │
│  │      ⌃ hover: mini-preview do PDF                      │   │
│  └───────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
```

### Citações com Mini-Preview (estilo NotebookLM)

Cada `[¹]` é interativo:
- **Hover**: Tooltip com o trecho literal do PDF + miniatura da página
- **Click**: Abre o PDF na página exata (viewer integrado ou nova aba)

### Benchmarking — Relatório é o output principal

No modo benchmarking, o card individual mostra menos dados (resumo do escopo + requisitos notáveis). O **relatório consolidado** é o deliverable principal, com:
- Tabela comparativa de como diferentes órgãos estruturaram a contratação
- Padrões emergentes (ex: "7 de 12 contratações exigem ISO 9001")
- Inovações e boas práticas destacadas
- Riscos comuns identificados

---

## 6. Ciclo de Vida Completo — Pesquisa de Mercado (End-to-End)

```mermaid
sequenceDiagram
    actor U as Usuário
    participant D as Dashboard
    participant M as Maestro
    participant S as Skills
    participant P as PNCP

    U->>D: Cria workspace<br/>"Manutenção de ar condicionado"
    D->>M: Busca + Triagem SLM (fluxo atual)
    M-->>D: 150 candidatos, 42 aprovados
    D-->>U: Lista de contratações

    U->>D: Clica "🔬 Análise Profunda"
    D->>M: Inicia análise modo=pesquisa_mercado

    Note over M: Fase 1: Varredura Rápida
    M->>S: Avaliar potencial dos 42 aprovados
    S-->>M: 18 ALTO, 15 MÉDIO, 9 BAIXO

    M-->>D: CHECKPOINT 1
    D-->>U: "18 com doc rica, 15 médio, 9 fraco.<br/>Começo pelos 18 ricos?"

    U->>D: "✅ Vai, mas prioriza SP e MG"
    D->>M: Redireciona com filtro UF

    Note over M: Fase 2: Análise Profunda
    loop Para cada contratação selecionada
        M->>P: Download PDFs filtrados
        M->>S: extrair_texto_pdf
        M->>S: extrair_precos + analisar_escopo
        M->>S: avaliar_compatibilidade
        S-->>D: Atualiza card em tempo real
    end

    M-->>D: CHECKPOINT 2 (após ~10)
    D-->>U: "10/18 analisados. Padrão:<br/>média R$280k, 70% empreitada global.<br/>Expandir para os 15 médios?"

    U->>D: "⏹️ Parar, dados suficientes"
    D->>M: Gerar relatório de síntese

    M->>S: gerar_relatorio (usa Gemini Pro)
    S-->>D: Relatório + dados estruturados
    D-->>U: Relatório disponível para download
```

---

## 7. Compatibilidade com Antigravity SDK

| Componente | Mapeamento Antigravity |
|---|---|
| **Maestro** | Agente principal (modelo Pro) com system prompt de orquestração |
| **Micro-skills** | Skills em markdown (`.md`) no diretório de skills do workspace |
| **Subagentes** | Workers descartáveis (Flash/barato) invocados pelo Maestro |
| **Checkpoints** | O Maestro para e aguarda input do usuário (padrão HITL) |
| **Grill-me** | O Maestro pode invocar grill-me sob demanda quando precisa de clarificação |
| **Estado** | Persistido no workspace (SQLite + checkpointer do LangGraph existente) |

---

## 7.1 Roteamento de Subagentes via RouterLLM

O `RouterLLM` (em `backend/app/llm/router.py`) é o componente central de roteamento de LLMs do sistema. Ele já implementa:
- **Prioridade por banco de dados**: providers são lidos e ordenados por `LLMProvider.priority` da tabela SQLite (`LLMProvider`).
- **Circuit Breaker**: providers em estado `open` são pulados automaticamente.
- **Rate Limiting**: RPM/RPD por modelo, com cooldown e backoff exponencial.
- **Fallback automático**: se o modelo 1 falhar (timeout, 429, etc.), o RouterLLM tenta o modelo 2, 3...N na ordem de prioridade.

### Como o Maestro deve usar o RouterLLM para rotear subagentes por papel:

```python
# backend/app/services/maestro_agent.py

from app.llm.router import RouterLLM
from app.db.session import SessionLocal
from app.db.models import LLMProvider

def _get_router_for_tier(tier: str) -> RouterLLM:
    """
    Retorna um RouterLLM filtrado por tier (nível de modelo).

    Tiers propostos (adicionado como campo `tier` na tabela LLMProvider):
    - 'maestro' → modelos Pro (Gemini 2.5 Pro, GPT-4o) — usados pelo Orquestrador
    - 'worker'  → modelos baratos (Gemini Flash, Qwen, etc.) — usados pelas micro-skills
    - 'any'     → sem filtro (comportamento atual)
    """
    db = SessionLocal()
    try:
        q = db.query(LLMProvider).filter(LLMProvider.enabled == True)
        if tier == 'maestro':
            q = q.filter(LLMProvider.tier == 'maestro')
        elif tier == 'worker':
            q = q.filter(LLMProvider.tier == 'worker')
        providers = q.order_by(LLMProvider.priority.asc()).all()
        models_config = [
            {"model": p.model, "api_key": p.api_key or "", "api_base": p.api_base}
            for p in providers
        ]
    finally:
        db.close()
    return RouterLLM(models_config=models_config)

# Uso no Maestro:
maestro_llm  = _get_router_for_tier('maestro')  # Pro para orquestração e síntese
worker_llm   = _get_router_for_tier('worker')   # Flash/barato para micro-skills
```

### Mudanças no Schema para suportar tiers:

| Campo | Tabela | Valores possíveis | Descrição |
|---|---|---|---|
| `tier` | `llm_providers` | `maestro`, `worker`, `any` | Papel do modelo no sistema agêntico |

```sql
-- Migração segura (já no padrão do session.py):
ALTER TABLE llm_providers ADD COLUMN tier VARCHAR DEFAULT 'any';
```

### Interface de usuário — seletor de tier na tela de LLMs:

O usuário já consegue reordenar providers pela UI. Bastará adicionar um **dropdown de Tier** ao lado do nome do provider para que o usuário defina qual modelo é Maestro vs. Worker sem tocar em código.

---

## 8. Evolução Gradual — Fases de Implementação

### Fase 0 ✅ Completa
Fluxo atual: Busca → Triagem SLM → Lista de contratações → Download ZIP manual.

### Fase 1 — MVP Backend (Infraestrutura Agêntica)
- [x] `extrair_texto_pdf` — [pdf_extraction.py](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/app/services/pdf_extraction.py) com pdfplumber + GCP Vision + Tesseract fallback
- [x] Micro-skills em markdown — [backend/app/skills/](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/app/skills/) (5 skills criadas)
- [x] Modelos Pydantic `ValorExtraido` e `ResultadoPesquisaMercado` — [models.py](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/app/domain/models.py)
- [x] Colunas de análise profunda no banco — [workspace_models.py](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/app/db/workspace_models.py) + migração segura em `session.py`
- [x] `MaestroAgentService` com Fase 1 (Varredura Rápida) e Fase 2 (Análise Profunda em Amostra) — [maestro_agent.py](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/app/services/maestro_agent.py)
- [x] Endpoints REST `/deep_analysis/scan` e `/deep_analysis/sample` — [workspace_endpoints.py](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/app/api/workspace_endpoints.py)
- [x] Suíte de testes 3/3 passando — [test_deep_file_analysis.py](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/backend/tests/test_deep_file_analysis.py)
- [ ] **RouterLLM tier system** — campo `tier` em `LLMProvider` + `_get_router_for_tier()` no Maestro *(próximo)*

### Fase 2 — Frontend + HITL Real-Time ✅ Completa
- [x] View expandida no card com dados estruturados extraídos (`analise_profunda_json`) — [DeepAnalysisView.jsx](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/frontend/src/components/DeepAnalysisView.jsx)
- [x] Citações com mini-preview do PDF (hover com tooltip de trecho + clique direto na página exata)
- [x] Painel de progresso da análise (live updates via SSE em tempo real) — [AnalysisProgressPanel.jsx](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/frontend/src/components/AnalysisProgressPanel.jsx)
- [x] Botões de checkpoint HITL: Expandir / Redirecionar / Parar
- [x] Dropdown de Tier (Maestro/Worker) na tela de configuração de LLMs
- [x] Acionamento híbrido: individual por card + em lote via botão no workspace

### Fase 3 — Relatório de Síntese

- [ ] Endpoint de geração do relatório consolidado (PDF + JSON)
- [ ] Relatório de Pesquisa de Mercado: tabela comparativa de preços, estatísticas (média, P25, P75)
- [ ] Relatório de Benchmarking: padrões emergentes, riscos, boas práticas
- [ ] Download do relatório formatado

### Fase 4 — Benchmarking Mode
- [ ] Skill de modo `benchmarking` (requisitos técnicos, SLAs, riscos, boas práticas)
- [ ] Relatório consolidado de benchmarking
- [ ] Agente pode re-triar candidatos DISCARDados ao encontrar evidências nos PDFs

### Fase 5 — Evolução Avançada (Futuro)
- [ ] Canvas/Board agêntico (organização visual por clusters de objetos)
- [ ] Cross-workspace intelligence (aprendizados alimentam outros workspaces)
- [ ] Integração com banco de arquivos / NotebookLM

---

## 9. Texto para `planned_features.md`

```markdown
### 📄 Análise Profunda dos Arquivos da Contratação (Sistema Agêntico)
- [ ] **Pipeline de Extração de Texto**: Integrar `pdfplumber` + fallback OCR (`pytesseract`) para extrair texto dos PDFs já filtrados pelo `FiltragemArquivosService`.
- [ ] **Análise em 2 Fases**:
  - [ ] Fase 1 (Varredura Rápida): Classificar potencial de aprofundamento de todos os aprovados usando metadados + nomes de arquivos (modelo leve, ~$0.01/contratação).
  - [ ] Fase 2 (Análise Profunda Seletiva): Amostra inteligente com diversidade (UF, valor, órgão), expansível sob demanda pelo usuário via checkpoints intermediários (~$0.03-0.06/PDF).
- [ ] **Micro-Skills Modulares (Antigravity SDK compatível)**:
  - [ ] `extrair_texto_pdf` — Extração programática de texto de PDFs.
  - [ ] `extrair_precos` — Valores, quantitativos, regime de execução, vigência.
  - [ ] `analisar_escopo` — Delimitação do perímetro, inclusões/exclusões.
  - [ ] `comparar_specs` — Comparação técnica com objeto referência.
  - [ ] `avaliar_compatibilidade` — Grau ALTA/MÉDIA/BAIXA com justificativa.
  - [ ] `gerar_relatorio` — Síntese consolidada (tabela comparativa + insights).
- [ ] **Skills de Modo**: `pesquisa_mercado` (precificação Art. 23) e `benchmarking` (inteligência técnica para ETP).
- [ ] **Agente Maestro Orquestrador**: Agente em modelo Pro que orquestra micro-skills via subagentes baratos (Flash). Grill-me sob demanda para clarificação. Checkpoints com opções Expandir/Redirecionar/Parar.
- [ ] **UX de Verificação**: Citações com mini-preview do PDF (hover estilo NotebookLM). View expandida no card com dados estruturados extraídos.
- [ ] **Deliverable Duplo**: Dados estruturados por candidato (granular) + relatório de síntese consolidado (macro).
- [ ] **Evolução Gradual**: Triagem atual (CriteriosBusca) coexiste. No futuro, o agente pode re-triar candidatos DISCARDados ao descobrir evidências nos PDFs.
```

---

## Questões em Aberto Para Implementação

> [!IMPORTANT]
> **Viewer de PDF integrado**: Para a citação com mini-preview funcionar, precisamos de um viewer de PDF no frontend. Opções: `pdf.js` (Mozilla), `react-pdf`, ou simplesmente abrir em nova aba com âncora de página.

> [!WARNING]
> **Limite de contexto para PDFs longos**: TRs de obras podem ter 50-200 páginas. Estratégia: para Gemini Flash 2.0 com 1M tokens, documentos até ~100 páginas (~70K tokens) cabem inteiros. Acima disso, aplicar chunking por seções detectadas via headings/ToC.

> [!NOTE]
> **Agentes leves vs Pro**: O Maestro (orquestração, decisões, síntese) roda em Pro. As micro-skills de extração individual (extrair_precos, analisar_escopo) rodam em Flash/modelo barato. `extrair_texto_pdf` é puro Python, sem LLM.
