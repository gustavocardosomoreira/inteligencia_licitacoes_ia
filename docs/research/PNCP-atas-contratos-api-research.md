# PNCP API Shortcuts & Data Quality Evaluation (Atas, Contratos & PDF Fallback)

**GitHub Issue:** #22  
**Projeto:** Inteligência de Licitações IA  
**Status:** ✅ Pesquisa Concluída & Auditada  
**Data:** 2026-08-06  

---

## 1. Pergunta Central & Resposta Auditada

> **Pergunta:** Os endpoints da API do PNCP para Atas (`/atas`), Contratos (`/contratos`) e Itens (`/itens`) fornecem especificações técnicas completas de produtos, ou contêm apenas rótulos genéricos ("trash metadata"), exigindo a leitura dos PDFs de Editais?

### Resposta Auditada
**USAR AMBOS EM FLUXO COMPLEMENTAR DE 2 CAMADAS.**

1. **Dados numéricos e homologados (Preço, CNPJ, Quantidade, Homologação)**:
   - Os endpoints REST do PNCP (`/itens`, `/resultados`, `/atas`, `/contratos`) fornecem preços unitários, quantitativos, CNPJ do fornecedor vencedor e números de empenho/contrato com **100% de exatidão em JSON** (< 500ms, R$ 0 LLM cost).
2. **Especificações Técnicas Qualitativas & Drivers de Custo (Processador, RAM, SLA, Garantia, ISO)**:
   - **Alerta de Qualidade:** As descrições no JSON do PNCP (`descricao`) são frequentemente resumos sucintos de linha única ("rótulos genéricos") inseridos por pregoeiros.
   - **O PDF do Edital/TR é OBRIGATÓRIO** para a comparação técnica qualitativa ("Estufa" equivalence: requisitos de garantia on-site 36 meses, níveis de SLA, marca/modelo aceito, memórias e certificações ISO).

---

## 2. Estratégia Híbrida Recomendada para o Agente Maestro

```mermaid
flowchart TD
    A[Maestro recebe candidato edital] --> B[Passo 1: Leitura de Metadados & API PNCP /itens e /resultados]
    B --> C[Extrai Preço Unitário, Quantidade e CNPJ Vencedor via JSON]
    C --> D[Passo 2: Inspeciona Tags de Arquivos]
    D --> E[FiltragemArquivosService identifica PDFs [RECOMENDADO_LEITURA]]
    E --> F[Passo 3: Subagente Executa extrair_especificacoes / ler_documento]
    F --> G[Extrai Specs Técnicas Ricas em PDF: SLA, RAM, Processador, Garantia]
    G --> H[salvar_analise: Combina Preço Exato da API com Specs Qualitativas do PDF]
```

### Protocolo de Validação de Dados:
- **Preços & Valores**: Extraídos prioritariamente das APIs `/itens`, `/resultados`, `/atas` ou `/contratos` para eliminar erros de OCR e alucinações.
- **Especificações Técnicas & SLA**: Extraídos via subagente lendo os PDFs classificados como `[RECOMENDADO_LEITURA]` por `FiltragemArquivosService`.
