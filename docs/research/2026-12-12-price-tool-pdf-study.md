# Experimento de desenho das ferramentas de preço — 12/12/2026

## Resultado e recomendação

Recomendo **B, duas ferramentas com criação opcionalmente acompanhada de avaliações**, sujeita a um teste do Maestro em condições controladas antes de decidir o catálogo definitivo. O fato documentado e a avaliação por alvo continuam sendo entidades independentes, como prevê o [ADR-012](../adr/ADR-012-auditable-price-evidence-and-directional-objectives.md). Quando a leitura já permite compreender a base e avaliar o alvo, a mesma chamada deve poder registrar ambas atomicamente. A ferramenta de avaliação por referência continua útil para feedback, conversões adicionais e novos alvos. A alternativa C é tecnicamente capaz de obter o mesmo resultado se usar uma união discriminada com operações exclusivas. A vantagem específica de B sobre C é de desenho da interface e manutenção, ainda sem evidência comportamental de superioridade.

Foram lidos **19 PDFs distintos, de 17 contratações**, com extração local e inspeção visual de páginas/tabelas relevantes. Em 10 foi possível determinar um valor na base de interesse, com ressalvas de escopo e natureza. Nos 9 restantes, o documento isolado não sustentou preço utilizável para o alvo. A separação das ferramentas não causou confusão espontânea observada: nesta rodada não houve seleção espontânea de ferramentas pelo Maestro. O erro de leitura parcial é uma possibilidade concreta demonstrada pelas fontes; um erro deliberadamente introduzido na simulação passou na validação dos três contratos. A capacidade de converter e a fidelidade da evidência dependem da leitura e dos controles de admissão, além do contrato de chamada.

## Conferência do coordenador

O coordenador verificou localmente os 19 PDFs, seus 19 hashes distintos, as 17
contratações de origem, a extração de texto e os limites das páginas citadas.
Também baixou novamente os documentos 6-07-03, 6-43-02 e 6-24-06 dos endereços
oficiais e confirmou igualdade dos hashes com as cópias estudadas. Inspecionou
visualmente a nota de preço anual da climatização (p.5), a tabela de locação do
parque de bombas (p.1) e a embalagem e os valores do café (p.1).

Essas fontes confirmam que registrar preço exige interpretação do item, da
unidade e do período. A inspeção do protótipo confirma o uso de payloads
construídos manualmente com decisões compartilhadas entre as alternativas.
Portanto, as contagens descrevem as chamadas necessárias para essas decisões;
a confusão ou o ganho de precisão do Maestro ao escolher ferramentas de forma
autônoma permanece sem medição. A recomendação B é um julgamento de desenho
apoiado nos cenários documentais e no custo das chamadas.

## Método e rastreabilidade

