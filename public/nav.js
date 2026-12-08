// Sidebar "Tools" dropdown: switch between the Image AI and Chat AI pages,
// carrying the API key and language over.
(function () {
  const select = document.getElementById('tool-switch');
  if (!select) return;
  select.addEventListener('change', () => {
    const current = new URLSearchParams(location.search);
    const next = new URLSearchParams();
    for (const k of ['key', 'lang']) if (current.get(k)) next.set(k, current.get(k));
    location.href = `${select.value}?${next}`;
  });
})();
