(() => {
  const allowedStates = new Set([
    'entry', 'interpreting', 'price-review', 'benchmark-review', 'benchmark-review-previous',
    'benchmark-no-question', 'benchmark-uncertain', 'file-error',
    'create-error', 'first-use',
  ]);
  const params = new URLSearchParams(location.search);
  const requestedState = params.get('state');
  const legacyBenchmarkStates = new Set(['benchmark-review-previous', 'benchmark-no-question', 'benchmark-uncertain']);
  const stateAliases = new Map([['price-review-b', 'price-review']]);
  let state = allowedStates.has(requestedState) ? requestedState : stateAliases.get(requestedState) || 'entry';
  if (legacyBenchmarkStates.has(state)) state = 'benchmark-review';
  let selectedMode = params.get('mode') === 'benchmark' ? 'benchmark' : params.get('mode') === 'price' ? 'price' : null;
  let priceGoal = params.get('goal') === 'ata' ? 'ata' : 'price';
  let benchmarkFocus = '';
  const escapeHtml = (value) => String(value).replace(/[&<>'"]/g, (character) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' }[character]));
  // The exploratory table variants are closed. Any old URL is intentionally
  // normalized to the single final composition.
  const tableVariant = 'a';
  let itemsManuallyEdited = false;
  const editorialVariants = new Set(['a']);
  const host = document.getElementById('variantHost');
  const stateControl = document.getElementById('stateControl');

  const files = ({ error = false, processing = false } = {}) => `
    <div class="file-list" aria-label="Arquivos adicionados">
      <div class="file-row"><span class="file-copy"><strong>Termo_de_Referencia_notebooks.pdf</strong><small>47 páginas · 1,1 MB</small></span><span class="file-state ${processing ? 'processing' : 'ready'}" aria-label="${processing ? 'Lendo arquivo' : 'Arquivo carregado'}">${processing ? 'LENDO' : ''}</span><button class="file-remove" type="button" aria-label="${processing ? 'Cancelar leitura de' : 'Remover'} Termo_de_Referencia_notebooks.pdf"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg></button></div>
      <div class="file-row"><span class="file-copy"><strong>Planilha_quantidades.xlsx</strong><small>32 KB</small></span><span class="file-state ready" aria-label="Arquivo carregado">✓</span><button class="file-remove" type="button" aria-label="Remover Planilha_quantidades.xlsx"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg></button></div>
      ${error ? '<div class="file-row file-error"><span class="file-copy"><strong>anexo_especificacoes.pdf</strong><small>Não foi possível ler este arquivo.</small></span><span class="file-state error">FALHOU</span><button type="button">Tentar novamente</button></div>' : ''}
    </div>`;

  const queries = () => `
    <div class="query-update-note" hidden role="status">A base foi alterada. As queries serão regeneradas antes da confirmação.</div>
    <details class="advanced"><summary>Termos de busca</summary><div class="advanced-body">
      <div class="query-list"><label>Query 1<input value="notebook corporativo 16gb ssd 512gb" /></label><label>Query 2<input value="monitor 27 qhd ips" /></label></div>
    </div></details>`;

  const benchmarkQueries = () => `
    <details class="advanced benchmark-queries"><summary>Consultas geradas para o PNCP</summary><div class="advanced-body">
      <div class="query-list"><label>Consulta<input value="contratação integrada mobilidade urbana operação assistida" /></label><label>Consulta complementar<input value="qualificação técnica divisão de responsabilidades mobilidade urbana" /></label></div>
      <p>Você poderá revisar os termos sem precisar editar a sintaxe para continuar.</p>
    </div></details>`;

  const recents = (empty = false) => `
    <section class="recent-block" aria-labelledby="recentTitle"><div class="recent-heading"><h2 id="recentTitle"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h6l2 2h10v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/></svg>Workspaces recentes</h2><span>Retome um trabalho anterior</span></div>
      ${empty ? '<div class="empty-recent">Seus Workspaces aparecerão aqui depois da primeira pesquisa.</div>' : '<div class="recent-grid"><button class="recent-card"><span class="workspace-card-top"><span class="workspace-count">31 contratações</span><span class="workspace-mode">PESQUISA DE PREÇOS</span></span><span class="workspace-title">Aquisição de equipamentos de informática, notebooks e monitores</span><span class="workspace-footer"><span>27/09/2026</span><span class="open-link">Abrir →</span></span></button><button class="recent-card"><span class="workspace-card-top"><span class="workspace-count">18 contratações</span><span class="workspace-mode">BENCHMARKING</span></span><span class="workspace-title">Serviços continuados de limpeza predial e conservação</span><span class="workspace-footer"><span>24/09/2026</span><span class="open-link">Abrir →</span></span></button><button class="recent-card"><span class="workspace-card-top"><span class="workspace-count">12 contratações</span><span class="workspace-mode">PESQUISA DE PREÇOS</span></span><span class="workspace-title">Registro de preços para materiais de expediente</span><span class="workspace-footer"><span>19/09/2026</span><span class="open-link">Abrir →</span></span></button></div>'}
    </section>`;

  const entry = ({ error = false, interpreting = false } = {}) => `
    <section class="entry-screen" aria-labelledby="entryTitle">
      <header class="entry-intro"><h1 id="entryTitle">Comece uma nova pesquisa</h1><p>Descreva sua necessidade ou adicione documentos para começar.</p></header>
      <div class="work-panel entry-panel">
      <div class="composer-block">
        <div class="composer-topline"><label class="input-label entry-object-label" for="researchInput">Objeto ou necessidade da contratação</label></div>
        <textarea id="researchInput" class="composer-textarea" rows="5" placeholder="Descreva o que precisa pesquisar ou cole aqui o conteúdo relevante...">Aquisição de notebooks corporativos, monitores QHD e docks USB-C para renovação do parque de informática.</textarea>
        <div class="composer-attachments">${files({ error, processing: interpreting })}<button class="attach-action secondary-action" type="button" aria-label="Adicionar arquivos" ${interpreting ? 'disabled' : ''}><span aria-hidden="true">＋</span> Anexar</button></div>
        ${error ? '<div class="inline-alert warning" role="status"><strong>Falha parcial.</strong><span>Um arquivo não pôde ser lido; as outras entradas foram preservadas.</span></div>' : ''}
        ${interpreting ? '<div class="interpretation-status" role="status" aria-live="polite"><span class="status-spinner" aria-hidden="true"></span><span>Interpretando sua entrada…</span></div>' : ''}
        <footer class="panel-actions"><fieldset class="mode-fieldset action-mode-fieldset"><legend class="sr-only">O que você quer fazer?</legend><div class="mode-segmented" aria-label="Escolha da tarefa"><label><input type="radio" name="research-mode" value="price" ${selectedMode === 'price' ? 'checked' : ''} ${interpreting || error ? 'disabled' : ''} /><span>Pesquisa de Preços</span></label><label><input type="radio" name="research-mode" value="benchmark" ${selectedMode === 'benchmark' ? 'checked' : ''} ${interpreting || error ? 'disabled' : ''} /><span>Benchmarking</span></label></div></fieldset><button class="primary-action analyze-entry" type="button" ${selectedMode && !interpreting && !error ? '' : 'disabled'}><span class="action-label">${error ? 'Criar Workspace' : interpreting ? 'Interpretando…' : selectedMode ? 'Criar Workspace' : 'Escolha a tarefa para continuar'}</span>${!error && !interpreting ? '<svg class="action-arrow" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>' : ''}</button></footer>
      </div>
      </div>
    </section>`;

  const treatment = (officialReference) => officialReference
    ? '<span class="treatment-status excluded"><i></i>Fora da pesquisa PNCP <small>SINAPI/EMOP</small></span>'
    : '<span class="treatment-status included"><i></i>Pesquisar no PNCP</span>';

  const removeButton = (number) => `<button class="remove-item icon-remove" type="button" aria-label="Remover item ${number}" title="Remover item"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg></button>`;

  const priceItemA = ({ number, description, unit, quantity, officialReference = false }) => `
    <tr class="price-item price-item-a ${officialReference ? 'official-reference' : ''}"><td class="item-number">${String(number).padStart(2, '0')}</td><td class="item-description"><div class="cell-edit" contenteditable="true" role="textbox" aria-label="Descrição do item ${number}">${description}</div></td><td class="item-unit"><div class="cell-edit compact-edit" contenteditable="true" role="textbox" aria-label="Unidade do item ${number}">${unit}</div></td><td class="item-quantity"><div class="cell-edit compact-edit" contenteditable="true" role="textbox" aria-label="Quantidade do item ${number}">${quantity}</div></td><td class="item-treatment">${treatment(officialReference)}</td><td class="item-actions">${removeButton(number)}</td></tr>`;

  const priceItemB = ({ number, description, unit, quantity, officialReference = false }) => `
    <article class="price-item price-item-b ${officialReference ? 'official-reference' : ''}"><div class="item-b-top"><span class="item-b-number">Item ${number}</span>${removeButton(number)}</div><div class="item-b-content"><div class="cell-edit description-edit" contenteditable="true" role="textbox" aria-label="Descrição do item ${number}">${description}</div><div class="item-b-fields"><label>Unidade<div class="cell-edit compact-edit" contenteditable="true" role="textbox" aria-label="Unidade do item ${number}">${unit}</div></label><label>Quantidade<div class="cell-edit compact-edit" contenteditable="true" role="textbox" aria-label="Quantidade do item ${number}">${quantity}</div></label></div></div><div class="item-b-treatment">${treatment(officialReference)}</div></article>`;

  const priceItemC = ({ number, description, unit, quantity, officialReference = false }) => `
    <div class="sheet-row price-item price-item-c ${officialReference ? 'official-reference' : ''}"><div class="sheet-cell sheet-number">${String(number).padStart(2, '0')}</div><div class="sheet-cell cell-edit" contenteditable="true" role="textbox" aria-label="Descrição do item ${number}">${description}</div><div class="sheet-cell cell-edit compact-edit" contenteditable="true" role="textbox" aria-label="Unidade do item ${number}">${unit}</div><div class="sheet-cell cell-edit compact-edit" contenteditable="true" role="textbox" aria-label="Quantidade do item ${number}">${quantity}</div><div class="sheet-cell sheet-treatment">${treatment(officialReference)}</div><div class="sheet-cell sheet-actions">${removeButton(number)}</div></div>`;

  const treatmentD = (officialReference) => officialReference
    ? '<span class="treatment-short excluded">Fora · SINAPI/EMOP</span>'
    : '<span class="treatment-short included">Pesquisa PNCP</span>';

  const priceItemD = ({ number, description, unit, quantity, officialReference = false }) => `
    <tr class="price-item price-item-d ${officialReference ? 'official-reference' : ''}"><td class="item-number">${String(number).padStart(2, '0')}</td><td class="item-description"><span class="display-value">${description}</span></td><td class="item-unit"><span class="display-value">${unit}</span></td><td class="item-quantity"><span class="display-value">${quantity}</span></td><td class="item-treatment">${treatmentD(officialReference)}</td><td class="item-actions"><button class="edit-item" type="button" aria-expanded="false" aria-label="Editar item ${number}" title="Editar item"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m4 16.5-.7 3.8 3.8-.7L18.2 8.5a2.1 2.1 0 0 0-3-3L4 16.5Z"/><path d="m13.7 7.3 3 3"/></svg></button>${removeButton(number)}</td></tr><tr class="price-edit-row" hidden><td colspan="6"><div class="inline-editor"><label>Descrição<input class="price-edit-input edit-description" value="${description}" /></label><label>Unidade<input class="price-edit-input edit-unit" value="${unit}" /></label><label>Quantidade<input class="price-edit-input edit-quantity" value="${quantity}" /></label><div class="inline-editor-actions"><button class="secondary-action cancel-item" type="button">Cancelar</button><button class="primary-action save-item" type="button">Salvar item</button></div></div></td></tr>`;

  const priceItemE = ({ number, description, unit, quantity, officialReference = false }) => `
    <article class="price-item price-item-e ${officialReference ? 'official-reference' : ''}"><div class="e-summary"><span class="e-number">${String(number).padStart(2, '0')}</span><div class="e-content"><strong class="e-description">${description}</strong><div class="e-meta"><span class="e-quantity"><b>${unit}</b> · ${quantity}</span>${treatmentD(officialReference)}</div></div><div class="e-actions"><button class="edit-item" type="button" aria-expanded="false" aria-label="Editar item ${number}" title="Editar item"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m4 16.5-.7 3.8 3.8-.7L18.2 8.5a2.1 2.1 0 0 0-3-3L4 16.5Z"/><path d="m13.7 7.3 3 3"/></svg></button>${removeButton(number)}</div></div><div class="price-edit-row price-edit-row-e" hidden><div class="inline-editor"><label>Descrição<input class="price-edit-input edit-description" value="${description}" /></label><label>Unidade<input class="price-edit-input edit-unit" value="${unit}" /></label><label>Quantidade<input class="price-edit-input edit-quantity" value="${quantity}" /></label><div class="inline-editor-actions"><button class="secondary-action cancel-item" type="button">Cancelar</button><button class="primary-action save-item" type="button">Salvar item</button></div></div></div></article>`;

  const priceItemF = ({ number, description, unit, quantity, officialReference = false }) => `
    <tr class="price-item price-item-f ${officialReference ? 'official-reference' : ''}"><td class="item-number">${String(number).padStart(2, '0')}</td><td class="item-description"><span class="display-value">${description}</span>${officialReference ? '<small class="f-exception">Fora da pesquisa · SINAPI/EMOP</small>' : ''}</td><td class="item-unit"><span class="display-value">${unit}</span></td><td class="item-quantity"><span class="display-value">${quantity}</span></td><td class="item-actions"><button class="edit-item" type="button" aria-expanded="false" aria-label="Editar item ${number}" title="Editar item"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m4 16.5-.7 3.8 3.8-.7L18.2 8.5a2.1 2.1 0 0 0-3-3L4 16.5Z"/><path d="m13.7 7.3 3 3"/></svg></button>${removeButton(number)}</td></tr><tr class="price-edit-row" hidden><td colspan="5"><div class="inline-editor"><label>Descrição<input class="price-edit-input edit-description" value="${description}" /></label><label>Unidade<input class="price-edit-input edit-unit" value="${unit}" /></label><label>Quantidade<input class="price-edit-input edit-quantity" value="${quantity}" /></label><div class="inline-editor-actions"><button class="secondary-action cancel-item" type="button">Cancelar</button><button class="primary-action save-item" type="button">Salvar item</button></div></div></td></tr>`;

  const priceItemG = ({ number, description, unit, quantity }) => `
    <tr class="price-item price-item-g"><td class="item-number">${String(number).padStart(2, '0')}</td><td class="item-description"><span class="display-value">${description}</span></td><td class="item-unit"><span class="display-value">${unit}</span></td><td class="item-quantity"><span class="display-value">${quantity}</span></td><td class="item-actions"><button class="edit-item" type="button" aria-expanded="false" aria-label="Editar item ${number}" title="Editar item"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m4 16.5-.7 3.8 3.8-.7L18.2 8.5a2.1 2.1 0 0 0-3-3L4 16.5Z"/><path d="m13.7 7.3 3 3"/></svg></button>${removeButton(number)}</td></tr><tr class="price-edit-row" hidden><td colspan="5"><div class="inline-editor"><label>Descrição<input class="price-edit-input edit-description" value="${description}" /></label><label>Unidade<input class="price-edit-input edit-unit" value="${unit}" /></label><label>Quantidade<input class="price-edit-input edit-quantity" value="${quantity}" /></label><div class="inline-editor-actions"><button class="secondary-action cancel-item" type="button">Cancelar</button><button class="primary-action save-item" type="button">Salvar item</button></div></div></td></tr>`;

  // A integral keeps a literal copy of its own renderer. M–P has a separate
  // renderer so later experiments cannot silently change A's item markup.
  const priceItemAIntegral = ({ number, description, unit, quantity }) => `
    <tr class="price-item price-item-g price-item-a-integral"><td class="item-number">${String(number).padStart(2, '0')}</td><td class="item-description"><span class="display-value">${description}</span></td><td class="item-unit"><span class="display-value">${unit}</span></td><td class="item-quantity"><span class="display-value">${quantity}</span></td><td class="item-actions"><button class="edit-item" type="button" aria-expanded="false" aria-label="Editar item ${number}" title="Editar item"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m4 16.5-.7 3.8 3.8-.7L18.2 8.5a2.1 2.1 0 0 0-3-3L4 16.5Z"/><path d="m13.7 7.3 3 3"/></svg></button>${removeButton(number)}</td></tr><tr class="price-edit-row" hidden><td colspan="5"><div class="inline-editor"><label>Descrição<input class="price-edit-input edit-description" value="${description}" /></label><label>Unidade<input class="price-edit-input edit-unit" value="${unit}" /></label><label>Quantidade<input class="price-edit-input edit-quantity" value="${quantity}" /></label><div class="inline-editor-actions"><button class="secondary-action cancel-item" type="button">Cancelar</button><button class="primary-action save-item" type="button">Salvar item</button></div></div></td></tr>`;

  const priceItem = (data) => editorialVariants.has(tableVariant) ? (tableVariant === 'a' ? priceItemAIntegral(data) : priceItemG(data)) : tableVariant === 'b' ? priceItemB(data) : tableVariant === 'c' ? priceItemC(data) : tableVariant === 'd' ? priceItemD(data) : tableVariant === 'e' ? priceItemE(data) : tableVariant === 'f' ? priceItemF(data) : priceItemA(data);

  const priceItems = () => [
    priceItem({ number: 1, description: 'Notebook corporativo 16 GB, SSD 512 GB', unit: 'UN', quantity: 24 }),
    priceItem({ number: 2, description: 'Monitor 27” QHD IPS', unit: 'UN', quantity: 24 }),
    priceItem({ number: 3, description: 'Dock USB-C com alimentação', unit: 'UN', quantity: 12 }),
    priceItem({ number: 4, description: 'Adequação de ponto elétrico para instalação das estações', unit: 'SV', quantity: 12, officialReference: true }),
  ].join('');

  const priceItemsG = () => [
    priceItemG({ number: 1, description: 'Notebook corporativo 16 GB, SSD 512 GB', unit: 'UN', quantity: 24 }),
    priceItemG({ number: 2, description: 'Monitor 27” QHD IPS', unit: 'UN', quantity: 24 }),
    priceItemG({ number: 3, description: 'Dock USB-C com alimentação', unit: 'UN', quantity: 12 }),
  ].join('');

  const priceItemsAIntegral = () => [
    priceItemAIntegral({ number: 1, description: 'Notebook corporativo 16 GB, SSD 512 GB', unit: 'UN', quantity: 24 }),
    priceItemAIntegral({ number: 2, description: 'Monitor 27” QHD IPS', unit: 'UN', quantity: 24 }),
    priceItemAIntegral({ number: 3, description: 'Dock USB-C com alimentação', unit: 'UN', quantity: 12 }),
  ].join('');

  const editorialItem = (data) => tableVariant === 'a' ? priceItemAIntegral(data) : priceItemG(data);

  const excludedItemsG = () => `
    <details class="excluded-items-g"><summary><span>1 item fora da pesquisa</span><small>Base oficial identificada</small></summary>
      <div class="excluded-table-wrap-g" tabindex="0" aria-label="Tabela de itens fora da pesquisa; role horizontalmente para ver todas as colunas"><table class="excluded-table-g" aria-label="Itens fora da pesquisa de preços"><thead><tr><th>Item</th><th>Descrição</th><th>Unidade</th><th>Quantidade</th><th>Base oficial</th><th aria-label="Ações"></th></tr></thead><tbody><tr class="excluded-item-g"><td class="excluded-number">04</td><td class="excluded-description">Adequação de ponto elétrico para instalação das estações</td><td>SV</td><td>12</td><td class="excluded-code-g">SINAPI 100015<br />EMOP 19367-A</td><td><button class="text-action include-excluded-item" type="button">Incluir na cesta</button></td></tr></tbody></table></div>
    </details>`;

  const excludedItemDialog = () => `
    <dialog class="official-reference-dialog" aria-labelledby="officialReferenceTitle">
      <form method="dialog">
        <h2 id="officialReferenceTitle">Incluir item na cesta ampla?</h2>
        <p>Este item possui um preço em sistema oficial de custos. Em respeito ao art. 23, § 2º da Lei nº 14.133/2021, este deve ser o valor adotado como referência. Por isso, ele foi excluído da cesta ampla de preços.<br />Deseja incluí-lo na cesta ampla mesmo assim?</p>
        <div class="official-reference-actions"><button class="primary-action" value="cancel">Manter fora da cesta</button><button class="secondary-action confirm-include-excluded" value="confirm">Incluir na cesta ampla</button></div>
      </form>
    </dialog>`;

  const priceGoalButton = (extraClass = '') => {
    const aScope = extraClass.includes('price-goal-option-a');
    const marker = aScope ? `<span class="scope-check" aria-hidden="true">${priceGoal === 'ata' ? '✓' : ''}</span>` : `${priceGoal === 'ata' ? '<span aria-hidden="true">✓</span> ' : '+ '}`;
    return `<button class="price-goal-option ${extraClass} ${priceGoal === 'ata' ? 'active' : ''}" type="button" data-price-goal="ata" aria-pressed="${priceGoal === 'ata'}" title="Limitar a busca de preços às Atas de Registro de Preços vigentes. A pesquisa normal consulta Editais e Atas.">${marker}${aScope ? '<span>Somente atas vigentes</span>' : 'Somente atas vigentes'}</button>`;
  };
  const priceGoalOption = () => `<div class="price-goal-row">${priceGoalButton()}</div>`;

  const queriesG = () => `
    <div class="query-update-note" hidden role="status">A base foi alterada. As consultas serão regeneradas antes da confirmação.</div>
    <details class="advanced advanced-g"><summary><span>Termos de busca</span></summary><div class="advanced-body">
      <div class="query-list-g"><label><span>Item 01 · Notebook corporativo</span><input value="notebook corporativo 16gb ssd 512gb" /></label><label><span>Item 02 · Monitor 27” QHD</span><input value="monitor 27 qhd ips" /></label><label><span>Item 03 · Dock USB-C</span><input value="dock usb-c com alimentação" /></label></div>
    </div></details>`;

  const priceReview = ({ createError = false } = {}) => {
    const tableMarkup = editorialVariants.has(tableVariant)
      ? `<div class="price-table-wrap price-table-wrap-g" tabindex="0" aria-label="Tabela de itens da pesquisa; role horizontalmente para ver todas as colunas"><table class="price-table price-table-g" aria-label="Itens que terão preços pesquisados"><colgroup><col class="table-col-item" /><col class="table-col-description" /><col class="table-col-unit" /><col class="table-col-quantity" /><col class="table-col-actions" /></colgroup><thead><tr><th>Item</th><th>Descrição</th><th>Unidade</th><th>Quantidade</th><th aria-label="Ações"></th></tr></thead><tbody class="price-items">${tableVariant === 'a' ? priceItemsAIntegral() : priceItemsG()}</tbody></table></div>`
      : tableVariant === 'b'
      ? `<div class="price-list-b price-items" aria-label="Itens identificados">${priceItems()}</div>`
      : tableVariant === 'c'
        ? `<div class="sheet-c price-items" role="table" aria-label="Itens identificados"><div class="sheet-row sheet-head-c" role="row"><div>Item</div><div>Descrição</div><div>Unidade</div><div>Quantidade</div><div>Tratamento</div><div></div></div>${priceItems()}</div>`
        : tableVariant === 'e'
          ? `<div class="price-list-e price-items" aria-label="Itens identificados">${priceItems()}</div>`
        : tableVariant === 'f'
          ? `<div class="price-table-wrap price-table-wrap-f"><table class="price-table price-table-f" aria-label="Itens identificados"><thead><tr><th>Item</th><th>Descrição</th><th>Unidade</th><th>Quantidade</th><th aria-label="Ações"></th></tr></thead><tbody class="price-items">${priceItems()}</tbody></table></div>`
        : `<div class="price-table-wrap"><table class="price-table" aria-label="Itens identificados"><thead><tr><th>Item</th><th>Descrição</th><th>Unidade</th><th>Quantidade</th><th>Tratamento</th><th aria-label="Ações"></th></tr></thead><tbody class="price-items">${priceItems()}</tbody></table></div>`;
    const editorial = editorialVariants.has(tableVariant);
    const aVariant = tableVariant === 'a';
    const referenceMarkup = editorial
      ? `<div class="reference-context-g reference-context-${tableVariant}"><div class="reference-copy-g"><span>Objeto</span><p class="${tableVariant}-object-title">Aquisição de notebooks corporativos, monitores QHD e docks USB-C para renovação do parque de informática.</p><textarea class="reference-editor-g" rows="3" hidden>Aquisição de notebooks corporativos, monitores QHD e docks USB-C para renovação do parque de informática.</textarea></div><div class="reference-actions-g"><button class="text-action edit-reference" type="button">Editar</button><button class="text-action cancel-reference" type="button" hidden>Cancelar</button><button class="primary-action save-reference" type="button" hidden>Salvar e atualizar itens</button></div></div>`
      : tableVariant === 'f' ? '<div class="focused-context"><div><span>Objeto</span><p>Aquisição de notebooks corporativos, monitores QHD e docks USB-C para renovação do parque de informática.</p></div><button class="text-action edit-entry" type="button">Editar entrada</button></div>' : '<label class="input-label">Objeto<textarea class="summary-input" rows="2">Aquisição de notebooks corporativos, monitores QHD e docks USB-C para renovação do parque de informática.</textarea></label><div class="method-note"><strong>Pesquisa por item</strong><span>Itens com código SINAPI/EMOP informado ficam fora da busca PNCP. Os demais serão pesquisados individualmente.</span></div>';
    const footerScopeA = `<div class="footer-scope-a"><label><input type="checkbox" data-price-goal="${priceGoal === 'ata' ? 'price' : 'ata'}" ${priceGoal === 'ata' ? 'checked' : ''} /><span>Pesquisar somente em atas vigentes</span></label><small>A pesquisa normal consulta Editais + atas.</small></div>`;
    const footerScopeB = `<div class="footer-scope-b"><div><strong>Escopo da busca</strong><small>Editais + atas por padrão</small></div><button class="footer-switch" type="button" data-price-goal="${priceGoal === 'ata' ? 'price' : 'ata'}" aria-pressed="${priceGoal === 'ata'}"><span class="switch-track"><span class="switch-thumb"></span></span><span>Somente atas vigentes</span></button></div>`;
    const footerScopeC = `<div class="footer-scope-c"><button class="footer-filter-chip ${priceGoal === 'ata' ? 'active' : ''}" type="button" data-price-goal="${priceGoal === 'ata' ? 'price' : 'ata'}" aria-pressed="${priceGoal === 'ata'}"><span class="footer-filter-icon" aria-hidden="true">⌕</span><span>Somente atas vigentes</span></button><small>${priceGoal === 'ata' ? 'Filtro ativo' : 'Filtro opcional'}</small></div>`;
    const footerScopeD = `<div class="footer-scope-d"><span>Fonte</span><div class="footer-segmented"><button class="footer-choice ${priceGoal === 'price' ? 'active' : ''}" type="button" data-price-goal="price" aria-pressed="${priceGoal === 'price'}">Editais + atas</button><button class="footer-choice ${priceGoal === 'ata' ? 'active' : ''}" type="button" data-price-goal="ata" aria-pressed="${priceGoal === 'ata'}">Somente atas vigentes</button></div></div>`;
    const footerScopeE = `<div class="footer-scope-e"><span class="footer-scope-kicker">Filtro opcional</span><button class="footer-quiet-toggle ${priceGoal === 'ata' ? 'active' : ''}" type="button" data-price-goal="${priceGoal === 'ata' ? 'price' : 'ata'}" aria-pressed="${priceGoal === 'ata'}"><span class="quiet-toggle-mark" aria-hidden="true">${priceGoal === 'ata' ? '✓' : '+'}</span><span>Somente atas vigentes</span></button><small>${priceGoal === 'ata' ? 'Ativo' : 'Editais + atas por padrão'}</small></div>`;
    const footerScopeF = `<div class="footer-scope-f"><button class="footer-source-bar ${priceGoal === 'ata' ? 'active' : ''}" type="button" data-price-goal="${priceGoal === 'ata' ? 'price' : 'ata'}" aria-pressed="${priceGoal === 'ata'}"><span class="source-bar-icon" aria-hidden="true">▣</span><span><strong>Fonte dos preços</strong><small>${priceGoal === 'ata' ? 'Somente atas vigentes' : 'Editais + atas'}</small></span><span class="source-bar-action">${priceGoal === 'ata' ? 'Desativar' : 'Restringir'}</span></button></div>`;
    const footerScopeG = `<div class="footer-scope-g"><span class="footer-scope-kicker">Pesquisar em</span><div class="footer-source-options"><button class="footer-source-option ${priceGoal === 'price' ? 'active' : ''}" type="button" data-price-goal="price" aria-pressed="${priceGoal === 'price'}"><span class="source-option-dot" aria-hidden="true"></span>Editais + atas</button><button class="footer-source-option ${priceGoal === 'ata' ? 'active' : ''}" type="button" data-price-goal="ata" aria-pressed="${priceGoal === 'ata'}"><span class="source-option-dot" aria-hidden="true"></span>Somente atas vigentes</button></div></div>`;
    const footerScopeH = `<div class="footer-scope-h"><button class="footer-link-toggle ${priceGoal === 'ata' ? 'active' : ''}" type="button" data-price-goal="${priceGoal === 'ata' ? 'price' : 'ata'}" aria-pressed="${priceGoal === 'ata'}"><span class="footer-funnel" aria-hidden="true">⌄</span><span>${priceGoal === 'ata' ? 'Usando somente atas vigentes' : 'Usar somente atas vigentes'}</span></button><span class="footer-link-help" title="A pesquisa padrão consulta Editais e Atas de Registro de Preços.">ⓘ</span></div>`;
    const footerScopeI = `<div class="footer-scope-i"><span class="pncp-toolbar-label">Fonte dos preços</span><div class="pncp-toolbar-tabs"><button class="pncp-toolbar-tab ${priceGoal === 'price' ? 'active' : ''}" type="button" data-price-goal="price" aria-pressed="${priceGoal === 'price'}">Editais + atas</button><button class="pncp-toolbar-tab ${priceGoal === 'ata' ? 'active' : ''}" type="button" data-price-goal="ata" aria-pressed="${priceGoal === 'ata'}">Somente atas vigentes</button></div></div>`;
    const footerScopeJ = `<div class="footer-scope-j"><div class="amber-context"><span class="amber-icon" aria-hidden="true">!</span><span><strong>${priceGoal === 'ata' ? 'Filtro de atas ativo' : 'Filtro opcional'}</strong><small>${priceGoal === 'ata' ? 'A busca está restrita a atas vigentes.' : 'A busca padrão consulta Editais + atas.'}</small></span></div><button class="amber-action ${priceGoal === 'ata' ? 'active' : ''}" type="button" data-price-goal="${priceGoal === 'ata' ? 'price' : 'ata'}" aria-pressed="${priceGoal === 'ata'}">${priceGoal === 'ata' ? 'Remover filtro' : 'Usar somente atas'}</button></div>`;
    const footerScopeK = `<div class="footer-scope-k"><div class="yellow-banner"><span class="yellow-banner-mark" aria-hidden="true">↳</span><span><strong>Pesquisa somente em atas vigentes</strong><small>${priceGoal === 'ata' ? 'Ativada para esta pesquisa' : 'Ative se o objetivo for comparar atas'}</small></span></div><button class="yellow-toggle ${priceGoal === 'ata' ? 'active' : ''}" type="button" data-price-goal="${priceGoal === 'ata' ? 'price' : 'ata'}" aria-pressed="${priceGoal === 'ata'}">${priceGoal === 'ata' ? 'Ativada' : 'Ativar'}</button></div>`;
    const footerScopeL = `<div class="footer-scope-l"><button class="orange-decision ${priceGoal === 'ata' ? 'active' : ''}" type="button" data-price-goal="${priceGoal === 'ata' ? 'price' : 'ata'}" aria-pressed="${priceGoal === 'ata'}"><span class="orange-decision-icon" aria-hidden="true">◉</span><span><strong>${priceGoal === 'ata' ? 'Somente atas vigentes' : 'Restringir a atas vigentes'}</strong><small>${priceGoal === 'ata' ? 'Clique para voltar a Editais + atas' : 'Escolha uma fonte específica'}</small></span><span class="orange-decision-arrow" aria-hidden="true">${priceGoal === 'ata' ? '×' : '→'}</span></button></div>`;
    const footerScopeMarkup = { a: footerScopeA, b: footerScopeB, c: footerScopeC, d: footerScopeD, e: footerScopeE, f: footerScopeF, g: footerScopeG, h: footerScopeH, i: footerScopeI, j: footerScopeJ, k: footerScopeK, l: footerScopeL }[tableVariant] || footerScopeA;
    const intentFooterM = `<footer class="intent-footer intent-footer-m"><div class="intent-lead"><strong>Como deseja iniciar?</strong><span>Os itens acima serão usados nos dois caminhos.</span></div><div class="intent-actions-m"><button class="economicity-action confirm-workspace" type="button" data-confirm-goal="ata"><strong>Avaliar economicidade de ata</strong><small>Pesquisar somente atas similares</small></button><button class="primary-action confirm-workspace" type="button" data-confirm-goal="price">Confirmar pesquisa ampla</button></div></footer>`;
    const intentFooterN = `<footer class="intent-footer intent-footer-n"><div class="intent-question-n"><div><strong>Você está avaliando a economicidade de uma ata?</strong><span>Se sim, a busca inicial considera somente atas similares.</span></div><div class="intent-answer-n"><button class="${priceGoal === 'price' ? 'active' : ''}" type="button" data-price-goal="price" aria-pressed="${priceGoal === 'price'}">Não</button><button class="${priceGoal === 'ata' ? 'active' : ''}" type="button" data-price-goal="ata" aria-pressed="${priceGoal === 'ata'}">Sim</button></div></div><button class="primary-action confirm-workspace" type="button">${priceGoal === 'ata' ? 'Confirmar e avaliar ata' : 'Confirmar pesquisa ampla'}</button></footer>`;
    const intentFooterO = `<footer class="intent-footer intent-footer-o"><div class="split-context-o"><strong>${priceGoal === 'ata' ? 'Economicidade de ata' : 'Pesquisa ampla'}</strong><span>${priceGoal === 'ata' ? 'Somente atas similares' : 'Editais e atas relevantes'}</span></div><div class="split-confirm-o"><button class="primary-action confirm-workspace" type="button">${priceGoal === 'ata' ? 'Confirmar e avaliar ata' : 'Confirmar e pesquisar'}</button><details><summary aria-label="Outras formas de pesquisar" title="Outras formas de pesquisar"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m7 10 5 5 5-5" /></svg></summary><div class="split-menu-o"><span>Iniciar como</span><button type="button" data-price-goal="price"><strong>Pesquisa ampla</strong><small>Editais e atas relevantes</small></button><button type="button" data-price-goal="ata"><strong>Economicidade de ata</strong><small>Somente atas similares</small></button></div></details></div></footer>`;
    const intentFooterP = priceGoal === 'ata'
      ? `<footer class="intent-footer intent-footer-p active"><div class="economicity-active-p"><span class="economicity-mark-p" aria-hidden="true">✓</span><div><strong>Economicidade de ata</strong><span>A pesquisa será feita somente em atas similares.</span></div><button type="button" data-price-goal="price">Alterar</button></div><button class="primary-action confirm-workspace" type="button">Confirmar e avaliar ata</button></footer>`
      : `<footer class="intent-footer intent-footer-p"><details class="economicity-drawer-p"><summary><span><strong>Vai avaliar a economicidade de uma ata?</strong><small>Use uma busca especializada, sem alterar os itens confirmados.</small></span><span class="drawer-action-p">Configurar</span></summary><div><p>O app pesquisará somente atas vigentes consideradas similares à sua referência.</p><button type="button" data-price-goal="ata">Pesquisar somente atas similares</button></div></details><button class="primary-action confirm-workspace" type="button">Confirmar pesquisa ampla</button></footer>`;
    const intentFooterB = priceGoal === 'ata'
      ? `<footer class="intent-footer intent-footer-b active"><div class="economicity-b-active"><span class="economicity-b-check" aria-hidden="true">✓</span><div><strong>Economicidade de ata</strong><span title="A busca será feita somente em atas vigentes e similares à referência.">Atas vigentes e similares</span></div><button type="button" data-price-goal="price">Voltar à pesquisa ampla</button></div><button class="primary-action confirm-workspace" type="button">Confirmar e avaliar ata</button></footer>`
      : `<footer class="intent-footer intent-footer-b"><div class="economicity-b-stage" data-economicity-stage><div class="economicity-b-visual" aria-hidden="true"><span class="economicity-b-folder-tab"></span><span class="economicity-b-folder-back"></span><span class="economicity-b-sheet sheet-one"></span><span class="economicity-b-sheet sheet-two"></span><span class="economicity-b-folder-front"></span></div><div class="economicity-b-copy"><strong>Economicidade de ata</strong><span title="A busca será feita somente em atas vigentes e similares à referência.">Atas vigentes e similares</span></div><button class="economicity-b-trigger" type="button" data-economicity-activate>Avaliar economicidade</button></div><button class="primary-action confirm-workspace" type="button">Confirmar pesquisa ampla</button></footer>`;
    // The approved price-review composition is the former B economicity footer
    // paired with the final A table body. It is now the only public version.
    const intentFooterMarkup = intentFooterB;
    const addItemMarkup = `<div class="a-add-item-row"><button class="text-action add-item add-item-below" type="button">+ Adicionar item</button><div class="new-item-editor-host" aria-live="polite"></div></div>`;
    const afterTableActions = editorial
      ? addItemMarkup
      : `<button class="text-action add-item add-item-below" type="button">+ Adicionar item</button>${priceGoalOption()}`;
    return `<section class="review-screen price-review price-variant-${tableVariant} ${editorial ? 'price-variant-g price-editorial' : ''}" aria-labelledby="priceReviewTitle"><header class="review-intro"><div><h1 id="priceReviewTitle">Confirme a pesquisa de preços</h1><p>Revise os itens, unidades e quantidades antes de abrir o Workspace.</p></div></header><div class="review-panel"><div class="review-body">
      ${createError ? '<div class="inline-alert error" role="alert"><strong>Não foi possível criar o Workspace.</strong><span>Sua revisão foi preservada. Tente novamente sem refazer a análise.</span></div>' : ''}
      ${referenceMarkup}
      ${editorial ? '' : `<div class="items-section-heading ${tableVariant === 'f' ? 'focused-items-heading' : ''}"><div><h2>${tableVariant === 'f' ? 'Itens da pesquisa' : 'Itens identificados'}</h2>${tableVariant === 'f' ? '<p>Revise descrição, unidade e quantidade. Itens SINAPI/EMOP não entram na busca PNCP.</p>' : ''}</div></div>`}
      ${tableMarkup}
      ${editorial ? excludedItemsG() : ''}${afterTableActions}${editorial ? queriesG() : queries()}
      ${editorial ? intentFooterMarkup : `<footer class="review-actions"><button class="secondary-action edit-entry" type="button">Editar entrada</button><div><span>A busca inicial no PNCP começa ao confirmar.</span><button class="primary-action confirm-workspace" type="button">${createError ? 'Tentar criar Workspace novamente' : 'Confirmar e abrir Workspace'}</button></div></footer>`}
    </div></div>${editorial ? excludedItemDialog() : ''}</section>`;
  };

  const benchmarkReviewPrevious = ({ noQuestion = false, scopeUncertain = false } = {}) => {
    const question = noQuestion || scopeUncertain ? '' : 'Como contratações semelhantes costumam estruturar os critérios de qualificação técnica e a divisão de responsabilidades?';
    const scopeMarkup = scopeUncertain ? '<div class="benchmark-scope-inline"><strong>Este objeto reúne mais de uma frente.</strong><span>Se sua dúvida se refere a uma parte específica, mencione-a na pergunta abaixo.</span></div>' : '';
    const noQuestionMarkup = noQuestion ? '<div class="benchmark-no-question-state"><strong>Nenhuma pergunta específica foi identificada.</strong><span>A busca começará por uma visão geral do objeto.</span><button class="text-action add-benchmark-question" type="button">Adicionar uma pergunta</button></div>' : '';
    const noQuestionEditor = noQuestion ? '<textarea id="benchmarkQuestion" class="benchmark-question-hidden" rows="3" hidden placeholder="Ex.: Como contratações semelhantes estruturam a qualificação técnica?"></textarea>' : `<textarea id="benchmarkQuestion" rows="3" ${scopeUncertain ? 'placeholder="Ex.: Quero comparar apenas a frente de tratamento e destinação final."' : ''}>${question}</textarea>`;
    const scopeDisabled = scopeUncertain ? 'disabled' : '';
    return `
      <section class="review-screen price-review benchmark-review benchmark-variant-b price-variant-a price-editorial" aria-labelledby="benchmarkTitle"><header class="review-intro"><div><h1 id="benchmarkTitle">Confirme o contexto do Benchmarking</h1><p>Revise a referência e a pergunta que orientarão a comparação.</p></div></header><div class="review-panel"><div class="review-body">
        <div class="reference-context-g reference-context-a"><div class="reference-copy-g"><span>Objeto</span><p class="a-object-title">Contratação integrada para implantação e operação assistida de solução de mobilidade urbana.</p></div><div class="reference-actions-g"><button class="text-action edit-entry" type="button">Editar</button></div></div>
        <section class="benchmark-question-editorial" aria-labelledby="benchmarkQuestionTitle"><h2 id="benchmarkQuestionTitle">O que você quer descobrir?</h2>${scopeMarkup}${noQuestionMarkup}${noQuestionEditor}<p>A pergunta orientará a busca no PNCP e a comparação posterior.</p></section>
        <details class="advanced advanced-g benchmark-queries-editorial"><summary><span>Termos de busca</span></summary><div class="advanced-body"><div class="query-list-g"><label><span>Objeto principal</span><input value="contratação integrada mobilidade urbana" /></label><label><span>Termos complementares</span><input value="implantação solução mobilidade urbana operação assistida" /></label></div></div></details>
        <footer class="review-actions"><button class="secondary-action edit-entry" type="button">Editar entrada</button><div><span>A confirmação inicia a descoberta PNCP, não uma análise profunda.</span><button class="primary-action confirm-workspace" type="button" ${scopeDisabled}>Confirmar e abrir Workspace</button></div></footer>
      </div></div></section>`;
  };

  const benchmarkReview = () => {
    const focusMarkup = benchmarkFocus ? `
      <section class="benchmark-focus-review" aria-labelledby="benchmarkFocusTitle">
        <div class="benchmark-focus-heading"><h2 id="benchmarkFocusTitle">Pergunta ou objetivo</h2><div class="benchmark-focus-heading-actions"><button class="text-action edit-benchmark-focus" type="button">Editar</button><button class="text-action remove-benchmark-focus" type="button">Remover</button></div></div>
        <p class="benchmark-focus-copy">${escapeHtml(benchmarkFocus)}</p>
        <textarea id="benchmarkFocusEditor" rows="3" hidden>${escapeHtml(benchmarkFocus)}</textarea>
        <small>Será usado como ponto de partida. Você poderá orientar o Maestro a qualquer momento.</small>
      </section>` : `
      <section class="benchmark-focus-optional" aria-labelledby="benchmarkFocusOptionalTitle">
        <button class="benchmark-focus-toggle" type="button" aria-expanded="false" aria-controls="benchmarkFocusEditorPanel">
          <span class="benchmark-focus-mark" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M4 12h16M12 4v16"/></svg></span>
          <span class="benchmark-focus-copy-block"><strong id="benchmarkFocusOptionalTitle">Adicionar pergunta ou objetivo (opcional)</strong><small>Se já souber o que quer investigar, escreva aqui. Você também pode começar apenas pelo objeto e conversar com o Maestro depois.</small></span>
        </button>
        <div class="benchmark-focus-editor" id="benchmarkFocusEditorPanel" hidden>
          <label for="benchmarkFocusInput">O que você quer descobrir?</label>
          <textarea id="benchmarkFocusInput" rows="3" placeholder="Ex.: Como contratações semelhantes estruturam a qualificação técnica?"></textarea>
          <div class="benchmark-focus-editor-actions"><button class="secondary-action cancel-benchmark-focus" type="button">Cancelar</button><button class="primary-action save-benchmark-focus" type="button">Salvar</button></div>
        </div>
      </section>`;
    const sourceFiles = `
      <details class="advanced advanced-g benchmark-source-files"><summary><span>Arquivos considerados</span><small>2</small></summary><div class="advanced-body"><div class="benchmark-source-list"><div><strong>TR_mobilidade_urbana.pdf</strong><span>Objeto e requisitos</span></div><div><strong>Estudo_tecnico_preliminar.pdf</strong><span>Contexto e justificativa</span></div></div></div></details>`;
    const terms = `
      <details class="advanced advanced-g benchmark-queries-editorial"><summary><span>Termos de busca</span></summary><div class="advanced-body"><div class="query-list-g"><label><span>Objeto principal</span><input value="contratação integrada mobilidade urbana" /></label><label><span>Termos complementares</span><input value="implantação solução mobilidade urbana operação assistida" /></label></div></div></details>`;
    return `
      <section class="review-screen price-review benchmark-review benchmark-understanding price-variant-a price-editorial" aria-labelledby="benchmarkTitle"><header class="review-intro"><div><h1 id="benchmarkTitle">Confirme o objeto do Benchmarking</h1><p>Revise o que será pesquisado antes de abrir o Workspace.</p></div></header><div class="review-panel"><div class="review-body">
        <div class="reference-context-g reference-context-a"><div class="reference-copy-g"><span>Objeto</span><p class="a-object-title">Contratação integrada para implantação e operação assistida de solução de mobilidade urbana.</p></div><div class="reference-actions-g"><button class="text-action edit-entry" type="button">Editar</button></div></div>
        ${focusMarkup}
        ${sourceFiles}
        ${terms}
        <footer class="review-actions"><button class="secondary-action edit-entry" type="button">Editar entrada</button><div><span>A confirmação inicia a descoberta de contratações no PNCP.</span><button class="primary-action confirm-workspace" type="button">Confirmar e abrir Workspace</button></div></footer>
      </div></div></section>`;
  };

  const screen = () => {
    if (state === 'interpreting') return entry({ interpreting: true });
    if (state === 'price-review') return priceReview();
    if (state === 'benchmark-review' || legacyBenchmarkStates.has(state)) return benchmarkReview();
    if (state === 'file-error') return entry({ error: true });
    if (state === 'create-error') return priceReview({ createError: true });
    return entry();
  };

  function updateUrl() {
    const url = new URL(location.href); url.searchParams.set('state', state); url.searchParams.set('table', tableVariant);
    url.searchParams.delete('appearance');
    if (selectedMode) url.searchParams.set('mode', selectedMode); else url.searchParams.delete('mode');
    if (selectedMode === 'price' && priceGoal === 'ata') url.searchParams.set('goal', 'ata'); else url.searchParams.delete('goal');
    url.searchParams.delete('benchmarkVariant');
    history.replaceState(null, '', url);
  }

  function bindActions() {
    host.querySelectorAll('input[name="research-mode"]').forEach((radio) => radio.addEventListener('change', () => {
      selectedMode = radio.value;
      const help = host.querySelector('#modeHelp'); const analyze = host.querySelector('.analyze-entry');
      if (help) help.textContent = selectedMode === 'price' ? 'O app identificará os itens e pedirá sua confirmação antes da busca.' : 'O app organizará o contexto e a pergunta que orientarão a comparação.';
      if (analyze) { analyze.disabled = false; const label = analyze.querySelector('.action-label'); if (label) label.textContent = 'Criar Workspace'; }
      render();
    }));
    host.querySelectorAll('[data-price-goal]').forEach((button) => button.addEventListener('click', () => { priceGoal = button.dataset.priceGoal; render(); }));
    host.querySelectorAll('[data-confirm-goal]').forEach((button) => button.addEventListener('click', () => { priceGoal = button.dataset.confirmGoal; updateUrl(); }));
    host.querySelector('[data-economicity-activate]')?.addEventListener('click', (event) => {
      const stage = event.currentTarget.closest('[data-economicity-stage]');
      if (!stage) return;
      event.currentTarget.disabled = true;
      stage.classList.add('is-transitioning');
      window.setTimeout(() => { priceGoal = 'ata'; render(); }, 700);
    });
    host.querySelectorAll('[data-price-goal-select]').forEach((select) => select.addEventListener('change', () => { priceGoal = select.value; render(); }));
    host.querySelector('.analyze-entry')?.addEventListener('click', () => { if (selectedMode) { state = 'interpreting'; render(); } });
    host.querySelectorAll('.edit-entry').forEach((button) => button.addEventListener('click', () => { state = 'entry'; render(); }));
    const markQueriesStale = () => { itemsManuallyEdited = true; const note = host.querySelector('.query-update-note'); if (note) note.hidden = false; };
    host.querySelectorAll('.summary-input, .price-item input, .price-item textarea, .price-item [contenteditable="true"], .price-edit-input').forEach((field) => field.addEventListener('input', markQueriesStale));
    host.querySelectorAll('.remove-item').forEach((button) => button.addEventListener('click', () => { const row = button.closest('.price-item'); if (editorialVariants.has(tableVariant)) row?.nextElementSibling?.remove(); row?.remove(); markQueriesStale(); }));
    host.querySelectorAll('.edit-item').forEach((button) => button.addEventListener('click', () => { const row = button.closest('.price-item'); const editor = tableVariant === 'e' ? row?.querySelector('.price-edit-row-e') : row?.nextElementSibling; if (!editor) return; const open = editor.hidden; editor.hidden = !open; button.setAttribute('aria-expanded', String(open)); if (open) editor.querySelector('input')?.focus(); }));
    host.querySelectorAll('.cancel-item').forEach((button) => button.addEventListener('click', () => { const editor = button.closest('.price-edit-row'); editor.hidden = true; editor.previousElementSibling?.querySelector('.edit-item')?.setAttribute('aria-expanded', 'false'); }));
    host.querySelectorAll('.save-item').forEach((button) => button.addEventListener('click', () => { const editor = button.closest('.price-edit-row'); const row = editor.classList.contains('price-edit-row-e') ? editor.previousElementSibling : editor.previousElementSibling; const description = editor.querySelector('.edit-description').value; const unit = editor.querySelector('.edit-unit').value; const quantity = editor.querySelector('.edit-quantity').value; const descriptionTarget = row.querySelector('.item-description .display-value') || row.querySelector('.e-description'); if (descriptionTarget) descriptionTarget.textContent = description; if (row.classList.contains('e-summary')) { const quantityTarget = row.querySelector('.e-quantity'); if (quantityTarget) quantityTarget.innerHTML = `<b>${unit}</b> · ${quantity}`; } else { const unitTarget = row.querySelector('.item-unit .display-value'); const quantityTarget = row.querySelector('.item-quantity .display-value'); if (unitTarget) unitTarget.textContent = unit; if (quantityTarget) quantityTarget.textContent = quantity; } editor.hidden = true; row.querySelector('.edit-item')?.setAttribute('aria-expanded', 'false'); markQueriesStale(); }));
    host.querySelector('.add-item')?.addEventListener('click', () => {
      const list = host.querySelector('.price-items'); if (!list) return;
      const editorHost = host.querySelector('.new-item-editor-host') || list;
      if (editorialVariants.has(tableVariant)) {
        const draft = editorHost.querySelector('.price-edit-row-draft');
        if (draft) { draft.querySelector('.edit-description')?.focus(); return; }
        const openEditor = [...list.querySelectorAll('.price-item')].map((item) => item.nextElementSibling).find((editor) => editor && !editor.hidden);
        if (openEditor) { openEditor.querySelector('.edit-description')?.focus(); return; }
      }
      const number = list.querySelectorAll('.price-item').length + 1;
      if (editorialVariants.has(tableVariant)) {
        const wrapper = document.createElement('tbody');
        wrapper.innerHTML = editorialItem({ number, description: '', unit: 'UN', quantity: 1 });
        const sourceItem = wrapper.querySelector('.price-item');
        const sourceEditor = sourceItem?.nextElementSibling;
        if (!sourceEditor) return;
        const editor = document.createElement('div');
        editor.className = 'new-item-editor price-edit-row-draft';
        editor.innerHTML = sourceEditor.querySelector('.inline-editor')?.outerHTML || '';
        if (!editor.querySelector('.inline-editor')) return;
        editor.hidden = false;
        editorHost.appendChild(editor);
        const saveDraft = () => {
          const description = editor.querySelector('.edit-description')?.value.trim();
          const unit = editor.querySelector('.edit-unit')?.value.trim() || 'UN';
          const quantity = editor.querySelector('.edit-quantity')?.value.trim() || '1';
          if (!description) { editor.querySelector('.edit-description')?.focus(); return; }
          const completed = document.createElement('tbody');
        completed.innerHTML = editorialItem({ number, description, unit, quantity });
        const item = completed.querySelector('.price-item');
          const itemEditor = item?.nextElementSibling;
          if (!item || !itemEditor) return;
          itemEditor.hidden = true;
          editor.remove();
          list.appendChild(item);
          list.appendChild(itemEditor);
          item.querySelectorAll('input, textarea').forEach((field) => field.addEventListener('input', markQueriesStale));
          item.querySelector('.remove-item')?.addEventListener('click', () => { item.nextElementSibling?.remove(); item.remove(); markQueriesStale(); });
          item.querySelector('.edit-item')?.addEventListener('click', () => { const rowEditor = item.nextElementSibling; if (!rowEditor) return; const open = rowEditor.hidden; rowEditor.hidden = !open; item.querySelector('.edit-item').setAttribute('aria-expanded', String(open)); if (open) rowEditor.querySelector('input')?.focus(); });
          const saveCompleted = () => {
            const nextDescription = itemEditor.querySelector('.edit-description')?.value.trim();
            if (!nextDescription) { itemEditor.querySelector('.edit-description')?.focus(); return; }
            item.querySelector('.item-description .display-value').textContent = nextDescription;
            item.querySelector('.item-unit .display-value').textContent = itemEditor.querySelector('.edit-unit')?.value.trim() || 'UN';
            item.querySelector('.item-quantity .display-value').textContent = itemEditor.querySelector('.edit-quantity')?.value.trim() || '1';
            itemEditor.hidden = true;
            item.querySelector('.edit-item')?.setAttribute('aria-expanded', 'false');
            markQueriesStale();
          };
          itemEditor.querySelector('.cancel-item')?.addEventListener('click', () => { itemEditor.hidden = true; item.querySelector('.edit-item')?.setAttribute('aria-expanded', 'false'); });
          itemEditor.querySelector('.save-item')?.addEventListener('click', saveCompleted);
          itemEditor.querySelectorAll('input').forEach((field) => field.addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); saveCompleted(); } }));
          markQueriesStale();
        };
        editor.querySelectorAll('input').forEach((field) => {
          field.addEventListener('input', markQueriesStale);
          field.addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); saveDraft(); } });
        });
        editor.querySelector('.save-item')?.addEventListener('click', saveDraft);
        editor.querySelector('.cancel-item')?.addEventListener('click', () => { editor.remove(); markQueriesStale(); });
        editor.querySelector('.edit-description')?.focus();
        markQueriesStale();
        return;
      }
      const wrapper = document.createElement(['a', 'd', 'f', 'g', 'h', 'i', 'j'].includes(tableVariant) ? 'tbody' : 'div'); wrapper.innerHTML = priceItem({ number, description: '', unit: 'UN', quantity: 1 }); while (wrapper.firstElementChild) list.appendChild(wrapper.firstElementChild);
      const items = list.querySelectorAll('.price-item'); const item = items[items.length - 1];
      item.querySelectorAll('input, textarea').forEach((field) => field.addEventListener('input', markQueriesStale));
      item.querySelector('.remove-item')?.addEventListener('click', () => { item.nextElementSibling?.remove(); item.remove(); markQueriesStale(); });
      if (editorialVariants.has(tableVariant)) {
        const editor = item.nextElementSibling;
        if (editor) {
          editor.hidden = false;
          item.querySelector('.edit-item')?.setAttribute('aria-expanded', 'true');
          editor.querySelector('.edit-description')?.focus();
          editor.querySelector('.cancel-item')?.addEventListener('click', () => { editor.hidden = true; item.querySelector('.edit-item')?.setAttribute('aria-expanded', 'false'); });
          editor.querySelector('.save-item')?.addEventListener('click', () => {
            const description = editor.querySelector('.edit-description').value;
            const unit = editor.querySelector('.edit-unit').value;
            const quantity = editor.querySelector('.edit-quantity').value;
            item.querySelector('.item-description .display-value').textContent = description;
            item.querySelector('.item-unit .display-value').textContent = unit;
            item.querySelector('.item-quantity .display-value').textContent = quantity;
            editor.hidden = true;
            item.querySelector('.edit-item')?.setAttribute('aria-expanded', 'false');
            markQueriesStale();
          });
        }
      } else {
        item.querySelector('.edit-item')?.addEventListener('click', () => { const editor = item.nextElementSibling; if (!editor) return; const open = editor.hidden; editor.hidden = !open; item.querySelector('.edit-item').setAttribute('aria-expanded', String(open)); if (open) editor.querySelector('input')?.focus(); });
        item.querySelector('textarea')?.focus();
      }
      markQueriesStale();
    });
    host.querySelector('.edit-reference')?.addEventListener('click', () => {
      const copy = host.querySelector('.reference-copy-g p'); const editor = host.querySelector('.reference-editor-g');
      if (!copy || !editor) return;
      copy.hidden = true; editor.hidden = false; editor.focus();
      host.querySelector('.edit-reference').hidden = true; host.querySelector('.cancel-reference').hidden = false; host.querySelector('.save-reference').hidden = false;
    });
    host.querySelector('.cancel-reference')?.addEventListener('click', () => {
      const copy = host.querySelector('.reference-copy-g p'); const editor = host.querySelector('.reference-editor-g');
      if (!copy || !editor) return;
      editor.value = copy.textContent; editor.hidden = true; copy.hidden = false;
      host.querySelector('.edit-reference').hidden = false; host.querySelector('.cancel-reference').hidden = true; host.querySelector('.save-reference').hidden = true;
    });
    host.querySelector('.save-reference')?.addEventListener('click', () => {
      if (itemsManuallyEdited && !window.confirm('Atualizar a referência pode reinterpretar a lista de itens. Continuar sem sobrescrever silenciosamente suas edições manuais?')) return;
      const copy = host.querySelector('.reference-copy-g p'); const editor = host.querySelector('.reference-editor-g');
      if (!copy || !editor) return;
      copy.textContent = editor.value.trim() || copy.textContent; editor.value = copy.textContent; editor.hidden = true; copy.hidden = false;
      host.querySelector('.edit-reference').hidden = false; host.querySelector('.cancel-reference').hidden = true; host.querySelector('.save-reference').hidden = true;
      const note = host.querySelector('.query-update-note'); if (note) { note.hidden = false; note.textContent = 'A referência mudou. Os itens e as consultas serão reinterpretados antes da confirmação.'; }
    });
    const excludedDialog = host.querySelector('.official-reference-dialog');
    host.querySelector('.include-excluded-item')?.addEventListener('click', () => excludedDialog?.showModal());
    host.querySelector('.confirm-include-excluded')?.addEventListener('click', () => {
      const row = host.querySelector('.excluded-item-g');
      const action = host.querySelector('.include-excluded-item');
      if (row && action) {
        action.replaceWith(Object.assign(document.createElement('span'), { className: 'excluded-included-status', textContent: 'Incluído na cesta ampla' }));
        row.classList.add('is-included');
      }
    });
    host.querySelector('.benchmark-focus-toggle')?.addEventListener('click', (event) => {
      const editor = host.querySelector('#benchmarkFocusEditorPanel');
      if (!editor) return;
      const expanded = !editor.hidden;
      editor.hidden = expanded;
      event.currentTarget.setAttribute('aria-expanded', String(!expanded));
      if (!expanded) host.querySelector('#benchmarkFocusInput')?.focus();
    });
    host.querySelector('.cancel-benchmark-focus')?.addEventListener('click', () => render());
    host.querySelector('.save-benchmark-focus')?.addEventListener('click', () => {
      const value = host.querySelector('#benchmarkFocusInput')?.value.trim();
      if (value) { benchmarkFocus = value; render(); }
    });
    host.querySelector('.edit-benchmark-focus')?.addEventListener('click', (event) => {
      const section = event.currentTarget.closest('.benchmark-focus-review');
      const copy = section?.querySelector('.benchmark-focus-copy');
      const editor = section?.querySelector('#benchmarkFocusEditor');
      if (!copy || !editor) return;
      const editing = !editor.hidden;
      if (editing) {
        const value = editor.value.trim();
        if (value) {
          benchmarkFocus = value;
          copy.textContent = value;
        }
        copy.hidden = false;
        editor.hidden = true;
        event.currentTarget.textContent = 'Editar';
      } else {
        copy.hidden = true;
        editor.value = benchmarkFocus;
        editor.hidden = false;
        event.currentTarget.textContent = 'Salvar';
        editor.focus();
      }
    });
    host.querySelector('.remove-benchmark-focus')?.addEventListener('click', () => {
      benchmarkFocus = '';
      render();
    });
    host.querySelectorAll('.confirm-workspace').forEach((button) => button.addEventListener('click', () => { button.textContent = 'Abrindo Workspace…'; button.disabled = true; }));
  }

  function render() {
    stateControl.value = state;
    const showRecents = state === 'entry' || state === 'first-use';
    host.innerHTML = `<div class="home-flow">${screen()}${showRecents ? recents(state === 'first-use') : ''}</div>`;
    bindActions();
    updateUrl();
  }
  stateControl.addEventListener('change', () => { state = stateControl.value; if (state.startsWith('benchmark')) selectedMode = 'benchmark'; if (state === 'price-review' || state === 'create-error') selectedMode = 'price'; render(); });
  render();
})();
