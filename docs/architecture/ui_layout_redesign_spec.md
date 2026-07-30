# 🎨 Especificação de Arquitetura UI/UX: Redesign de Espaço Vertical

> Documento de referência arquitetural salvando as decisões de layout para o modo de **Pesquisa de Preços (Art. 23)** e a eliminação da disputa de espaço vertical entre o Agente Maestro e a Fila de Contratações.

---

## 🎯 Decisão Arquitetural Principal: Ideia 4 — Widget Flutuante & Modal Glassmorphic (Raycast / Cursor Style)

Para o fluxo de **Pesquisa de Preços**, a **Ideia 4** é a arquitetura principal de interface.

![Ideia 4: Widget Flutuante de Comando + Modal Glassmorphic de Checkpoint](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/mockups/ui_idea4_floating_command.jpg)

### Componentes Principais (Ideia 4):
1. **Fila de Contratações em Altura Total (100vh)**:
   - A listagem de editais/contratações ocupa toda a área útil vertical da tela sem divisões ou containers fixos acima.
2. **Barra de Comando Flutuante (`Floating Command Bar` - Rodapé Central)**:
   - Uma pílula de comando discreta e elegante fixada no rodapé inferior central (estilo Raycast / Cursor `Cmd+K`).
   - Permite enviar instruções rápidas ao Agente Maestro (ex: *"Análise profunda nos melhores editais"*).
3. **Modal Glassmorphic de Checkpoint (Pop-up Central)**:
   - Quando o Agente Maestro aciona a ferramenta `solicitar_decisao_usuario` ou atinge um Checkpoint HITL, abre-se um modal central em vidro fosco (`backdrop-filter: blur(12px)`) com destaque visual.
   - Exibe a pergunta do Maestro, 2 a 3 botões simples de ação e 1 campo de instrução livre.
   - Ao responder, o modal fecha suavemente e a Fila de Contratações permanece 100% visível.

---

## 🛡️ Opção Alternativa Preservada com Seletor UI: Ideia 1 — Gaveta Lateral Deslizante (Slide-Over Overlay Drawer)

A **Ideia 1** é preservada como layout alternativo, alternável dinamicamente via seletor visual no topo do Workspace.

![Ideia 1: Gaveta Lateral Deslizante (Slide-Over Overlay Drawer)](file:///c:/Users/gusta/Documents/Antigravity%20Projects/inteligencia_licitacoes_ia/docs/architecture/mockups/ui_idea1_overlay_drawer.jpg)

### Componentes Principais (Ideia 1):
1. **Drawer Lateral Retrátil**:
   - O chat do Agente Maestro reside em uma gaveta lateral deslizante (`slide-over drawer`) no lado direito da tela.
2. **Sobreposição Suave (`Overlay`)**:
   - Quando ativado pelo usuário ou quando o Maestro aciona um Checkpoint, a gaveta desliza sobrepondo-se à lista de editais.
   - Quando ocioso, recolhe-se liberando 100% da área útil do dashboard.

---

## 🛠️ Tecnologia de Interface
Tanto a Ideia 4 quanto a Ideia 1 utilizam o container da biblioteca **`@assistant-ui/react` em Modo Completo**, estilizado via CSS customizado em `index.css`.
