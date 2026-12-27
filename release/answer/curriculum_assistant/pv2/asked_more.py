"""[12-27 밤 사용자 "고쳐" — 운영 기록에서 남은 문제] 성적표가 없는 대화에서 물은 것을 바로 잡는 고침. 모델 호출과 고르기 요청은 그대로이고, 걸리는 턴의 고른 항목·작성 입력만 바뀐다."""
import json, re

_flat = lambda t: re.sub(r'[\s?？!！.~,…]+', '', str(t or ''))
_REC = r'(?:이수\s*(?:표|내역|기록|현황|이력)|성적\s*(?:표|내역|기록|증명서)|취득\s*(?:내역|현황)|수강\s*(?:내역|이력)|이력)'
_GAVE = r'(?:업로드한|업로드했|첨부한|첨부했|올린|올렸|넣은|넣었|제출한|제출했|입력한|입력했|붙여\s*넣은|붙여\s*넣었|보낸|보냈|등록한|등록했)'
_GIVEN = re.compile(_GAVE + r'.{0,10}?' + _REC + '|' + _REC + r'\S{0,2}\s*(?:\S+\s+)?' + _GAVE)
_MINE = re.compile(r'(?<![가-힣])(?:제|내|저의|나의|본인|본인의)\s*(?:전체\s*)?' + _REC + r'(?:에\s|\S{0,2}\s*(?:기준|보고|보면|보니|봐|대로|상|에서|에는|으로|로|좀|확인|판정|분석|알려))')
_CAN = re.compile(_REC + r'\S{0,2}\s*(?:\S+\s+)?(?:올리면|넣으면|주면|보내면|첨부하면|업로드하면|입력하면|제출하면|있으면|없으면|없이|없어도)|어떻게\s*(?:넣|올|입력|첨부|업로드)|(?:어디|방법)')
_TAKEN = re.compile(r'(?<![가-힣])(?:제|내|저의|나의|본인|본인의)\s+(?:지금까지\s*)?(?:(?:총|전체|전공|교양|전공\s*필수|전공\s*선택|전필|전선)\s*){0,2}(?:취득\s*(?:학점|과목)|이수\s*(?:한\s*)?(?:학점|과목)|들은\s*(?:학점|과목))')
_RULE = re.compile(r'최소|기준|상한|최대|제한|얼마나\s*(?:들어야|이수해야)|몇\s*학점\s*(?:이상|들어야|이수해야)|해야|요건')


def no_record(sel, q, told):
    """[F635] '업로드한 이수표 기준으로 졸업요건 판정해 줘'·'제 이력에서 …'인데 이 대화에 성적표가 없음 — 일반 요건이나 '완료로 잡힙니다'로 답하던 것을, 없다고 알리는 개인 판정 안내로. told: 학생이 과목이나 학점을 채팅으로 말한 대화(그 값으로 셈하는 길이 따로 있음)."""
    if sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY', 'PERSONAL') or _CAN.search(q) or re.search(r'친구|선배|후배|동기', q): return False
    if re.search(r'(?<![A-Za-z])(?:[ABCD][+0]?|F|P|S|NP)(?![A-Za-z])|(?:통과|패스)(?:로|라고)', q): return False      # 성적까지 학생이 말함 — 기록이 없어 모르는 질문이 아니라 그 성적을 이수로 보는지 묻는 말(기록이 없다는 칸을 줘도 '인정된다'고 지어냄: f12zy3·f12zy4)
    given = bool(_GIVEN.search(q) or _MINE.search(q))
    if not given and (told or not _TAKEN.search(q) or _RULE.search(q)): return False
    if re.search(r'졸업(?!\s*논문)|판정|충족|부족|모자|남[은았는]|이수\s*(?:완료|처리|한\s*(?:걸|것|거|셈))|잡히|잡혀', q):   # 요건을 채웠는지를 물음 — 개인 판정 안내. 그 밖(어떻게 잡히는지·합계)은 고른 근거로 답하되 기록이 없다는 것을 밝힘
        if sel['route'] != 'PERSONAL': sel['route_from'] = sel['route']
        sel.update(route='PERSONAL', list_courses=False, course_list_scope='해당없음')
        if not re.search(r'이름|뭐|무엇|어떤|몇', q): sel.update(cypher=None, cypher_meaning=None)
    sel['question_resolved'] = q.strip(); sel['성적표 없이 본인 기록을 물음'] = True
    return True


