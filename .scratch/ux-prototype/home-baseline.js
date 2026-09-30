(() => {
  const textarea = document.getElementById('needInput');
  const submit = document.getElementById('createWorkspaceBtn');
  const note = document.getElementById('baselineActionNote');
  const form = document.getElementById('baselineForm');

  textarea?.addEventListener('input', () => {
    submit.disabled = !textarea.value.trim();
    note.hidden = true;
  });

  document.querySelectorAll('.scope-btn').forEach((button) => {
    button.addEventListener('click', () => {
      document.querySelectorAll('.scope-btn').forEach((candidate) => {
        const active = candidate === button;
        candidate.classList.toggle('codex-pill-btn-secondary', !active);
        candidate.setAttribute('aria-pressed', String(active));
      });
    });
  });

  form?.addEventListener('submit', (event) => {
    event.preventDefault();
    note.hidden = false;
  });
})();
