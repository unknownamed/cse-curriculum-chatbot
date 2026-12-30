/* 관리자 페이지가 이 주소에서 열릴 때만 목록 아래에 링크를 보인다 */ (() => {
  const f = document.getElementById('sb-foot');
  fetch('/admin', { credentials: 'same-origin' })
    .then((r) => {
      f.hidden = !r.ok;
      return r.text();
    })
    .catch(() => {});
})();
/* 휴대폰에서는 표의 칸 이름을 칸마다 보여 준다 */ (() => {
  const mark = (t) => {
    const h = [...t.querySelectorAll('thead th')].map((x) => x.textContent.trim());
    t.querySelectorAll('tbody tr').forEach((r) =>
      [...r.children].forEach((c, i) => {
        if (h[i] && c.dataset.label !== h[i]) c.dataset.label = h[i];
      }),
    );
  };
  const all = (n) => {
    n.querySelectorAll?.('.gj-table').forEach(mark);
    const t = n.closest?.('.gj-table');
    if (t) mark(t);
  };
  all(document);
  new MutationObserver((l) =>
    l.forEach((m) =>
      m.addedNodes.forEach((n) => {
        if (n.nodeType === 1) all(n);
      }),
    ),
  ).observe(document.body, { childList: true, subtree: true });
})();
