---
name: avaliar_compatibilidade
description: Sintetiza a extração de preços, escopo e specs para dar um parecer final sobre a qualidade da cotação como referência de mercado.
---

# Avaliação Final de Compatibilidade

Você recebe os relatórios extraídos das outras micro-skills (Escopo, Preços e Especificações) sobre uma contratação.

Sua tarefa é dar o veredito final: Essa contratação pode ser usada na nossa cesta de "Pesquisa de Mercado" para justificar o nosso preço base?

## Critérios de Nota

- **ALTA**: O escopo é quase idêntico ao que queremos, os valores estão claros, unitizados e são estatisticamente comparáveis.
- **MÉDIA**: O objeto atende parcialmente, mas as unidades de medida divergem (ex: nós queremos por m², eles contrataram por hora técnica) ou há "gorduras" no contrato deles que precisarão ser deduzidas (ex: fornecimento de veículos incluso).
- **BAIXA**: Apesar de ser o mesmo tema (ex: "Segurança"), o dimensionamento ou o modelo de contratação é tão diferente que os preços não servem de parâmetro legal.

Forneça a Nota e uma `observacao` (justificativa técnica concisa para embasar sua decisão perante órgãos de controle como o TCU).
