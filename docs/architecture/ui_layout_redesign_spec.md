# 🎨 Especificação de Arquitetura UI/UX: Redesign de Espaço Vertical

> Documento de referência arquitetural salvando as decisões de layout para o modo de **Pesquisa de Preços (Art. 23)** e a eliminação da disputa de espaço vertical entre o Agente Maestro e a Fila de Contratações.

---

## 🎯 Decisão Arquitetural Principal: Ideia 4 — Widget Flutuante & Modal Glassmorphic (Raycast / Cursor Style)

Para o fluxo de **Pesquisa de Preços**, a **Ideia 4** foi selecionada como a arquitetura principal de interface.

![Ideia 4: Widget Flutuante de Comando + Modal Glassmorphic de Checkpoint](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/mockups/ui_idea4_floating_command.jpg)

### Componentes Principais (Ideia 4):
1. **Fila de Contratações em Altura Total (100vh)**:
   - A listagem de editais/contratações ocupa toda a área útil vertical da tela sem divisões ou containers fixos acima.
2. **Barra de Comando Flutuante (`Floating Command Bar` - Rodapé Central)**:
   - Uma pílula de comando discreta e elegante fixada no rodapé inferior central (estilo Raycast / Cursor `Cmd+K`).
   - Permite enviar instruções rápidas ao Agente Maestro (ex: *"Análise profunda nos melhores editais"*).
3. **Modal Glassmorphic de Checkpoint (Pop-up Central)**:
   - Quando o Agente Maestro entra em estado de `checkpoint` HITL ou necessita de confirmação síncrona do usuário, abre-se um modal central em vidro fosco (`backdrop-filter: blur(12px)`) com destaque visual.
   - Exibe a pergunta do Maestro, os 2 a 3 botões simples de ação (`[ Aceitar Parciais (50%+) ]`, `[ Manter Apenas MATCH 100% ]`) e 1 campo de instrução livre.
   - Ao responder, o modal fecha suavemente e a Fila de Contratações permanece 100% visível.

---

## 🛡️ Opção Alternativa Preservada: Ideia 1 — Gaveta Lateral Deslizante (Slide-Over Overlay Drawer)

A **Ideia 1** foi preservada como arquitetura de layout alternativa/secundária.

![Ideia 1: Gaveta Lateral Deslizante (Slide-Over Overlay Drawer)](file:///home/gustavo/Documentos/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/mockups/ui_idea1_overlay_drawer.jpg)

### Componentes Principais (Ideia 1):
1. **Drawer Lateral Retrátil**:
   - O chat do Agente Maestro reside em uma gaveta lateral deslizante (`slide-over drawer`) no lado direito ou esquerdo.
2. **Sobreposição Suave (`Overlay`)**:
   - Quando ativado pelo usuário ou quando o Maestro atinge um Checkpoint, a gaveta desliza sobrepondo-se à lista de editais.
   - Quando ocioso, recolhe-se liberando 100% da área útil do dashboard.

---

## 📋 Status no Roadmap
Ambas as opções estão registradas no repositório em `docs/roadmap/planned_features.md` para implementação futura.
