# Relatório de Benchmark de Triagem: Individual vs Lotes (Batch)

- **Modelo Avaliado**: `inception/mercury-2`
- **Modo de Simulação**: `Não (API Real)`
- **Total de Contratações Avaliadas**: 120 itens (6 buscas x 20 contratações)
- **Data da Execução**: 2026-07-23 00:48:09

## Resumo Comparativo
| Tamanho Lote | Acurácia | Tempo Total (s) | Tempo/Item (s) | Tokens Entrada | Tokens Saída | Custo Standard (USD) | Custo c/ Prompt Caching (USD) | Economia Caching |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 (Individual) | 87.5% | 69.91s | 0.583s | 38773 | 11999 | $0.006508 | $0.004855 | $0.001653 (25.4%) |
| 3 | 86.7% | 29.67s | 0.247s | 41255 | 9764 | $0.006023 | $0.006023 | $0.000000 (0.0%) |
| 5 | 81.7% | 21.62s | 0.180s | 30038 | 9136 | $0.004994 | $0.004994 | $0.000000 (0.0%) |
| 10 | 81.7% | 18.18s | 0.151s | 22352 | 8748 | $0.004301 | $0.004301 | $0.000000 (0.0%) |
| 20 | 84.2% | 16.68s | 0.139s | 18579 | 8278 | $0.003877 | $0.003877 | $0.000000 (0.0%) |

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
| 1 | Prestação de serviços de manutenção de a... | 20 | 95.0% | 17.51s | 0.875s | 5056 | 1848 |
| 2 | Prestação de serviços contínuos de limpe... | 20 | 85.0% | 11.11s | 0.555s | 7281 | 2132 |
| 3 | Execução de obras de pavimentação asfált... | 20 | 80.0% | 10.45s | 0.523s | 7359 | 2080 |
| 4 | Aquisição de cestas básicas de alimentos... | 20 | 95.0% | 9.95s | 0.498s | 4567 | 1775 |
| 5 | Contratação de serviços de desenvolvimen... | 20 | 100.0% | 10.10s | 0.505s | 6780 | 1900 |
| 6 | Contratação de serviços de engenharia co... | 20 | 70.0% | 10.79s | 0.540s | 7730 | 2264 |


### Configuração: `BATCH-3`
| Busca ID | Necessidade | Itens | Acurácia | Tempo Total | Tempo Médio/Item | Tokens Input | Tokens Output |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Prestação de serviços de manutenção de a... | 20 | 90.0% | 5.06s | 0.253s | 6435 | 1573 |
| 2 | Prestação de serviços contínuos de limpe... | 20 | 70.0% | 4.71s | 0.236s | 7337 | 1689 |
| 3 | Execução de obras de pavimentação asfált... | 20 | 90.0% | 5.26s | 0.263s | 7555 | 1768 |
| 4 | Aquisição de cestas básicas de alimentos... | 20 | 95.0% | 4.63s | 0.232s | 6177 | 1464 |
| 5 | Contratação de serviços de desenvolvimen... | 20 | 95.0% | 4.41s | 0.221s | 6652 | 1463 |
| 6 | Contratação de serviços de engenharia co... | 20 | 80.0% | 5.60s | 0.280s | 7099 | 1807 |


### Configuração: `BATCH-5`
| Busca ID | Necessidade | Itens | Acurácia | Tempo Total | Tempo Médio/Item | Tokens Input | Tokens Output |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Prestação de serviços de manutenção de a... | 20 | 85.0% | 3.41s | 0.170s | 4662 | 1420 |
| 2 | Prestação de serviços contínuos de limpe... | 20 | 80.0% | 3.76s | 0.188s | 5381 | 1574 |
| 3 | Execução de obras de pavimentação asfált... | 20 | 75.0% | 3.61s | 0.180s | 5517 | 1704 |
| 4 | Aquisição de cestas básicas de alimentos... | 20 | 95.0% | 3.19s | 0.159s | 4528 | 1355 |
| 5 | Contratação de serviços de desenvolvimen... | 20 | 95.0% | 3.84s | 0.192s | 4766 | 1324 |
| 6 | Contratação de serviços de engenharia co... | 20 | 60.0% | 3.82s | 0.191s | 5184 | 1759 |


### Configuração: `BATCH-10`
| Busca ID | Necessidade | Itens | Acurácia | Tempo Total | Tempo Médio/Item | Tokens Input | Tokens Output |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Prestação de serviços de manutenção de a... | 20 | 85.0% | 2.18s | 0.109s | 3444 | 1251 |
| 2 | Prestação de serviços contínuos de limpe... | 20 | 80.0% | 3.19s | 0.160s | 4079 | 1539 |
| 3 | Execução de obras de pavimentação asfált... | 20 | 85.0% | 4.02s | 0.201s | 4087 | 1714 |
| 4 | Aquisição de cestas básicas de alimentos... | 20 | 80.0% | 2.59s | 0.129s | 3434 | 1310 |
| 5 | Contratação de serviços de desenvolvimen... | 20 | 95.0% | 3.12s | 0.156s | 3439 | 1249 |
| 6 | Contratação de serviços de engenharia co... | 20 | 65.0% | 3.08s | 0.154s | 3869 | 1685 |


### Configuração: `BATCH-20`
| Busca ID | Necessidade | Itens | Acurácia | Tempo Total | Tempo Médio/Item | Tokens Input | Tokens Output |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Prestação de serviços de manutenção de a... | 20 | 85.0% | 1.45s | 0.073s | 2869 | 1186 |
| 2 | Prestação de serviços contínuos de limpe... | 20 | 80.0% | 3.59s | 0.180s | 3418 | 1507 |
| 3 | Execução de obras de pavimentação asfált... | 20 | 75.0% | 4.16s | 0.208s | 3349 | 1465 |
| 4 | Aquisição de cestas básicas de alimentos... | 20 | 95.0% | 1.48s | 0.074s | 2841 | 1220 |
| 5 | Contratação de serviços de desenvolvimen... | 20 | 100.0% | 2.46s | 0.123s | 2902 | 1273 |
| 6 | Contratação de serviços de engenharia co... | 20 | 70.0% | 3.53s | 0.177s | 3200 | 1627 |

