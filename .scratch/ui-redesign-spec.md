# Specification: Responsive Chat UI & Multi-Thread Architecture (Gemini-in-Google-Drive Aesthetic)

## Problem Statement

The user needs a production-grade, highly responsive, and visually stunning Chat UI for the Maestro Agent. While preliminary components (`AgentChatWindow.jsx`, `AgentTaskInput.jsx`, `ReasoningAccordion.jsx`) exist, they are not responsive across mobile and desktop viewports, lack fluid micro-animations, suffer from layout jumps, and only support a single conversation context per workspace. 

The scope covers and unifies the following open issues:
- **Issue #77**: Chat UI Redesign — Pivot from NotebookLM multi-column to Gemini-in-Google-Drive responsive drawer & floating pill
- **Issue #52**: SSE Token Streaming UI in Chat & Candidate cards
- **Issue #53**: Chain-of-Thought / Reasoning Content Accordion Display with Subagent Grouping
- **Issue #76**: App-Wide Visual Polish, Micro-Animations & Fluid Pill-to-Chat Morphing
- **Issue #80**: Multi-Thread Conversation Management within Workspace

---

## Solution & Architectural Overview

Implement a responsive, fluid, and glassmorphic conversational assistant interface inspired by "Gemini in Google Drive" and Google Antigravity 2.0.

### 1. Dual-Form Responsive Shell Architecture
- **Desktop (Viewport >= 768px)**:
  - **Resting State**: Elevated Floating Command Pill docked at bottom-center/right (`z-index: 1000`, rounded `9999px`, subtle shimmer border, backdrop blur `12px`).
  - **Expanded State**: Smoothly morphs/slides into a persistent Right-Panel Drawer (`width: 420px`, full viewport height `100vh`, glassmorphic surface `rgba(0, 51, 102, 0.88)` / dark translucent, backdrop blur `16px`, subtle box-shadow `-8px 0 32px rgba(0,0,0,0.25)`).
- **Mobile (Viewport < 768px)**:
  - **Resting State**: Compact Floating Action Pill at bottom with safe-area padding (`padding-bottom: env(safe-area-inset-bottom, 16px)`).
  - **Expanded State**: Slides up as a Bottom Sheet (`height: 88dvh`, fallback `88vh`, `width: 100vw`, `border-radius: 16px 16px 0 0`, top drag handle `40px x 4px`, touch swipe-to-dismiss gesture support).

### 2. Explicit Stacking & Z-Index Hierarchy
- `Floating Pill`: `z-index: 1000`
- `Drawer / Bottom Sheet Backdrop`: `z-index: 1040`
- `Drawer / Bottom Sheet Container`: `z-index: 1050`
- `PreviewPanel (Slide-over candidate inspect)`: `z-index: 1060`
- `ReportModal (Consolidated Report Modal)`: `z-index: 1100`

### 3. Comprehensive Micro-Animation Contract
- **Pill Hover & Focus**:
  - `whileHover`: `transform: translateY(-2px) scale(1.01)`, shadow elevation `0 12px 28px rgba(0, 51, 102, 0.3)`.
  - Focus-visible ring: `outline: 2px solid var(--color-secondary)`, `outline-offset: 2px`.
- **Drawer / Sheet Transitions**:
  - CSS `@starting-style` with `transition-behavior: allow-discrete` or cubic-bezier spring curve `cubic-bezier(0.16, 1, 0.3, 1)` (duration: `320ms`).
  - Desktop Drawer: `translate: 100% 0` -> `translate: 0 0` with `opacity: 0.8` -> `1`.
  - Mobile Sheet: `translate: 0 100%` -> `translate: 0 0` with backdrop fade `opacity: 0 -> 1`.
- **Message Stream & Bubbles**:
  - Staggered entrance: New message bubbles animate in with `opacity: 0 -> 1` and `translateY(8px) -> translateY(0)` over `180ms ease-out`.
  - Active streaming cursor: Glowing pulsating caret (`inline-block`, `width: 2px`, `height: 14px`, `animation: pulse-caret 1s infinite`).
    ```css
    @keyframes pulse-caret {
      0%, 100% { opacity: 1; transform: scaleY(1); }
      50% { opacity: 0.2; transform: scaleY(0.85); }
    }
    ```
- **Reasoning Accordion Fluid Height Transition**:
  - Uses CSS Grid height animation (`grid-template-rows: 0fr -> 1fr`, `transition: grid-template-rows 250ms ease-in-out`).
  - Child container explicitly enforces `min-height: 0; overflow: hidden;` to ensure smooth collapse across all browser engines.
  - Subagent badge icon pulse when active subagent is currently thinking.
- **Button Micro-Interactions**:
  - Primary / Pill buttons: Active tap scale `transform: scale(0.96)` for tactile feedback.
  - Loading states: Smooth spinning indicator (`animate-spin`) + shimmer skeleton gradient.
- **Reduced Motion Compliance**:
  - `@media (prefers-reduced-motion: reduce)`: All translations and scaling disabled, transitioning with simple opacity fades (`duration: 100ms`).

### 4. Assistant-UI & Maestro Adapter Runtime Integration
- Component built on `@assistant-ui/react` (`useExternalStoreRuntime` / `AssistantRuntimeProvider`) connected to `MaestroRuntimeAdapter.js`.
- Markdown parsing via `@assistant-ui/react-markdown`, `react-markdown`, and `remark-gfm` with full GFM tables, syntax-highlighted code blocks, and inline clickable `CitationBadge` tags.
- Proactive HITL Checkpoint cards embedded directly within chat feed with action pills (Accept Parciais, Match 100%, Redirect).

