# PNCP PDF Optimization & Short Document Priority Strategy (Atas & Contratos vs. Full Editais)

**GitHub Issue:** #22  
**Projeto:** Inteligência de Licitações IA  
**Status:** ✅ Pesquisa & Arquitetura Concluídas  
**Data:** 2026-08-06  

---

## 1. Pergunta Central & Resposta Auditada

> **Pergunta:** Por que focar na identificação e leitura prioritária de PDFs de Atas de Registro de Preços e Contratos em vez de ler o Edital completo?

### Resposta Direta
**EFICIÊNCIA DE CONTEXTO E ECONOMIA DE TOKENS (10x MAIS RÁPIDO).**

1. **PDFs Curto-Prioritários (5 a 10 páginas)**:
   - PDFs de **Atas de Registro de Preços** (`[PDF_CURTO_PRIORITARIO]`) e **Contratos/Termos Aditivos** são documentos concisos de **5 a 10 páginas** que contêm a tabela exata de especificações técnicas homologadas, preços unitários e vigências sem a gordura de regras de julgamento ou credenciamento.
   - Fornecem a inteligência completa exigida pelo Maestro com **10 vezes menos tokens**, resposta rápida e **zero diluição de contexto**.
2. **Edital Completo (100 a 150 páginas)**:
   - Usado como `[RECOMENDADO_LEITURA]` apenas quando Atas ou Contratos não estiverem anexados à contratação no PNCP.

---

## 2. Tagging de Prioridade de Documentos (`FiltragemArquivosService`)

A classe `FiltragemArquivosService` em `backend/app/services/files.py` implementa a classificação inteligente `classificar_prioridade_documento`:

```python
# Tags transmitidas no contexto do Agente Maestro:
# 1. [PDF_CURTO_PRIORITARIO] -> Atas, Contratos, Empenhos (5-10 pgs - ALTA PRIORIDADE)
# 2. [RECOMENDADO_LEITURA]   -> Termo de Referência, Projeto Básico, Edital Principal
# 3. [RUIDO_BUROCRATICO]     -> Habilitação, Certidões, Recursos, Declarantes
```

O Maestro Agent recebe essas tags diretamente em seu contexto (`obter_detalhes_candidato` / `AgentInputContext`), permitindo selecionar autonomamente os arquivos curtos para extração rápida de alta precisão.
