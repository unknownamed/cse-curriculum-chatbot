/* (메인) 답 아래 지식그래프 근거 — 작성 모델이 실제로 받은 근거 항목(노드)과 관계(엣지)만 흰 바탕·검정 선으로 그린다.
   사용자 "노드 엣지만 보여줘 … 최대한 깔끔하게 흰색 검정": 제목 줄·범례·점 바탕·색 막대·종류 글자 없음.
   입력: payload.answer_generation.fact_note 의 '근거'(항목·값·원문·출처…)와 '관계'([앞, 관계, 뒤]).
   외부 라이브러리 없음. 화살표 방향대로 단을 나눈 배치(같은 근거 → 같은 그림). 노드를 누르면 그 항목의 원문 값·출처만 아래에 보임. */
(function () {
  const SVG = 'http://www.w3.org/2000/svg';
  function h(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (k === 'class') n.className = v;
      else if (k === 'text') n.textContent = v;
      else n.setAttribute(k, v);
    }
    kids.flat().forEach((c) => c != null && n.append(c));
    return n;
  }
  function s(tag, attrs) {
    const n = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs || {})) n.setAttribute(k, v);
    return n;
  }
  function shortRel(r) {
    return (
      String(r || '')
        .replace(/\(.*?\)/g, '')
        .trim() || String(r || '')
    );
  }
  function textOf(v) {
    if (v == null) return '';
    if (typeof v !== 'object') return String(v);
    if (Array.isArray(v)) return v.map(textOf).filter(Boolean).join(', ');
    return Object.entries(v)
      .map(([k, x]) => `${k} ${textOf(x)}`)
      .join(' · ');
  }
  function measure(label, size) {
    let w = 0;
    for (const ch of label) w += /[\u0000-ÿ]/.test(ch) ? 0.56 : 1;
    return w * (size || 12.5);
  }
  function clip(label, max) {
    if (measure(label) <= max) return label;
    let out = '';
    for (const ch of label) {
      if (measure(out + ch + '…') > max) break;
      out += ch;
    }
    return out + '…';
  }

  function build(fact) {
    const items = Array.isArray(fact?.['근거']) ? fact['근거'] : [],
      rels = Array.isArray(fact?.['관계']) ? fact['관계'] : [];
    const nodes = [],
      byName = new Map();
    const add = (name, item) => {
      if (byName.has(name)) return byName.get(name);
      const label = clip(String(name), 176);
      const n = {
        id: nodes.length,
        name: String(name),
        label,
        picked: item?.['조회 경로'] === '질문에서 선택',
        ghost: !item,
        item,
        w: Math.max(56, measure(label) + 26),
        h: 32,
      };
      nodes.push(n);
      byName.set(name, n);
      return n;
    };
    items.forEach((it) => add(it['항목'], it));
    const edges = [],
      seen = new Set();
    rels.forEach((r) => {
      if (!Array.isArray(r) || r.length < 3) return;
      const a = add(
          r[0],
          items.find((i) => i['항목'] === r[0]),
        ),
        b = add(
          r[2],
          items.find((i) => i['항목'] === r[2]),
        );
      const key = a.id + '|' + b.id + '|' + r[1];
      if (a === b || seen.has(key)) return;
      seen.add(key);
      edges.push({ a, b, rel: String(r[1]), label: shortRel(r[1]) });
    });
    return { nodes, edges };
  }

  /* 단 나눔 배치: 화살표 방향대로 단(왼→오, 좁은 화면은 위→아래), 단 안 순서는 이웃 평균(엇갈림 줄이기), 연결 없는 항목은 맨 아래 줄. */
  function layout(g, availW) {
    const n = g.nodes.length;
    if (!n) return;
    const GAPX = 70,
      GAPY = 12,
      ROWGAP = 54,
      COMPGAP = 30;
    const out = new Map(g.nodes.map((v) => [v, []])),
      inn = new Map(g.nodes.map((v) => [v, []]));
    g.edges.forEach((e) => {
      out.get(e.a).push(e.b);
      inn.get(e.b).push(e.a);
    });
    const nb = (v) => out.get(v).concat(inn.get(v));
    const seen = new Set(),
      comps = [];
    g.nodes.forEach((v) => {
      if (seen.has(v)) return;
      const list = [],
        st = [v];
      seen.add(v);
      while (st.length) {
        const x = st.pop();
        list.push(x);
        nb(x).forEach((y) => {
          if (!seen.has(y)) {
            seen.add(y);
            st.push(y);
          }
        });
      }
      comps.push(list);
    });
    const isolated = comps.filter((c) => c.length === 1).map((c) => c[0]),
      groups = comps.filter((c) => c.length > 1).sort((a, b) => b.length - a.length);
    // 고리 끊기(DFS 역방향 간선 뒤집기) → 단 = 가장 긴 경로
    const succ = new Map(g.nodes.map((v) => [v, new Set()])),
      pred = new Map(g.nodes.map((v) => [v, new Set()])),
      state = new Map();
    const link = (a, b) => {
      succ.get(a).add(b);
      pred.get(b).add(a);
    };
    const dfs = (v) => {
      state.set(v, 1);
      for (const w of out.get(v)) {
        if (!state.has(w)) {
          link(v, w);
          dfs(w);
        } else if (state.get(w) === 1) link(w, v);
        else link(v, w);
      }
      state.set(v, 2);
    };
    g.nodes
      .filter((v) => !inn.get(v).length)
      .concat(g.nodes)
      .forEach((v) => {
        if (!state.has(v)) dfs(v);
      });
    const L = new Map();
    const lev = (v) => {
      if (L.has(v)) return L.get(v);
      L.set(v, 0);
      let m = 0;
      pred.get(v).forEach((u) => {
        m = Math.max(m, lev(u) + 1);
      });
      L.set(v, m);
      return m;
    };
    g.nodes.forEach(lev);
    g.nodes.forEach((v) => {
      if (!pred.get(v).size && succ.get(v).size) L.set(v, Math.min(...[...succ.get(v)].map((w) => L.get(w))) - 1);
    });
    const place = (list, orient) => {
      const minL = Math.min(...list.map((v) => L.get(v)));
      const layers = [];
      list.forEach((v) => {
        const k = L.get(v) - minL;
        (layers[k] = layers[k] || []).push(v);
      });
      const LS = layers.filter(Boolean),
        pos = new Map(),
        at = new Map();
      LS.forEach((l, i) =>
        l.forEach((v, j) => {
          at.set(v, i);
          pos.set(v, j / (l.length || 1));
        }),
      );
      for (let it = 0; it < 8; it++) {
        (it % 2 ? [...LS].reverse() : LS).forEach((l) => {
          l.forEach((v) => {
            const ns = nb(v).filter((x) => at.get(x) !== at.get(v));
            v._bc = ns.length ? ns.reduce((s, x) => s + pos.get(x), 0) / ns.length : pos.get(v);
          });
          l.sort((a, b) => a._bc - b._bc || a.id - b.id);
          l.forEach((v, j) => pos.set(v, j / l.length));
        });
      }
      if (orient === 'LR') {
        let x = 0;
        LS.forEach((l) => {
          const cw = Math.max(...l.map((v) => v.w));
          l.forEach((v) => (v.x = x + cw / 2));
          x += cw + GAPX;
        });
        LS.forEach((l) => {
          let y = 0;
          l.forEach((v) => {
            v.y = y + v.h / 2;
            y += v.h + GAPY;
          });
          l.forEach((v) => (v.y -= y / 2));
        });
        for (let it = 0; it < 10; it++) {
          (it % 2 ? [...LS].reverse() : LS).forEach((l) => {
            const des = l.map((v) => {
              const ns = nb(v).filter((x) => at.get(x) !== at.get(v));
              return ns.length ? ns.reduce((s, x) => s + x.y, 0) / ns.length : v.y;
            });
            const ys = [];
            l.forEach((v, i) => {
              ys.push(i ? Math.max(des[i], ys[i - 1] + (l[i - 1].h + v.h) / 2 + GAPY) : des[i]);
            });
            const sh = des.reduce((s, d, i) => s + d - ys[i], 0) / l.length;
            l.forEach((v, i) => (v.y = ys[i] + sh));
          });
        }
      } else {
        let y = 0;
        LS.forEach((l) => {
          let lines = [[]],
            w = 0;
          l.forEach((v) => {
            if (w && w + v.w > availW) {
              lines.push([]);
              w = 0;
            }
            lines[lines.length - 1].push(v);
            w += v.w + 16;
          });
          lines.forEach((line) => {
            const tw = line.reduce((s, v) => s + v.w, 0) + 16 * (line.length - 1);
            let x = -tw / 2;
            line.forEach((v) => {
              v.x = x + v.w / 2;
              v.y = y + v.h / 2;
              x += v.w + 16;
            });
            y += 32 + 18;
          });
          y += ROWGAP - 18;
        });
      }
    };
    const box = (list) => {
      const xs = list.flatMap((v) => [v.x - v.w / 2, v.x + v.w / 2]),
        ys = list.flatMap((v) => [v.y - v.h / 2, v.y + v.h / 2]);
      return { x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys) };
    };
    let orient = 'LR';
    groups.forEach((c) => place(c, 'LR'));
    if (
      groups.some((c) => {
        const b = box(c);
        return (b.x1 - b.x0) * 0.82 > availW;
      }) &&
      availW < 760
    ) {
      orient = 'TB';
      groups.forEach((c) => place(c, 'TB'));
    }
    g.orient = orient;
    // 묶음을 위에서 아래로 쌓고, 연결 없는 항목은 맨 아래 줄(폭에 맞춰 줄바꿈)
    let top = 0,
      maxW = availW;
    groups.forEach((c) => {
      const b = box(c);
      maxW = Math.max(maxW, b.x1 - b.x0);
    });
    groups.forEach((c) => {
      const b = box(c);
      c.forEach((v) => {
        v.x -= b.x0 + (b.x1 - b.x0) / 2;
        v.y += top - b.y0;
      });
      top += b.y1 - b.y0 + COMPGAP;
    });
    let line = [],
      w = 0;
    const flush = () => {
      const tw = line.reduce((s, v) => s + v.w, 0) + 14 * (line.length - 1);
      let x = -tw / 2;
      line.forEach((v) => {
        v.x = x + v.w / 2;
        v.y = top + v.h / 2;
        x += v.w + 14;
      });
      top += 32 + 12;
      line = [];
      w = 0;
    };
    isolated.forEach((v) => {
      if (w && w + v.w > maxW * 0.95) flush();
      line.push(v);
      w += v.w + 14;
    });
    if (line.length) flush();
  }

  function render(card, g, onPick) {
    const wrap = h('div', { class: 'kg-canvas' });
    const svg = s('svg', {
      class: 'kg-svg',
      role: 'img',
      'aria-label': `지식그래프 근거: 항목 ${g.nodes.length}개, 관계 ${g.edges.length}개`,
    });
    wrap.append(svg);
    const mid = 'kg-arrow-' + Math.random().toString(36).slice(2);
    const defs = s('defs');
    const mk = s('marker', {
      id: mid,
      viewBox: '0 0 10 10',
      refX: '9',
      refY: '5',
      markerWidth: '6',
      markerHeight: '6',
      orient: 'auto-start-reverse',
    });
    mk.append(s('path', { d: 'M0,1.5 L9,5 L0,8.5 z', class: 'kg-arrowhead' }));
    defs.append(mk);
    svg.append(defs);
    const view = s('g');
    svg.append(view);
    const eLayer = s('g'),
      nLayer = s('g');
    view.append(eLayer, nLayer);
    const edgeEls = g.edges.map((e) => {
      const grp = s('g', { class: 'kg-edge' });
      const p = s('path', { class: 'kg-edge-line', 'marker-end': `url(#${mid})` });
      const t = s('text', { class: 'kg-edge-label', 'text-anchor': 'middle' });
      t.textContent = e.label;
      const bg = s('rect', { class: 'kg-edge-label-bg', rx: '3' });
      const title = s('title');
      title.textContent = `${e.a.name} — ${e.rel} → ${e.b.name}`;
      grp.append(title, p, bg, t);
      eLayer.append(grp);
      return { e, grp, p, t, bg };
    });
    const nodeEls = g.nodes.map((v) => {
      const grp = s('g', {
        class: `kg-node${v.picked ? ' kg-picked' : ''}${v.ghost ? ' kg-ghost' : ''}`,
        tabindex: '0',
        role: 'button',
        'aria-label': v.name,
      });
      const r = s('rect', { x: -v.w / 2, y: -v.h / 2, width: v.w, height: v.h, rx: '7', class: 'kg-node-box' });
      const t = s('text', { x: 0, y: 4.5, 'text-anchor': 'middle', class: 'kg-node-label' });
      t.textContent = v.label;
      const title = s('title');
      title.textContent = v.name;
      grp.append(title, r, t);
      nLayer.append(grp);
      return { v, grp };
    });
    // 같은 곳으로 모이는(또는 같은 곳에서 나가는) 같은 이름의 관계가 셋 이상이면 이름은 가운데 하나에만
    const grp = new Map();
    g.edges.forEach((e) => {
      for (const k of ['b' + e.b.id + '|' + e.label, 'a' + e.a.id + '|' + e.label]) {
        if (!grp.has(k)) grp.set(k, []);
        grp.get(k).push(e);
      }
    });
    g.edges.forEach((e) => (e.show = true));
    grp.forEach((list) => {
      if (list.length < 3) return;
      const sorted = [...list].sort((x, y) => x.a.y + x.b.y - (y.a.y + y.b.y) || x.a.x + x.b.x - (y.a.x + y.b.x));
      sorted.forEach((e, i) => {
        if (i !== Math.floor((sorted.length - 1) / 2)) e.show = false;
      });
    });
    function ends(e) {
      const a = e.a,
        b = e.b,
        lr = g.orient !== 'TB';
      if (lr && Math.abs(b.x - a.x) > (a.w + b.w) / 2) {
        const r = b.x > a.x ? 1 : -1;
        return [a.x + (r * a.w) / 2, a.y, b.x - (r * b.w) / 2, b.y, 'h'];
      }
      if (!lr && Math.abs(b.y - a.y) > (a.h + b.h) / 2) {
        const d = b.y > a.y ? 1 : -1;
        return [a.x, a.y + (d * a.h) / 2, b.x, b.y - (d * b.h) / 2, 'v'];
      }
      if (Math.abs(b.y - a.y) >= Math.abs(b.x - a.x)) {
        const d = b.y > a.y ? 1 : -1;
        return [a.x, a.y + (d * a.h) / 2, b.x, b.y - (d * b.h) / 2, 'v'];
      }
      const r = b.x > a.x ? 1 : -1;
      return [a.x + (r * a.w) / 2, a.y, b.x - (r * b.w) / 2, b.y, 'h'];
    }
    function draw() {
      edgeEls.forEach(({ e, p, t, bg }) => {
        const [sx, sy, ex, ey, m] = ends(e);
        const d =
          m === 'h'
            ? `M${sx},${sy} C${(sx + ex) / 2},${sy} ${(sx + ex) / 2},${ey} ${ex},${ey}`
            : `M${sx},${sy} C${sx},${(sy + ey) / 2} ${ex},${(sy + ey) / 2} ${ex},${ey}`;
        p.setAttribute('d', d);
        const lx = (sx + ex) / 2,
          ly = (sy + ey) / 2;
        t.style.display = bg.style.display = e.show ? '' : 'none';
        t.setAttribute('x', lx);
        t.setAttribute('y', ly + 3.5);
        const w = measure(e.label, 10.5) + 8;
        bg.setAttribute('x', lx - w / 2);
        bg.setAttribute('y', ly - 7);
        bg.setAttribute('width', w);
        bg.setAttribute('height', 14);
      });
      nodeEls.forEach(({ v, grp }) => grp.setAttribute('transform', `translate(${v.x},${v.y})`));
    }
    function fit() {
      if (!g.nodes.length) return;
      const xs = g.nodes.flatMap((v) => [v.x - v.w / 2, v.x + v.w / 2]),
        ys = g.nodes.flatMap((v) => [v.y - v.h / 2, v.y + v.h / 2]);
      const pad = 14;
      const box = {
        x: Math.min(...xs) - pad,
        y: Math.min(...ys) - pad,
        w: Math.max(...xs) - Math.min(...xs) + 2 * pad,
        h: Math.max(...ys) - Math.min(...ys) + 2 * pad,
      };
      const cw = (wrap.clientWidth || card.clientWidth || 680) - 2,
        scale = Math.min(1, Math.max(0.82, cw / box.w));
      svg.setAttribute('viewBox', `${box.x} ${box.y} ${box.w} ${box.h}`);
      svg.style.width = box.w * scale + 'px';
      svg.style.height = box.h * scale + 'px';
    }
    draw();
    const nb = new Map(g.nodes.map((v) => [v, new Set([v])]));
    g.edges.forEach((e) => {
      nb.get(e.a).add(e.b);
      nb.get(e.b).add(e.a);
    });
    const focus = (v) => {
      nodeEls.forEach(({ v: x, grp }) => grp.classList.toggle('kg-dim', !!v && !nb.get(v).has(x)));
      edgeEls.forEach(({ e, grp }) => grp.classList.toggle('kg-dim', !!v && e.a !== v && e.b !== v));
    };
    let selected = null;
    const pick = (v) => {
      selected = selected === v ? null : v;
      nodeEls.forEach((x) => x.grp.classList.toggle('kg-selected', x.v === selected));
      focus(selected);
      onPick(selected);
    };
    nodeEls.forEach(({ v, grp }) => {
      grp.addEventListener('mouseenter', () => focus(v));
      grp.addEventListener('mouseleave', () => focus(selected));
      grp.addEventListener('click', () => pick(v));
      grp.addEventListener('keydown', (ev) => {
        if (ev.key === 'Enter' || ev.key === ' ') {
          ev.preventDefault();
          pick(v);
        }
      });
    });
    return { wrap, fit };
  }

  function sources(list, linkFor) {
    const box = h('div', { class: 'kg-sources' });
    (list || []).forEach((src) => {
      const m = /^PDF\s*(\d+)\s*(?:~\s*\d+\s*)?쪽/.exec(String(src).trim());
      box.append(
        m
          ? h('a', { href: linkFor(Number(m[1])), target: '_blank', rel: 'noopener', text: String(src) })
          : h('span', { text: String(src) }),
      );
    });
    return box;
  }

  function detail(panel, v, linkFor) {
    panel.replaceChildren();
    panel.hidden = !v;
    if (!v) return;
    const it = v.item;
    panel.append(h('div', { class: 'kg-detail-title', text: v.name }));
    if (!it) return;
    const rows = [],
      vals = it['값'];
    if (vals && typeof vals === 'object' && !Array.isArray(vals))
      Object.entries(vals).forEach(([k, x]) => rows.push([k, textOf(x)]));
    else if (vals != null) rows.push(['값', textOf(vals)]);
    for (const k of ['과목', '행', '값 행', '범위']) if (it[k] != null) rows.push([k, textOf(it[k])]);
    (it['원문이 정한 것'] || []).forEach((x) => panel.append(h('p', { class: 'kg-fact', text: textOf(x) })));
    if (rows.length) {
      const dl = h('dl', { class: 'kg-kv' });
      rows.slice(0, 14).forEach(([k, x]) => dl.append(h('dt', { text: k }), h('dd', { text: x })));
      panel.append(dl);
    }
    if (it['원문']) panel.append(h('blockquote', { class: 'kg-quote', text: textOf(it['원문']) }));
    (it['원문이 정하지 않은 것'] || []).forEach((x) =>
      panel.append(h('p', { class: 'kg-fact kg-open', text: '정하지 않음: ' + textOf(x) })),
    );
    if ((it['출처'] || []).length) panel.append(sources(it['출처'], linkFor));
  }

  /* 답 아래에 바로 붙이는 진입점. linkFor(page) → PDF 쪽 링크 주소. */
  window.kgEvidenceCard = function (host, payload, opts) {
    const g = build(payload?.answer_generation?.fact_note);
    if (!g.nodes.length) return null;
    const linkFor = (opts && opts.linkFor) || ((p) => `/curriculum.pdf#page=${p}`);
    const card = h('section', { class: 'kg-card', 'aria-label': '답의 근거가 된 지식그래프' });
    host.append(card);
    layout(g, Math.max(260, (host.clientWidth || 680) - 4));
    const panel = h('div', { class: 'kg-detail', hidden: '' });
    const view = render(card, g, (v) => detail(panel, v, linkFor));
    const legend = h('div', { class: 'kg-legend' });
    if (g.nodes.some((v) => v.picked)) {
      const a = h('span');
      a.append(h('i', { class: 'p' }), document.createTextNode('질문에서 찾은 항목'));
      legend.append(a);
    }
    const b2 = h('span');
    b2.append(h('i'), document.createTextNode('함께 확인한 관련 항목'));
    legend.append(b2, h('span', {}, '누르면 원문과 쪽수가 나와요'));
    card.append(view.wrap, legend, panel);
    requestAnimationFrame(view.fit);
    return card;
  };
  window.kgEvidenceCard._build = build;
})();