- Revisão do CONTEXT.md, ADR-012, handoff vigente, início do caderno do produto e skills research/PDF. Worktree codex/maestro-tools, HEAD 0a8c927d1c7dce36320a18614756a824ab32febf. Pesquisa e protótipos locais, sem subagentes e sem execução do aplicativo.
- Descoberta intencional de contratações reais pela API de consulta e de arquivos oficiais PNCP, com variedade de objetos e naturezas documentais. Alvos escolhidos a partir dos metadados antes da leitura dos PDFs individuais; o anexo da UFSM herdou o alvo do TR, e o contrato de elevador teve seu alvo registrado antes do download. Corpus de conveniência, sem amostragem aleatória.
- 23 arquivos baixados. Um retornou ZIP (6-00-02), um PDF de uma página estava visualmente em branco (8-46-01), dois PDFs legíveis ficaram fora da análise substantiva (6-24-05 mapa de riscos e 8-01-02 autorização). Nenhum desses quatro entra nos 19. A primeira tentativa de consulta por requests sofreu reset de conexão; a consulta por curl.exe funcionou. Sem bloqueio externo remanescente.
- Extração por PyMuPDF de todas as páginas e pdftotext em modo layout; inspeção de sete folhas de contato e páginas/tabelas relevantes ampliadas, inclusive o anexo da UFSM e a tabela do contrato de elevadores. Leitura dirigida por preço, escopo, unidade, vigência, tipo de documento e cláusulas pertinentes. Não se afirma leitura palavra por palavra de todo o boilerplate. A extração com colunas desalinhadas foi confrontada visualmente.
- Em cada caso, o pesquisador registrou alvo, identidade da fonte, descrição, unidade, quantidade, preços, data disponível, ressalvas, primeiro preço, retorno à fonte e provas por página PDF (contagem física a partir de 1). Campos desconhecidos ficam nulos. Data de edição/assinatura do documento não é automaticamente data da cotação. As citações são fragmentos curtos, com indicação de transcrições visuais cuja sequência literal não aparece na extração ordenada.
- O mesmo conjunto de decisões manuais alimentou A, B e C. A foi representado pelos schemas do repositório e pela restrição de criação verificada em backend/app/domain/maestro_prices.py; B e C são protótipos explícitos em memória. Não houve chamada a entrypoint real, SQLite, API de modelo ou serviço do aplicativo. Identificadores scratch são sintéticos; a escala e o vínculo com documentos reais não foram validados pelo aplicativo. O modelo desta sessão realizou a leitura dirigida e decidiu os casos; não há confirmação independente de rótulo de roteamento ou esforço de raciocínio do modelo. Os contratos foram exercitados em sequência com conhecimento comum, portanto não constituem grupos independentes.

### Corpus e decisões por PDF

A coluna valor-alvo indica cálculo documentalmente sustentado, não aptidão automática a uma amostra principal. Todos os nove preços estimados calculáveis foram tratados como referências complementares nesta leitura; o contrato assinado foi mantido com a natureza contratada. Os links levam ao arquivo oficial, o PNCP identifica a contratação de origem. Os SHA256 completos, título, tipo oficial, URL e metadados verificáveis estão em `cases-reviewed.json` e `manifest-complete.json`. O primeiro preço visível, a descrição integral do caso, os campos faltantes e as provas estão no JSON por PDF.