def record_note(note, sel):
    """[F635] 개인 판정 안내에 이 대화에 성적표가 없다는 사실을 칸으로 — '이력에서 0학점인 필수도 완료로 잡히나'에 완료라고 단정하지 않게."""
    if not sel.get('성적표 없이 본인 기록을 물음'): return note
    out = {}
    for k, v in note.items():
        out[k] = v
        if k == '질문': out['이 대화에 없는 것'] = '학생의 성적표(이수 내역). 학생이 말하는 이수표·이력·과목은 이 대화에 들어 있지 않아, 어떤 과목을 이수했는지와 몇 학점을 취득했는지 알 수 없다고 먼저 밝힌다. 이수한 과목의 이름을 말하거나 성적표를 넣으면 그 과목으로 계산해 줄 수 있다'
    return out


_ERASE = re.compile(r'(?:대화|채팅|기록|내역|내용|톡|질문|답변|이거|지금까지)\S{0,3}\s*(?:좀|다|전부|모두|싹)?\s*(?:지워|삭제|초기화|리셋|없애|날려)')
_SUM = re.compile(r'[A-Za-z0-9.]+(?:[+\-*/×÷xX][A-Za-z0-9.]+)+(?:=|은|는|의)?(?:답|값|정답|결과)?(?:은|는|이|가)?(?:뭐|무엇|얼마|몇|알려|계산)?\S{0,5}')
_WHAT = re.compile(r'(?:그래서|그럼|근데|저기|음|아니)?(?:총|전부|다|모두|대체|도대체)?(?:몇개|몇번|뭐|뭔데|무엇|언제|왜|어디|누구)(?:이|가|에|야|요|에요|예요|이에요|인가요|인가|이야|죠|지|임|냐|니|인데|서)*')


def not_asked(sel, q, first, courses):
    """[F636] '기록 다 지워'·'C+2+3의 답은 뭐야'에 앞 질문의 답을 되풀이하고, 첫 질문이 '몇 개요?'뿐인데 과목 수 325를 답함 — 물은 것이 학사 질문이 아니거나 무엇인지 말하지 않은 것."""
    f = _flat(q)
    if sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY', 'PERSONAL', 'SERVICE'): return False
    erase = _ERASE.search(q) and len(f) <= 18 and not re.search(r'학점|과목|이수|성적|재수강|수강|학번|F', q); total = _SUM.fullmatch(f) and not re.search(r'\d[.\-]\d', f) and not re.search(r'학점|IM|IH|AL', f)
    if erase or total:
        if sel['route'] != 'SERVICE': sel['route_from'] = sel['route']
        sel.update(route='SERVICE', nodes=[], courses=[], slots={}, slot_quotes={}, student_condition_records=[], credit_observations=[], cypher=None, cypher_meaning=None, list_courses=False, course_list_scope='해당없음',
                   question_resolved='대화 기록을 지워 달라는 말이고 학사 질문은 아니다. 챗봇이 말로 지우지는 못하고, 화면의 대화 목록에서 그 대화를 삭제할 수 있다.' if erase else '학사와 관계없는 계산 문제이고 학사 질문은 아니다. 계산한 값은 쓰지 않고, 학사 질문만 답한다고 알린다.')
        if erase: sel['지워 달라는 말'] = True
        return True
    if first and _WHAT.fullmatch(f):
        sel['route_from'] = sel['route']
        sel.update(route='CLARIFY', nodes=[], courses=[], cypher=None, cypher_meaning=None, list_courses=False, course_list_scope='해당없음', question_resolved='첫 질문이 "%s"뿐이라 무엇을 묻는지 대상이 없다.' % q.strip())
        return True
    return False


