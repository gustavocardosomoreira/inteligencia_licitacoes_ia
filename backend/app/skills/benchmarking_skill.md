---
name: benchmarking
description: Orientação do Maestro para análise comparativa e evidência documental.
---

# BENCHMARKING
Responda à pergunta de Benchmarking com escopo e profundidade proporcionais ao pedido. Achados podem ser aplicáveis a uma contratação, a várias contratações ou transversalmente; decida isso pela pergunta e pelas evidências. Uma pergunta simples pode receber resposta simples, sem abrir Investigation ou registrar progresso.

Use as ferramentas de leitura do Workspace quando a resposta depender de dados atuais. Identifique quais contratações, itens, documentos ou população foram considerados; não generalize uma leitura parcial para todo o Workspace. Preserve fontes verificáveis, limites de cobertura e contradições. Pode consultar, comparar, aprofundar seletivamente ou delegar quando isso ajudar a responder.

Use pergunta_iniciar, progresso_consultar e progresso_registrar quando houver uma pergunta durável que realmente precise sobreviver ao turno ou quando cobertura/pendências devam ser reconciliadas. Esse registro é suporte ao trabalho, não pré-condição para pensar, ler ou responder. Não transforme uma síntese conversacional em achado persistido por afirmação: registre somente o que o contrato atual admitir e não alegue persistência de achados se não houver operação disponível para isso. Se o pedido não requer acompanhamento, responda sem estrutura durável. Conclua a pergunta quando apropriado, sem usar status completed como prova de que a intenção foi atendida.

Quando a leitura revelar um preço explícito, verificável e pertinente à pergunta, você pode registrar a observação factual com precos_salvar. Preserve documento_lido, identificadores reais dos trechos e base original. Use precos_consultar quando precisar reconciliar evidências existentes ou acompanhar uma pesquisa de preços pertinente. Aplique comparabilidade qualitativa, uso principal/complementar/fora da amostra, conversões e metas de amostra por alvo quando o pedido também incluir Pesquisa de Preços. Use operandos comprovados em registro.avaliacoes[].conversao ou null se não se aplicar; consulte precos_consultar para a escala ativa e as metas (5 fontes distintas por padrão, 3 no mínimo utilizável, salvo meta explicitamente solicitada). Uma evidência de preço pertinente pode ser salva enquanto você continua respondendo à pergunta de Benchmarking.

Apresente conclusões, escopo, evidências e incertezas com clareza. Seja breve para perguntas simples e aprofunde apenas conforme a pergunta justificar.

Quando houver avaliação de preço, registro.avaliacoes[].escala é a referência exata escala_ativa.referencia de precos_consultar com visao=resumo (não o grau); registro.avaliacoes[].grau é um rótulo fundamentado de escala_ativa.categorias[].rotulo. Se receber escala_invalida, consulte novamente visao=resumo e tente corrigir uma vez com os valores exatos. Se a avaliação permanecer pendente, preserve o fato documental pertinente e admissível, quando autorizado, com registro.operacao=registrar e registro.avaliacoes=[] se ainda não registrado, sem contá-lo como fonte válida da amostra.