| PDF / PNCP / páginas | Documento (tipo / título) | Alvo declarado | Preço de fonte / quantidade | Valor-alvo e decisão | Provas PDF |
|---|---|---|---|---|---|
| [6-01-02](https://pncp.gov.br/api/pncp/v1/orgaos/82827148000169/compras/2026/85/arquivos/2) / 82827148000169-1-000085/2026 / 14 p. | Termo de Referência / TERMO DE REFERÊNCIA | Serviços elétricos sem materiais, R$/hora | R$ 98,33 unit.; R$ 399.219,80 total; qtd. 4060; hora trabalhada | R$ 98,33; base calculável; complementar | 1, 14 |
| [6-07-03](https://pncp.gov.br/api/pncp/v1/orgaos/00394429000100/compras/2026/3222/arquivos/3) / 00394429000100-1-003222/2026 / 23 p. | Termo de Referência / TR.pdf | Manutenção de climatização, R$/equipamento/mês | R$ 1.609,42 unit.; R$ 180.255,04 total; qtd. 112; equipamento/ano | R$ 134,12; base calculável; complementar | 1, 5, 15 |
| [6-07-20](https://pncp.gov.br/api/pncp/v1/orgaos/00394429000100/compras/2026/3222/arquivos/20) / 00394429000100-1-003222/2026 / 6 p. | Outros Documentos / RELACAO DE EQUIPAMENTOS.pdf | Manutenção de climatização, R$/equipamento/mês | — unit.; — total; qtd. 2; equipamento | —; sem preço; fora | 1 |
| [6-11-04](https://pncp.gov.br/api/pncp/v1/orgaos/95591764000105/compras/2026/358/arquivos/4) / 95591764000105-1-000358/2026 / 23 p. | Termo de Referência / 319/2026.pdf | Terraplanagem, R$/hora-máquina | — unit.; R$ 577.847,00 total; qtd. —; unidade ausente | —; global sem discriminação; fora | 1, 15 |
| [6-11-03](https://pncp.gov.br/api/pncp/v1/orgaos/95591764000105/compras/2026/358/arquivos/3) / 95591764000105-1-000358/2026 / 2 p. | Outros Documentos / Anexo ao TR 319 do Pregao 494-2026.pdf | Terraplanagem, R$/hora-máquina | R$ 187,56 unit.; — total; qtd. 300; hora | R$ 187,56; base calculável; complementar | 1 |
| [6-14-03](https://pncp.gov.br/api/pncp/v1/orgaos/10952708000104/compras/2026/137/arquivos/3) / 10952708000104-1-000137/2026 / 17 p. | Termo de Referência / 14/2026.pdf | Equipamento de cozinha industrial instalado, R$/unidade | R$ 64.800,00 unit.; R$ 64.800,00 total; qtd. 1; unidade | R$ 64.800,00; base calculável; complementar | 1, 15 |
| [6-18-06](https://pncp.gov.br/api/pncp/v1/orgaos/00489828000155/compras/2026/812/arquivos/6) / 00489828000155-1-000812/2026 / 33 p. | Termo de Referência / 14/2026.pdf | Condução de veículos com dedicação exclusiva, R$/posto/mês | R$ 7.793,07 unit.; R$ 467.584,20 total; qtd. 1; posto/mês | R$ 7.793,07; base calculável; complementar | 1, 2, 3 |
| [6-24-06](https://pncp.gov.br/api/pncp/v1/orgaos/00394494013700/compras/2026/3/arquivos/6) / 00394494013700-1-000003/2026 / 16 p. | Termo de Referência / 27/2026.pdf | Café para consumo administrativo, R$/kg | R$ 37,01 unit.; R$ 79.978,61 total; qtd. 2161; pacote de 500 g | R$ 74,02; base calculável; complementar | 1, 12 |
| [6-43-02](https://pncp.gov.br/api/pncp/v1/orgaos/00394429000100/compras/2026/3224/arquivos/2) / 00394429000100-1-003224/2026 / 28 p. | Termo de Referência / TERMO DE REFERENCIA.pdf | Locação de bomba de infusão, R$/bomba/mês | R$ 10.833,91 unit.; R$ 650.034,60 total; qtd. 60; UN: conjunto mensal de 49 bombas | R$ 221,10; base calculável; complementar | 1, 4 |
| [8-01-04](https://pncp.gov.br/api/pncp/v1/orgaos/19463485000188/compras/2026/30/arquivos/4) / 19463485000188-1-000030/2026 / 6 p. | Estudo Técnico Preliminar / SEI_79118656_Estudo_Tecnico_Preliminar_32.pdf | Transporte terrestre por ônibus com água e seguro, R$/viagem | — unit.; — total; qtd. —; Serviço / Km rodado (indefinido) | —; sem preço; fora | 1, 2 |
| [8-06-01](https://pncp.gov.br/api/pncp/v1/orgaos/08778268000160/compras/2026/744/arquivos/1) / 08778268000160-1-000744/2026 / 1 p. | Ato que autoriza a Contratação Direta / Ato que autoriza a Contratação Direta | Cortina hospitalar instalada, R$/m² | R$ 61.900,00 unit.; R$ 61.900,00 total; qtd. 1; Un (lote único) | —; fato sem base do alvo; fora | 1 |
| [8-13-03](https://pncp.gov.br/api/pncp/v1/orgaos/81839540000165/compras/2026/15/arquivos/3) / 81839540000165-1-000015/2026 / 2 p. | Outros Documentos / Ata | Iluminação natalina, R$/metro de mangueira LED | R$ 46.025,00 estimado/adjudicado; R$ 39.999,99 arrematado; divergência | —; conflito; fora | 1, 2 |
| [8-18-03](https://pncp.gov.br/api/pncp/v1/orgaos/13366927000191/compras/2026/31/arquivos/3) / 13366927000191-1-000031/2026 / 17 p. | Termo de Referência / TERMO_DE_REFERENCIA | Licença Autodesk AEC Collection anual, R$/licença/ano | R$ 16.830,36 unit.; R$ 33.660,72 total; qtd. 2; licença/ano | R$ 16.830,36; base calculável; complementar | 1, 3, 14, 17 |
| [8-27-02](https://pncp.gov.br/api/pncp/v1/orgaos/30746268000138/compras/2026/30/arquivos/2) / 30746268000138-1-000030/2026 / 16 p. | Termo de Referência / 7º TERMO DE REFERENCIA (31) | Reforma de cadeira escolar, R$/cadeira | R$ 56,63 unit.; R$ 16.989,00 total; qtd. 300; unidade | R$ 56,63; base calculável; complementar | 5, 16 |
| [8-38-01](https://pncp.gov.br/api/pncp/v1/orgaos/76285345000109/compras/2026/313/arquivos/1) / 76285345000109-1-000313/2026 / 7 p. | Outros Documentos / Processo Administrativo 239.pdf | Pneu de carriola 3,25 x 8, R$/unidade | — unit.; R$ 2.450,00 total; qtd. —; unidade ausente | —; global sem discriminação; fora | 3, 6 |
| [8-40-01](https://pncp.gov.br/api/pncp/v1/orgaos/76285345000109/compras/2026/315/arquivos/1) / 76285345000109-1-000315/2026 / 6 p. | Outros Documentos / Processo Administrativo 248..pdf | Estante de aço instalada, R$/unidade | — unit.; R$ 12.861,54 total; qtd. —; unidade ausente | —; global sem discriminação; fora | 3, 5 |
| [8-43-01](https://pncp.gov.br/api/pncp/v1/orgaos/00509968000148/compras/2026/4230/arquivos/1) / 00509968000148-1-004230/2026 / 3 p. | Ato que autoriza a Contratação Direta / Ato que autorizou a Dispensa de licitacao - Proad 10344-2026.pdf | Lavanderia, R$/kg | — unit.; R$ 7.656,00 total; qtd. —; unidade ausente | —; fato sem base do alvo; fora | 1, 2 |
| [8-49-01](https://pncp.gov.br/api/pncp/v1/orgaos/12133001000193/compras/2026/1285/arquivos/1) / 12133001000193-1-001285/2026 / 2 p. | Outros Documentos / AtoQueAutorizaAContratacaoDireta | Locação de veículo com motorista, R$/mês | — unit.; — total; qtd. —; unidade ausente | —; sem preço; fora | 1, 2 |
| [contract-69-01](https://pncp.gov.br/api/pncp/v1/orgaos/03507415002864/contratos/2025/69/arquivos/1) / 03507415002864-1-000042/2025 / 23 p. | Contrato assinado 065/2025/SESP / CONT._065_2025.pdf | Manutencao preventiva e corretiva de elevador, por equipamento/mes, com pecas se documentadas | R$ 1.469,00 unit.; R$ 35.256,00 total; qtd. 24; SV (serviço mensal por equipamento, inferido) | R$ 1.469,00; base calculável; complementar | 1, 2, 4 |

## Achados concretos

1. **Climatização, 6-07-03, p.1, 5 e 15.** A tabela registra 112 equipamentos, R$ 1.609,42 por equipamento e R$ 180.255,04 no item. A nota da p.5 esclarece que é o “preço anual de manutenção de um equipamento”. A p.15 também prevê divisão por 12 do valor total para lançamento mensal. O equivalente da preventiva de split 9–12 mil BTU é R$ 180.255,04 ÷ 112 ÷ 12 = **R$ 134,12/equipamento/mês**, com corretiva e peças em itens distintos. A leitura inicial de um suposto preço mensal de R$ 1.609,42 inflaria o valor em 12 vezes. O fato deve conservar o período anual; a conversão pertence à avaliação. A hipótese mensal foi injetada deliberadamente nos protótipos, não foi um erro espontâneo da leitura.

2. **Bombas de infusão, 6-43-02, p.1, 4 e 18.** A descrição “Locação mensal de 49 (quarenta e nove) Bombas” e a vigência de cinco anos dão significado a UN, quantidade 60, valor unitário R$ 10.833,91 e total R$ 650.034,60. R$ 650.034,60 ÷ 60 ÷ 49 = **R$ 221,10/bomba/mês**, equivalente médio do conjunto. O valor mensal do parque é R$ 10.833,91, que é outro alvo legítimo. A média do parque não prova a tarifa de contratação de uma única bomba e os consumíveis são separados. Feedback explícito sobre locação isolada levou a revisão de uso para fora da amostra sem alterar o fato.

3. **Café, 6-24-06, p.1 e 12.** A extração linear entrelaçava linhas de café e açúcar. Na tabela visual, são 2.161 pacotes de 500 g de café 100% arábica, R$ 37,01 por pacote, R$ 79.978,61 total. A p.12 identifica natureza estimada. Para kg, R$ 37,01 ÷ 0,5 = **R$ 74,02/kg**. Para um novo alvo de pacote de 500 g, usa-se R$ 37,01 direto. Reavaliação independe de reenviar a descrição e valores originais. A qualidade superior limita a generalização ao café genérico.

4. **Terraplanagem, 6-11-04 e 6-11-03.** O TR p.15 traz R$ 577.847,00 global e remete à tabela anexa; não sustenta preço por hora de uma máquina específica. O anexo efetivamente recuperado traz primeiro um item de transporte a R$ 42,12/km e depois a retroescavadeira de 88 HP, item 2 p.1, **R$ 187,56/hora** como preço máximo, quantidade 300. As colunas de proposta estão vazias; R$ 56.268,00 é produto calculado, não total publicado nessa célula. A necessidade de ler outro arquivo surgiu da própria fonte. O rótulo km de outras linhas também exige ler a descrição para distinguir km, m³×km ou t×km. Sem recuperar o anexo, o alvo ficou sem valor.

5. **Ata natalina, 8-13-03, p.1–2.** R$ 1,00 era intervalo de lances. A p.1 apresenta estimado R$ 46.025,00 e arrematado R$ 39.999,99, para uma sequência com “(+7 itens)”. A p.2 registra reajuste de R$ 39.999,99 e adjudicação de R$ 46.025,00. Não há composição por item suficiente para extrair R$/metro de mangueira LED. A escolha silenciosa de qualquer um dos totais, ou divisão por 100 m, seria injustificada. A fonte deve permanecer como evidência do conflito até obtenção de homologação e planilha discriminada.

Outros contrastes documentais: a licença Autodesk tem R$ 1,00 como intervalo de lances (8-18-03 p.1) e R$ 16.830,36/licença/ano na p.3. A mesa de R$ 182,33 precede a cadeira de R$ 56,63 (8-27-02 p.5). No contrato 065/2025/SESP, PNCP 03507415002864-2-000069/2025, o primeiro item é plataforma de 325 kg a R$ 1.068,00. O item 2 p.2 é elevador convencional Otis de 450 kg, com peças, 24 serviços por 24 meses a R$ 1.469,00, total R$ 35.256,00. A p.4 confirma a rotina mensal. A natureza é contratada após pregão; não foi convertida automaticamente para o enum homologado. As categorias atuais de preço do schema são homologado e estimado_publicado; é necessária política explícita para admitir esta fonte assinada. No TR de motorista, p.1–3, a multiplicação correta é de um posto a R$ 7.793,07 por 60 meses, não a simples multiplicação do preço pela quantidade de postos.

## Contagens da leitura e limites de admissão

| Resultado documental | PDFs |
|---|---:|
| Base do alvo calculável (com ressalvas) | 10 |
| Sem preço | 3 |
| Global sem discriminação do item | 3 |
| Fato documentado sem base comparável ao alvo | 2 |
| Conflito de preços, sem resolução documental | 1 |
| Total | 19 |

Dos 10 calculáveis, 9 são estimativas publicadas e um é contrato assinado. Entre os 9 insuficientes há 5 com valores globais/autorizados potencialmente úteis para outros fins, 3 sem preço e 1 com conflito. A ausência de preço utilizável para o alvo não significa que o documento deva ser descartado. Um fato genuíno de lote pode ter valor informativo mesmo sem equivalência ao item, desde que identidade, natureza e evidência de origem sejam sustentadas. Não foram inventadas identidades de lote nem mapeamentos de natureza para ampliar a amostra de protótipos.

Oito casos registrados apresentaram primeiro preço que exigia correção de base, identificação de outro item ou natureza não pertinente ao alvo: 6-07-03, 6-11-03, 6-24-06, 6-43-02, 8-13-03, 8-18-03, 8-27-02 e contract-69-01. Esta contagem é de diferenças documentais observadas, não de erros cometidos por um agente. A tabela de motorista contém ainda diferença de horizonte temporal entre preço unitário e total. Em todos os registros há indicação de páginas/releitura pertinente, mas não houve instrumentação de número de visitas por página ou latência de leitura. Houve recuperação adicional efetiva do anexo UFSM, além da inclusão planejada de um contrato assinado. Sete fragmentos de prova da primeira extração não foram localizados como sequência contínua de texto normalizado na conferência automatizada, e ficaram identificados como transcrições visuais/fragmentos de tabela em cases-reviewed.json. As páginas de vigência das bombas e natureza estimada do café foram corrigidas para p.4 e p.12, respectivamente.

A data de preço explícita foi registrada somente no contrato assinado. Nos 18 demais, a data de documento, quando disponível, não foi usada como data de preço. O código atual sinaliza campos pendentes se unidade, quantidade ou data de preço são nulas. Consequentemente, os nove payloads estimados válidos no schema podem continuar pendentes no aplicativo; o experimento não comprova admissão final, cálculo elegível ou estatística de amostra principal.

## Exercício dos contratos A, B e C

**A — atual:** precos_observacao_salvar cria o fato e devolve a referência. A docstring e a implementação rejeitam avaliações na criação, mesmo que o JSON Schema aceite a estrutura. precos_comparabilidade_registrar registra avaliação revisionada por alvo e conversão comprovada. A avaliação precisa da referência retornada. Para correção de fato, a primeira tool recebe todos os campos e avaliações completas de todos os alvos já avaliados na revisão vigente. Esta é uma dependência real da interface, constatada na leitura do código.

**B — híbrido:** a mesma primeira tool pode criar o fato sozinho ou junto de avaliações por alvo. No protótipo, uma avaliação aninhada de criação omite observacao, que é vinculada à referência criada. Correção preserva a regra de reavaliar todos os alvos vigentes. A segunda tool recebe avaliação de referência existente, podendo adicionar alvo ou substituir avaliação, sem repetir o fato. A união de fato e avaliação na criação deve ser transacional no produto; o ledger em memória apenas demonstra o formato e o estado final, sem testar transações ou concorrência.

**C — única tool:** uma união discriminada por operacao=salvar/avaliar reaproveita os mesmos formatos de B. A avaliação de fato existente continua podendo referenciar somente seu ID. Uma única tool não implica reenviar os dados do fato ou fundir os modelos de domínio. Uma estrutura plana com vários campos opcionais seria outra proposta, mais ambígua, que não foi exercitada.

Foram construídos payloads manualmente para os nove casos estimados calculáveis, usando a mesma leitura para as três alternativas. Os schemas foram validados com jsonschema Draft 2020-12 e um ledger scratch comparou os estados finais. Os IDs, escala e recibos são sintéticos. O protótipo não executa as verificações de escopo, vigência, provas, projeção, persistência, deduplicação e elegibilidade do backend. A única validação específica de A adicionada ao ledger reproduz a restrição observada no código, e a correção exige todas as avaliações ativas do fato. Nenhum dos 9 casos sem preço-alvo foi artificialmente preenchido para gerar payload completo, e o contrato assinado calculável foi excluído por não haver mapeamento de natureza confirmado.

| Medida observada no protótipo | A | B | C |
|---|---:|---:|---:|
| Chamadas iniciais (9 fatos + 9 avaliações) | 18 | 9 | 9 |
| Bytes UTF-8 dos payloads iniciais | 12991 | 12451 | 12721 |
| Reavaliação e dois novos alvos | 3 | 3 | 3 |
| Erro injetado e correção | 3 | 2 | 2 |
| Chamadas totais | 24 | 14 | 14 |
| Bytes UTF-8 totais | 17468 | 16868 | 17291 |

As 52 chamadas scratch efetivamente executadas correspondem a 36 chamadas iniciais, 9 de feedback/novos alvos e 7 do cenário de erro injetado. Os estados de fatos e avaliações ficaram iguais ao final em A/B/C. A redução de 18 para 9 chamadas iniciais é consequência do agrupamento permitido em B/C. B economizou 540 bytes dos payloads iniciais frente a A (4,16%); C economizou 270 bytes (2,08%), com o envelope da operação. Medição de JSON compacto em UTF-8, excluindo nomes de tools, schemas de catálogo, mensagens de sistema, respostas, recibos reais, tokens de raciocínio e custo de leitura. Bytes não são tokens; nenhuma economia total de tokens, tempo ou custo de inferência foi medida.

### Reavaliação, novos alvos e feedback

- Bombas: a primeira avaliação expressa o equivalente médio mensal por bomba. O feedback exige preço da locação isolada, portanto a revisão passa a fora e retira a conversão. O mesmo fato suporta depois o alvo adicional de mensalidade do parque completo (R$ 10.833,91).
- Café: o fato original permanece em pacotes de 500 g. Ao alvo adicional de pacote, aplica-se mesma_base (R$ 37,01); o alvo de kg continua com conversão de R$ 74,02.
- Climatização: injetou-se propositalmente um registro errado de R$ 1.609,42 por equipamento/mês, apoiado somente na p.1. Todos os três contratos aceitaram a estrutura do payload errado, inclusive a avaliação errada. Após feedback apontando p.5 e p.15, todos corrigiram o fato para equipamento/ano e a avaliação para R$ 134,12/mês, com divisores documentados, numa chamada de correção por contrato. A exigência de repetir avaliações já ativas decorre da mudança do fato; a reavaliação exclusiva do alvo não tem esse custo. São três versões do mesmo erro artificial, não três erros naturais. Não se testou aceitação dessa falsidade pelo backend real.

O fato de a validação de schema não detectar uma unidade semanticamente falsa é importante: um número plausível e todos os campos preenchidos não garantem que a evidência corresponda à base. O catálogo A expõe uma fronteira temporal em que o fato pode existir antes da avaliação. Essa fronteira é um risco de salvamento prematuro e eventual retrabalho, especialmente se a próxima ação precisar recuperar o fato e nova evidência. B/C tornam possível adiar a gravação até a decisão conjunta, mas também permitem criar fato isolado. O efeito real dessa escolha no comportamento do Maestro não foi medido. Uma avaliação obrigatória junto à criação tampouco garantiria leitura suficiente e poderia pressionar o modelo a inventar comparabilidade quando faltam provas.

## Comparação de desenho e custo

| Critério | A | B | C |
|---|---|---|---|
| Chamadas iniciais com avaliação conhecida | 2 por fato | 1 por fato | 1 por fato |
| Avaliar fato existente | 1 chamada por alvo | 1 chamada por alvo | 1 chamada por alvo |
| Fato independente de alvo | Preservado | Preservado | Preservado com operações discriminadas |
| Janela de gravação antes da avaliação | Obrigatória | Opcional | Opcional |
| Código de evolução | Contrato vigente | Expandir criação e vinculação atômica, reutilizar avaliação | Mesmo núcleo de B e fachada única com despacho por operação |
| Instruções ao agente | Ensinar sequência e ID devolvido | Ensinar quando ler, registrar junto ou postergar, e quando reavaliar por ID | Ensinar as mesmas decisões mais o discriminador; um nome de tool a menos |
| Correção de fato já avaliado | Reenviar fato e avaliações afetadas | Igual | Igual |
| Tokens/custo total e seleção espontânea | Não medidos | Não medidos | Não medidos |

A preserva um fluxo simples e explícito por operação, e exige que o agente atravesse duas chamadas mesmo quando já compreendeu integralmente fato e alvo. B reutiliza as duas responsabilidades e elimina essa ida e volta no caso comum estudado. Exige alterações reais na validação, vinculação do identificador de fato às avaliações novas, rollback, recibos, deduplicação e consistência das projeções. C pode ter o mesmo núcleo de implementação e uma fachada discriminada; reduz o número de nomes de tools, mas concentra mais alternativas na descrição e exige despacho e validação por modo. O custo comparativo de implementação e prompts é julgamento de desenho, não medição de linhas de código, tokens ou latência.

Recomendação prática de contrato B:

- Admitir somente fato com identidade de item/lote e natureza de preço sustentadas, mantendo quantidade, período, escopo e unidade originais. Quando falta evidência material de base, ler a seção de definição, notas, vigência, anexos e tabelas correlatas antes de inferir valores. A captura parcial legítima precisa indicar pendência e nunca ser projetada como preço utilizável sem avaliação e requisitos aplicáveis.
- Permitir avaliações/conversões na criação quando já fundamentadas. Uma avaliação não deve servir para consertar silenciosamente um fato errado. Alteração de unidade original exige correção do fato e revalidação das avaliações afetadas. Uma conversão documentada preserva o valor de origem.
- Manter a segunda ferramenta para mudança de alvo, complementação de avaliação e feedback. Incluir regras explícitas para distinguir estimativa, homologação, preço contratado, intervalo de lance e total de grupo; discutir o tratamento de contratos assinados como política de domínio. A recomendação de atomicidade não é implementação autorizada neste experimento.

Para decidir eficácia comportamental, um próximo teste deveria manter o mesmo corpus ou subconjuntos equivalentes e alvo, congelar prompts, escala e evidências acessíveis, variar apenas o catálogo e a instrução indispensável de cada formato, distribuir ordem dos contratos entre sessões independentes e registrar chamadas espontâneas, leituras anteriores ao primeiro salvamento, unidades erradas, fatos prematuros, correções, conversões, aptidão e consumo real de tokens. Avaliar com oráculo independente, incluindo casos de ambiguidade e ausência de preço. Este relatório não substitui esse teste nem constitui evidência de eficácia do agente.

## Evidências para revisão

Diretório [price-tool-pdf-study](../../.scratch/price-tool-pdf-study/).

- [cases-reviewed.json](../../.scratch/price-tool-pdf-study/cases-reviewed.json): 19 registros, alvos, valores, data, natureza, ressalvas, provas, SHA256, campos ausentes e retorno à fonte; versão consolidada após conferência. [cases.json](../../.scratch/price-tool-pdf-study/cases.json) preserva o registro anterior à segunda conferência.
- [manifest-complete.json](../../.scratch/price-tool-pdf-study/manifest-complete.json): 23 arquivos recuperados, incluindo os quatro excluídos. [targets.json](../../.scratch/price-tool-pdf-study/targets.json), metadados oficiais por contratação, PDFs, extrações TXT/layout e renders preservados no diretório. [contract-69-target.txt](../../.scratch/price-tool-pdf-study/contract-69-target.txt) registra o alvo suplementar.
- [prototype.py](../../.scratch/price-tool-pdf-study/prototype.py), [prototype-schemas.json](../../.scratch/price-tool-pdf-study/prototype-schemas.json), [prototype-traces.json](../../.scratch/price-tool-pdf-study/prototype-traces.json) e [prototype-results.json](../../.scratch/price-tool-pdf-study/prototype-results.json): formatos, execução e resultados scratch. O ledger é deliberadamente separado do código de produção.
- [report.py](../../.scratch/price-tool-pdf-study/report.py): geração deste relatório e verificações de quantidade, hashes, páginas, contagens e rastros.

Reprodução local a partir da raiz: python .scratch/price-tool-pdf-study/prototype.py e python .scratch/price-tool-pdf-study/report.py. O relatório foi produzido sem mudança de produto, commits, publicação, Railway ou alteração de evals históricos.
