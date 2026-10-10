// Shared candidate view for the local Workspace prototypes; no production data changes.
(() => {
  const shell = document.getElementById('prototypeShell');
  const isBenchmark = shell.dataset.workspaceMode === 'benchmark';
  const params = new URLSearchParams(location.search);
  const isAtas = location.pathname.endsWith('/atas-prototype.html') || params.get('view') === 'atas';
  const ataCards = "\n          <article class=\"candidate-card ata-card\" data-id=\"ata-1\" data-pncp-url=\"https://pncp.gov.br/atas/76276849000154/2026/327/1\">\n            <div class=\"candidate-card-layout candidate-summary\">\n              <div class=\"candidate-card-copy\">\n                <div class=\"candidate-title-row\"><a href=\"#\">Ata nº RP-024/2026/MP/2026</a></div>\n                <div class=\"candidate-card-meta-row\"><span><strong>Id ata PNCP:</strong> 76276849000154-1-000327/2026-000001</span></div>\n                <div class=\"candidate-card-meta-row\"><span><strong>Última Atualização:</strong> 10/10/2026</span></div>\n                <div class=\"candidate-card-meta-row\"><span><strong>Órgão:</strong> MINISTERIO PUBLICO DO ESTADO DE SANTA CATARINA PROCURADORIA GERAL DE JUSTICA</span></div>\n                <div class=\"candidate-card-meta-row\"><span><strong>Local:</strong> Florianópolis/SC</span></div>\n                <div class=\"candidate-card-meta-row\"><span><strong>Permite Adesão:</strong> Sim</span></div>\n                <div class=\"candidate-object\"><strong>Objeto:</strong> Registro de preços para futuras aquisições de sofás de 1 (um) e 2 (dois) lugares, em tecido.</div>\n              </div>\n              <div class=\"candidate-card-actions simplified-actions\"><button class=\"details-btn\">Detalhes &amp; Arquivos</button><div class=\"quiet-actions\"><button class=\"favorite-btn\" title=\"Favorito\" aria-label=\"Adicionar aos favoritos\">☆</button><button class=\"more-btn\" title=\"Mais opções\">⋯</button></div></div>\n            </div>\n            <div class=\"candidate-detail\"><div class=\"detail-panel active\"><button class=\"document-row\"><span class=\"file-icon\">PDF</span><span class=\"document-copy\"><b>Ata de Registro de Preços</b><small>Ata assinada</small></span><span class=\"doc-action\">Abrir</span></button><button class=\"document-row\"><span class=\"file-icon\">PDF</span><span class=\"document-copy\"><b>1º Termo Aditivo</b><small>Prorrogação da vigência da ata</small></span><span class=\"doc-action\">Abrir</span></button></div></div>\n          </article>\n          <article class=\"candidate-card ata-card\" data-id=\"ata-2\" data-pncp-url=\"https://pncp.gov.br/atas/03080427000135/2024/10/2\">\n            <div class=\"candidate-card-layout candidate-summary\">\n              <div class=\"candidate-card-copy\">\n                <div class=\"candidate-title-row\"><a href=\"#\">Ata nº 90010/2024</a></div>\n                <div class=\"candidate-card-meta-row\"><span><strong>Id ata PNCP:</strong> 03080427000135-1-000010/2024-000002</span></div>\n                <div class=\"candidate-card-meta-row\"><span><strong>Última Atualização:</strong> 10/10/2026</span></div>\n                <div class=\"candidate-card-meta-row\"><span><strong>Órgão:</strong> AGENCIA ESTADUAL DE METROLOGIA - AEM/MS</span></div>\n                <div class=\"candidate-card-meta-row\"><span><strong>Local:</strong> Campo Grande/MS</span></div>\n                <div class=\"candidate-card-meta-row\"><span><strong>Permite Adesão:</strong> Não</span></div>\n                <div class=\"candidate-object\"><strong>Objeto:</strong> Aquisição de uniformes para os colaboradores da Agência Estadual de Metrologia de Mato Grosso do Sul – AEM/MS.</div>\n              </div>\n              <div class=\"candidate-card-actions simplified-actions\"><button class=\"details-btn\">Detalhes &amp; Arquivos</button><div class=\"quiet-actions\"><button class=\"favorite-btn\" title=\"Favorito\" aria-label=\"Adicionar aos favoritos\">☆</button><button class=\"more-btn\" title=\"Mais opções\">⋯</button></div></div>\n            </div>\n            <div class=\"candidate-detail\"><div class=\"detail-panel active\"><button class=\"document-row\"><span class=\"file-icon\">PDF</span><span class=\"document-copy\"><b>Ata de Registro de Preços</b><small>Ata assinada</small></span><span class=\"doc-action\">Abrir</span></button></div></div>\n          </article>\n          <article class=\"candidate-card ata-card\" data-id=\"ata-3\" data-pncp-url=\"https://pncp.gov.br/atas/15126437000143/2025/689/2\">\n            <div class=\"candidate-card-layout candidate-summary\">\n              <div class=\"candidate-card-copy\">\n                <div class=\"candidate-title-row\"><a href=\"#\">Ata nº 00108/2025</a></div>\n                <div class=\"candidate-card-meta-row\"><span><strong>Id ata PNCP:</strong> 15126437000143-1-000689/2025-000002</span></div>\n                <div class=\"candidate-card-meta-row\"><span><strong>Última Atualização:</strong> 10/10/2026</span></div>\n                <div class=\"candidate-card-meta-row\"><span><strong>Órgão:</strong> EMPRESA BRASILEIRA DE SERVIÇOS HOSPITALARES</span></div>\n                <div class=\"candidate-card-meta-row\"><span><strong>Local:</strong> Curitiba/PR</span></div>\n                <div class=\"candidate-card-meta-row\"><span><strong>Permite Adesão:</strong> Sim</span></div>\n                <div class=\"candidate-object\"><strong>Objeto:</strong> Aquisição parcelada de medicamentos oftálmicos para o CHC/UFPR.</div>\n              </div>\n              <div class=\"candidate-card-actions simplified-actions\"><button class=\"details-btn\">Detalhes &amp; Arquivos</button><div class=\"quiet-actions\"><button class=\"favorite-btn\" title=\"Favorito\" aria-label=\"Adicionar aos favoritos\">☆</button><button class=\"more-btn\" title=\"Mais opções\">⋯</button></div></div>\n            </div>\n            <div class=\"candidate-detail\"><div class=\"detail-panel active\"><button class=\"document-row\"><span class=\"file-icon\">PDF</span><span class=\"document-copy\"><b>Ata de Registro de Preços</b><small>Ata assinada</small></span><span class=\"doc-action\">Abrir</span></button></div></div>\n          </article>\n        ";
  if (isAtas) {
    const column = document.getElementById('candidateColumn');
    column.querySelectorAll('.candidate-card').forEach(card => card.remove());
    column.insertAdjacentHTML('beforeend', ataCards);
    column.querySelectorAll('.candidate-card').forEach(card => {
      card.dataset.title = card.querySelector('.candidate-title-row a').textContent.trim();
      card.querySelector('.details-btn').setAttribute('aria-label', 'Abrir arquivos desta ata');
    });
    shell.dataset.candidateView = 'atas';
    document.querySelector('.mobile-app-workspace-copy > span').textContent = '3 atas';
    const divider = document.querySelector('.benchmark-candidate-divider > span');
    if (divider) divider.textContent = 'ATAS';
  } else shell.dataset.candidateView = 'editais';

  const target = (benchmark, atas) => {
    const next = new URL(benchmark ? 'benchmark-workspace-final-prototype.html' : atas ? 'atas-prototype.html' : 'index.html', location.href);
    for (const key of ['cards', 'detail', 'viewport', 'density', 'research', 'stats', 'rail']) {
      if (params.has(key)) next.searchParams.set(key, params.get(key));
    }
    if (benchmark && atas) next.searchParams.set('view', 'atas');
    if (shell.dataset.detailPlacementPreference) next.searchParams.set('detail', shell.dataset.detailPlacementPreference);
    if (shell.classList.contains('card-style-normal')) next.searchParams.set('cards', 'normal');
    else if (shell.classList.contains('card-style-clean')) next.searchParams.set('cards', 'clean');
    return next.href;
  };
  const valueFor = (card, label) => {
    const row = [...card.querySelectorAll('.candidate-card-meta-row span')].find(span => span.querySelector('strong')?.textContent.trim() === label);
    return row ? row.textContent.slice(label.length).trim() : '';
  };
  const parentIdFor = card => valueFor(card, 'Id ata PNCP:').replace(/-\d{6}$/, '');
  // Parent titles and prices are fictional display data for the prototype.
  const parentSamples = {
    '76276849000154-1-000327/2026': { title: 'Pregão nº 327/2026', estimated: 'R$ 58.000,00', awarded: 'R$ 54.600,00' },
    '03080427000135-1-000010/2024': { title: 'Pregão nº 90010/2024', estimated: 'R$ 126.000,00', awarded: 'R$ 119.850,00' },
    '15126437000143-1-000689/2025': { title: 'Pregão nº 689/2025', estimated: 'R$ 342.500,00', awarded: 'R$ 318.400,00' }
  };
  if (isAtas) {
    const controls = document.getElementById('prototypeControls');
    const stateControl = document.createElement('label');
    stateControl.className = 'prototype-parent-state';
    stateControl.textContent = 'Dados da contratação: ';
    const stateSelect = document.createElement('select');
    stateSelect.setAttribute('aria-label', 'Simular disponibilidade da contratação-pai');
    stateSelect.innerHTML = '<option value="ready">Disponíveis</option><option value="pending">Preparando</option><option value="failed">Falha</option>';
    let demoState = ['pending', 'failed'].includes(params.get('parentState')) ? params.get('parentState') : 'ready';
    stateSelect.value = demoState;
    stateSelect.addEventListener('change', () => { demoState = stateSelect.value; });
    stateControl.appendChild(stateSelect);
    controls.appendChild(stateControl);
    document.querySelectorAll('.ata-card').forEach(card => {
      const parentId = parentIdFor(card);
      card.dataset.ataId = valueFor(card, 'Id ata PNCP:');
      card.dataset.id = parentId;
      const link = document.createElement('a');
      link.className = 'ata-linked-procurement';
      const next = new URL(target(isBenchmark, false));
      next.searchParams.set('parent', parentId);
      link.href = next.href;
      link.innerHTML = '<b>Contratação vinculada:</b><span></span><span aria-hidden="true">→</span>';
      link.querySelector('span').textContent = parentSamples[parentId].title + ' · Id PNCP: ' + parentId;
      link.title = 'Mostrar esta contratação na visão Editais';
      card.querySelector('.candidate-detail').prepend(link);
      const status = document.createElement('div');
      status.className = 'ata-parent-status';
      status.setAttribute('role', 'status');
      status.hidden = true;
      link.after(status);
      let opening = false;
      link.addEventListener('click', async event => {
        event.preventDefault();
        event.stopPropagation();
        if (opening) return;
        opening = true;
        const state = demoState;
        status.hidden = state === 'ready';
        status.classList.remove('failed');
        status.textContent = 'Preparando contratação…';
        link.setAttribute('aria-busy', 'true');
        // Mock only: real navigation awaits the scheduler's base-data result.
        if (state !== 'ready') await new Promise(resolve => setTimeout(resolve, 900));
        if (state === 'failed') {
          status.classList.add('failed');
          status.textContent = 'Não foi possível carregar a contratação: PNCP indisponível nesta simulação. Aguarde e tente novamente.';
          opening = false;
          link.removeAttribute('aria-busy');
          return;
        }
        const destination = new URL(target(isBenchmark, false));
        destination.searchParams.set('parent', parentId);
        location.href = destination.href;
      });
    });
  } else {
    // Fixed acquisition fixture: seven edital candidates, then three new parents
    // discovered through atas. Navigation never inserts or reorders candidates.
    const fixture = document.createElement('template');
    fixture.innerHTML = ataCards;
    const column = document.getElementById('candidateColumn');
    const baseline = column.querySelector('.candidate-card').cloneNode(true);
    fixture.content.querySelectorAll('.ata-card').forEach(source => {
      const parentId = parentIdFor(source);
      const existing = [...column.querySelectorAll('.candidate-card')].some(card => valueFor(card, 'Id contratação PNCP:') === parentId);
      if (existing) return;
      const card = baseline.cloneNode(true);
      card.dataset.id = parentId;
      card.dataset.title = parentSamples[parentId].title;
      card.classList.remove('open', 'selected');
      const title = card.querySelector('.candidate-title-row a');
      title.textContent = card.dataset.title;
      const copy = card.querySelector('.candidate-card-copy');
      copy.querySelectorAll('.candidate-card-meta-row').forEach(row => row.remove());
      const fields = [['Id contratação PNCP:', parentId], ['Modalidade da Contratação:', 'Pregão - Eletrônico'], ['Valor Estimado:', parentSamples[parentId].estimated], ['Valor Homologado:', parentSamples[parentId].awarded], ['Órgão:', valueFor(source, 'Órgão:')], ['Local:', valueFor(source, 'Local:')]];
      fields.forEach(([label, value]) => {
        const row = document.createElement('div');
        row.className = 'candidate-card-meta-row';
        const span = document.createElement('span');
        const caption = document.createElement('strong');
        caption.textContent = label + ' ';
        span.append(caption, document.createTextNode(value));
        row.appendChild(span);
        copy.insertBefore(row, copy.querySelector('.candidate-object'));
      });
      copy.querySelector('.candidate-object').replaceWith(source.querySelector('.candidate-object').cloneNode(true));
      // Do not relabel the unrelated baseline's items/files as this parent's data.
      card.querySelectorAll('.detail-panel').forEach(panel => {
        panel.innerHTML = '<div class="empty-state">Conteúdo desta contratação não incluído na amostra do protótipo.</div>';
      });
      card.querySelectorAll('.detail-tab span').forEach(count => { count.textContent = '—'; });
      column.appendChild(card);
    });
  }
  const tabs = document.querySelectorAll('.source-view-tab');
  tabs.forEach((link, i) => {
    const atas = i === 1;
    link.href = target(isBenchmark, atas);
    link.setAttribute('data-route', '');
    link.classList.toggle('active', atas === isAtas);
    if (atas === isAtas) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
    if (atas) link.querySelector('b').textContent = '3';
    else link.querySelector('b').textContent = '10';
  });
  if (!isAtas) document.querySelector('.mobile-app-workspace-copy > span').textContent = '10 editais';
  const mode = document.querySelector('.context-mode');
  mode.title = 'Trocar entre Pesquisa de Preços e Benchmarking';
  mode.addEventListener('click', () => { location.href = target(!isBenchmark, isAtas); });
  const modeShortcut = document.querySelector('.prototype-controls .proto-btn');
  if (modeShortcut) modeShortcut.onclick = () => { location.href = target(!isBenchmark, isAtas); };
})();

