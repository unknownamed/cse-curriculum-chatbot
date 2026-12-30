(() => {
  document.querySelectorAll('.starter button').forEach((b) =>
    b.addEventListener('click', () => {
      const q = document.getElementById('question');
      if (q.disabled) return;
      q.value = b.dataset.q;
      q.dispatchEvent(new Event('input', { bubbles: true }));
      document.getElementById('form').requestSubmit();
    }),
  );
  document.querySelectorAll('button.icon-btn[aria-label]').forEach((b) => {
    if (!b.title) b.title = b.getAttribute('aria-label');
  });
})();
