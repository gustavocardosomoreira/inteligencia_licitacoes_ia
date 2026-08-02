# Relatório de Pesquisa Ticket R1: Google NotebookLM & Capacidades de Saída Estruturada

**Projeto:** Inteligência de Licitações IA  
**Status:** ✅ Pesquisa concluída  
**Data:** 2026-08-01

---

## 1. Pergunta Central
> **O Google NotebookLM API consegue produzir saídas estruturadas estritas (JSON, tabelas, comparações pontuadas) a partir de raciocínio multi-documento em PDFs de licitação? Ou produz apenas resumos em texto livre?**

### Resposta Direta
**Não de forma nativa nem garantida via API oficial.**
- O **Google NotebookLM** (versão de consumo/web) foi projetado primariamente como um assistente de pesquisa conversacional e gerenciador de cadernos RAG, **sem uma API de desenvolvimento pública/oficial para consumo direto**.
- A Google oferece a **Gemini Notebook Enterprise API** para administradores Google Workspace/GCP gerenciarem cadernos e fontes, mas para chamadas de LLM com aplicação rígida de schema (`response_schema`), o serviço oficial e recomendado da Google é a **Gemini API (Gemini 1.5 Pro / Flash)**.
- O NotebookLM emite exclusivamente **resumos e respostas em texto livre (Markdown)**. Embora seja possível solicitar saída JSON via *prompt engineering*, o NotebookLM **não suporta aplicação de schema nativo (JSON Schema / Pydantic / Controlled Generation)**.
- A biblioteca Python usada atualmente no repositório (`notebooklm-py`) é um SDK **não-oficial e engenheirado de forma reversa** via Playwright e cookies de sessão, que depende de pós-processamento Regex (`clean_json_response`).

---

## 2. Análise Detalhada dos 6 Pontos do Escopo

### 2.1 Capacidades da API e Formatos de Saída
* **Status da API:**
  * **Consumidor:** Não possui API oficial para desenvolvedores.
  * **Enterprise:** A API Enterprise foca em operações administrativas CRUD de cadernos e fontes em ambiente Google Cloud/Workspace.
  * **SDK Atual (`notebooklm-py`):** Biblioteca Python assíncrona que simula chamadas RPC internas e usa login via Playwright com persistência em `storage_state` (perfil `default`).
* **Formatos de Saída:**
  * Nativamente, a resposta do chat retorna uma string de texto Markdown.
  * Solicitar JSON via prompt funciona em casos simples, mas o modelo pode incluir conversações textuais no entorno, truncar dados longos ou violar a sintaxe JSON, pois não há controle de decodificação no nível do token.

### 2.2 Raciocínio Multi-Documento
* **Limites de Fontes por Caderno:**
  * **Plano Gratuito:** Até 50 fontes por caderno.
  * **Planos Plus / Pro / Ultra:** De 100 a 600 fontes por caderno.
  * **Limites por Fonte:** 200 MB por arquivo PDF/Doc e até 500.000 palavras por fonte.
* **Qualidade do Raciocínio Multi-Documento:**
  * Excelente capacidade para síntese qualitativa e perguntas e respostas cruzadas (ex: comparar requisitos de habilitação em 5 editais distintos especificando `selected_sources`).
  * O motor RAG interno gera embeddings automaticamente ao enviar os arquivos (`client.sources.add_file`).

### 2.3 Qualidade de Extração para Dados de Licitação (Tabelas, Preços, Quantidades, Especificações)
* **Pontos Fortes:**
  * Ampla compreensão do português jurídico/administrativo brasileiro (editais, termos de referência, anexos).
  * Capacidade de localizar cláusulas específicas ocultas em textos extensos.
* **Limitações Críticas em Licitações:**
  * **Tabelas de Itens Extensas:** Em licitações com dezenas ou centenas de itens (ex: tabelas de insumos ou equipamentos), a geração em texto livre tende a omitir itens ou desalinhar colunas.
  * **Precisão Numérica e Tipagem:** Valores unitários, totais acumulados, códigos CATMAT/CATSER e unidades de medida sofrem risco de alucinação ou formatação inconsistente quando forçados para JSON via prompt.

### 2.4 Garantia de Formato Estruturado (Pós-Processamento e Validação)
Para garantir saídas JSON válidas a partir do NotebookLM, é indispensável a seguinte esteira de pós-processamento:
1. **Higienização Inicial (Regex):** Extrair o bloco ` ```json ... ``` ` ou capturar da primeira `{` até a última `}` (já presente em `clean_json_response`).
2. **Validação de Schema (Pydantic):** Validar a estrutura extraída contra modelos Pydantic da aplicação.
3. **Mecanismo de Reparo (Fallback com Gemini 1.5 Flash):** Caso a validação do Pydantic falhe (erro de sintaxe JSON ou campos ausentes), rotear a resposta bruta do NotebookLM para o **Gemini 1.5 Flash** com `response_schema` e `response_mime_type="application/json"` para reestruturação determinística.

