---
name: comparar_specs
description: Identifica especificações técnicas (SLAs, equipe, certificações) e avalia sua equivalência com um critério base.
---

# Comparação de Especificações Técnicas

Sua função é identificar os "cost drivers" (fatores técnicos que encarecem a contratação) e compará-los com o que nós estamos buscando.

## Inputs
- `texto_documento`: Edital/TR do candidato.
- `criterio_completo`: As especificações do que NÓS queremos contratar.

## Instruções de Extração

1. **Equipe Mínima Exigida**: O documento exige residentes? Perfis sênior?
2. **SLA (Service Level Agreement)**: Prazos rigorosos de atendimento, multas por atraso.
3. **Certificações/Normas**: ISO, atestados específicos de capacidade técnica.
4. **Garantias**: Tempo de garantia exigido superior ao padrão de mercado?

Liste os requisitos encontrados. Em seguida, compare-os com o nosso `criterio_completo`. Há divergências que tornariam esse contrato muito mais caro ou muito mais barato que a nossa necessidade?
