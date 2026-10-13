// Secondary explanations for the local prototype, including keyboard focus.
(() => {
  const styles = document.createElement('link');
  styles.rel = 'stylesheet';
  styles.href = new URL('ux-hovers.css', document.currentScript.src).href;
  document.head.appendChild(styles);
  document.documentElement.classList.add('has-ux-hovers');
  const tooltip = document.createElement('div');
  tooltip.className = 'ux-hover-tooltip';
  tooltip.id = 'uxPrototypeTooltip';
  tooltip.setAttribute('role', 'tooltip');
  tooltip.hidden = true;
  document.body.appendChild(tooltip);
  let owner = null;
  let previousDescription = null;
  let closeTimer;
  const hints = [
    ['.details-btn', 'Abrir detalhes e arquivos desta contratação'],
    ['.favorite-btn', el => el.getAttribute('aria-label') || 'Favoritar'],
    ['.more-btn,.workspace-overflow,.config-kebab', el => el.getAttribute('aria-label') || 'Mais opções'],
    ['.rail-pin,.research-rail-spine,.stats-rail-spine', el => el.getAttribute('aria-label')],
    ['.config-mini-switch', el => el.getAttribute('aria-label')],
    ['.file-remove,.edit-item,.remove-item', el => el.getAttribute('aria-label')],
    ['.citation-link', el => 'Ver a fonte ' + el.textContent.trim()],
    ['.context-mode', 'Trocar entre Pesquisa de Preços e Benchmarking no mesmo Workspace'],
    ['.report-link', 'Consultar o relatório da pesquisa'],
    ['.search-filter', 'Filtrar os resultados desta pesquisa']
  ];
  function hide() {
    clearTimeout(closeTimer);
    tooltip.hidden = true;
    if (owner) {
      if (previousDescription === null) owner.removeAttribute('aria-describedby');
      else owner.setAttribute('aria-describedby', previousDescription);
    }
    owner = null;
  }
  function show(target) {
    if (!target || target.disabled) return;
    const card = target.querySelector('.research-hover-card');
    const hint = hints.find(([selector]) => target.matches(selector));
    const copy = hint ? (typeof hint[1] === 'function' ? hint[1](target) : hint[1]) : target.getAttribute('title');
    if (!card && !copy) return;
    hide();
    owner = target;
    previousDescription = target.getAttribute('aria-describedby');
    target.setAttribute('aria-describedby', [previousDescription, tooltip.id].filter(Boolean).join(' '));
    tooltip.replaceChildren();
    tooltip.classList.toggle('ux-research-tooltip', Boolean(card));
    if (card) [...card.children].forEach(child => tooltip.appendChild(child.cloneNode(true)));
    else tooltip.textContent = copy;
    tooltip.hidden = false;
    const rect = target.getBoundingClientRect();
    const box = tooltip.getBoundingClientRect();
    let left = card ? rect.right + 8 : rect.left;
    let top = card ? rect.top : rect.bottom + 6;
    if (left + box.width > innerWidth - 8) left = rect.left - box.width - 8;
    if (top + box.height > innerHeight - 8) top = rect.top - box.height - 6;
    tooltip.style.left = Math.max(8, left) + 'px';
    tooltip.style.top = Math.max(8, top) + 'px';
  }
  const trigger = target => target.closest?.('button,a[title],input[title],textarea[title],summary[title]');
  document.addEventListener('pointerover', event => {
    if (event.pointerType === 'touch') return;
    if (tooltip.contains(event.target)) { clearTimeout(closeTimer); return; }
    const target = trigger(event.target);
    if (target && target !== owner) show(target);
  });
  document.addEventListener('pointerout', event => {
    if (owner && !owner.contains(event.relatedTarget) && !tooltip.contains(event.relatedTarget)) closeTimer = setTimeout(hide, 180);
  });
  document.addEventListener('focusin', event => show(trigger(event.target)));
  document.addEventListener('focusout', hide);
  document.addEventListener('keydown', event => { if (event.key === 'Escape') hide(); });
  document.addEventListener('scroll', hide, true);
  window.addEventListener('resize', hide);
})();
