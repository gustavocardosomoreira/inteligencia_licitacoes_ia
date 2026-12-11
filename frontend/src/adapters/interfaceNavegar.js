import { useWorkspaceStore } from '../store/workspaceStore';
import { z } from 'zod';
import parameters from './interfaceNavegar.schema.json';

const inputSchema = z.fromJSONSchema(parameters);

function result(entrega, mensagem, vazio = false) {
  return {
    estado: entrega === 'aplicada' ? (vazio ? 'vazio' : 'sucesso') : 'parcial',
    dados: { entrega, mensagem },
    impedimentos: entrega === 'aplicada' ? [] : [{
      codigo: entrega === 'emitida' ? 'aplicacao_nao_confirmada' : 'interface_indisponivel',
      mensagem, campos: ['destino'], recuperacao: 'Verifique o acervo e a interface ativa.',
    }],
    recibo: null,
  };
}

function candidateId(reference) {
  const match = typeof reference === 'string' && /^@candidate-([1-9][0-9]*)$/.exec(reference);
  const id = match && Number(match[1]);
  return Number.isSafeInteger(id) && id > 0 ? id : null;
}

function isVisible(element) {
  for (let node = element; node; node = node.parentElement) {
    if (node.hidden || node.inert || getComputedStyle(node).display === 'none') return false;
  }
  return true;
}

function activeBrowser(workspaceId) {
  return Array.from(document.querySelectorAll('[data-maestro-browser-workspace]')).find(
    element => element.dataset.maestroBrowserWorkspace === String(workspaceId)
      && isVisible(element),
  );
}

// A mounted queue acknowledges the presentation through its committed DOM.
// Store updates alone cannot certify that a card or filtered list was shown.
async function confirmPresentation(workspaceId, isCurrent, matches) {
  for (let attempt = 0; attempt < 20 && isCurrent(); attempt += 1) {
    const browser = activeBrowser(workspaceId);
    if (browser && matches(browser)) return true;
    await new Promise(resolve => setTimeout(resolve, 25));
  }
  return false;
}

export function createInterfaceNavegarTool(workspaceId, runtime) {
  return {
    toolName: 'interface_navegar',
    type: 'frontend',
    description: 'Muda a apresentação reversível da interface para abrir, destacar, filtrar ou restaurar dados.',
    parameters,
    async execute(input, { abortSignal, toolCallId } = {}) {
      const get = useWorkspaceStore.getState;
      const conversationId = get().activeThreadId;
      const ownsCall = () => !runtime || (runtime.threads.mainItem.getState().remoteId === conversationId
        && runtime.thread.getState().messages.some(message => message.content.some(
          part => part.type === 'tool-call' && part.toolCallId === toolCallId,
        )));
      const isCurrent = () => !abortSignal?.aborted
        && String(get().currentWorkspace?.id) === String(workspaceId)
        && get().activeThreadId === conversationId
        && get().activeTab === 'workspace' && ownsCall();
      const unavailable = mensagem => result('indisponivel', mensagem);
      if (!isCurrent() || !activeBrowser(workspaceId)) {
        return unavailable('O acervo deste workspace não está disponível na interface ativa.');
      }
      const parsed = inputSchema.safeParse(input);
      if (!parsed.success) return unavailable('Destino de apresentação inválido.');
      const { destino } = parsed.data;
      let issued = false;
      try {
        const action = destino?.acao;
        let matches;
        let empty = false;
        if (action === 'abrir_contratacao' || action === 'destacar_contratacao') {
          const id = candidateId(destino.contratacao);
          if (!id) return unavailable('Referência de contratação inválida.');
          const revealed = await get().revealCandidate(id, { expandItems: false, isCurrentRequest: isCurrent });
          if (!revealed || !isCurrent()) return unavailable('Contratação indisponível no acervo ativo.');
          issued = true;
          const requestId = get().browserNavigationRequestId;
          if (action === 'abrir_contratacao') void get().openCandidateDetail(id);
          else get().closeCandidateDetail();
          matches = browser => {
            if (get().browserNavigationRequestId !== requestId) return false;
            const card = browser.querySelector('[data-maestro-highlighted][data-candidate-id="' + id + '"]');
            return Boolean(card && get().browserScrollTarget == null
              && (action === 'abrir_contratacao'
                ? browser.querySelector('[data-testid="candidate-preview-panel"][data-candidate-id="' + id + '"]')
                  && browser.dataset.maestroOpenCandidate === String(id)
                : card.dataset.maestroHighlighted === 'true'));
          };
        } else if (action === 'filtrar_acervo' || action === 'restaurar_acervo') {
          const restoring = action === 'restaurar_acervo';
          const ids = restoring ? [] : [...new Set(destino.contratacoes.map(candidateId))];
          if (ids.includes(null)) return unavailable('Referência de contratação inválida.');
          const query = restoring ? '' : (destino.busca || '').trim();
          const page = await get().presentBrowserFilter(workspaceId, { query, ids, isCurrentRequest: isCurrent });
          if (!page) return unavailable('Não foi possível carregar o acervo solicitado.');
          issued = true;
          const requestId = get().browserNavigationRequestId;
          empty = page.total === 0;
          const visibleIds = page.rows.map(row => String(row.candidate_id));
          matches = browser => {
            const displayedIds = Array.from(browser.querySelectorAll('[data-maestro-highlighted][data-candidate-id]'),
              card => card.dataset.candidateId);
            return get().browserNavigationRequestId === requestId
              && browser.dataset.maestroBrowserRequest === String(requestId)
              && browser.dataset.maestroBrowserLoading === 'false'
              && browser.dataset.maestroBrowserView === 'editais'
              && browser.querySelector('[role="searchbox"]')?.value === query
              && JSON.stringify(displayedIds) === JSON.stringify(visibleIds);
          };
        } else return unavailable('Ação de apresentação indisponível.');

        const confirmed = await confirmPresentation(workspaceId, isCurrent, matches);
        return confirmed
          ? result('aplicada', 'A apresentação solicitada foi aplicada.', empty)
          : result('emitida', 'A ação foi emitida, mas sua apresentação não foi confirmada.');
      } catch {
        return issued ? result('emitida', 'A ação foi emitida, mas sua apresentação não foi confirmada.')
          : unavailable('Não foi possível aplicar a apresentação solicitada.');
      }
    },
  };
}
