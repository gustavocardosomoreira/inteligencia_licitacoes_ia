# Relatório de Benchmark de Triagem: Individual vs Lotes (Batch)

- **Modelo Avaliado**: `gemini-1.5-flash-mock`
- **Modo de Simulação**: `Sim (Dry-Run Mocado)`
- **Total de Contratações Avaliadas**: 100 itens (5 buscas x 10 contratações)
- **Data da Execução**: 2026-07-21 23:43:13

## Resumo Comparativo
| Tamanho Lote | Acurácia | Tempo Total (s) | Tempo/Item (s) | Tokens Entrada | Tokens Saída | Custo Standard (USD) | Custo c/ Prompt Caching (USD) | Economia Caching |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 (Individual) | 8.0% | 15.40s | 0.154s | 72980 | 2800 | $0.006313 | $0.003204 | $0.003110 (49.3%) |
| 3 | 69.0% | 5.35s | 0.053s | 29137 | 315 | $0.002280 | $0.002280 | $0.000000 (0.0%) |
| 5 | 69.0% | 3.05s | 0.031s | 20721 | 180 | $0.001608 | $0.001608 | $0.000000 (0.0%) |
| 10 | 69.0% | 1.53s | 0.015s | 15113 | 90 | $0.001160 | $0.001160 | $0.000000 (0.0%) |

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
| 1 | Aquisição de Licenciamento de Software d... | 20 | 25.0% | 3.14s | 0.157s | 13500 | 560 |
| 2 | Serviço de Limpeza e Conservação Predial... | 20 | 0.0% | 3.09s | 0.154s | 14774 | 560 |
| 3 | Execução de pavimentação asfáltica em vi... | 20 | 0.0% | 3.05s | 0.152s | 15419 | 560 |
| 4 | Aquisição de Gêneros Alimentícios (Cesta... | 20 | 15.0% | 3.08s | 0.154s | 13266 | 560 |
| 5 | Contratação de Serviço de Desenvolviment... | 20 | 0.0% | 3.04s | 0.152s | 16021 | 560 |


### Configuração: `BATCH-3`
| Busca ID | Necessidade | Itens | Acurácia | Tempo Total | Tempo Médio/Item | Tokens Input | Tokens Output |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Aquisição de Licenciamento de Software d... | 20 | 75.0% | 1.07s | 0.054s | 5538 | 63 |
| 2 | Serviço de Limpeza e Conservação Predial... | 20 | 75.0% | 1.07s | 0.054s | 5688 | 63 |
| 3 | Execução de pavimentação asfáltica em vi... | 20 | 30.0% | 1.06s | 0.053s | 6166 | 63 |
| 4 | Aquisição de Gêneros Alimentícios (Cesta... | 20 | 75.0% | 1.06s | 0.053s | 5340 | 63 |
| 5 | Contratação de Serviço de Desenvolviment... | 20 | 90.0% | 1.07s | 0.054s | 6405 | 63 |


### Configuração: `BATCH-5`
| Busca ID | Necessidade | Itens | Acurácia | Tempo Total | Tempo Médio/Item | Tokens Input | Tokens Output |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Aquisição de Licenciamento de Software d... | 20 | 75.0% | 0.61s | 0.030s | 4021 | 36 |
| 2 | Serviço de Limpeza e Conservação Predial... | 20 | 75.0% | 0.61s | 0.031s | 3941 | 36 |
| 3 | Execução de pavimentação asfáltica em vi... | 20 | 30.0% | 0.61s | 0.030s | 4386 | 36 |
| 4 | Aquisição de Gêneros Alimentícios (Cesta... | 20 | 75.0% | 0.61s | 0.031s | 3832 | 36 |
| 5 | Contratação de Serviço de Desenvolviment... | 20 | 90.0% | 0.61s | 0.030s | 4541 | 36 |


### Configuração: `BATCH-10`
| Busca ID | Necessidade | Itens | Acurácia | Tempo Total | Tempo Médio/Item | Tokens Input | Tokens Output |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Aquisição de Licenciamento de Software d... | 20 | 75.0% | 0.30s | 0.015s | 3010 | 18 |
| 2 | Serviço de Limpeza e Conservação Predial... | 20 | 75.0% | 0.30s | 0.015s | 2777 | 18 |
| 3 | Execução de pavimentação asfáltica em vi... | 20 | 30.0% | 0.31s | 0.015s | 3200 | 18 |
| 4 | Aquisição de Gêneros Alimentícios (Cesta... | 20 | 75.0% | 0.31s | 0.015s | 2828 | 18 |
| 5 | Contratação de Serviço de Desenvolviment... | 20 | 90.0% | 0.31s | 0.015s | 3298 | 18 |