### 2.5 Limites de Taxa (Rate Limits), Custos e Processamento em Lote
* **NotebookLM (via `notebooklm-py`):**
  * **Custo:** Gratuito na camada de consumo, porém com **alto risco operacional**.
  * **Rate Limits & Bloqueios:** Sem SLA oficial; requisições paralelas em lote sofrem com retentativas, expiração de sessão e possíveis bloqueios/CAPTCHA do Google.
  * **Gargalo de Sessão:** Exige sessão ativa do navegador. Falhas na renovação de cookies travam workers headless em produção.
* **Gemini 1.5 Pro / Flash API (Via Google GenAI SDK / File API):**
  * **Custo:** Pagamento por uso (Pay-as-you-go) ou Free Tier (15 RPM / 1M TPM).
  * **Suporte Nativo a JSON:** `response_schema` com Pydantic / Zod / JSON Schema.
  * **SLA & Concorrência:** Pronto para execução assíncrona em lote e pipelines CI/CD/Docker sem dependência de browser.

### 2.6 Diagnóstico da Implementação Atual (`backend/app/services/notebooklm_service.py`)
Análise do código no repositório:
1. **Higienização por Regex (`clean_json_response`):**
   - *Linhas 11-34:* Tenta isolar o bloco JSON de textos Markdown. É vulnerável a respostas truncadas ou malformadas.
2. **Gerenciamento de Cadernos LRU (`MAX_NOTEBOOKS = 10`):**
   - *Linhas 43-48, 91-117:* Controla um pool de no máximo 10 cadernos. Funciona bem para limitação local, mas requer evicção constante em workspaces com alto volume.
3. **Autenticação e Dependência do Playwright (`_interactive_login`):**
   - *Linhas 50-89:* Se a sessão expirar, dispara `notebooklm.auth.login()`, exigindo navegação gráfica interativa. **Quebrará em ambientes de produção headless (Docker, AWS ECS, Kubernetes)**.
4. **Consulta e Filtro de Fontes (`query_candidate`):**
   - *Linhas 142-161:* Realiza requisições com `selected_sources` usando endpoints RPC privados da Google, sujeitos a quebras imprevistas em atualizações de interface do NotebookLM.

---

## 3. Matriz Comparativa: NotebookLM vs. Gemini 1.5 API (File API)

| Critério | NotebookLM (`notebooklm-py`) | Gemini 1.5 Pro/Flash API (Nativo) |
| :--- | :--- | :--- |
| **API Oficial** | ❌ Não (SDK não-oficial de engenharia reversa) | ✅ Sim (Google GenAI SDK oficial) |
| **Garantia de JSON (`response_schema`)** | ❌ Não (Texto livre + Prompt + Regex) | ✅ Sim (Nativo via Pydantic / JSON Schema) |
| **Suporte a PDFs Extensos** | ✅ Sim (Até 50-600 PDFs por caderno) | ✅ Sim (Contexto de 1M - 2M tokens via File API) |
| **Login e Autenticação** | ⚠️ Instável (Cookies de browser / Playwright) | ✅ Estável (API Key de Produção) |
| **Extração de Tabelas Complexas** | ⚠️ Moderado / Risco de truncamento | ✅ Alto (Leitura multimodal direta de PDF) |
| **Pronto para Produção / Docker** | ❌ Não (Requer navegador / intervenção) | ✅ Sim (Totalmente headless e stateless) |
| **Custo Operacional** | Gratuito (mas com alto custo de manutenção) | Pago por uso (Muito baixo custo no Flash) |

---

## 4. Recomendações de Arquitetura para o Ticket R1

1. **Uso Recomendado para o `notebooklm_service.py`:**
   - Reservar o NotebookLM para funcionalidades qualitativas e interativas de usuário (chat aberto com cadernos, resumos de apoio, geração de roteiros/áudios do edital).
2. **Recomendação para Extração Estruturada (Tabelas de Licitação / Preços / Requisitos):**
   - Implementar a extração estrita de dados utilizando **Gemini 1.5 Flash/Pro via Google GenAI SDK (`google-genai`)** com a seguinte arquitetura:
     - Upload de PDFs via **File API (`genai.upload_file`)**.
     - Definição da estrutura de saída via **Pydantic** e inclusão em `response_schema` com `response_mime_type="application/json"`.