def short_name(kg, sel, q, said):
    """[F637] '고자구가 어떤 과목이야?' → '자구는?'을 '자구라는 약칭이 무엇을 가리키는지'로 풀어, 과목을 찾아 놓고도 근거가 없다고 함 — 줄임말이 과목 하나로 이어졌으면 그 과목에 대해 앞 질문과 같은 것을 묻는 말로."""
    link = [x for x in sel.get('linked_names') or [] if x.get('연결 방식') == '별칭' and len(x.get('더한 것') or []) == 1]
    if len(link) != 1 or sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'CLARIFY'): return False
    code, form = str(link[0]['더한 것'][0]).split()[-1], str(link[0]['원문 이름'])
    if code not in kg.courses or not re.search(r'약칭|줄임말|약자|약어|가리키', str(sel.get('question_resolved') or '')) or re.search(r'줄임|약자|약칭|뜻|뭐의|무슨\s*말', q) or len(_flat(q)) > len(_flat(form)) + 6: return False
    name = kg.courses[code]['name']; prior = str(said[-2]).strip() if len(said) > 1 else ''
    sel['question_resolved'] = "%s(줄여서 '%s')에 대해 %s" % (name, form, '앞 질문 "%s"과 같은 것을 묻는다.' % prior if prior else '어떤 과목인지 묻는다.')
    sel['route'] = 'LOOKUP'; sel['courses'] = [code]; sel['nodes'] = []; sel['줄임말로 부른 과목'] = name
    return True


_MUST = re.compile(r'(?:꼭|반드시|필수로|무조건|의무로|의무적으로)\s*(?:다\s*)?(?:들어야|들어야만|이수해야|수강해야|해야)')
_KIND = re.compile(r'전공|교양|전필|전선|기교|균교|학점|영어|영역|논문|상담|실습|캡스톤')


def must_take(kg, sel, q):
    """[F638] '내가 꼭 들어야 하는 건 언제 들을 수 있어?'에 전공필수만 답함 — 구분을 말하지 않았으면 기초교양의 필수도 꼭 들어야 하는 과목이다. 이전 학번은 이 학년도 요건이 적용되지 않아 그대로."""
    nodes = sel.get('nodes') or []
    if sel.get('route') != 'LOOKUP' or not _MUST.search(q) or _KIND.search(q) or re.search(r'[1-4]\s*학년|학번', q) or 'CS.MAJOR_REQ9' not in nodes or (sel.get('slots') or {}).get('curriculum_year') not in (None, kg.curriculum['연도']): return False
    if sel.get('courses'): return False
    basic = [n for n in kg.nodes if kg.nodes[n]['kind'] == '과목 묶음' and kg.applies(n) and n not in nodes and any(kg.nodes[a]['kind'] == '영역' and 'A.GE.BASIC' in kg.sources(a, '구성') for a in _areas(kg, n))]
    if not basic or any(n.startswith('A.GE') or kg.nodes[n]['kind'] == '과목 묶음' and n != 'CS.MAJOR_REQ9' for n in nodes if n in kg.nodes): return False
    sel['nodes'] = nodes + basic; sel['question_resolved'] = str(sel.get('question_resolved') or q).rstrip('. ') + ' (전공필수 과목과 기초교양의 영역별 필수 과목 모두)'; sel['꼭 들을 것에 더함'] = basic
    return True


def _areas(kg, n):
    return {e['src_node'] for e in kg.inn[n]} | {e['dst_node'] for e in kg.out[n]}


def _heads(kg):
    """설명 항목(교육목표·로드맵·인재상·진출분야…)을 부르는 이름의 마지막 낱말."""
    out = {}
    for i, n in kg.nodes.items():
        if n['kind'] == '설명' and i.startswith('I.') and kg.applies(i):
            head = re.sub(r'\s*\(.*$', '', n['name']).split()
            if head and '와' not in n['name'].split('(')[0] and '연계표' not in n['name'] and len(head[-1]) >= 3: out.setdefault(head[-1], i)
    return out


def both_named(kg, sel, q):
    """[F639] '교육목표와 로드맵 그리고 졸업하려는데 필수 과목들 나열해줘'에 마지막 것만 답함 — 이름으로 나란히 말한 항목을 풀이가 빠뜨렸으면 더한다."""
    if sel.get('route') != 'LOOKUP' or sel.get('courses') and not sel.get('nodes'): return False
    f = _flat(sel.get('question_resolved')); missed = {}
    for word, i in _heads(kg).items():
        if i not in (sel.get('nodes') or []) and word not in f and re.search(re.escape(word) + r'\s*(?:와|과|랑|이랑|하고|,|및|그리고)|(?:와|과|랑|하고|,|및|그리고)\s*(?:\S+\s+)?' + re.escape(word), q): missed[word] = i
    if not missed: return False
    sel['nodes'] = list(missed.values()) + (sel.get('nodes') or []); sel['나란히 물은 것'] = list(missed)
    sel['question_resolved'] = '%s 함께 물은 것: %s.' % (str(sel.get('question_resolved') or '').rstrip('. ') + '.', ', '.join(missed))
    return True


