# Relatório de Benchmark de Triagem: Individual vs Lotes (Batch)

- **Modelo Avaliado**: `gemini-1.5-flash-mock`
- **Modo de Simulação**: `Sim (Dry-Run Mocado)`
- **Total de Contratações Avaliadas**: 100 itens (5 buscas x 20 contratações)
- **Data da Execução**: 2026-07-22 17:27:00

## Resumo Comparativo
| Tamanho Lote | Acurácia | Tempo Total (s) | Tempo/Item (s) | Tokens Entrada | Tokens Saída | Custo Standard (USD) | Custo c/ Prompt Caching (USD) | Economia Caching |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 (Individual) | 66.0% | 15.40s | 0.154s | 69626 | 2896 | $0.006091 | $0.003125 | $0.002966 (48.7%) |
| 3 | 66.0% | 5.37s | 0.054s | 28112 | 4148 | $0.003353 | $0.003353 | $0.000000 (0.0%) |
| 5 | 66.0% | 3.08s | 0.031s | 20202 | 4019 | $0.002721 | $0.002721 | $0.000000 (0.0%) |
| 10 | 66.0% | 1.53s | 0.015s | 14927 | 3937 | $0.002301 | $0.002301 | $0.000000 (0.0%) |
| 20 | 66.0% | 0.77s | 0.008s | 12289 | 3892 | $0.002089 | $0.002089 | $0.000000 (0.0%) |

## Análise e Conclusões Matemáticas
1. **Acurácia vs. Tamanho do Lote**:
   - Chamadas individuais de 1 item tendem a maximizar a acurácia, pois o modelo foca toda a sua atenção em analisar apenas aquele edital.
   - Conforme o tamanho do lote aumenta (3, 5, 10), pode haver perda de contexto e 'atenção perdida' (loss-in-the-middle), o que impacta negativamente a acurácia de triagem.

2. **Latência**:
   - O processamento em lotes reduz significativamente a latência agregada média por item, pois diminui a sobrecarga de conexões HTTP (RTT) individuais.

3. **Custo e Caching**:
   - **Com Prompt Caching**: No modo individual (Lote 1), as chamadas subsequentes dentro da mesma busca aproveitam o cache do contexto e dos critérios. Isso pode reduzir o custo de entrada em até 75% no Gemini, tornando a chamada individual financeiramente competitiva com o lote, além de preservar a acurácia máxima.
   - **Sem Prompt Caching**: Chamadas em lote são muito mais baratas pois o cabeçalho estático e as diretrizes gerais são enviados 1 única vez para vários candidatos, economizando tokens de entrada redundantes.

## Detalhamento por Cenário de Busca

### Configuração: `INDIVIDUAL`
| Busca ID | Necessidade | Itens | Acurácia | Tempo Total | Tempo Médio/Item | Tokens Input | Tokens Output |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Licenciamento de software de escritório ... | 20 | 75.0% | 3.10s | 0.155s | 13385 | 578 |
| 2 | Prestação de serviços contínuos de limpe... | 20 | 75.0% | 3.07s | 0.153s | 13999 | 579 |
| 3 | Execução de obras de pavimentação asfált... | 20 | 30.0% | 3.11s | 0.155s | 14299 | 580 |
| 4 | Aquisição de cestas básicas de alimentos... | 20 | 60.0% | 3.04s | 0.152s | 13306 | 580 |
| 5 | Contratação de serviços de desenvolvimen... | 20 | 90.0% | 3.09s | 0.154s | 14637 | 579 |


### Configuração: `BATCH-3`
| Busca ID | Necessidade | Itens | Acurácia | Tempo Total | Tempo Médio/Item | Tokens Input | Tokens Output |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Licenciamento de software de escritório ... | 20 | 75.0% | 1.07s | 0.053s | 5528 | 829 |
| 2 | Prestação de serviços contínuos de limpe... | 20 | 75.0% | 1.09s | 0.054s | 5445 | 829 |
| 3 | Execução de obras de pavimentação asfált... | 20 | 30.0% | 1.06s | 0.053s | 5805 | 830 |
| 4 | Aquisição de cestas básicas de alimentos... | 20 | 60.0% | 1.08s | 0.054s | 5382 | 830 |
| 5 | Contratação de serviços de desenvolvimen... | 20 | 90.0% | 1.07s | 0.054s | 5952 | 830 |


### Configuração: `BATCH-5`
| Busca ID | Necessidade | Itens | Acurácia | Tempo Total | Tempo Médio/Item | Tokens Input | Tokens Output |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Licenciamento de software de escritório ... | 20 | 75.0% | 0.62s | 0.031s | 4029 | 803 |
| 2 | Prestação de serviços contínuos de limpe... | 20 | 75.0% | 0.61s | 0.031s | 3816 | 804 |
| 3 | Execução de obras de pavimentação asfált... | 20 | 30.0% | 0.61s | 0.031s | 4193 | 804 |
| 4 | Aquisição de cestas básicas de alimentos... | 20 | 60.0% | 0.62s | 0.031s | 3870 | 804 |
| 5 | Contratação de serviços de desenvolvimen... | 20 | 90.0% | 0.61s | 0.031s | 4294 | 804 |


### Configuração: `BATCH-10`
| Busca ID | Necessidade | Itens | Acurácia | Tempo Total | Tempo Médio/Item | Tokens Input | Tokens Output |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Licenciamento de software de escritório ... | 20 | 75.0% | 0.30s | 0.015s | 3029 | 787 |
| 2 | Prestação de serviços contínuos de limpe... | 20 | 75.0% | 0.31s | 0.015s | 2729 | 787 |
| 3 | Execução de obras de pavimentação asfált... | 20 | 30.0% | 0.31s | 0.015s | 3118 | 788 |
| 4 | Aquisição de cestas básicas de alimentos... | 20 | 60.0% | 0.31s | 0.015s | 2862 | 788 |
| 5 | Contratação de serviços de desenvolvimen... | 20 | 90.0% | 0.30s | 0.015s | 3189 | 787 |


### Configuração: `BATCH-20`
| Busca ID | Necessidade | Itens | Acurácia | Tempo Total | Tempo Médio/Item | Tokens Input | Tokens Output |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Licenciamento de software de escritório ... | 20 | 75.0% | 0.15s | 0.008s | 2529 | 778 |
| 2 | Prestação de serviços contínuos de limpe... | 20 | 75.0% | 0.15s | 0.008s | 2186 | 778 |
| 3 | Execução de obras de pavimentação asfált... | 20 | 30.0% | 0.15s | 0.008s | 2580 | 779 |
| 4 | Aquisição de cestas básicas de alimentos... | 20 | 60.0% | 0.15s | 0.008s | 2357 | 779 |
| 5 | Contratação de serviços de desenvolvimen... | 20 | 90.0% | 0.15s | 0.008s | 2637 | 778 |

