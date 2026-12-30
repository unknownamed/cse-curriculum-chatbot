/* 화면 — 이수 내역 넣기(붙여넣기·PDF) → 인식 결과 확인·고치기 → 판정 표 → 이 대화에 적용(대화 상태 student_state).
   판정은 서버 /api/grad/judge(프로그램, 모델 없음). 설명 문장은 적용 뒤 보내는 질문에 작성 모델이 쓴다. 이 파일은 index.html 끝에 넣는다. */
(() => {
  const $ = (id) => document.getElementById(id);
  const panel = $('grad-panel');
  let parsed = null,
    judged = null,
    jolup = null,
    as26 = false;
  const RESULT_CLASS = { 충족: 'ok', 부족: 'no', '확인하지 못함': 'unk' };
  function msg(id, text, kind) {
    const box = $(id);
    box.textContent = text || '';
    box.className = 'gj-msg' + (kind ? ' ' + kind : '');
    if (kind === 'err') box.scrollIntoView({ block: 'center' });
  }
  function step(n) {
    [1, 2, 3].forEach((i) => {
      $('gj-step' + i).hidden = i !== n;
      document.querySelectorAll('.gj-bar li')[i - 1].className = i < n ? 'done' : i === n ? 'on' : '';
    });
    panel.querySelector('.panel-body').scrollTop = 0;
  }
  async function api(path, body) {
    const r = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw Object.assign(Error(j.message || j.error || 'HTTP ' + r.status), { payload: j });
    return j;
  }
  function fileB64(file) {
    return new Promise((ok, bad) => {
      const fr = new FileReader();
      fr.onload = () => ok(String(fr.result).split(',')[1]);
      fr.onerror = bad;
      fr.readAsDataURL(file);
    });
  }
  let pdfFile = null,
    last = null; // 마지막에 넣은 것(PDF 또는 글)을 읽는다 — 앞서 넣은 글이 남아 새 PDF를 가리지 않게
  function setLast(v) {
    last = v;
    $('gj-source').textContent =
      v === 'pdf' && pdfFile ? `읽을 것: ${pdfFile.name}` : v === 'text' ? '읽을 것: 붙여 넣은 글' : '';
  }
  function setFile(f) {
    pdfFile = f || null;
    setLast(f ? 'pdf' : $('gj-text').value.trim() ? 'text' : null);
    $('gj-drop-name').textContent = f ? `${f.name} · ${(f.size / 1024).toFixed(0)}KB` : '';
    $('gj-drop').classList.toggle('has', !!f);
  }
  // 파일이 둘 이상이면 어느 것도 받지 않고 멈춘다(첫 파일만 고르거나 합쳐 읽지 않음 — 같은 과목이 두 번 세어지거나 다른 학생 것이 섞임)
  function setFiles(list) {
    const files = [...(list || [])];
    if (files.length > 1) {
      setFile(null);
      $('gj-file').value = '';
      return msg(
        'gj-msg1',
        `파일이 ${files.length}개입니다. 와글 '전체 성적 열람'은 모든 학기가 한 파일에 나옵니다. 그 PDF 하나만 넣어 주세요.`,
        'err',
      );
    }
    if (files[0] && !(files[0].type === 'application/pdf' || /\.pdf$/i.test(files[0].name))) {
      setFile(null);
      $('gj-file').value = '';
      return msg('gj-msg1', 'PDF 파일만 넣을 수 있습니다. 와글에서 만든 성적표 PDF를 골라 주세요.', 'err');
    }
    msg('gj-msg1', '');
    setFile(files[0] || null);
    $('gj-file').value = '';
    if (pdfFile) readSheet();
  }
  $('gj-file').addEventListener('change', (e) => setFiles(e.target.files));
  ['dragenter', 'dragover'].forEach((t) =>
    $('gj-drop').addEventListener(t, (e) => {
      e.preventDefault();
      $('gj-drop').classList.add('over');
    }),
  );
  ['dragleave', 'drop'].forEach((t) =>
    $('gj-drop').addEventListener(t, (e) => {
      e.preventDefault();
      $('gj-drop').classList.remove('over');
    }),
  );
  $('gj-drop').addEventListener('drop', (e) => {
    if (e.dataTransfer.files.length) setFiles(e.dataTransfer.files);
  });
  $('gj-text').addEventListener('input', () => setLast($('gj-text').value.trim() ? 'text' : pdfFile ? 'pdf' : null));
  let reading = 0;
  async function readSheet() {
    const mine = ++reading; // 읽는 동안 다른 파일을 고르면 나중 것만 쓴다
    const text = $('gj-text').value; // 줄 끝의 빈칸(성적이 비어 있는 과목)도 그대로 보낸다
    const usePdf = !!pdfFile && last !== 'text';
    if (!usePdf && !text.trim()) return msg('gj-msg1', 'PDF 파일을 골라 주세요.', 'err');
    if (usePdf && pdfFile.size > 10 * 1024 * 1024) return msg('gj-msg1', 'PDF가 10MB를 넘습니다.', 'err');
    msg('gj-msg1', '읽는 중입니다…');
    try {
      const body = usePdf ? { pdf_base64: await fileB64(pdfFile) } : { text };
      if ($('gj-jolup').value.trim()) body.jolup_text = $('gj-jolup').value.trim();
      const res = await api('/api/grad/parse', body);
      if (mine !== reading || !panel.open) return;
      const T = res.transcript,
        W = T.wagle_summary || {},
        isSheet =
          T.courses.length &&
          (T.department ||
            T.admission_year ||
            W['총취득학점'] != null ||
            Object.keys(W['이수구분별 취득학점'] || {}).length);
      if (res.problem_text || !isSheet) {
        // 읽지 못한 PDF·글: 원인 한 줄 + 같은 해결 안내, PDF였으면 붙여넣기 칸을 펼침
        const why =
          {
            PRINTER_OUTLINED:
              "이 PDF는 'Microsoft Print to PDF'로 저장되어 글자가 그림으로 바뀌어 있어 읽을 수 없습니다.",
            NO_TEXT: '이 PDF에는 읽을 수 있는 글자가 없습니다(사진·스캔·그림으로 저장된 PDF).',
          }[res.transcript.pdf_problem] ||
          (res.problem_text ? res.problem_text : '와글 전체성적열람 성적표가 아닌 PDF라 받지 않았습니다.');
        if (res.transcript.input_problem) return msg('gj-msg1', res.problem_text.replace('넣은 글', '넣은 PDF'), 'err'); // 성적표가 둘 이상 — 다른 방법 안내 없이 그 뜻만

        return msg(
          'gj-msg1',
          why + " PC 크롬에서 와글 '출력(본문)' → 대상 'PDF로 저장'으로 다시 만들어 주세요.",
          'err',
        );
      }
      parsed = res.transcript;
      jolup = res.jolup || null;
      as26 = false;
      msg('gj-msg1', '');
      renderParsed(res);
      step(2);
    } catch (e) {
      if (mine === reading) msg('gj-msg1', '읽지 못했습니다: ' + e.message, 'err');
    }
  }
  const COLS = [
    ['년도', 4],
    ['학기', 4],
    ['이수구분', 14],
    ['학수번호', 8],
    ['과목명', 18],
    ['학점', 3],
    ['성적', 3],
  ];
  function renderParsed(res) {
    drawSum(res);
    const t = res.transcript,
      body = $('gj-rows');
    body.replaceChildren();
    t.courses.forEach((row, i) => body.append(courseRow(row, i)));
    const said = t['학생이 적은 칸'] || [],
      need = !t.department || !t.admission_year || said.length;
    $('gj-who').hidden = !need;
    if (need) {
      $('gj-who-dept').value = t.department || '';
      $('gj-who-year').value = t.admission_year || '';
      $('gj-who-dept').disabled = !!t.department && !said.includes('학과');
      $('gj-who-year').disabled = !!t.admission_year && !said.includes('입학연도');
    }
  }
  // 표를 고칠 때마다 서버가 다시 견준 결과로 요약과 알림을 새로 그린다
  function drawSum(res) {
    const t = res.transcript,
      c = res.check || {};
    const sum = $('gj-read-sum');
    sum.replaceChildren();
    const chip = (label, value, kind) => {
      const s = document.createElement('span');
      s.className = 'gj-chip' + (kind ? ' ' + kind : '');
      s.append(Object.assign(document.createElement('b'), { textContent: label }), ' ' + value);
      sum.append(s);
    };
    chip('학과', t.department || '확인하지 못함', t.department ? '' : 'warn');
    chip('입학연도', t.admission_year ? t.admission_year + '학번' : '확인하지 못함', t.admission_year ? '' : 'warn');
    chip('과목', t.courses.length + '개');
    if (c['와글 총취득학점'] != null)
      chip(
        '와글 요약과 대조',
        c['이수구분별 일치'] && c['와글 총취득학점'] === c['읽은 표 합'] ? '일치' : '다름 — 아래 표를 확인해 주세요',
        c['이수구분별 일치'] && c['와글 총취득학점'] === c['읽은 표 합'] ? 'ok' : 'warn',
      );
    else if (Object.keys((t.wagle_summary || {})['이수구분별 취득학점'] || {}).length)
      chip(
        '와글 요약과 대조',
        c['이수구분별 일치'] ? '이수구분별 학점만 일치(총취득학점 줄 없음)' : '다름 — 아래 표를 확인해 주세요',
        c['이수구분별 일치'] ? 'ok' : 'warn',
      ); // 합계가 일부만 있거나 없는 글
    else chip('와글 요약과 대조', '합계 없음', 'warn');
    if (t.missed_lines) chip('읽지 못한 줄', t.missed_lines + '줄', 'warn'); // 서버가 주는 값은 줄 수(숫자)
    const notes = $('gj-notes');
    notes.replaceChildren();
    (res.notices || []).forEach((n) =>
      notes.append(
        Object.assign(document.createElement('li'), {
          textContent: n['글'],
          className: n['종류'] === '확인' ? 'warn' : '',
        }),
      ),
    );
    notes.hidden = !notes.children.length;
    $('gj-count').textContent = `${t.courses.length}과목`;
    // 와글 합계와 다르거나 견줄 합계가 없으면(덜 복사한 글) 확인 표시를 해야 판정한다
    const total = c['와글 총취득학점'],
      gap = total != null && !(c['이수구분별 일치'] && total === c['읽은 표 합']),
      none = total == null;
    const why = gap
      ? `와글에 적힌 총취득학점은 ${total}학점인데 읽은 과목의 합은 ${c['읽은 표 합']}학점입니다. 빠진 과목을 '과목 추가'로 넣거나 PDF를 다시 만들어 주세요.`
      : none
        ? 'PDF에 와글의 총취득학점이 없어 과목이 다 들어왔는지 견줄 수 없습니다. 전체성적열람의 출력(본문)으로 PDF를 다시 만드는 것이 가장 정확합니다.'
        : '';
    if ($('gj-short-why').textContent !== why) {
      $('gj-short-why').textContent = why;
      $('gj-short-ok').checked = false;
    }
    $('gj-short-box').hidden = !why;
    $('gj-judge').disabled = !!why && !$('gj-short-ok').checked;
  }
  $('gj-short-ok').addEventListener('change', () => {
    $('gj-judge').disabled = !$('gj-short-ok').checked;
  });
  let recheckTimer = null,
    recheckNo = 0;
  function recheck() {
    clearTimeout(recheckTimer);
    const no = ++recheckNo;
    recheckTimer = setTimeout(async () => {
      if (!parsed) return;
      try {
        const r = await api('/api/grad/judge', { transcript: parsed, jolup });
        if (no === recheckNo && parsed)
          drawSum({ transcript: parsed, check: r.judgment['읽기 확인'], notices: r.notices });
      } catch {}
    }, 500);
  }
  function whoChanged() {
    if (!parsed) return;
    const d = $('gj-who-dept'),
      y = $('gj-who-year'),
      said = new Set(parsed['학생이 적은 칸'] || []);
    if (!d.disabled) {
      parsed.department = d.value || null;
      d.value ? said.add('학과') : said.delete('학과');
    }
    if (!y.disabled) {
      const v = /^(19|20)\d\d$/.test(y.value.trim()) ? Number(y.value.trim()) : null;
      parsed.admission_year = v;
      v ? said.add('입학연도') : said.delete('입학연도');
    }
    parsed['학생이 적은 칸'] = [...said];
    recheck();
  }
  $('gj-who-dept').addEventListener('change', whoChanged);
  $('gj-who-year').addEventListener('input', whoChanged);
  function courseRow(row) {
    const tr = document.createElement('tr');
    COLS.forEach(([k, size]) => {
      const td = document.createElement('td');
      const inp = document.createElement('input');
      inp.value = row[k] ?? '';
      inp.size = size;
      inp.setAttribute('aria-label', k);
      inp.dataset.k = k;
      if (k === '학점' || k === '년도') inp.inputMode = 'numeric';
      inp.addEventListener('input', () => {
        row[k] = k === '학점' || k === '년도' ? (inp.value === '' ? null : Number(inp.value)) : inp.value;
        tr.classList.add('edited');
        recheck();
      });
      td.append(inp);
      tr.append(td);
    });
    const td = document.createElement('td');
    const del = document.createElement('button');
    del.type = 'button';
    del.className = 'gj-x';
    del.textContent = '삭제';
    del.setAttribute('aria-label', `${row['과목명'] || '과목'} 삭제`);
    del.addEventListener('click', () => {
      parsed.courses.splice(parsed.courses.indexOf(row), 1);
      tr.remove();
      $('gj-count').textContent = `${parsed.courses.length}과목`;
      recheck();
    });
    td.append(del);
    tr.append(td);
    tr._row = row;
    return tr;
  }
  $('gj-add').addEventListener('click', () => {
    const row = { 년도: null, 학기: '', 이수구분: '', 학수번호: '', 과목명: '', 학점: null, 설계학점: null, 성적: '' };
    parsed.courses.push(row);
    const tr = courseRow(row);
    $('gj-rows').append(tr);
    tr.querySelector('input').focus();
    $('gj-count').textContent = `${parsed.courses.length}과목`;
  });
  $('gj-back1').addEventListener('click', () => step(1));
  $('gj-judge').addEventListener('click', async () => {
    msg('gj-msg2', '판정하는 중입니다…');
    $('gj-judge').disabled = true;
    try {
      const r = await api('/api/grad/judge', { transcript: parsed, jolup });
      judged = r.judgment;
      as26 = false;
      drawSum({ transcript: parsed, check: judged['읽기 확인'], notices: r.notices });
      renderJudged($('gj-result'), judged, r.notices);
      msg('gj-msg2', '');
      step(3);
    } catch (e) {
      msg('gj-msg2', '판정하지 못했습니다: ' + e.message, 'err');
    } finally {
      $('gj-judge').disabled = false;
    }
  });
  $('gj-back2').addEventListener('click', () => step(2));
  const judge26 = (base) =>
    api('/api/grad/judge', {
      transcript: { ...parsed, admission_year: base },
      jolup: jolup
        ? {
            ...jolup,
            ...(jolup['입학년도'] ? { 입학년도: base } : {}),
            ...(jolup['적용년도'] ? { 적용년도: base } : {}),
          }
        : null,
    });
  /* 횟수 요건은 채웠는지를 말로: 부족한 요건의 요약(brief)에서는 이미 채운 것을 뺀다 */
  const gjWhy = (r, brief) =>
    String(r['설명'] || '')
      .split('; ')
      .map((s) => {
        const m = /^(\S+) 이수 (\d+)회\((\d+)회 이상\)$/.exec(s);
        if (!m) return s;
        return +m[2] >= +m[3]
          ? brief
            ? ''
            : `${m[1]}은 충족(${m[2]}회 이수, ${m[3]}회 이상)`
          : `${m[1]} ${m[2]}회 이수(${m[3]}회 이상 필요)`;
      })
      .filter(Boolean)
      .join('; ');
  /* 더 따야 할 학점: 무엇 몇 학점인지. 기준을 넘긴 교양·전공은 자유선택 자리를 채운 것으로 계산했다고 밝힌다 */
  const gjMore = (j, a) => {
    const part = j['구분마다 더 들어야 하는 최소 학점'] || {},
      sum = j['학점 합계'] || {},
      used = j['넘긴 학점으로 채운 잔여학점'],
      r1 = (x) => Math.round(x * 10) / 10;
    const ge = +part['교양 학점'] || 0,
      ma = +part['전공 학점'] || 0,
      free = r1(a - ge - ma),
      bits = [
        ['교양', ge],
        ['전공', ma],
        ['자유선택', free],
      ].filter((x) => x[1] > 0);
    let text =
      `요건을 모두 채우려면 적어도 ${a}학점을 더 따야 합니다(지금 듣는 과목 포함).` +
      (bits.length ? ` ${bits.map((x) => x[0] + ' ' + x[1] + '학점').join(' + ')}입니다.` : '');
    return used ? text + ' ' + gjOver(j) : text;
  };
  /* 기준보다 더 이수한 학점을 자유선택 자리로 센 것을 밝히는 말 */
  const gjOver = (j) => {
    const sum = j['학점 합계'] || {},
      r1 = (x) => Math.round(x * 10) / 10;
    const base = (n) => {
      const r = (j['요건별'] || []).find((x) => x['요건'] === n),
        m = /^(\d+)학점 이상/.exec((r || {})['기준'] || '');
      return m ? +m[1] : null;
    };
    const over = [
      ['교양', '교양 학점', sum['교양 인정']],
      ['전공', '전공 학점', sum['전공']],
    ]
      .map(([n, row, v]) => [n, base(row), v])
      .filter((x) => x[1] != null && x[2] > x[1])
      .map((x) => `${x[0]} ${r1(x[2] - x[1])}학점(기준 ${x[1]}학점)`);
    const text = over.length
      ? `기준보다 더 이수한 ${over.join('과 ')}은 자유선택 자리를 채운 것으로 계산했습니다.`
      : '부족한 요건을 채우다 기준을 넘기는 학점은 자유선택 자리를 채운 것으로 계산했습니다.';
    return text + ' 이 계산은 교육과정 자료에 직접 적혀 있지 않으니 학과에 확인하세요.';
  };
  function renderJudged(box, j, notices) {
    box.replaceChildren();
    const checks = (notices || []).filter((n) => n['종류'] === '확인');
    if (checks.length) {
      const ul = document.createElement('ul');
      ul.className = 'gj-notes';
      checks.forEach((n) =>
        ul.append(Object.assign(document.createElement('li'), { textContent: n['글'], className: 'warn' })),
      );
      box.append(ul);
    }
    const head = document.createElement('div');
    head.className =
      'gj-verdict ' + (j['결론'] === '부족한 요건 있음' ? 'no' : j['결론'] === '판정하지 않음' ? 'skip' : 'unk');
    const title =
      {
        '부족한 요건 있음': '아직 채우지 못한 요건이 있습니다',
        '판정하지 않음':
          (j['범위'] || {})['입학연도'] == null
            ? '입학연도를 확인하지 못해 판정하지 않았습니다'
            : '판정 대상이 아닙니다',
        '확인한 요건 모두 충족': '확인한 요건을 모두 충족했습니다',
      }[j['결론']] || '확인한 요건은 모두 충족했습니다';
    head.append(Object.assign(document.createElement('strong'), { textContent: title }));
    const sub = document.createElement('p');
    if (j['결론'] === '판정하지 않음' && (j['범위'] || {})['입학연도'] == null)
      sub.textContent =
        "'과목 고치기'를 눌러 입학연도를 골라 주세요. 이 판정은 2026학번 컴퓨터공학과 단일전공 학생만 합니다.";
    else if (j['결론'] === '판정하지 않음') {
      const r = j['범위'] || {};
      sub.textContent =
        [...(r['판정하지 않는 이유'] || [])].join(' · ') + ' — 이 판정은 2026학번 컴퓨터공학과 단일전공 학생만 합니다.';
    } else if (j['결론'] === '부족한 요건 있음') {
      const n = j['요건별'].filter((r) => r['결과'] === '부족').length;
      sub.textContent = `부족한 요건 ${n}개 · 인정 학점 ${j['학점 합계']['인정 학점']}학점`;
    } else
      sub.textContent =
        '다만 원문·학사담당자 답으로 확인할 수 없는 요건이 남아 있어 졸업 가능 여부는 정하지 않았습니다.';
    head.append(sub);
    const R = j['범위'] || {},
      base = R['기준 학번'],
      why = R['판정하지 않는 이유'] || []; // 이전 학번이라서만 판정하지 않는 성적표: 원하면 2026 기준으로 계산해 본다
    if (
      j['결론'] === '판정하지 않음' &&
      R['입학연도'] &&
      base &&
      R['입학연도'] < base &&
      why.length &&
      why.every((x) => /^(\d{4}학번 — |적용 교육과정이 )/.test(x))
    ) {
      sub.textContent = `졸업 요건 판정은 ${base}학번 기준으로만 합니다. 원하시면 ${R['입학연도']}학번 성적표도 ${base}학번 기준으로 계산해 볼 수 있습니다.`;
      const go = Object.assign(document.createElement('button'), {
        type: 'button',
        className: 'gj-as26',
        textContent: `${base}학번 기준으로 계산해 보기`,
      });
      go.addEventListener('click', async () => {
        go.disabled = true;
        try {
          const r = await judge26(base);
          judged = r.judgment;
          as26 = true;
          renderJudged(box, judged, r.notices);
          panel.querySelector('.panel-body').scrollTop = 0;
        } catch (e) {
          go.disabled = false;
          toastText('계산하지 못했습니다: ' + e.message);
        }
      });
      head.append(go);
    }
    if (as26 && parsed)
      head.append(
        Object.assign(document.createElement('p'), {
          className: 'gj-real',
          textContent: `${base}학번 기준으로 계산해 본 결과입니다. ${parsed.admission_year}학번에게 실제로 적용되는 기준은 다를 수 있습니다.`,
        }),
      );
    const short = (j['요건별'] || []).filter((r) => r['결과'] === '부족');
    if (short.length) {
      const ul = document.createElement('ul');
      ul.className = 'gj-short';
      short.forEach((r) => {
        const li = document.createElement('li');
        li.append(
          Object.assign(document.createElement('b'), { textContent: r['요건'] }),
          ' — ' +
            ([
              r['부족'] ? `${r['부족']}학점 부족` : '',
              r['빠진 과목']?.length ? '빠진 과목 ' + r['빠진 과목'].join(', ') : '',
              r['빠진 영역']?.length ? '빠진 영역 ' + r['빠진 영역'].join(', ') : '',
            ]
              .filter(Boolean)
              .join(' · ') || r['기준']),
        );
        const w = r['요건'] === '졸업 잔여학점' && j['넘긴 학점으로 채운 잔여학점'] ? '' : gjWhy(r, true);
        if (w) li.append(Object.assign(document.createElement('small'), { textContent: ' ' + w }));
        ul.append(li);
      });
      head.append(ul);
      const more = j['모든 요건을 채우는 데 더 들어야 할 학점'] || {},
        a = more['최소']; // 지금까지 딴 학점에서 셈
      if (a > 0)
        head.append(Object.assign(document.createElement('p'), { className: 'gj-more', textContent: gjMore(j, a) }));
    } else if (j['넘긴 학점으로 채운 잔여학점'])
      head.append(Object.assign(document.createElement('p'), { className: 'gj-more', textContent: gjOver(j) }));
    box.append(head);
    if (j['결론'] === '판정하지 않음') return;
    const wrap = document.createElement('div');
    wrap.className = 'gj-table-wrap';
    const table = document.createElement('table');
    table.className = 'gj-table res';
    table.innerHTML = '<thead><tr><th>요건</th><th>기준</th><th>내 이수</th><th>결과</th></tr></thead>';
    const tb = document.createElement('tbody');
    j['요건별'].forEach((r) => {
      const tr = document.createElement('tr');
      tr.className = 'r-' + (RESULT_CLASS[r['결과']] || 'unk');
      const more = [
        r['부족'] ? `${r['부족']}학점 부족` : '',
        r['빠진 과목']?.length ? '빠진 과목: ' + r['빠진 과목'].join(', ') : '',
        r['빠진 영역']?.length ? '빠진 영역: ' + r['빠진 영역'].join(', ') : '',
        gjWhy(r),
      ]
        .filter(Boolean)
        .join(' · ');
      [r['요건'], r['기준'], r['학생']].forEach((v) =>
        tr.append(Object.assign(document.createElement('td'), { textContent: v ?? '' })),
      );
      const td = document.createElement('td');
      const b = document.createElement('span');
      b.className = 'gj-badge ' + (RESULT_CLASS[r['결과']] || 'unk');
      b.textContent = r['결과'];
      td.append(b);
      if (more) td.append(Object.assign(document.createElement('small'), { textContent: more }));
      tr.append(td);
      tr.title = (r['근거'] || []).join(' · ');
      tb.append(tr);
    });
    table.append(tb);
    wrap.append(table);
    box.append(wrap);
    const unsure = j['확인하지 못한 요건'] || [];
    if (unsure.length) {
      const d = document.createElement('details');
      d.className = 'gj-unsure';
      d.open = true;
      d.append(
        Object.assign(document.createElement('summary'), {
          textContent: `확인하지 못한 요건 ${unsure.length}개 — 학과 사무실에서 확인해 주세요`,
        }),
      );
      const ul = document.createElement('ul');
      unsure.forEach((u) => {
        const li = document.createElement('li');
        li.append(Object.assign(document.createElement('b'), { textContent: u['요건'] }), ' — ' + u['이유']);
        ul.append(li);
      });
      d.append(ul);
      box.append(d);
    }
    const skipped = j['학점에 넣지 않은 과목'] || [];
    if (skipped.length)
      box.append(
        Object.assign(document.createElement('p'), {
          className: 'gj-foot',
          textContent:
            '학점에 넣지 않은 과목: ' + skipped.map((s) => `${s['과목명']}(${s['성적'] || '성적 없음'})`).join(', '),
        }),
      );
    box.append(
      Object.assign(document.createElement('p'), {
        className: 'gj-foot',
        textContent:
          '기준: 2026학년도 컴퓨터공학과 교육과정(원문)과 학사담당자 답변. 행에 마우스를 올리면 근거 위치가 보입니다. 넣은 이수 내역이 맞다는 전제의 결과입니다.',
      }),
    );
  }
  $('gj-apply').addEventListener('click', async () => {
    const state = {
      contract: 'GRAD_STATE_V1',
      transcript: {
        department: parsed.department,
        admission_year: parsed.admission_year,
        courses: parsed.courses,
        wagle_summary: parsed.wagle_summary || {},
        ...(as26 ? { '2026 기준으로 계산': true } : {}),
        ...(parsed['학생이 적은 칸']?.length ? { '학생이 적은 칸': parsed['학생이 적은 칸'] } : {}),
      },
      jolup,
    };
    if (!(await applyStudent(state))) return;
    try {
      await saveConversation();
    } catch {}
    panel.close();
    gradChip();
    question.value = as26
      ? '2026학번 기준으로 내 졸업 요건 충족 여부를 계산해 줘'
      : '내 이수 내역으로 졸업 요건 충족 여부를 알려 줘';
    question.dispatchEvent(new Event('input', { bubbles: true }));
    $('form').requestSubmit();
  });
  /* 답 아래 '내 기록': 서버가 준 값(payload.grad_record)만 표로. 답 글(.answer)과 다음 질문의 앞 대화에는 들어가지 않는다. */
  window.gjRecord = (host, payload) => {
    host.querySelector(':scope > .gj-own')?.remove();
    if (payload && payload.grad_ignored) {
      const note = document.createElement('p');
      note.className = 'gj-own';
      note.textContent =
        '이 답에는 넣은 이수 내역을 쓰지 않았습니다. 이수 내역 판정은 2026학번 컴퓨터공학과 단일전공 교육과정에서만 합니다.';
      host.append(note);
      return;
    }
    const rec = payload && payload.grad_record;
    if (!rec) return;
    const mk = (tag, text, cls) => {
      const n = document.createElement(tag);
      if (text != null) n.textContent = text;
      if (cls) n.className = cls;
      return n;
    };
    const grid = (head, rows) => {
      const wrap = mk('div', null, 'gj-table-wrap'),
        t = mk('table', null, 'gj-table'),
        tr = mk('tr');
      head.forEach((h) => {
        const th = mk('th', h);
        th.scope = 'col';
        tr.append(th);
      });
      const th = mk('thead');
      th.append(tr);
      const tb = mk('tbody');
      rows.forEach((r) => tb.append(r));
      t.append(th, tb);
      wrap.append(t);
      return wrap;
    };
    const line = (cells) => {
      const tr = mk('tr');
      cells.forEach((c) => {
        const td = mk('td');
        td.append(c instanceof Node ? c : document.createTextNode(c ?? ''));
        tr.append(td);
      });
      return tr;
    };
    const badge = (v) => mk('span', v, 'gj-badge ' + (RESULT_CLASS[v] || 'unk'));
    const courseRows = (list) =>
      list.map((c) => line([c['과목명'], c['결과'] || c['학기'], c['학점'] ?? '', c['성적'] || '']));
    const box = mk('section', null, 'gj-own');
    box.setAttribute('aria-label', '내 기록');
    box.append(mk('h4', '내 기록'), mk('p', '넣은 이수 내역에서 찾은 값입니다.', 'gj-own-note'));
    if (rec['과목']) box.append(grid(['과목', '학기', '학점', '성적'], courseRows(rec['과목'])));
    if (rec['요건']) {
      const judged = rec['요건'].some((r) => r['결과']);
      box.append(
        grid(
          judged ? ['요건', '기준', '내 값', '결과'] : ['구분', '내 값'],
          rec['요건'].map((r) => {
            if (!judged) return line([r['요건'], r['내 값']]);
            const cell = mk('span');
            cell.append(badge(r['결과']));
            const more = [
              r['부족'] ? `${r['부족']}학점 부족` : '',
              r['빠진 과목']?.length ? '빠진 과목: ' + r['빠진 과목'].join(', ') : '',
              r['빠진 영역']?.length ? '빠진 영역: ' + r['빠진 영역'].join(', ') : '',
              gjWhy(r),
            ]
              .filter(Boolean)
              .join(' · ');
            if (more) cell.append(mk('small', more));
            return line([r['요건'], r['기준'], r['내 값'], cell]);
          }),
        ),
      );
      rec['요건']
        .filter((r) => r['들은 과목']?.length)
        .forEach((r) => {
          const d = mk('details');
          d.append(
            mk('summary', `${r['요건']} · 들은 과목 ${new Set(r['들은 과목'].map((c) => c['과목명'])).size}개`),
            grid(['과목', '학기', '학점', '성적'], courseRows(r['들은 과목'])),
          );
          box.append(d);
        });
    }
    const answer = host.querySelector('.answer');
    answer ? answer.after(box) : host.append(box);
  };
  function gradState() {
    const s = session.applied;
    return s && s.contract === 'GRAD_STATE_V1' ? s : null;
  }
  function gradChip() {
    const s = gradState(),
      chip = $('gj-chip'),
      other = !!window.__curriculumOther;
    $('grad-open').hidden = other;
    document.querySelectorAll('.gj-starter').forEach((b) => (b.hidden = other));
    chip.hidden = !s;
    if (s && other)
      $('gj-chip-text').textContent =
        '이수 내역은 이 교육과정 질문에 쓰지 않습니다(2026학번 컴퓨터공학과 단일전공만 판정)';
    else if (s)
      $('gj-chip-text').textContent =
        `이수 내역 적용 중 · ${s.transcript.admission_year ? s.transcript.admission_year + '학번' : '학번 미확인'} · ${s.transcript.courses.length}과목${s.transcript['2026 기준으로 계산'] ? ' · 2026 기준으로 계산' : ''}`;
  }
  window.gradChip = gradChip;
  const _apply = session.apply.bind(session);
  session.apply = (s) => {
    _apply(s);
    queueMicrotask(gradChip);
  };
  $('gj-chip-view').addEventListener('click', async () => {
    const s = gradState();
    if (!s) return;
    parsed = JSON.parse(JSON.stringify(s.transcript));
    jolup = s.jolup;
    try {
      let r = await api('/api/grad/judge', { transcript: parsed, jolup });
      as26 = parsed['2026 기준으로 계산'] === true && r.judgment['결론'] === '판정하지 않음';
      if (as26) r = await judge26(r.judgment['범위']['기준 학번']);
      judged = r.judgment;
      renderParsed({ transcript: parsed, check: judged['읽기 확인'], notices: r.notices });
      renderJudged($('gj-result'), judged, r.notices);
      $('gj-apply').textContent = '고친 내용으로 다시 적용';
      panel.showModal();
      step(3);
    } catch (e) {
      toastText('결과를 불러오지 못했습니다: ' + e.message);
    }
  });
  $('gj-chip-clear').addEventListener('click', async () => {
    if (
      !(await askConfirmation(
        '이 대화에서 넣은 이수 내역을 뺍니다. 이후 질문에는 이수 내역을 쓰지 않습니다. 이미 받은 답은 그대로 남습니다.',
      ))
    )
      return;
    if (session.clarification) await conversations.cancelClarification();
    cancelPendingQuery();
    session.apply(null);
    studentScopeNeedsReview = false;
    scheduleConversationSave();
    try {
      await saveConversation();
    } catch {}
    gradChip();
  });
  function toastText(t) {
    const b = $('toast');
    if (!b) return;
    b.textContent = t;
    b.hidden = false;
    setTimeout(() => (b.hidden = true), 3500);
  }
  function openPanel() {
    reading++;
    parsed = null;
    judged = null;
    $('gj-file').value = '';
    $('gj-text').value = '';
    $('gj-jolup').value = '';
    setFile(null);
    $('gj-apply').innerHTML = '<span class="on-wide">이 대화에 </span>적용하고 설명 듣기';
    step(1);
    msg('gj-msg1', '');
    panel.showModal();
  }
  $('grad-open').addEventListener('click', openPanel);
  document.querySelectorAll('[data-grad-open]').forEach((b) => b.addEventListener('click', openPanel));
  panel.querySelector('[data-close]').addEventListener('click', () => panel.close());
  document
    .querySelectorAll('.gj-howto img')
    .forEach((img) => img.addEventListener('click', () => img.classList.toggle('big')));
  gradChip();
})();
