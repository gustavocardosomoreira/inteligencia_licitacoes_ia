# Demonstração: Interface de Inteligência de Licitações (Fase 6)

A arquitetura do Frontend foi completamente construída com base em tecnologias web modernas e práticas de design premium. O objetivo é garantir que o sistema não apenas funcione bem, mas que tenha uma **Aparência Profissional e Elegante**.

## O que foi construído?

1. **Design System Moderno (`index.css`)**:
   - **Paleta de Cores HSL:** Uso de um *Dark Mode* sofisticado com fundos azulados e escuros (`#0B0E14` e `#151A23`) que não cansam a visão.
   - **Tipografia:** Fonte `Inter` (do Google Fonts) importada globalmente para dar aquele toque de startup moderna.
   - **Glassmorphism:** Os painéis laterais e blocos centrais possuem fundos de vidro translúcido (`backdrop-filter: blur`) com bordas suaves, dando uma sensação de profundidade maravilhosa.
   - **Micro-animações:** Botões e painéis com transições suaves (`transform: translateY(-2px)`) ao passar o mouse.
   - **Status Badges:** Pílulas coloridas para cada status da IA (MATCH em verde esmeralda, COMPLETO em azul, PARCIAL em laranja, e DISCARD em vermelho).

2. **Layout Principal (`App.jsx`)**:
   - **Sidebar Lateral (Esquerda):** Painel de navegação que fixa a identidade visual ("Inteligência de Licitações IA") e permite alternar entre "Pesquisa de Mercado" e "Benchmarking ETP". Também inclui o botão para forçar Backup no Drive.
   - **Área Central (Dashboard):** 
     - Um grande campo de busca central para colar os Termos de Referência.
     - Botão primário para iniciar a análise no PNCP.
     - **Loading State:** Durante a busca, o layout entra num estado de carregamento hipnótico informando que a IA está trabalhando.

## Como rodar e visualizar agora mesmo?

> [!TIP]
> **Você pode testar a interface na sua própria máquina!**

Abra o seu terminal do Windows local, navegue até a pasta do projeto e rode o servidor de desenvolvimento do Vite:

```bash
cd "Antigravity Projects/inteligencia-licitacoes-ia/frontend"
npm run dev
```

Em seguida, abra o link no seu navegador (geralmente `http://localhost:5173`). 

---

> [!IMPORTANT]
> **O que acha do Design Premium?**
> Ao abrir o link, você verá a interface limpa e responsiva. Se as cores e a estrutura agradarem, nós daremos o próximo e último grande passo: **Conectar esse Frontend ao nosso Backend em Python (FastAPI)!**