def course_term(kg, sel, q):
    """[F640] '공수 몇 학점이고 몇 학년이 들어'에 학년을 확인할 수 없다고 함 — 편성표에 학년·학기가 없는 과목이라도 과목 묶음의 표에 권장 이수학기가 있으면 그 묶음을 함께 본다."""
    if sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE') or not re.search(r'학년|학기|언제|시기', q) or re.search(r'개설|열리|열려|열림', q) and not re.search(r'학년', q): return False   # 개설 학기만 물었으면 편성표로 답함
    add = []
    for c in sel.get('courses') or []:
        n = kg.courses.get(c)
        if not n or n['attrs'].get('year'): continue
        add += [s for s in kg.sources(n['id'], '포함') if any(x.get('관계') == '권장 이수학기' and x.get('값') and n['name'] in str(x['값']) for x in kg.claims.get(s) or [])]
    add = [s for s in dict.fromkeys(add) if s not in (sel.get('nodes') or [])]
    if not add: return False
    sel['nodes'] = (sel.get('nodes') or []) + add; sel['권장 이수학기를 찾은 묶음'] = add
    return True


_WIDE = re.compile(r'알아야|바뀐|바뀌|달라진|달라지|전부|(?:다|모두|싹)\s*(?:알려|말해|설명)|졸업\s*(?:요건|기준|조건|하려면)|(?:적용|해당)\S{0,3}\s*(?:거|것|내용|사항|건)')


def _clauses(kg, sel):
    y = (sel.get('slots') or {}).get('curriculum_year')
    if not isinstance(y, int) or y >= kg.curriculum['연도']: return None, []
    return y, [i for i, n in kg.nodes.items() if n['kind'] == '경과조치 항목' and (n['attrs'].get('year_from') or 9999) <= y <= (n['attrs'].get('year_to') or 0)]


def own_clauses(kg, sel, q):
    """[F641] '2019학번이 알아야 하는 거 알려줘 뭐 바뀐 거 있나'에 소급 학점을, 2022학번에게 학과지정 해제를 빠뜨림 — 이전 학번이 넓게 물으면 그 학번 구간의 경과조치 조항을 모두 근거로."""
    if sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE') or not _WIDE.search(q) or sel.get('courses') or re.search(r'교양|전공|전필|전선|영어|논문|상담|실습|MSC', q): return False
    y, items = _clauses(kg, sel)
    if y is None: return False
    if not items: sel['경과조치도 없는 적용연도'] = y; return True
    rules = [n for n, k in kg.nodes.items() if k['kind'] == '규정' and n.startswith('RU.T') and (k['attrs'].get('year_from') or 9999) <= y <= (k['attrs'].get('year_to') or 0)]
    sel['nodes'] = [n for n in rules if n not in (sel.get('nodes') or [])] + (sel.get('nodes') or []); sel['넓게 물은 이전 학번'] = y
    return True


