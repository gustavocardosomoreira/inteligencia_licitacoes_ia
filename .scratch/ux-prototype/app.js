(() => {
  const shell = document.getElementById('prototypeShell');
  const cards = [...document.querySelectorAll('.candidate-card')];
  const sideRail = document.getElementById('sideRail');
  const selectionCount = document.getElementById('selectionCount');
  const selectedHeading = document.getElementById('selectedHeading');
  const selectedList = document.getElementById('selectedList');
  const maestroPopover = document.getElementById('maestroPopover');
  const researchRail = document.getElementById('researchRail');
  const researchRailSpine = document.getElementById('researchRailSpine');
  const researchRailScrim = document.getElementById('researchRailScrim');
  const statsRailSpine = document.getElementById('statsRailSpine');
  const pinResearchRail = document.getElementById('pinResearchRail');
  const pinStatsRails = [...document.querySelectorAll('.rail-pin-right')];
  const workArea = document.querySelector('.work-area');
  const candidateList = document.querySelector('.candidate-list');
  const selected = new Set();
  const SIDE_DETAIL_MIN_WIDTH = 1440;
  let detailPlacementPreference = 'below';
  let currentDetailPlacement = 'below';
  let currentRailMode = 'visible';
  let researchRailPinned = false;
  let statsRailPinned = false;
  let lastCandidateScrollTop = 0;
  let lastPageScrollTop = 0;
  let mobileDrawer = null;
  let mobileDrawerPanel = null;
  let mobileDrawerContent = null;
  let mobileDrawerGesture = null;
  let viewportOverride = null;
  let currentViewportMode = 'desktop';
  let currentCardStyle = 'clean';

  function editalPncpUrl(card) {
    if (card.dataset.pncpUrl) return card.dataset.pncpUrl;
    const id = card.querySelector('.candidate-card-copy')?.textContent.match(/\d{14}-\d-\d{6}\/\d{4}/)?.[0];
    const match = id?.match(/^(\d{14})-\d-(\d{6})\/(\d{4})$/);
    return match
      ? `https://pncp.gov.br/editais/${match[1]}/${match[3]}/${Number(match[2])}`
      : 'https://pncp.gov.br/app/editais';
  }

  function installPncpMenu(card) {
    const more = card.querySelector('.more-btn');
    if (!more || more.dataset.pncpMenuInstalled) return;
    more.dataset.pncpMenuInstalled = 'true';
    const menu = document.createElement('div');
    menu.className = 'pncp-card-menu';
    menu.hidden = true;
    menu.innerHTML = '<a target="_blank" rel="noreferrer">Abrir no PNCP <span aria-hidden="true">↗</span></a>';
    menu.querySelector('a').href = editalPncpUrl(card);
    document.body.appendChild(menu);
    more.setAttribute('aria-haspopup', 'menu');
    more.setAttribute('aria-expanded', 'false');
    more.addEventListener('click', e => {
      e.stopPropagation();
      document.querySelectorAll('.pncp-card-menu').forEach(other => {
        if (other !== menu) other.hidden = true;
      });
      menu.hidden = !menu.hidden;
      more.setAttribute('aria-expanded', String(!menu.hidden));
      if (!menu.hidden) {
        const rect = more.getBoundingClientRect();
        menu.style.left = Math.max(8, Math.min(rect.right - menu.offsetWidth, innerWidth - menu.offsetWidth - 8)) + 'px';
        menu.style.top = (rect.bottom + menu.offsetHeight + 8 > innerHeight ? rect.top - menu.offsetHeight - 4 : rect.bottom + 4) + 'px';
      }
    });
  }

  function stripCloneIds(root) {
    root.removeAttribute?.('id');
    root.querySelectorAll?.('[id]').forEach(el => el.removeAttribute('id'));
    root.querySelectorAll?.('[aria-labelledby],[aria-controls]').forEach(el => {
      el.removeAttribute('aria-labelledby');
      el.removeAttribute('aria-controls');
    });
    return root;
  }

  function ensureSideDetailContext(card) {
    const detail = card.querySelector('.candidate-detail');
    if (!detail || detail.querySelector('.side-detail-context')) return;

    const title = card.querySelector('.candidate-title-row a')?.textContent.trim() || card.dataset.title || 'Contratação selecionada';
    const spans = [...card.querySelectorAll('.candidate-card-meta-row span')];
    const valueFor = label => {
      const span = spans.find(item => item.querySelector('strong')?.textContent.trim() === label);
      const strong = span?.querySelector('strong');
      return span && strong ? span.textContent.slice(strong.textContent.length).trim() : '';
    };
    const context = document.createElement('button');
    context.type = 'button';
    context.className = 'side-detail-context';
    context.title = 'Voltar ao card de ' + title;
    context.setAttribute('aria-label', 'Voltar ao card de ' + title);
    context.innerHTML = '<strong class="side-detail-context-title"></strong><span class="side-detail-context-meta"></span><span class="side-detail-context-values"></span>';
    context.querySelector('.side-detail-context-title').textContent = title;
    const meta = context.querySelector('.side-detail-context-meta');
    ['Órgão:', 'Local:'].forEach(label => {
      const value = valueFor(label);
      if (!value) return;
      const row = document.createElement('span');
      const caption = document.createElement('b');
      caption.textContent = label + ' ';
      row.append(caption, document.createTextNode(value));
      meta.appendChild(row);
    });
    const values = context.querySelector('.side-detail-context-values');
    const labels = card.classList.contains('ata-card')
      ? ['Permite Adesão:', 'Última Atualização:']
      : ['Valor Estimado:', 'Valor Homologado:'];
    labels.forEach(label => {
      const value = valueFor(label);
      if (!value) return;
      const row = document.createElement('span');
      const caption = document.createElement('b');
      caption.textContent = label + ' ';
      row.append(caption, document.createTextNode(value));
      values.appendChild(row);
    });
    detail.prepend(context);
    context.addEventListener('click', event => {
      event.stopPropagation();
      card.querySelector('.candidate-summary').scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth', block: 'start' });
      shell.classList.remove('queue-toolbar-hidden');
    });
    if (window.ResizeObserver) new ResizeObserver(() => {
      if (context.offsetHeight) detail.style.setProperty('--side-detail-context-height', context.offsetHeight + 'px');
    }).observe(context);
  }

  cards.forEach(ensureSideDetailContext);

  function refreshMobileDrawerContent() {
    if (!mobileDrawerContent) return;
    mobileDrawerContent.innerHTML = '';

    const utilities = document.createElement('section');
    utilities.className = 'mobile-drawer-utilities';
    utilities.innerHTML = `
      <div class="mobile-drawer-count">Todos <b>31</b></div>
      <div class="mobile-drawer-search">
        <input type="text" placeholder="Buscar por título, órgão, PNCP ou UF" aria-label="Busca instantânea">
        <button type="button">Filtros</button>
      </div>
      <div class="mobile-drawer-workspace-actions">
        <button type="button">${shell.dataset.workspaceMode === 'benchmark' ? 'Benchmarking' : 'Pesquisa de Preços'} <span aria-hidden="true">⌄</span></button>
        <button type="button">Relatório</button>
        <button type="button" aria-label="Mais ações do workspace">⋯</button>
      </div>`;
    mobileDrawerContent.appendChild(utilities);

    if (researchRail) {
      const researchClone = stripCloneIds(researchRail.cloneNode(true));
      researchClone.classList.add('mobile-drawer-section', 'mobile-drawer-research');
      mobileDrawerContent.appendChild(researchClone);
    }
    if (sideRail) {
      const statsClone = stripCloneIds(sideRail.cloneNode(true));
      statsClone.classList.add('mobile-drawer-section', 'mobile-drawer-stats');
      mobileDrawerContent.appendChild(statsClone);
    }
  }

  function openMobileDrawer() {
    if (!shell.classList.contains('view-mobile-prototype') || !mobileDrawer) return;
    refreshMobileDrawerContent();
    mobileDrawer.classList.add('open');
    mobileDrawer.setAttribute('aria-hidden', 'false');
  }

  function closeMobileDrawer() {
    if (!mobileDrawer) return;
    mobileDrawer.classList.remove('open');
    mobileDrawer.setAttribute('aria-hidden', 'true');
  }

  function ensureMobileDrawer() {
    if (mobileDrawer) return;
    mobileDrawer = document.createElement('div');
    mobileDrawer.className = 'mobile-prototype-drawer';
    mobileDrawer.setAttribute('aria-hidden', 'true');
    mobileDrawer.innerHTML = `
      <button class="mobile-drawer-edge" type="button" aria-label="Abrir ferramentas do workspace"></button>
      <button class="mobile-drawer-scrim" type="button" aria-label="Fechar ferramentas do workspace"></button>
      <aside class="mobile-drawer-panel" aria-label="Ferramentas do workspace">
        <header><strong>Workspace</strong><button class="mobile-drawer-close" type="button" aria-label="Fechar">×</button></header>
        <div class="mobile-drawer-content"></div>
      </aside>`;
    shell.appendChild(mobileDrawer);
    mobileDrawerPanel = mobileDrawer.querySelector('.mobile-drawer-panel');
    mobileDrawerContent = mobileDrawer.querySelector('.mobile-drawer-content');
    mobileDrawer.querySelector('.mobile-drawer-edge')?.addEventListener('click', openMobileDrawer);
    mobileDrawer.querySelector('.mobile-drawer-scrim')?.addEventListener('click', closeMobileDrawer);
    mobileDrawer.querySelector('.mobile-drawer-close')?.addEventListener('click', closeMobileDrawer);

    const beginGesture = e => {
      if (!shell.classList.contains('view-mobile-prototype')) return;
      const drawerOpen = mobileDrawer.classList.contains('open');
      if (!drawerOpen && e.clientX > 22) return;
      mobileDrawerGesture = { startX: e.clientX, startY: e.clientY, drawerOpen };
    };
    const moveGesture = e => {
      if (!mobileDrawerGesture) return;
      const dx = e.clientX - mobileDrawerGesture.startX;
      const dy = e.clientY - mobileDrawerGesture.startY;
      if (Math.abs(dy) > Math.abs(dx) + 12) { mobileDrawerGesture = null; return; }
      if (!mobileDrawerGesture.drawerOpen && dx > 54) { openMobileDrawer(); mobileDrawerGesture = null; }
      if (mobileDrawerGesture.drawerOpen && dx < -54) { closeMobileDrawer(); mobileDrawerGesture = null; }
    };
    const endGesture = () => { mobileDrawerGesture = null; };
    shell.addEventListener('pointerdown', beginGesture);
    shell.addEventListener('pointermove', moveGesture);
    shell.addEventListener('pointerup', endGesture);
    shell.addEventListener('pointercancel', endGesture);
  }

  ensureMobileDrawer();
  function ensureMobileCardSummaries() {
    cards.forEach(card => {
      const copy = card.querySelector('.candidate-card-copy');
      if (!copy || copy.querySelector('.mobile-card-summary')) return;

      const spans = [...copy.querySelectorAll('.candidate-card-meta-row span')];
      const valueFor = label => {
        const span = spans.find(item => item.querySelector('strong')?.textContent.trim() === label);
        const strong = span?.querySelector('strong');
        return span && strong ? span.textContent.slice(strong.textContent.length).trim() : '';
      };

      const summary = document.createElement('div');
      summary.className = 'mobile-card-summary';

      const contextLine = document.createElement('div');
      contextLine.className = 'mobile-card-context-line';
      contextLine.textContent = [
        valueFor('Modalidade da Contratação:'),
        valueFor('Órgão:'),
        valueFor('Local:'),
        valueFor('Última Atualização:')
      ].filter(Boolean).join(' · ');

      const priceLine = document.createElement('div');
      priceLine.className = 'mobile-card-price-line';
      const estimated = valueFor('Valor Estimado:');
      const homologated = valueFor('Valor Homologado:');
      priceLine.textContent = [
        estimated ? `Est. ${estimated}` : '',
        homologated ? `Homol. ${homologated}` : ''
      ].filter(Boolean).join(' · ');

      if (contextLine.textContent) summary.appendChild(contextLine);
      if (priceLine.textContent) summary.appendChild(priceLine);
      copy.insertBefore(summary, copy.querySelector('.candidate-object'));
    });
  }

  ensureMobileCardSummaries();

  function normalizeScrollLayoutState() {
    shell.classList.remove('queue-toolbar-hidden');
    lastCandidateScrollTop = candidateList?.scrollTop || 0;
    lastPageScrollTop = window.scrollY || document.documentElement.scrollTop || 0;
    requestAnimationFrame(updateResearchPlacement);
  }

  function applyBaseTheme() {
    shell.classList.add('view-clean', 'view-theme-clean', 'view-theme-clean-hover');
    shell.classList.remove('view-theme-panel', 'view-theme-hybrid', 'view-normal', 'view-mobile-app');
    const searchInput = shell.querySelector('.candidate-search-wrap input');
    if (searchInput) searchInput.placeholder = 'Buscar por título, órgão, PNCP ou UF';
  }

  function setCardStyle(value) {
    const style = value === 'normal' ? 'normal' : 'clean';
    currentCardStyle = style;
    shell.classList.toggle('card-style-normal', style === 'normal');
    shell.classList.toggle('card-style-clean', style === 'clean');
    document.querySelectorAll('[data-card-style]').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.cardStyle === style);
    });
    normalizeScrollLayoutState();
  }

  function applyViewportMode(value) {
    currentViewportMode = value === 'mobile' ? 'mobile' : 'desktop';
    const isMobile = currentViewportMode === 'mobile';
    shell.classList.toggle('view-mobile-prototype', isMobile);
    if (!isMobile) closeMobileDrawer();
    document.querySelectorAll('[data-viewport]').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.viewport === currentViewportMode);
    });
    updateResearchPlacement();
    normalizeScrollLayoutState();
  }

  function syncResponsiveViewport() {
    const automaticMobile = window.innerWidth <= 560;
    applyViewportMode(viewportOverride || (automaticMobile ? 'mobile' : 'desktop'));
  }

  function setViewportMode(value) {
    viewportOverride = value === 'mobile' ? 'mobile' : 'desktop';
    applyViewportMode(viewportOverride);
  }

  function setToolbarVariant(value) {
    const variant = ['a', 'b', 'c'].includes(value) ? value : 'a';
    shell.dataset.toolbarVariant = variant;
    document.querySelectorAll('[data-toolbar-variant]').forEach(btn => btn.classList.toggle('active', btn.dataset.toolbarVariant === variant));
  }

  function setDensity(value) {
    shell.classList.toggle('density-compact', value === 'compact');
    document.querySelectorAll('[data-density]').forEach(btn => btn.classList.toggle('active', btn.dataset.density === value));
    document.querySelectorAll('[data-ui-density]').forEach(btn => btn.classList.toggle('active', btn.dataset.uiDensity === value));
  }

  function syncSideDetailState() {
    const hasOpenCard = cards.some(card => card.classList.contains('open'));
    shell.classList.toggle(
      'has-side-detail',
      currentDetailPlacement === 'side' && hasOpenCard
    );
  }

  function syncDetailPlacementFromPreference() {
    const canUseSide =
      !shell.classList.contains('view-mobile-prototype') &&
      window.innerWidth >= SIDE_DETAIL_MIN_WIDTH;
    currentDetailPlacement =
      detailPlacementPreference === 'side' && canUseSide ? 'side' : 'below';
    shell.classList.toggle('detail-side', currentDetailPlacement === 'side');
    shell.dataset.detailPlacementPreference = detailPlacementPreference;
    shell.dataset.detailPlacementActual = currentDetailPlacement;
    document.querySelectorAll('[data-detail-placement]').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.detailPlacement === detailPlacementPreference);
    });
    syncSideDetailState();
    updateWideLateralGeometry();
  }

  function setDetailPlacement(value) {
    detailPlacementPreference = value === 'side' ? 'side' : 'below';
    syncDetailPlacementFromPreference();
  }

  function updateWideLateralGeometry() {
    if (!workArea || currentDetailPlacement !== 'side' || shell.classList.contains('view-mobile-prototype')) {
      shell.style.removeProperty('--side-detail-list-reserve');
      shell.style.removeProperty('--side-detail-right-offset');
      return;
    }

    const detail = shell.querySelector('.candidate-card.open .candidate-detail');
    if (!detail) {
      shell.style.removeProperty('--side-detail-list-reserve');
      shell.style.removeProperty('--side-detail-right-offset');
      return;
    }

    const shellStyle = getComputedStyle(shell);
    const gap = Number.parseFloat(shellStyle.getPropertyValue('--side-detail-gap')) || 5;
    const statsRight = Number.parseFloat(shellStyle.getPropertyValue('--stats-panel-right')) || 14;
    const statsWidth = Number.parseFloat(shellStyle.getPropertyValue('--stats-panel-width')) || 280;
    const statsSpineWidth = 20;
    const statsPanelVisible = Boolean(sideRail) && currentRailMode === 'visible' && shell.dataset.sidePanelMode === 'panel';
    const spineRect = statsRailSpine?.getBoundingClientRect();
    const hasDesktopSpine = spineRect && spineRect.width > 0 && Number.isFinite(spineRect.left);
    const detailRightOffset = hasDesktopSpine
      ? Math.max(0, window.innerWidth - spineRect.left + gap)
      : statsPanelVisible
        ? statsRight + statsWidth + statsSpineWidth + gap
        : 0;
    shell.style.setProperty('--side-detail-right-offset', `${detailRightOffset}px`);

    const workRect = workArea.getBoundingClientRect();
    const detailRect = detail.getBoundingClientRect();
    const reserve = Math.max(0, workRect.right - detailRect.left + gap);
    shell.style.setProperty('--side-detail-list-reserve', `${reserve}px`);
  }

  function setRailMode(value) {
    currentRailMode = value === 'hidden' ? 'hidden' : 'visible';
    shell.classList.toggle('rail-hidden', currentRailMode === 'hidden');
    document.documentElement.classList.toggle('prototype-page-scroll', currentRailMode === 'hidden');
    document.body.classList.toggle('prototype-page-scroll', currentRailMode === 'hidden');
    document.querySelectorAll('[data-rail]').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.rail === currentRailMode);
    });
    statsRailSpine?.setAttribute('aria-label', currentRailMode === 'hidden' ? 'Mostrar painel lateral direito' : 'Ocultar painel lateral direito');
    syncSideDetailState();
    normalizeScrollLayoutState();
  }

  function hideResearchRail() {
    shell.classList.add('research-rail-collapsed');
    shell.classList.remove('research-rail-mobile-open');
    researchRailSpine?.setAttribute('aria-label', shell.dataset.workspaceMode === 'benchmark' ? 'Mostrar painel de perguntas' : 'Mostrar painel de pesquisas');
  }

  function showResearchRail() {
    shell.classList.remove('research-rail-collapsed');
    shell.classList.toggle('research-rail-mobile-open', shell.dataset.sidePanelMode === 'drawer');
    researchRailSpine?.setAttribute('aria-label', shell.dataset.workspaceMode === 'benchmark' ? 'Ocultar painel de perguntas' : 'Ocultar painel de pesquisas');
  }

  function setResearchRailPinned(value) {
    researchRailPinned = Boolean(value);
    shell.classList.toggle('research-rail-pinned', researchRailPinned);
    pinResearchRail?.setAttribute('aria-pressed', String(researchRailPinned));
    if (pinResearchRail) {
      const label = researchRailPinned ? 'Desafixar painel' : 'Fixar painel';
      pinResearchRail.setAttribute('aria-label', label);
      pinResearchRail.setAttribute('title', label);
    }
  }

  function setStatsRailPinned(value) {
    statsRailPinned = Boolean(value);
    shell.classList.toggle('stats-rail-pinned', statsRailPinned);
    pinStatsRails.forEach(btn => {
      btn.setAttribute('aria-pressed', String(statsRailPinned));
      const label = statsRailPinned ? 'Desafixar painel' : 'Fixar painel';
      btn.setAttribute('aria-label', label);
      btn.setAttribute('title', label);
    });
  }

  function closeOverlayRailsFromOutsideClick(target) {
    const cleanMode = shell.classList.contains('view-clean');
    if (!cleanMode) return;

    const leftOverlayOpen =
      shell.dataset.researchPlacement === 'overlay' &&
      !shell.classList.contains('research-rail-collapsed');
    const rightOverlayOpen =
      shell.dataset.statsPlacement === 'overlay' &&
      currentRailMode === 'visible';

    const clickedLeftRail = researchRail?.contains(target) || researchRailSpine?.contains(target);
    const clickedRightRail = sideRail?.contains(target) || statsRailSpine?.contains(target);

    if (leftOverlayOpen && !researchRailPinned && !clickedLeftRail) hideResearchRail();
    if (rightOverlayOpen && !statsRailPinned && !clickedRightRail) setRailMode('hidden');
  }

  function updateResearchPlacement() {
    if (!workArea) return;
    const mobile = shell.classList.contains('view-mobile-prototype') || window.innerWidth <= 560;
    const sidePanelMode = mobile ? 'mobile' : (window.innerWidth >= 900 ? 'panel' : 'drawer');
    const placement = sidePanelMode === 'panel' ? 'docked' : 'overlay';
    const researchPanelWidth = Math.min(320, Math.max(220, Math.floor((window.innerWidth - 540) / 2)));
    const statsPanelWidth = Math.min(280, Math.max(180, Math.floor((window.innerWidth - 540) / 2)));
    const leftInset = 5;
    const rightInset = 14;
    const spineWidth = 20;
    const centralGap = 5;
    const workRect = workArea.getBoundingClientRect();
    const leftSpineReserve = sidePanelMode === 'panel'
      ? Math.max(0, Math.ceil(leftInset + spineWidth + centralGap - workRect.left))
      : 0;
    const leftReserve = sidePanelMode === 'panel'
      ? Math.max(0, Math.ceil(leftInset + researchPanelWidth + spineWidth + centralGap - workRect.left))
      : 0;
    const rightBoundary = window.innerWidth - rightInset - statsPanelWidth - spineWidth - centralGap;
    const rightReserve = sidePanelMode === 'panel' && sideRail
      ? Math.max(0, Math.ceil(workRect.right - rightBoundary))
      : 0;

    shell.dataset.sidePanelMode = sidePanelMode;
    shell.dataset.researchPlacement = placement;
    shell.dataset.statsPlacement = placement;
    shell.style.setProperty('--research-panel-width', `${sidePanelMode === 'panel' ? researchPanelWidth : 280}px`);
    shell.style.setProperty('--stats-panel-width', `${sidePanelMode === 'panel' ? statsPanelWidth : 280}px`);
    shell.style.setProperty('--research-panel-left', `${leftInset}px`);
    shell.style.setProperty('--stats-panel-right', `${rightInset}px`);
    shell.style.setProperty('--left-spine-reserve', `${leftSpineReserve}px`);
    shell.style.setProperty('--left-panel-reserve', `${leftReserve}px`);
    shell.style.setProperty('--right-panel-reserve', `${rightReserve}px`);
    updateWideLateralGeometry();
  }

  researchRailSpine?.addEventListener('click', () => {
    if (shell.classList.contains('research-rail-collapsed') || !researchRail || getComputedStyle(researchRail).display === 'none') showResearchRail();
    else hideResearchRail();
  });
  pinResearchRail?.addEventListener('click', e => {
    e.stopPropagation();
    setResearchRailPinned(!researchRailPinned);
  });
  pinStatsRails.forEach(btn => btn.addEventListener('click', e => {
    e.stopPropagation();
    setStatsRailPinned(!statsRailPinned);
  }));
  researchRailScrim?.addEventListener('click', e => closeOverlayRailsFromOutsideClick(e.target));
  window.addEventListener('resize', () => {
    if (viewportOverride === null) syncResponsiveViewport();
    else updateResearchPlacement();
    syncDetailPlacementFromPreference();
  });
  if (window.ResizeObserver && workArea) {
    new ResizeObserver(updateResearchPlacement).observe(workArea);
  }

  function updateQueueToolbarVisibility() {
    if (!candidateList) return;
    const currentScrollTop = candidateList.scrollTop;
    if (currentScrollTop <= 6) {
      shell.classList.remove('queue-toolbar-hidden');
    } else if (currentScrollTop > lastCandidateScrollTop + 2) {
      shell.classList.add('queue-toolbar-hidden');
    } else if (currentScrollTop < lastCandidateScrollTop - 2) {
      shell.classList.remove('queue-toolbar-hidden');
    }
    lastCandidateScrollTop = currentScrollTop;
  }
  candidateList?.addEventListener('scroll', updateQueueToolbarVisibility, { passive: true });
  window.addEventListener('scroll', () => {
    if (!document.body.classList.contains('prototype-page-scroll')) return;
    const currentScrollTop = window.scrollY || document.documentElement.scrollTop || 0;
    if (currentScrollTop <= 6) {
      shell.classList.remove('queue-toolbar-hidden');
    } else if (currentScrollTop > lastPageScrollTop + 2) {
      shell.classList.add('queue-toolbar-hidden');
    } else if (currentScrollTop < lastPageScrollTop - 2) {
      shell.classList.remove('queue-toolbar-hidden');
    }
    lastPageScrollTop = currentScrollTop;
  }, { passive: true });
  researchRail?.querySelectorAll('.research-item').forEach(item => {
    item.addEventListener('click', () => {
      researchRail.querySelectorAll('.research-item').forEach(row => row.classList.remove('inspected'));
      item.classList.add('inspected');
    });
  });

  function updateSelection() {
    cards.forEach(c => c.classList.toggle('selected', selected.has(c.dataset.id)));
    if (selectionCount) selectionCount.textContent = selected.size;
    if (selectedHeading) selectedHeading.textContent = `${selected.size} ${selected.size === 1 ? 'contratação' : 'contratações'}`;
    if (selectedList) selectedList.innerHTML = '';
    [...selected].forEach((id, index) => {
      const card = cards.find(c => c.dataset.id === id);
      if (!card) return;
      const item = document.createElement('div');
      item.className = 'selected-item';
      item.innerHTML = `<span class="selected-n">${index + 1}</span><div><b>${card.dataset.title}</b><small>Ctrl+clique para remover</small></div>`;
      selectedList?.appendChild(item);
    });
    sideRail?.classList.toggle('has-selection', selected.size >= 2);
    const selectionToolbar = document.getElementById('selectionToolbar');
    const selectedToolbarCount = document.getElementById('selectedToolbarCount');
    if (selectionToolbar) selectionToolbar.hidden = selected.size === 0;
    if (selectedToolbarCount) selectedToolbarCount.textContent = selected.size;
    if (sideRail && selected.size >= 2) activateRail('selection');
    else if (sideRail) activateRail('stats');
    if (mobileDrawer?.classList.contains('open')) refreshMobileDrawerContent();
  }

  function activateRail(name) {
    document.querySelectorAll('.rail-tab').forEach(t => t.classList.toggle('active', t.dataset.railTab === name));
    document.querySelectorAll('.rail-panel').forEach(p => p.classList.toggle('active', p.dataset.railPanel === name));
  }

  function toggleOpen(card) {
    const willOpen = !card.classList.contains('open');
    cards.forEach(c => { if (c !== card) c.classList.remove('open'); });
    card.classList.toggle('open', willOpen);
    syncSideDetailState();
    updateWideLateralGeometry();
  }

  document.getElementById('cardStyleControl').addEventListener('click', e => {
    const btn = e.target.closest('[data-card-style]');
    if (btn) setCardStyle(btn.dataset.cardStyle);
  });
  document.querySelectorAll('[data-route]').forEach(link => link.addEventListener('click', e => {
    e.preventDefault();
    const next = new URL(link.getAttribute('href'), location.href);
    next.searchParams.set('cards', currentCardStyle);
    next.searchParams.set('detail', detailPlacementPreference);
    if (viewportOverride !== null) next.searchParams.set('viewport', viewportOverride);
    location.href = next;
  }));

  document.getElementById('detailPlacementControl').addEventListener('click', e => {
    const btn = e.target.closest('[data-detail-placement]');
    if (btn) setDetailPlacement(btn.dataset.detailPlacement);
  });

  document.getElementById('viewportControl').addEventListener('click', e => {
    const btn = e.target.closest('[data-viewport]');
    if (btn) setViewportMode(btn.dataset.viewport);
  });

  statsRailSpine?.addEventListener('click', () => setRailMode(currentRailMode === 'hidden' ? 'visible' : 'hidden'));
  document.addEventListener('click', e => closeOverlayRailsFromOutsideClick(e.target));

  cards.forEach(card => {
    installPncpMenu(card);
    const summary = card.querySelector('.candidate-summary');
    let longPressTimer = null;
    let longPressTriggered = false;
    let longPressStart = null;
    const cancelLongPress = () => {
      if (longPressTimer) clearTimeout(longPressTimer);
      longPressTimer = null;
      longPressStart = null;
    };
    summary.addEventListener('pointerdown', e => {
      if (!shell.classList.contains('view-mobile-prototype') || e.target.closest('button,a,input')) return;
      longPressTriggered = false;
      longPressStart = { x: e.clientX, y: e.clientY };
      longPressTimer = setTimeout(() => {
        longPressTriggered = true;
        const id = card.dataset.id;
        selected.has(id) ? selected.delete(id) : selected.add(id);
        updateSelection();
        card.classList.remove('mobile-actions-open');
        if (navigator.vibrate) navigator.vibrate(18);
      }, 520);
    });
    summary.addEventListener('pointermove', e => {
      if (!longPressStart) return;
      if (Math.hypot(e.clientX - longPressStart.x, e.clientY - longPressStart.y) > 10) cancelLongPress();
    });
    summary.addEventListener('pointerup', cancelLongPress);
    summary.addEventListener('pointercancel', cancelLongPress);
    summary.addEventListener('pointerleave', cancelLongPress);
    summary.addEventListener('click', e => {
      if (longPressTriggered) {
        longPressTriggered = false;
        e.preventDefault();
        return;
      }
      if (e.target.closest('.candidate-card-actions')) return;
      if (e.ctrlKey || e.metaKey) {
        const id = card.dataset.id;
        selected.has(id) ? selected.delete(id) : selected.add(id);
        updateSelection();
        return;
      }
      toggleOpen(card);
    });
    card.querySelectorAll('.detail-tab').forEach(tab => {
      tab.addEventListener('click', e => {
        e.stopPropagation();
        const name = tab.dataset.tab;
        card.querySelectorAll('.detail-tab').forEach(t => t.classList.toggle('active', t === tab));
        card.querySelectorAll('.detail-panel').forEach(p => p.classList.toggle('active', p.dataset.panel === name));
      });
    });
    card.querySelectorAll('.document-row,.related-row button,.candidate-card-actions button').forEach(el => el.addEventListener('click', e => e.stopPropagation()));
    const favoriteBtn = card.querySelector('.favorite-btn');
    favoriteBtn?.addEventListener('click', () => {
      const active = favoriteBtn.classList.toggle('is-favorite');
      favoriteBtn.textContent = active ? '★ Favorito' : '☆ Favoritar';
      favoriteBtn.setAttribute('aria-label', active ? 'Remover dos favoritos' : 'Adicionar aos favoritos');
      if (shell.classList.contains('view-mobile-prototype')) card.classList.remove('mobile-actions-open');
    });
    card.querySelector('.details-btn')?.addEventListener('click', () => {
      toggleOpen(card);
      if (shell.classList.contains('view-mobile-prototype')) card.classList.remove('mobile-actions-open');
    });
    card.querySelector('.more-btn')?.addEventListener('click', () => {
      if (!shell.classList.contains('view-mobile-prototype')) return;
      cards.forEach(other => { if (other !== card) other.classList.remove('mobile-actions-open'); });
      card.classList.toggle('mobile-actions-open');
    });
    card.querySelectorAll('a[href="#"]').forEach(el => el.addEventListener('click', e => e.preventDefault()));
  });

  document.addEventListener('click', () => {
    document.querySelectorAll('.pncp-card-menu').forEach(menu => { menu.hidden = true; });
    document.querySelectorAll('.more-btn[aria-haspopup="menu"]').forEach(button => button.setAttribute('aria-expanded', 'false'));
  });

  document.querySelectorAll('.rail-tab').forEach(tab => tab.addEventListener('click', () => activateRail(tab.dataset.railTab)));
  document.getElementById('clearSelection')?.addEventListener('click', () => { selected.clear(); updateSelection(); });
  document.getElementById('collapseStats')?.addEventListener('click', () => sideRail?.classList.add('stats-is-collapsed'));
  document.getElementById('expandStats')?.addEventListener('click', () => sideRail?.classList.remove('stats-is-collapsed'));

  function openMaestro() {
    maestroPopover.classList.add('open');
    maestroPopover.setAttribute('aria-hidden', 'false');
  }
  function closeMaestro() {
    maestroPopover.classList.remove('open');
    maestroPopover.setAttribute('aria-hidden', 'true');
  }
  document.getElementById('openMaestro').addEventListener('click', openMaestro);
  document.getElementById('closeMaestro').addEventListener('click', closeMaestro);

  const params = new URLSearchParams(location.search);
  const legacyVisual = params.get('visual');
  applyBaseTheme();
  setCardStyle(params.get('cards') || (legacyVisual === 'normal' ? 'normal' : 'clean'));
  viewportOverride = params.has('viewport')
    ? (params.get('viewport') === 'mobile' ? 'mobile' : 'desktop')
    : (legacyVisual === 'mobile-prototype' ? 'mobile' : null);
  syncResponsiveViewport();
  setToolbarVariant(params.get('toolbar') || 'a');
  setDetailPlacement(params.get('detail') === 'side' ? 'side' : 'below');
  setRailMode(params.get('rail') === 'visible' ? 'visible' : 'hidden');
  updateResearchPlacement();
  // Prototype default: both contextual side panels start collapsed. Explicit
  // query params keep the alternate states easy to compare.
  if (params.get('research') !== 'visible') hideResearchRail();
  if (params.get('stats') !== 'visible') sideRail?.classList.add('stats-is-collapsed');
  const state = params.get('state');
  if (params.has('parent')) {
    const parent = cards.find(card => card.dataset.id === params.get('parent'));
    if (parent) {
      toggleOpen(parent);
      requestAnimationFrame(() => parent.querySelector('.candidate-summary').scrollIntoView({ block: 'start' }));
    }
  }
  if (state === 'normal-documents') {
    toggleOpen(cards[0]);
    cards[0].querySelector('[data-tab="documents"]').click();
    return;
  }
  if (state === 'clean-open') {
    setDetailPlacement('below');
    toggleOpen(cards[0]);
    return;
  }
  if (state === 'clean-side-open') {
    setDetailPlacement('side');
    toggleOpen(cards[0]);
    return;
  }
  if (params.get('demo') === 'multi') {
    selected.clear();
    cards.slice(0, 3).forEach(c => selected.add(c.dataset.id));
    updateSelection();
  }
  if (params.get('open') === 'first') toggleOpen(cards[0]);
})();
