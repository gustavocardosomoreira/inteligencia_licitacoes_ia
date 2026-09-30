const settings = {
  appearance: 'clean',
  detail: 'lateral',
  chat: 'drawer',
  reasoning: false,
};

document.querySelectorAll('.config-segmented').forEach((group) => {
  group.addEventListener('click', (event) => {
    const button = event.target.closest('button[data-value]');
    if (!button) return;
    const key = group.dataset.setting;
    settings[key] = button.dataset.value;
    group.querySelectorAll('button[data-value]').forEach((item) => {
      item.classList.toggle('is-selected', item === button);
    });
  });
});

const reasoningToggle = document.getElementById('reasoningToggle');
const reasoningValue = document.getElementById('reasoningValue');
reasoningToggle.addEventListener('click', () => {
  settings.reasoning = !settings.reasoning;
  reasoningToggle.classList.toggle('is-on', settings.reasoning);
  reasoningToggle.setAttribute('aria-checked', String(settings.reasoning));
  reasoningToggle.setAttribute('aria-label', `${settings.reasoning ? 'Desativar' : 'Ativar'} exibição de raciocínio`);
  reasoningValue.textContent = settings.reasoning ? 'Ativo' : 'Desativado';
});

const root = document.getElementById('settingsRoot');
const router = document.getElementById('routerView');
document.getElementById('openRouter').addEventListener('click', () => {
  root.hidden = true;
  router.hidden = false;
  window.scrollTo({ top: 0, behavior: 'instant' });
});
document.getElementById('closeRouter').addEventListener('click', () => {
  router.hidden = true;
  root.hidden = false;
  window.scrollTo({ top: 0, behavior: 'instant' });
});

const goHome = () => { window.location.href = 'home-prototype.html'; };
document.getElementById('goHome').addEventListener('click', goHome);
document.getElementById('navHome').addEventListener('click', goHome);