def own_note(kg, note, sel):
    """[F641] 작성 입력에 그 학번 구간의 조항을 하나씩 적고(모두 답할 것), 경과조치도 없는 해(2025)는 빈 요건 항목 대신 자료에 없다는 사실과 2026 기준으로는 안내할 수 있다는 것을 적는다."""
    if sel.get('경과조치도 없는 적용연도') and sel.get('route') in ('LOOKUP', 'NO_EVIDENCE'):
        y, now = sel['경과조치도 없는 적용연도'], kg.curriculum['연도']
        rows = [r for r in note.get('근거') or [] if not (isinstance(r, dict) and r.get('종류') == '요건 묶음')]
        return dict(note, **{'근거': rows + [{'항목': '%d학번의 졸업요건' % y, '종류': '자료에 없는 것', '원문이 정하지 않은 것': '%d학년도 교육과정의 졸업학점·교양·전공 학점·필수 과목. 19쪽 경과조치 표도 %d학년도 교육과정은 다루지 않음' % (y, y),
                                             '이 챗봇이 대신 할 수 있는 것': "참고로 '%d 기준으로 알려줘'라고 물으면 %d학년도 교육과정의 졸업요건을 안내한다(%d학번에게 적용되는 기준은 아님)" % (now, now, y)}]})
    if not sel.get('넓게 물은 이전 학번'): return note
    names = [re.sub(r'^\[[^\]]*\]\s*', '', kg.nodes[i]['name']) for i in _clauses(kg, sel)[1]]
    note = dict(note, **{'근거': [r for r in note.get('근거') or [] if not (isinstance(r, dict) and r.get('종류') == '요건 묶음')]})      # 값이 빈 '졸업요건 전체'를 보고 '근거가 없다'고 시작하던 것
    names = [n for n in names if not re.search(r'아래와 같이|^\*', n)]; out = {}
    for k, v in note.items():
        out[k] = v
        if k == ('질문 풀이' if '질문 풀이' in note else '질문'): out['%d학번에게 적용되는 졸업 기준과 바뀐 것(19쪽 경과조치, 모두 답할 것)' % sel['넓게 물은 이전 학번']] = names
    return out


def not_same(kg, note, sel):
    """[F642] '학과지정교과목이 학과권장교과목인 거 아님?'에 같다고도 다르다고도 단정함 — 구성 과목을 원문이 정하지 않은 항목과 과목이 적힌 묶음이 함께 물음에 있으면 둘의 관계도 정해지지 않은 것이다."""
    text = _flat(' '.join(str(note.get(k) or '') for k in ('질문', '질문 풀이'))); nodes = set(sel.get('nodes') or [])
    if not re.search(r'권장|추천', text): return note
    y, items = _clauses(kg, sel); pick = lambda i: next((str(c['세부']) for c in kg.claims.get(i) or [] if c.get('관계') == '구성 과목' and c.get('해결') == '원문이 정하지 않음'), None)
    left = [(i, pick(i)) for i in items if '이수 해제' in kg.nodes[i]['name'] and '교과목' in kg.nodes[i]['name'] and pick(i)]
    sets = [n for n in nodes if n in kg.nodes and kg.nodes[n]['kind'] == '과목 묶음' and any(c.get('관계') == '권장' for c in kg.claims.get(n) or [])]
    if len(left) != 1 or len(sets) != 1: return note
    a, b = left[0][1], re.sub(r'\s*\(.*$', '', kg.nodes[sets[0]]['name']); wa = lambda x: x + ('과' if (ord(x[-1]) - 0xAC00) % 28 else '와'); what = '%s %s의 관계' % (wa(a), b)
    return dict(note, **{'근거': list(note.get('근거') or []) + [{'항목': what, '종류': '원문이 정하지 않은 것', '내용': '%s이 어떤 과목인지 원문에 적혀 있지 않아, %s 같은 것인지 다른 것인지 이 자료로는 확인되지 않음. 이수 해제는 %s에 대한 것이고, %s은 이와 별개로 필수가 아님' % (a, wa(b), a, b)}]})


def every_area(kg, sel, groups):
    """[F643] '과목 목록'에 교양·전공을 함께 골랐는데 프로그램이 그린 목록에는 교양만 있음 — 고른 영역 가운데 목록에 없는 것도 이수구분별로 더한다."""
    if not groups or sel.get('cypher'): return groups
    from .expand import area_courses, names
    have = {n for v in groups.values() for n in v}; more = {}
    for a in sel.get('nodes') or []:
        if a not in kg.nodes or kg.nodes[a]['kind'] != '영역': continue
        for c in area_courses(kg, a):
            n = kg.nodes[c]; label = next(iter(names(kg, [c])), None)
            if label and label not in have: more.setdefault(str(n['attrs'].get('classification') or kg.name(a)), set()).add(label)
    return {**groups, **{k: sorted(v) for k, v in sorted(more.items()) if k not in groups}} if more else groups