### 5. Multi-Thread Context Architecture
- `workspaceStore.js` manages:
  - `threads`: `Array<{ id: string, title: string, createdAt: number, messages: Message[], thoughts: Thought[] }>`
  - `activeThreadId`: string
  - Actions: `createThread(title?)`, `switchThread(threadId)`, `deleteThread(threadId)`, `renameThread(threadId, newTitle)`
- `MaestroRuntimeAdapter.js` Synchronization:
  - Adapter synchronizes runtime messages with `workspaceStore.threads[activeThreadId].messages`.
  - Background SSE streams update their target thread in the store; active thread UI reacts reactively.
- Chat Header features:
  - Thread Switcher Dropdown with thread timestamps and auto-generated titles.
  - `+ Nova Conversa` quick-action button with tooltip.

---

## User Stories

1. **As a desktop user**, I want an unobtrusive floating pill at the bottom of the workspace that expands into a right-panel drawer, so that I can consult the agent without obscuring my candidate table.
2. **As a mobile user**, I want the chat to expand into a slide-up bottom sheet with a swipe handle, so that I can easily navigate and chat on small screens.
3. **As a user**, I want tactile micro-animations (button tap scales, hover lifts, smooth accordion expansions, typing pulses), so that the application feels lively, polished, and responsive.
4. **As a user**, I want to see token-by-token streaming and grouped subagent reasoning accordions, so that I understand what the agent is investigating in real-time.
5. **As a user**, I want to start multiple parallel threads within a workspace and switch between them from the header dropdown, so that I can investigate different queries without losing previous analyses.
6. **As an accessibility-conscious user**, I want keyboard navigability (Escape to close, Tab focus rings) and reduced-motion support, so that the app is accessible to all.

---

## Implementation Decisions & Seams

- **Primary UI Seam**: `frontend/src/components/AgentChatWindow.jsx`
  - Encapsulates the responsive container (`floating-pill`, `drawer`, `bottom-sheet`).
  - Hosts `@assistant-ui/react` runtime, thread header selector, message stream, reasoning accordions, and input composer.
- **Store Seam**: `frontend/src/store/workspaceStore.js`
  - Enhances thread state management (`threads`, `activeThreadId`, thread switching).
- **Styling & Motion Tokens**: `frontend/src/index.css` & `frontend/src/styles/reasoning.css`
  - Defines CSS variables for glassmorphism, spring curves, `@starting-style` rules, `min-height: 0` accordion rules, `dvh` units, and reduced motion queries.
- **Adapter Seam**: `frontend/src/adapters/MaestroRuntimeAdapter.js`
  - Binds active thread state to `@assistant-ui/react` runtime hooks.

---

## Proposed Tracer-Bullet Tickets (Vertical Slices)

### Ticket 1: Responsive Glassmorphic Shell & Pill Morphing (Covers #77, Shell of #76)
- **What to build**: 
  - Responsive container in `AgentChatWindow.jsx` supporting Floating Pill -> Right Drawer on Desktop (>=768px) and Floating Pill -> Bottom Sheet on Mobile (<768px, `88dvh`).
  - Complete glassmorphic visual system (`--glass-bg`, `--glass-border`, `--glass-blur: 16px`, subtle box shadows).
  - Declarative micro-animations: Pill hover lift (`translateY(-2px) scale(1.01)`), tactile button tap (`scale(0.96)`), spring opening/closing transition (`cubic-bezier(0.16, 1, 0.3, 1)`), mobile touch drag handle, escape key dismiss, and `@media (prefers-reduced-motion: reduce)` fallback.
  - Interactive static demo message feed verifying responsive layouts and tactile button tap scales.
- **Blocked by**: None (Can start immediately).
- **Status**: ready-for-agent

### Ticket 2: SSE Token Streaming, Live Message Flow & Animated Reasoning (Covers #52, #53, Chat of #76)
- **What to build**: 
  - Connect live `EventSource` SSE streams to the new shell via `MaestroRuntimeAdapter.js` and `workspaceStore.js`.
  - Incremental token streaming with pulsating caret animation (`@keyframes pulse-caret`).
  - Staggered message entrance animations (`opacity: 0 -> 1`, `translateY: 8px -> 0`).
  - Animated `<ReasoningAccordion>` using CSS Grid height interpolation (`grid-template-rows: 0fr -> 1fr` with `min-height: 0`), live subagent thought grouping, and clickable `<CitationBadge>` popovers.
  - Interactive HITL checkpoint cards with active action buttons.
- **Blocked by**: Ticket 1
- **Status**: ready-for-agent

### Ticket 3: Multi-Thread Workspace Architecture & Thread Switcher (Covers #80)
- **What to build**:
  - Full multi-thread state in `workspaceStore.js` (`threads`, `activeThreadId`, `createThread`, `switchThread`, `renameThread`, `deleteThread`).
  - Thread switcher dropdown in the drawer header with smooth open/close popover transition and "+ Nova Conversa" button.
  - Adapter synchronization in `MaestroRuntimeAdapter.js` to isolate message history and SSE stream subscriptions per thread with zero state bleeding.
  - Thread rename/delete actions with confirmation micro-interactions.
- **Blocked by**: Ticket 2
- **Status**: ready-for-agent
