# Diagnóstico: Regressão na Exibição de Itens e Cache de Metadados (Wave 2)

## 1. Descrição dos Sintomas Relatados
- **Itens Não Aparecem**: Contratações novas carregam metadados e arquivos, mas a lista de itens/lotes no frontend fica vazia.
- **Refetch Aparente**: Fechar e reabrir os detalhes de uma contratação parece forçar um novo carregamento ("refetch") que demora, em vez de exibir a UI instantaneamente a partir do cache.

## 2. A Causa Raiz Real

Ambos os problemas são causados por **exceções não tratadas no processamento de metadados**, mas em duas etapas diferentes do fluxo.

### Problema Principal: Falha de Validação do Pydantic (HATEOAS)
Na Wave 2, a forma como os dados são processados mudou. Quando a API do PNCP retorna metadados de uma contratação (`buscar_metadados_contratacao`), o campo `"itens"` às vezes não é uma lista de itens, mas sim um link HATEOAS (ex: `"itens": "https://pncp.gov.br/api/pncp/v1/orgaos/.../itens"`) ou um objeto contendo o link.

No código de `buscar_metadados_com_cache` (em `backend/app/services/ingestion.py`), há a seguinte lógica:
```python
if isinstance(dados_novos, dict) and "itens" not in dados_novos:
    # Busca itens da API de itens
```
Como `"itens"` **já está presente** (como uma URL string), essa condição falha. O código ignora a busca real de itens e mantém a URL no dicionário `dados_novos`.

Em seguida, ele chama `_parse_search_item(dados_novos)`. Essa função pega `"itens"` (que é uma string) e tenta instanciar `ContratacaoPNCP`. No entanto, o modelo Pydantic define:
```python
class ContratacaoPNCP(BaseModel):
    itens: Optional[List[dict]] = None
```
Como o valor passado é uma string e não uma lista, o Pydantic lança um **`ValidationError`**.

**Impacto deste erro:**
1. O `ValidationError` interrompe o fluxo de `buscar_metadados_com_cache`, que falha e não retorna o `meta_obj`.
2. Como `meta_obj` falhou, o serviço `get_candidate_detail` captura o erro, mas **nunca chega a preencher `cand.metadata_json`**.
3. O frontend recebe um JSON com `"metadata": null`, e por isso a lista de itens nunca é renderizada.
4. Ao fechar e reabrir a contratação, o frontend chama a API de detalhes novamente. Como `cand.metadata_json` continua vazio no banco de dados, o backend tenta buscar do PNCP de novo, falha de novo e não salva de novo. Isso gera a demora (spinner) e a impressão de que o cache não está sendo usado.

### Problema Secundário: O Cálculo do Valor Estimado
Existe um segundo erro no código de `get_candidate_detail` (em `backend/app/services/workspace_service.py`), logo após a serialização do `metadata_json`:
```python
val = sum((it.valorUnitarioEstimado or 0.0) * (it.quantidade or 1.0) for it in meta_obj.itens if it.valorUnitarioEstimado)
```
Os elementos de `meta_obj.itens` são dicionários (`List[dict]`). Tentar acessar `it.valorUnitarioEstimado` com notação de ponto lança um `AttributeError: 'dict' object has no attribute 'valorUnitarioEstimado'`.

Se o Problema Principal for corrigido (e a lista de itens passar a existir), esse Problema Secundário fará com que o código crashe nesta linha, impedindo a atualização do `cand.valor_estimado` (embora o `metadata_json` seja salvo corretamente antes dessa linha).

## 3. Plano de Correção Recomendado

A correção deve ser feita em dois pontos no backend:

### Correção A: Ignorar HATEOAS em `ingestion.py`
Em `backend/app/services/ingestion.py`, dentro de `buscar_metadados_com_cache`, devemos garantir que, se `"itens"` vier como string ou dicionário (link HATEOAS), ele seja descartado para forçar o fetch real da lista de itens:

```python
        # Enriquece com a lista de itens da API do PNCP se ausente ou se for apenas um link HATEOAS
        if isinstance(dados_novos, dict):
            # Se a API retornou HATEOAS string ou objeto para 'itens', descartamos
            if "itens" in dados_novos and not isinstance(dados_novos["itens"], list):
                del dados_novos["itens"]
                
            if "itens" not in dados_novos:
                try:
                    itens_list = self.pncp_client.list_licitacao_itens(numero_controle_pncp)
                    if itens_list:
                        dados_novos["itens"] = itens_list
                except Exception as e_itens:
                    print(f"Aviso ao buscar itens para {numero_controle_pncp}: {e_itens}")
```

### Correção B: Acessar dicionário corretamente em `workspace_service.py`
Em `backend/app/services/workspace_service.py`, dentro de `get_candidate_detail`, alterar a notação de ponto para notação de dicionário no cálculo do valor:

```python
                    if not val and meta_obj.itens:
                        val = sum(
                            (it.get("valorUnitarioEstimado") or 0.0) * (it.get("quantidade") or 1.0)
                            for it in meta_obj.itens if it.get("valorUnitarioEstimado")
                        )
```

## 4. O Comportamento do Frontend ("Refetching")

O usuário notou que o frontend faz um refetch toda vez que o botão é clicado, em vez de exibir instantaneamente.
A função `openCandidateDetail` no frontend de fato não verifica o cache (`selectedCandidateDetail`), ela **sempre faz uma requisição HTTP** (`GET /candidate/id`). 
No entanto, quando os problemas acima forem corrigidos e `cand.metadata_json` for salvo no PostgreSQL, esse "refetch" do frontend será processado pelo backend em poucos milissegundos lendo o banco de dados, e o spinner será quase imperceptível. Atualmente, o spinner demora porque o backend tenta reconsultar a API externa do PNCP a cada clique.