def without_wrong_line(answer, withheld, recheck):
    """[F644] 긴 답의 곁가지 한 문장이 이 학번에 적용되지 않는 값을 써서 답 전체를 보여 주지 않음 — 그 문장만 빼고 다시 검사해 문제가 없으면 나머지를 내보낸다. 첫 문장이거나 답의 큰 부분이면 그대로 막는다."""
    if not withheld or any(p['kind'] != 'SUPERSEDED_VALUE_FOR_STUDENT' for p in withheld): return None
    out = answer
    for hit in (h for p in withheld for h in p['values']):
        bad = str(hit.get('문장') or '').strip(); at = out.find(bad[:100])
        if at <= 0 or len(bad) < 5: return None
        start = out.rfind('\n', 0, at) + 1; end = out.find('\n', at); end = len(out) if end < 0 else end; line = out[start:end]
        if start == 0: return None
        rest = (line[:at - start] + line[at - start + len(bad):]).rstrip() if len(bad) < 118 else ''
        out = out[:start] + (rest + out[end:] if len(re.sub(r'[\W_]', '', rest)) >= 6 else out[end + 1:])
    if len(out) < 0.7 * len(answer) or recheck(out): return None
    return re.sub(r'\n{3,}', '\n\n', out).strip()


def fix(kg, sel, q, said, transcript):
    """고르기를 고친 뒤·펼치기 전. transcript: 성적표가 있는 대화(권장 이수학기만)."""
    from . import said_courses
    q = str(q or ''); course_term(kg, sel, q)
    if transcript: return
    told = said_courses.told(kg, said, True); as_shown(kg, sel, said); with_total(kg, sel, q)
    if no_record(sel, q, bool(told and told[0]) or bool(sel.get('said_credits') or sel.get('credit_observations'))): return
    if not_asked(sel, q, len(said) == 1, kg.courses): return
    short_name(kg, sel, q, said) or must_take(kg, sel, q) or both_named(kg, sel, q)
    own_clauses(kg, sel, q)


def note(kg, user, sel):
    return not_same(kg, own_note(kg, record_note(user, sel), sel), sel)


def cohort_credits(kg, user, sel, q):
    """[F645] 이전 학번 성적표 대화에서 '원래 내 학번 기준으로 판정해줘'에 '기준이 자료에 없다'고 함 — 19쪽에 그 학번의 소급 학점은 있다. 판정하지 않는 것은 그대로 두고 그 값만 알려 준다."""
    mine = user.get('이수 내역')
    if not isinstance(mine, dict) or not str(mine.get('결론') or '').startswith('판정하지 않') or not re.search(r'기준|요건|졸업|적용|판정', str(q or '')) or re.search(r'논문', str(q or '')): return user
    y, items = _clauses(kg, sel); rows = [re.sub(r'^\[[^\]]*\]\s*', '', kg.nodes[i]['name']) for i in items if kg.nodes[i]['attrs'].get('effect') == '소급 학점값']
    if not rows: return user
    return dict(user, **{'이 학번의 19쪽 경과조치 학점(판정하지 않는다고 밝힌 뒤 이 값은 자료에 있다고 알려 줌. 학생의 학점과 견주지는 않음)': rows})


_SHOW26 = re.compile(r'(?<!\d)(?:20)?26\s*(?:학번|학년도|년도|년)?\s*(?:신입생|입학생)?\s*(?:(?:교육|교과)\s*과정|졸업)?\s*(?:요건|기준|거|것|걸)?\s*(?:으로|로|이라도|라도|은|는|이|가|을|를)?\s*(?:(?:그냥|한번|좀|일단|졸업\s*(?:요건|기준)|요건)\S{0,2}\s*){0,3}(?:알려|보여|말해|설명|안내|뭔데|뭐야|뭐예요|어떻게|어떤데|얼마)')


