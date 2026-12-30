/* 관리자가 다른 교육과정 자료를 추가했을 때만 보이는 교육과정 고르기. 하나뿐이면 아무것도 그리지 않는다.
   어느 교육과정으로 답할지는 서버가 대화마다 적어 둔 것으로 정한다. 여기서는 새 대화의 고르기와, 진행 중인 대화가 무엇으로 답하는지 보여 주기만 한다. */
(function () {
  let list = [],
    picked = null,
    mode = 'free',
    shown = null,
    ticket = 0;
  const has = () => !!document.querySelector('#messages .message'),
    current = () => conversations.current?.id || null;
  /* 추가 자료를 고르면 첫 화면의 제목·예시 질문도 그 자료 것으로, 기본 자료로 돌아오면 원래대로 */
  const title = document.querySelector('.welcome-title'),
    ask = document.getElementById('question'),
    chips = [...document.querySelectorAll('.starter button')],
    first = { title: title.textContent, ask: ask.placeholder, chips: chips.map((b) => [b.textContent, b.dataset.q]) };
  function face() {
    const id = mode === 'locked' ? shown : picked,
      c = list.find((x, i) => i && x.id === id),
      q = (c && c['예시']) || [];
    title.textContent = c ? c['이름'] : first.title;
    ask.placeholder = c ? '이 자료에 대해 질문하세요' : first.ask;
    chips.forEach((b, i) => {
      const [t, s] = c ? [q[i], q[i]] : first.chips[i];
      b.hidden = !t;
      b.style.display = t ? '' : 'none';
      if (t) {
        b.textContent = t;
        b.dataset.q = s;
      }
    });
    document.querySelectorAll('.starter-title').forEach((x) => (x.style.display = c && !q.length ? 'none' : ''));
  }
  function draw() {
    let box = document.getElementById('curriculum-pick');
    face();
    if (list.length < 2 && !(mode === 'locked' && shown && !list.some((c) => c.id === shown))) {
      if (box) box.remove();
      window.__curriculumId = null;
      window.__curriculumOther = false;
      window.gradChip && gradChip();
      return;
    }
    if (!box) {
      box = document.createElement('label');
      box.id = 'curriculum-pick';
      box.style.cssText = 'display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:13px;margin:0 0 6px 4px';
      box.innerHTML =
        '<span>자료</span><select aria-label="질문할 자료" style="font:inherit;font-size:14px;padding:8px 10px;border:1px solid #cfd6df;border-radius:10px;background:#fff;color:inherit;max-width:100%"></select><span class="pick-note" style="color:#5b6470"></span>';
      const shell = document.querySelector('.composer-shell');
      if (shell) shell.insertBefore(box, shell.firstChild);
      else document.body.appendChild(box); /* 질문 칸 위(넓은 화면에서는 chat-head가 숨음) */
      box.querySelector('select').addEventListener('change', (e) => {
        picked = e.target.value;
        draw();
      });
    }
    const sel = box.querySelector('select'),
      want = mode === 'locked' ? shown || list[0].id : list.some((c) => c.id === picked) ? picked : list[0].id;
    sel.replaceChildren();
    for (const c of list) {
      const o = document.createElement('option');
      o.value = c.id;
      o.textContent = c['이름'] + (c['추가 자료'] ? ' (추가 자료)' : '');
      sel.append(o);
    }
    if (!list.some((c) => c.id === want)) {
      const o = document.createElement('option');
      o.value = want;
      o.textContent = '지금은 쓰지 않는 자료';
      sel.append(o);
    }
    sel.value = want;
    sel.disabled = mode === 'locked';
    window.__curriculumId = want;
    window.__curriculumOther = want !== list[0].id;
    window.gradChip && gradChip();
    box.querySelector('.pick-note').textContent = mode === 'locked' ? '다른 자료는 새 대화에서 고를 수 있습니다' : '';
  }
  async function load(restored) {
    const mine = ++ticket,
      id = current(),
      ask = restored && has() && id;
    try {
      const r = await fetch('/api/curricula' + (ask ? '?chat=' + encodeURIComponent(id) : ''), { cache: 'no-store' });
      if (!r.ok) return;
      const j = await r.json();
      list = j.curricula || [];
      if (ask && mine === ticket && id === current())
        shown = (j.bound && j.bound.curriculum_id) || (list[0] && list[0].id) || null;
    } catch (e) {
      return;
    }
    draw();
  }
  function sync() {
    /* 첫 질문을 보내면 그 고르기 그대로 잠그고, 새 대화면 푼다 */
    const next = has() ? 'locked' : 'free';
    if (next === mode) return;
    if (next === 'locked') shown = window.__curriculumId;
    else shown = null;
    mode = next;
    draw();
  }
  const restore = window.restoreConversation,
    controls = window.updateQueryControls;
  window.restoreConversation = function (record) {
    const out = restore.apply(this, arguments);
    mode = has() ? 'locked' : 'free';
    shown = null;
    load(true);
    return out;
  };
  window.updateQueryControls = function () {
    const out = controls.apply(this, arguments);
    sync();
    return out;
  };
  mode = has() ? 'locked' : 'free';
  load(true);
  setInterval(() => load(false), 60000);
})();