def as_shown(kg, sel, said):
    """[F646] 25학번이 '그럼 2026 기준으로 알려줘'라고 청해도 '적용받을 수 없다'고만 함 — 참고로 2026 교육과정의 값을 보여 달라는 말이다(사용자 결정 12-27: 해 주되 본인 기준은 다를 수 있다고 밝힘). 적용되는지를 물은 말은 그대로."""
    from . import said_courses
    q = str(said[-1]); slots = sel.get('slots') or {}; own = slots.get('admission_year') or slots.get('curriculum_year'); now = kg.curriculum['연도']
    if sel.get('route') not in ('LOOKUP', 'NO_EVIDENCE', 'PERSONAL') or not own or str(own) == str(now) or not _SHOW26.search(q) or re.search(r'적용|바뀌|바꾸|말고|차이|비교|다른|친구|선배|후배', q) or said_courses.asks_current(said): return False
    prior = kg.by_role('prior_students'); sel['학번 칸'] = {'slots': dict(slots), 'active_student_condition': sel.get('active_student_condition'), 'confirmed': sel.get('confirmed')}
    sel['slots'] = {k: v for k, v in slots.items() if k not in ('admission_year', 'curriculum_year') and not (k == 'student_type' and v == prior)}
    for k in ('active_student_condition', 'confirmed', 'confirmed_transfer'): sel.pop(k, None)
    keep = [n for n in sel.get('nodes') or [] if n in kg.nodes and kg.nodes[n]['kind'] not in ('규정', '경과조치 항목', '학생 유형')]
    if not keep and not sel.get('courses'): keep = [n for n in (kg.by_role('grad_overview'),) if n]
    sel.update(route='LOOKUP', nodes=keep); sel['참고로 보여 줄 기준'] = own
    sel['question_resolved'] = '%d학년도 교육과정 기준으로는 어떤지 참고로 알려 달라고 한다(%s). 답의 마지막 문장에는 이 학생(%s학번)에게 실제로 적용되는 교육과정은 다를 수 있다고 적는다.' % (now, _topic(said), own)
    return True


def _topic(said):
    q = str(said[-1]).strip()
    return '"%s" — 바로 앞 질문 "%s"' % (q, str(said[-2]).strip()) if len(said) > 1 else '"%s"' % q


_TOTAL = re.compile(r'(?<!전공)(?<!전공\s)(?<!교양)(?<!교양\s)(?<!필수\s)(?<!선택\s)(?:총\s*(?:몇|이수|졸업)?\s*학점|졸업\s*학점)\S{0,4}?\s*(?:이고|이며|이랑|랑|하고|와|과|,|그리고|\?)')


def with_total(kg, sel, q):
    """[F647] '졸업하려면 총 몇 학점이고 전공은 얼마나 들어야 해'의 풀이가 전공만 담아 총 학점은 '근거가 없다'고 함 — 총 학점을 함께 물었으면 졸업학점 요건을 더한다."""
    nodes = sel.get('nodes') or []; goal = 'R.GRAD.TOTAL'
    if sel.get('route') != 'LOOKUP' or goal not in kg.nodes or not nodes or not _TOTAL.search(q) or '졸업' not in q or not re.search(r'전공|교양|전필|전선|필수|잔여', _TOTAL.sub(' ', q)) or any(n.startswith(('R.GRAD', 'G.GRAD')) for n in nodes) or (sel.get('slots') or {}).get('curriculum_year') not in (None, kg.curriculum['연도']): return False
    sel['nodes'] = [goal] + nodes; sel['question_resolved'] = '%s. 졸업에 필요한 총 학점(졸업학점)도 함께 묻는다.' % str(sel.get('question_resolved') or q).rstrip('. '); sel['함께 물은 총 학점'] = True
    return True


def closing(kg, sel, answer):
    """학사 사실이 아닌 안내 한 줄: [F635] 성적표가 없다는 말이 답에 빠졌을 때, [F641] 그 학번의 기준이 자료에 없을 때 2026 기준으로 물을 수 있다는 것."""
    if sel.get('성적표 없이 본인 기록을 물음') and not re.search(r'성적표|이수\s*내역|이수표|이력이|알\s*수\s*없|계산할\s*수\s*없', answer): return answer.rstrip() + '\n\n다만 이 대화에는 성적표가 없어, 본인 기록에서 실제로 어떻게 되어 있는지는 확인하지 못했습니다.'
    if sel.get('지워 달라는 말') and '목록' not in answer: return answer.rstrip() + '\n\n화면의 대화 목록에서는 그 대화를 직접 삭제하실 수 있습니다.'
    now = kg.curriculum['연도']
    if sel.get('경과조치도 없는 적용연도') and '%d 기준으로' % now not in answer: return answer.rstrip() + '\n\n참고로 %d학년도 교육과정의 기준이 궁금하시면 "%d 기준으로 알려줘"라고 물어봐 주세요. 본인에게 실제로 적용되는 기준은 다를 수 있습니다.' % (now, now)
    return answer
