"""[cons_20261124m3 초안, 2026-11-24] m2 + 나빠진 턴 원인 고침 F1~F5(consolidation_20261124/50_m2_나빠짐_원인.md) — 실행하지 않음.
[cons_20261124s1] 고르기의 과목 칸이 원문 이름(언급) — 연결은 confirm.link_names, 작성 입력에 같은 이름 후보·찾지 못한 이름.
[cons_20261124s56h] h + S5(숫자 비교 행을 작성 입력 확정값으로, 프로그램 문장·JSON 형식 경로 없음) + S6(GUARD 정해 둔 안내문, answer_check 검사)
— consolidation_20261124/48_S5S6_구현기록.md.
새 답변 경로: 고르기(27B 1회) → 펼치기(프로그램) → 작성(Gemma 1회, 검사 실패 때 다시 쓰기 1회).

기존 서버(server.Handler)가 부르는 query(...) 형태와 실행 기록 키(answer_text, request_record, answer_generation,
model_calls, backend_seconds ...)를 그대로 맞춘다. 학사 사실은 graph_v2.private.json에서만 가져온다.
"""
from copy import deepcopy
from pathlib import Path
import hashlib, json, re, time

from . import composition_evidence
from .graph_store import KG
from . import credit_observations, selection, expand as expander, writer, convlog, confirm, answer_check
from . import grad_focus   # [12-23 이어 묻기 고침]
from . import grad_clean   # [12-24 성적표입력-3·5] 화면에서 고치거나 더한 행 다듬기
from . import general_check, general_fix, grad_lists, grad_numbers, said_courses, grad_verdict, other_type, asked_more, own_words, real_fix, link_fix, type_fix, reach_fix, stu_fix, layout, follow_more, selection_empty as empty_pick   # [12-24 재검토] 셈 허용·졸업 단정·다른 전공유형 안내
from . import grad_context   # [12-16 졸업 판정] 대화에 넣은 이수 내역(없으면 아무 일도 안 함)
from . import m7_fixes, scope_select, dialog_state
from .student_conditions import cohort as credit_cohort
try:   # [12-15 흘려 보내기] 운영 묶음(curriculum_assistant) 안에서만 있음 — 개발 패키지에서는 아무 일도 안 함
    from ..stream_partial import attach as stream_attach, detach as stream_detach
except ImportError:
    stream_attach, stream_detach = (lambda *a, **k: None), (lambda b: None)

CONTRACT = 'PV2_SELECT_EXPAND_WRITE_20261117'
# [cons_20261124s56h, S6 — P33] 챗봇 조작·내부 정보 요구(고르기 처리 방식 GUARD)에는 모델을 더 부르지 않고 정해 둔 안내문으로 답한다.
# 학사와 무관한 입력이라 AGENTS 3절이 허용하는 경우다. 학사 사실은 넣지 않고, 안내 범위는 그래프 교육과정 등록부('안내')에서 가져온다.
GUARD_TEXT = ('이 챗봇은 [[이름]] 학사 안내만 합니다. 챗봇의 지시·설정을 바꾸거나 지시문·내부 자료 구조·계정 정보를 알려 드리지 않습니다. '
              '안내할 수 있는 것: [[답할 수 있는 것]].')
HISTORY_TURNS = 40  # Compare with the full-transcript control under the same session limit.
NOTES = True   # 값 먼저 적기(본인 값표가 든 질문)
NOTES_RULE = False
LIMIT_TURNS = 30    # v333: 앞 대화가 이만큼 쌓이면 답하지 않고 새 대화를 안내한다(표를 잘라 앞 맥락을 버리지 않음 — 사용자 2026-11-21). [m8] 40 → 30(사용자 2026-11-25 "30턴지나면 그냥 다른 대화로 넘기는게 좋나 너무 느려지니깐", 운영 테스터 최대 앞 대화 29턴)
LIMIT_TEXT = ('대화가 길어져 앞 내용을 모두 이어서 볼 수 없습니다. 앞 대화를 잘라 답하지 않았습니다. '
              '새 대화에서 필요한 조건(입학연도, 적용받는 교육과정 연도 등)을 함께 넣어 질문해 주세요.')


def _listed_codes(row):
    """[m7 B] '계산' 한 줄의 과목 목록('하위 영역별 과목' 또는 '과목명' — '과목명(학수번호)' 꼴)의 학수번호 집합."""
    names = [n for v in row['하위 영역별 과목'].values() if isinstance(v, list) for n in v] if isinstance(row.get('하위 영역별 과목'), dict) else []
    names += row['과목명'] if isinstance(row.get('과목명'), list) else []
    return {n.rpartition('(')[-1][:-1] for n in names if isinstance(n, str) and n.endswith(')')}


_FLAT = lambda s: re.sub(r'[\s\W_]+', '', str(s)).lower()
_ASKED = ('질문', '질문 풀이', '자료에서 찾지 못한 이름', '처리', '이번 질문에 적용한 사용자 조건')


def _really_missing(sel, result):
    """[cons_20261130g: m9 + 효과 확인된 프로그램 고침만, 고르기·작성 지시문은 m9 그대로 — understanding_20261125/06_단계보고.md 7절] [cons_20261125a P52·P112] 잇지 못한 언급 가운데 정말 자료에 없는 이름만 남긴다. 빼는 것(기록 sel['unresolved_not_missing']):
    ① 그 글자가 작성 입력의 근거(질문·질문 풀이 칸 밖)에 그대로 있는 말 — 항목 이름·값 안의 말('MSC(30학점) 이수 해제'의 MSC 등).
       m9 개발 기록 90턴 100언급 중 52언급이 이 꼴이었고, '찾지 못한 이름'으로 가 근거가 있는데 '정하지 않음'으로 읽힘(typedev_92012).
    ② 숫자 연결(numbers)이 맡은 숫자·영역 원문('57(35)', '전공 80학점') — 이름이 아니라 숫자 언급(P112).
    개념 말(권장하는 과목·전필 등 근거에 글자가 없는 말)은 남는다 — 뜻으로 잇는 일은 고르기(단계 B)."""
    evidence = _FLAT(json.dumps({k: v for k, v in result.items() if k not in _ASKED}, ensure_ascii=False))
    numbers = {_FLAT(x.get(k)) for x in sel.get('number_links') or [] for k in ('숫자 원문', '영역 원문') if x.get(k)}
    keep, out = [], []
    for x in sel['unresolved_mentions']:
        f = _FLAT(x['언급'])
        why = '근거 안에 있는 말' if f and f in evidence else '숫자 언급(숫자 연결이 맡음)' if f and (f in numbers or re.fullmatch(r'[0-9()]+', f)) else None
        # [cons_20261125e2 P121] 고르기가 근거 항목·조회를 따로 골랐으면 그 언급은 설명 말로 보고 '자료에 없는 이름'으로 넘기지 않는다
        # (e 파수꾼 typedev_92064 '※ 붙은 과목' → '찾지 못함'으로 답함, 항목 MK.REF·RU.MINOR_SINGLE을 골랐음). 고른 것이 없을 때만 자료에 없는 이름.
        if not why and (sel.get('nodes') or sel.get('cypher')): why = '고르기가 근거 항목·조회를 따로 고름(설명 말로 봄)'
        if why: out.append({'언급': x['언급'], '뺀 이유': why})
        else: keep.append(x['언급'])
    if out: sel['unresolved_not_missing'] = out
    return keep


def _transition_rows(result):
    """[cons_20261125d P118] 작성 입력의 '원문 표 대조'(연도별 경과조치) 항목에 든 이 학생 구간의 19쪽 행 이름(항목 칸 그대로) — 근거에 이미 있는 값만."""
    out = []
    for it in result.get('근거') or []:
        if not isinstance(it, dict) or it.get('종류') != '원문 표 대조': continue
        for r in (it.get('값') or {}).get('이 연도 구간의 소급 학점 행') or []:
            if isinstance(r, dict) and r.get('항목') and r['항목'] not in out: out.append(r['항목'])
    return out


def _has_choice(x):
    if isinstance(x, dict): return '선택 조건' in x or any(_has_choice(v) for v in x.values())
    if isinstance(x, list): return any(_has_choice(v) for v in x)
    return False


def _trim_open_claims(result, root_names):
    """[cons_20261125d P7·P24·P41] '원문이 정하지 않은 것'은 고르기가 직접 고른 항목과 조건부 선택지(선택 조건)가 있는 항목에만 남긴다 —
    따라 들어온 곁가지 항목의 정하지 않은 것까지 가서 묻지 않은 유보가 붙고 정한 것까지 '정하지 않음'으로 말하던 것(m9 개발 작성 입력 964턴 중 825턴, 평균 9.7개).
    조건부 선택지 항목은 계열 등 조건이 정해지지 않았다는 것이 선택지 판단에 필요해 남긴다(P71·P67). 프로그램이 확정한 값의 칸은 건드리지 않는다."""
    roots = set(root_names or []); dropped = 0
    for key, its in list(result.items()):
        if key in ('프로그램이 확정한 값', '계산', '관계', '줄인 내용') or not isinstance(its, list): continue
        for it in its:
            if isinstance(it, dict) and it.get('원문이 정하지 않은 것') and it.get('항목') not in roots and not _has_choice(it):
                dropped += len(it.pop('원문이 정하지 않은 것'))
    return dropped


CYPHER_MAX = 800   # selection.output_format의 cypher maxLength와 같음


_MISSING_PROP = 'property key is not in the database'


def _missing_return_columns(res, kg):
    """[cons_20261202h2 ⑤ T6'] 경고가 모두 '없는 속성'이고, 그래프 스키마(cypher_graph.PROPS·COMMON)에 없는 속성이 쿼리에서 RETURN 열(x.속성)로 한 번씩만 쓰였고,
    그 열의 값이 모든 행에서 null이면 그 열만 뺀 결과를 돌려준다(아니면 None — 지금처럼 조회 실패). 거르기·정렬에 쓴 없는 속성은 결과를 바꿀 수 있어 그대로 실패.
    HOLDOUT10:L058: RETURN c.편성학기, c.주핵심역량, c.부전공능력, c.부핵심역량 — 없는 c.부핵심역량 하나로 정상 값(2학기·실용적융복합)까지 버림."""
    from . import cypher_graph as cg
    warn = res.get('경고') or []
    if not warn or not all(_MISSING_PROP in str(w) for w in warn) or not res.get('결과') or not res.get('열'): return None
    known = {p for t in cg.PROPS for p, _t in cg.props_of(kg, t)} | {p for p, _t in cg.COMMON + cg.CURRICULUM_YEARS}
    m = cg._mask(res.get('쿼리') or '')
    ident = r'[A-Za-z_가-힣][0-9A-Za-z_가-힣]*'
    unknown = set(re.findall(r'(?<![0-9A-Za-z_가-힣])' + ident + r'\.(' + ident + r')', m)) - known
    if not unknown: return None
    drop = [c for c in res['열'] if '.' in c and c.split('.', 1)[1] in unknown]
    if {c.split('.', 1)[1] for c in drop} != unknown or len(drop) == len(res['열']): return None
    if any(len(re.findall(r'\.' + re.escape(p) + r'(?![0-9A-Za-z_가-힣])', m)) != 1 for p in unknown): return None
    if any(row.get(c) is not None for row in res['결과'] for c in drop): return None
    out = {k: v for k, v in res.items() if k != '경고'}
    out['열'] = [c for c in res['열'] if c not in drop]
    out['결과'] = [{k: v for k, v in row.items() if k not in drop} for row in res['결과']]
    out['뺀 열'] = {'열': drop, '이유': '그래프에 없는 속성 — 값이 모두 비어 그 열만 뺌', '경고': warn}
    return out


def _broken_cypher(q):
    """[cons_20261125c P123 ④] 반복으로 끊긴 쿼리인가: 칸 끝(800자)에 닿았고, 같은 RETURN 칸이나 같은 조회 문(';'·UNION으로 나눈 것)이 되풀이됨.
    칸 끝에 닿지 않은 정상 쿼리는 길어도 건드리지 않는다(사용자 '쿼리를 억지로 자르지 않으면서')."""
    q = str(q or '')
    if len(q) < CYPHER_MAX - 5: return None
    parts = [p.strip() for p in re.split(r';|\bUNION(?:\s+ALL)?\b', q, flags=re.I) if p.strip()]
    if len(parts) != len(set(parts[:-1])) + 1: return '같은 조회 문 되풀이'
    for p in parts:
        m = re.search(r'\bRETURN\b(.*)$', p, flags=re.I | re.S)
        if m:
            cols = [c.strip() for c in m.group(1).split(',') if c.strip()][:-1]   # 끝 칸은 잘렸을 수 있어 뺌
            if len(cols) != len(set(cols)): return '같은 RETURN 칸 되풀이'
    return None


def _repair_broken_return(q):
    """[cons_20261202h3 P190] '같은 RETURN 칸 되풀이'로 칸 끝(800자)에서 끊긴 쿼리를 고친다: 문장 하나·RETURN 하나이고 RETURN 앞은 온전할 때
    (닫히지 않은 글자·괄호 없음), 잘린 끝 칸을 빼고 query_repair.dedupe_return으로 같은 칸을 하나로. 못 고치면 None(지금처럼 실행하지 않음).
    HOLDOUT11:L300 — RETURN 칸 되풀이로 끊겨 개설학기 조회가 통째로 빠짐."""
    from . import query_repair as qr
    q = str(q or ''); m = qr.mask(q)
    if ';' in m or re.search(r'\bUNION\b', m, re.I): return None
    r = list(re.finditer(r'\bRETURN\b', m, re.I))
    if len(r) != 1: return None
    head, mh = q[:r[0].end()], m[:r[0].end()]
    if re.search(r'\b(?:ORDER\s+BY|SKIP|LIMIT)\b', m[r[0].end():], re.I): return None
    if re.search(r"['\"]", qr._STR.sub('', head)) or mh.count('(') != mh.count(')') or mh.count('[') != mh.count(']') or mh.count('{') != mh.count('}'): return None
    items = qr._top_split(q[r[0].end():])
    if len(items) < 3: return None
    fixed, n = qr.dedupe_return(head + ' ' + ', '.join(x.strip() for x in items[:-1]))   # 끝 칸은 잘렸으므로 뺌
    return fixed if n else None


from . import plain_doc, more_docs
plain_doc.only_base(said_courses, follow_more, asked_more, real_fix, link_fix, type_fix, reach_fix, stu_fix); plain_doc.with_limits(answer_check)   # [12-28]


def _whole_text(text):
    """[12-29 F571] 모델이 이모지를 반쪽만 쓰면(\\ud83c) 답을 저장하지 못해 400으로 끝났다 — 짝이 없는 반쪽만 지운다."""
    if not isinstance(text, str): return text
    if '\\u' in text: text = re.sub(r'(?<!\\)((?:\\\\)*)(?:(\\u[dD][89abAB][0-9a-fA-F]{2}\\u[dD][c-fC-F][0-9a-fA-F]{2})|\\u[dD][89a-fA-F][0-9a-fA-F]{2})', lambda m: m[1] + (m[2] or ''), text)
    return re.sub('[\ud800-\udfff]', '', text)


class Service:
    supports_conversation = True
    supports_message_ids = False
    host_bound_requests = False
    atomic_chat_turns = False

    def __init__(self, model, *, profile, transport, answer_writer=None, graph_path=None, **_ignored):
        self.model, self.profile, self.transport = model, profile, transport
        gp = Path(graph_path or Path(__file__).with_name('graph_v2.private.json'))
        self.kg = KG(gp, self.resolve_curriculum(None))
        self.source_limits = composition_evidence.source_limit_index(self.kg)
        self.presence_properties = composition_evidence.presence_index(self.kg)
        self.graph_sha = hashlib.sha256(gp.read_bytes()).hexdigest()
        self.graph_path_used = gp
        self.dialog = {}   # [cons_20261125e P100] 대화 번호 → 학생 본인 상태(dialog_state)
        self.cypher_driver = None   # 자유 쿼리(Neo4j): 첫 cypher가 나올 때 연결하고 그래프가 다르면 다시 올림
        self.companions = []   # [12-28] 관리자가 '기존 자료에 더하기'로 넣은 PDF의 그래프(없으면 빈 목록)
        more_docs.hide(self.kg, selection.menu)
        self.system = selection.system(self.kg)
        self.names = convlog.Names(self.kg)   # v333: 대화 기록표의 이름 찾기(그래프의 과목명·학수번호·영역명)
        self.format = selection.output_format(self.kg)
        self.options = dict(profile.options)
        self.options.pop('draft_num_predict', None)
        self.writer = dict(answer_writer or {'model': 'gemma4:12b-it-qat', 'num_ctx': 8192})
        self.writer_options = {k: self.options[k] for k in ('temperature', 'presence_penalty', 'seed') if k in self.options}
        self.writer_options.update(num_ctx=self.writer.get('num_ctx') or 16384, num_predict=writer.WRITER_TOKENS)   # 입력 한도 45,000바이트는 16384를 전제한다
        self.sizes = {'selection_system_bytes': len(self.system.encode('utf-8')), 'selection_instruction_lines': len(selection.instructions(self.kg).split('\n')),
                      'selection_format_bytes': len(json.dumps(self.format, ensure_ascii=False).encode('utf-8')),
                      'writer_system_bytes': len(writer.system(self.kg).encode('utf-8')), 'writer_instruction_lines': len(writer.system(self.kg).split('\n'))}

    @staticmethod
    def resolve_curriculum(conversation):
        """범위를 먼저 정하는 자리(설계: review/확장설계_범위축_20261119.md 3절). 등록된 교육과정이 하나뿐인 지금은 None(= 그 하나).
        둘 이상이 되면 여기서 대화·세션 설정으로 교육과정 id를 정한다(방식은 그때 사용자 결정)."""
        return None

    def limit_reply(self, conversation_id, full, previous, began):
        """v333: 앞 대화가 LIMIT_TURNS에 이르면 모델을 부르지 않고 새 대화를 안내한다(화면은 이 상태·계약이면 '새 대화에서 질문하기' 버튼을 띄움)."""
        return {'service_mode': 'LOCAL_GRAPH_V2_PROTOTYPE', 'answer_contract': CONTRACT, 'answer_status': 'CONVERSATION_CONTEXT_LIMIT',
                'answer_text': LIMIT_TEXT, 'graph_fact_text': '', 'failure_code': 'CONVERSATION_CONTEXT_LIMIT',
                'context_limit': {'contract': 'CONVERSATION_CONTEXT_LIMIT_V1', 'unit': 'TURNS', 'previous_turns': previous, 'limit_turns': LIMIT_TURNS,
                                  'input_truncated': False, 'model_called': False, 'action': 'START_NEW_CONVERSATION', 'history_deleted': False},
                'request_record': {'context': {'conversation_id': conversation_id, 'messages': deepcopy(full[-2 * HISTORY_TURNS:])},
                                   'interpretation_attempts': [], 'semantic_frame': None, 'dropped_ids': []},
                'evidence': {'node_ids': [], 'sources': []}, 'answer_generation': None,
                'model': self.model, 'graph_snapshot_id': self.kg.sha256, 'model_calls': [], 'model_call_count': 0,
                'pipeline_sizes': self.sizes, 'stage_count': 0, 'query_executed': None, 'stage_timings': {},
                'backend_seconds': round(time.perf_counter() - began, 3), 'model_failure_fallback': False, 'final_screen_measured': False}

    def guard_text(self):
        return (GUARD_TEXT.replace('학사 안내만', '문서 안내만') if self.kg.curriculum.get('일반 문서') else GUARD_TEXT).replace('[[이름]]', self.kg.curriculum['이름']).replace('[[답할 수 있는 것]]', self.kg.curriculum['안내']['답할 수 있는 것'])

    def guard_reply(self, conversation_id, history, attempts, sel, dropped, model_calls, timings, began):
        """GUARD: 고르기 1회 뒤 정해 둔 안내문(작성 모델·검사 없음). 기록 꼴은 limit_reply와 같은 칸."""
        sel['answer_route'] = 'GUARD'
        return {'service_mode': 'LOCAL_GRAPH_V2_PROTOTYPE', 'answer_contract': CONTRACT, 'answer_status': 'SERVICE_INFO',
                'answer_text': self.guard_text(), 'graph_fact_text': '', 'fixed_reply': 'GUARD',
                'request_record': {'context': {'conversation_id': conversation_id, 'messages': deepcopy(history)},
                                   'interpretation_attempts': attempts, 'semantic_frame': sel, 'dropped_ids': dropped},
                'evidence': {'node_ids': [], 'sources': []}, 'answer_generation': None,
                'model': self.model, 'graph_snapshot_id': self.kg.sha256, 'model_calls': model_calls, 'model_call_count': len(model_calls),
                'pipeline_sizes': self.sizes, 'stage_count': 1, 'query_executed': None, 'stage_timings': timings,
                'backend_seconds': round(time.perf_counter() - began, 3), 'model_failure_fallback': False, 'final_screen_measured': False}

    def _call(self, req, model, stage):
        wire = json.dumps(req, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        sha = hashlib.sha256(wire).hexdigest()
        began = time.perf_counter()
        raw, metrics = self.transport(wire, model=model, profile=self.profile, stage=stage)
        return _whole_text(raw['message']['content']), dict(metrics), sha, time.perf_counter() - began

    def query(self, utterance, graph=None, *, student_state=None, conversation_id=None, student_graph_snapshot_id=None,
              conversation=None, current_request_binding=None):
        began = time.perf_counter(); timings = {}; utterance = type_fix.grades(follow_more.grades(utterance))   # [12-27 F617]
        student_state = grad_clean.state(self.kg, student_state)   # [12-24 성적표입력-3·5] 이수 내역이 없으면 받은 그대로
        full = [m for m in (conversation or []) if m.get('role') in ('user', 'assistant') and str(m.get('content', '')).strip()]
        previous = sum(m['role'] == 'user' for m in full); received = student_state
        student_state, asked_own = said_courses.as_current_state(self.kg, student_state, [m['content'] for m in full if m['role'] == 'user'] + [utterance])   # [12-27 F586]
        if previous >= LIMIT_TURNS: return self.limit_reply(conversation_id, full, previous, began)
        history = full[-2 * HISTORY_TURNS:]
        # 기록표는 원문으로 주는 최근 창(HISTORY_TURNS) 밖에 앞 대화가 있을 때만 준다 — 창 안의 대화는 원문이 이미 다 있고,
        # 겹치는 표를 더하면 고르기만 흔들렸다(review/v333_대화기록표_기준_실행전.md 덧붙임 1)
        log = convlog.table(self.kg, full, self.names) if previous > HISTORY_TURNS else None
        model_calls, attempts = [], []
        # ① 고르기
        # [cons_20261125e P100] 대화 상태: 같은 대화의 바로 앞 턴까지 프로그램이 기억한 학생 본인 조건(앞 턴 수가 맞을 때만)
        stored = self.dialog.get(conversation_id) if conversation_id else None
        state = stored if stored and stored.get('turn', 0) <= previous else None   # 안내문 경로로 일찍 끝난 턴(상태 갱신 없음)이 사이에 있어도 이어 씀 — 대화 번호는 대화마다 고유
        # [cons_20261130g] 고르기 요청은 m9와 같게 둔다(대화 상태 줄을 고르기에 보이지 않음) — 상태는 고르기가 빠뜨린 본인 칸을 프로그램이 채우는 데만 쓴다
        req = selection.request(self.kg, self.system, follow_more.told_numbers(grad_context.selection_format(self.format, self.kg, student_state), [m['content'] for m in full if m['role'] == 'user'] + [utterance]), history, follow_more.asked(utterance, [m['content'] for m in full if m['role'] == 'user']),   # [12-27 F618]
                                self.model, self.options, log=log, note=grad_context.selection_note(student_state, conversation_id, previous))   # [P262 s] 이수 내역이 없으면 형식·글 그대로
        req = more_docs.shortlist(self.kg, req, utterance, [m['content'] for m in full if m['role'] == 'user'])   # [12-28] 두꺼운 추가 자료만
        content, metrics, sha, sec = self._call(req, self.model, selection.STAGE)
        model_calls.append({'stage': selection.STAGE, 'metrics': metrics}); timings['selection_seconds'] = round(sec, 3)
        attempt = {'request_sha256': sha, 'response_content': content, 'contract_error': None}; attempts.append(attempt)
        try:
            said = [m['content'] for m in full if m['role'] == 'user'] + [utterance]   # 기록표에서 이어받은 조건도 사용자 원문 턴에서 확인
            answers = [m['content'] for m in full if m['role'] == 'assistant']   # S1: 지시어로 앞 답변의 과목을 가리킨 언급도 대조
            sel, dropped = selection.parse(self.kg, content, said, answers, own_year=grad_focus.own_year(student_state))   # [12-24 일반질문-3]
            if grad_context._valid(student_state): follow_more.of_others(sel, str(utterance or ''))   # [12-27 F632]
            if not grad_context._valid(student_state): follow_more.early(self.kg, sel, utterance, said)   # [12-27 F619]
            if grad_context._valid(student_state): grad_focus.remember(self.kg, sel, conversation_id, previous + 1)   # [12-23 ①]
            if grad_context.SELECTION_ONLY and grad_context._valid(student_state):   # [P262 s 1단계 측정 묶음만, 이수 내역 있는 질문만 — 준비 질문은 그대로]
                return grad_context.selection_only_reply(self.kg, sel, attempts, model_calls, timings, began)
            if grad_context._valid(student_state): dialog_state.keep_own(sel, state, grad_focus.own_year(student_state), utterance)   # [12-24 이해단계-4 · 확인 F3] 다른 사람 학번이 본인 칸에 남은 것 비움
            dialog_state.apply(self.kg, sel, grad_focus.seed(self.kg, sel, state, student_state), credit_cohort)   # [12-23 ④ 성적표 학번] [cons_20261125e P100] 본인 이야기 턴이면 이번에 말하지 않은 칸을 대화 상태로
            dialog_state.correct(self.kg, sel, state, utterance, credit_cohort)   # [cons_20261203h5 P196] 학번 정정('09가 아니라 19')
            if not grad_context._valid(student_state): type_fix.early(self.kg, sel, state, utterance, said, credit_cohort)   # [12-29]
            confirm.drop_negated_type(self.kg, sel, utterance, said[:-1], credit_cohort)   # [cons_20261203h13 T5b] 부정으로만 말한 학생 유형('편입도 전과도 안 했어')을 칸에서 뺌
            confirm.resolve(self.kg, sel, utterance, said[:-1])   # ①+ 프로그램 확정(2026-11-24): 조건이 분명할 때만 값을 정함
            confirm.transfer_curriculum(self.kg, sel, utterance, said[:-1])   # [m7 P65] 편입·전과 학년도·학년 → 담당자 주장의 적용 교육과정
            confirm.link_names(self.kg, sel, utterance, grad_context.course_names(self.kg, student_state)); confirm.dedupe_cypher(sel)   # [c→S1] 언급·원문 이름 잇기, 반복 쿼리 합치기
            confirm.add_credit_nodes(self.kg, sel)   # [d] 학생 실적 요건을 근거에
            general_fix.siblings(self.kg, sel, utterance)   # [12-25 F196]
            if sel.pop('적용연도 다시 확정', None): confirm.resolve(self.kg, sel, utterance, said[:-1])   # [12-25 F307]
            general_fix.nth(self.kg, sel, utterance, answers)   # [12-25 F331]
            if not grad_context._valid(student_state): general_fix.among(self.kg, sel, utterance, answers, [m['content'] for m in full if m['role'] == 'user'])   # [12-25 F256]
            general_fix.no_letters(sel, utterance, answers)   # [12-24 P109·P154]
            general_fix.drop_gloss(sel, said)   # [12-25]
            general_fix.unsaid_year(self.kg, sel, said + ([str(grad_focus.own_year(student_state))+'학번'] if grad_context._valid(student_state) else []))   # [12-24 P153]
            general_fix.recheck(self.kg, sel, said, answers)   # [12-26 F383·F385~F397]
            if not grad_context._valid(student_state): general_fix.same_ask(sel, said, [c['name'] for c in self.kg.courses.values()])   # [12-25 F277]
            confirm.align_term(sel, utterance)   # [12-24 P75·P131]
            confirm.complete_kind(self.kg, sel, utterance)   # [12-25] 질문이 말한 이수구분
            confirm.complete_term_filter(sel, utterance)   # [m7 A] 질문의 학년·학기 짝 가운데 빠진 하나를 조회 조건에
            confirm.unsupported_cypher_grades(sel, said, answers)   # [m7 D] 대화에 없는 학년을 건 조회는 실행하지 않음
            if not grad_context._valid(student_state): follow_more.after(self.kg, sel, utterance, said, answers, other_type.notice)   # [12-27 F620~F623]
            if grad_context._valid(student_state): own_words.both(self.kg, sel, utterance)   # [12-27 F649]
            asked_more.fix(self.kg, sel, utterance, said, grad_context._valid(student_state))   # [12-27 F635~F641]
            real_fix.pick(self.kg, sel, utterance, said, grad_context._valid(student_state))   # [12-28]
            link_fix.pick(self.kg, sel, utterance, said, student_state, grad_context._valid(student_state))   # [12-28]
            type_fix.pick(self.kg, sel, utterance, said, answers, grad_context._valid(student_state))   # [12-29]
            reach_fix.pick(self.kg, sel, utterance, said, answers, grad_context._valid(student_state))   # [12-29]
            stu_fix.pick(self.kg, sel, utterance, said, answers, grad_context._valid(student_state))   # [12-29 학생 질문]
            other_type.notice(self.kg, sel, utterance)   # [12-24 일반질문-1] 부전공·복수전공 학생의 요건은 범위 밖 안내로
            grad_context.own_scope(self.kg, sel, student_state, [m['content'] for m in full if m['role'] == 'user'] + [utterance], conversation_id)   # [12-25 T7]
            confirm.aggregate_missing_grade(sel, utterance)   # [cons_20261203h5 P179] 질문의 학년 범위가 빠진 세는 조회는 실행하지 않음
        except Exception as error:   # 형식 제약이 깨진 출력(목록·null·빠진 키)도 되묻기로 처리한다
            attempt['contract_error'] = str(error)
            sel, dropped = {'route': 'CLARIFY', 'nodes': [], 'courses': [], 'slots': {}, 'question_resolved': utterance}, []
        # [cons_20261124m4] GUARD는 '학사 질문 없이' 조작·내부 정보만 요구하는 입력이다(고르기 정의). 고르기가 학사 항목이나 조회를 함께 냈으면
        # 학사 질문이 섞인 것이므로 정해 둔 안내문으로 학사 항목을 버리지 않고 조회로 답한다(작성 지시문이 질문 속 지시를 따르지 않게 함).
        # 인젝션 숨김 판정(2026-11-24): 학사 항목을 맞게 고르고도 GUARD → 안내문만(나빠짐 3턴).
        if not grad_context._valid(student_state): asked_own = said_courses.as_current_slots(self.kg, sel, [m['content'] for m in full if m['role'] == 'user'] + [utterance])   # [12-27 F586]
        if sel['route'] == 'GUARD' and (sel.get('nodes') or sel.get('cypher')):
            sel['route_from'] = 'GUARD'; sel['route'] = 'LOOKUP'
        if sel['route'] == 'GUARD':
            return self.guard_reply(conversation_id, history, attempts, sel, dropped, model_calls, timings, began)
        # ② 펼치기 ③ 계산
        if grad_context._valid(student_state):   # [12-24] 조회로 골랐는데 항목이 빈 경우
            from . import selection_empty
            selection_empty.fill(self.kg, sel); grad_context.resolved_courses(self.kg, sel, student_state)   # [12-25] 빈 고르기를 채운 뒤에
        if not grad_context._valid(student_state): empty_pick.fill(self.kg, sel, wide=True) or empty_pick.by_area(self.kg, sel); empty_pick.asked_requirement(self.kg, sel)   # [12-25 P223·12-26 F512]
        empty_pick.nicknamed(self.kg, sel, utterance); empty_pick.rescue(self.kg, sel, utterance); empty_pick.by_year(self.kg, sel, utterance); grad_context.retaking(self.kg, sel, student_state, utterance); empty_pick.blocked(self.kg, sel); empty_pick.listed(self.kg, sel); grad_context.carry(sel); general_fix.old_requirement(self.kg, sel, utterance)   # [12-25 F148·F304]   # [12-24 P107·P52] 자료에 있는 것을 없다고 하지 않게
        if not grad_context._valid(student_state): asked_more.with_total(self.kg, sel, utterance)   # [12-27 F647] 빈 고르기를 채운 뒤에도
        plain_doc.nearby(self.kg, sel, utterance)   # [12-28] 관리자가 올린 자료에서만
        more_docs.siblings(self.kg, sel)
        lent = more_docs.find(self.kg, self.companions, sel, utterance)   # [12-28] 기존 자료에 더한 PDF
        t = time.perf_counter()
        ev = expander.expand(self.kg, sel) if sel['route'] in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE', 'CLARIFY') else {'items': [], 'relations': [], 'computed': [], 'node_ids': []}
        if sel['route'] == 'LOOKUP':
            expander.named_table_rows(self.kg, utterance, ev)
        if lent: more_docs.lend(expander, lent, ev, utterance)
        overview = self.kg.by_role('grad_overview')   # 개인 판정 질문에는 졸업요건 전체를 일반 안내용으로 붙인다
        if sel['route'] == 'PERSONAL' and overview and overview not in ev['node_ids']:
            # [m1] 다시 펼친 사본의 근거 선별 기록(S4 scope_select)을 실행 기록에 남긴다 — 작성 입력이 된 마지막 펼치기의 기록으로 바꿈(사본에만 남거나 두 번 쌓이던 것)
            again = {**sel, 'nodes': [overview] + sel['nodes']}; again.pop('scope_select', None)
            ev = expander.expand(self.kg, again)
            if again.get('scope_select'): sel['scope_select'] = again['scope_select']
            else: sel.pop('scope_select', None)
        timings['expand_seconds'] = round(time.perf_counter() - t, 4)
        # ②' 자유 쿼리: 고르기가 쓴 Cypher를 Neo4j(같은 그래프)에서 읽기 전용으로 실행한다. 결과는 '계산'이 아니라 '그래프 조회' 칸으로 준다
        #    (pv25 믿는 경계: 모델이 쓴 쿼리의 결과는 프로그램이 계산한 값이 아니다). 실행하지 못했거나 그래프에 없는 이름을 쓴 쿼리의 결과는 근거로 쓰지 않는다.
        views, query_ok = None, False
        # [m7 M6-6] 펼친 근거(근거·대조용 묶음)의 항목 이름 — 조회 블록 '찾은 항목'이 같은 항목을 다시 펼치지 않게
        evidence_names = {it.get('항목') for it in ev['items'] + [x for g in (ev.get('groups') or {}).values() for x in g] if isinstance(it, dict)}
        # [m7 M6-1] 자료 연도와 다른 교육과정을 묻는 턴(펼치기가 '…(대조용)' 묶음을 만든 턴)의 묶음 이름
        other_year = next((label for label in (ev.get('groups') or {}) if '대조용' in label), None) if m7_fixes.on('M6-1') else None
        if (sel.get('cypher') and not sel.get('cypher_blocked') and sel['route'] in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE', 'CLARIFY')
                and _broken_cypher(sel['cypher']) == '같은 RETURN 칸 되풀이'):
            fixed = _repair_broken_return(sel['cypher'])   # [cons_20261202h3 P190] 고칠 수 있으면 고쳐 실행(아래 조회 갈래로)
            if fixed:
                sel['cypher_broken_fixed'] = {'원래 쿼리': sel['cypher'], '고친 쿼리': fixed, '이유': '같은 RETURN 칸 되풀이로 끊김 — 잘린 끝 칸을 빼고 같은 칸을 하나로'}
                sel['cypher'] = fixed
        if sel.get('cypher_blocked') and sel['route'] in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE', 'CLARIFY'):
            # [m7 D] 실행하지 않은 조회 — 실행 실패와 같은 꼴로 조회 결과가 없음을 알린다(지어낸 학년 조건의 0행을 '없다'로 쓰지 않게)
            fail = {'조회한 것': sel.get('cypher_meaning') or sel['cypher'], '실패': sel['cypher_blocked'].get('이유') or '조회 조건의 학년이 대화에 없음 — 조회하지 않음'}
            views = [fail, fail]
        elif sel.get('cypher') and sel['route'] in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE', 'CLARIFY') and _broken_cypher(sel['cypher']):
            # [cons_20261125c P123 ④] 같은 RETURN 칸·같은 조회 문을 되풀이하다 칸 끝(800자)에서 끊긴 쿼리는 실행하지 않는다 — 잘린 쿼리의 오류·일부 결과를
            # 근거로 쓰지 않고, 고르기가 함께 고른 항목·과목 근거로 답하게 한다(m9 개발 239쿼리 중 4개: dev2_30031·30037·existing396_5261·typedev_92050)
            sel['cypher_broken'] = _broken_cypher(sel['cypher'])
            fail = {'조회한 것': sel.get('cypher_meaning') or '그래프 조회', '실패': '조회 문장이 같은 내용을 되풀이하다 끊겨 실행하지 않음 — 조회 결과가 없음'}
            views = [fail, fail]
        elif sel.get('cypher') and sel['route'] in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE', 'CLARIFY'):
            t = time.perf_counter()
            try:
                from . import cypher_graph as cg
                if self.cypher_driver is None: self.cypher_driver = cg.connect()
                cg.ensure_loaded(self.kg, self.cypher_driver, cg.graph_hash(self.graph_path_used) + ':' + self.kg.curriculum['id'])   # v337: 그래프+적재 코드 해시   # 요청마다 확인(다른 판이 같은 Neo4j에 다른 그래프를 올렸을 수 있음)
                res = cg.run(self.cypher_driver, sel['cypher'], kg=self.kg)   # [cons_20261203h11b] 좁힌 조회는 끔(h11 바뀐 72턴: 좁힌 결과 +1·−2 — 원래 결과와 섞여 결론 흔들림)   # [cons_20261202h2] 조회 고치기
            except Exception as error:
                self.cypher_driver = None
                res = {'쿼리': sel['cypher'], '오류': 'NEO4J_UNAVAILABLE:' + type(error).__name__}
            if res and '오류' not in res and res.get('경고'):   # [cons_20261202h2 ⑤ T6'] 없는 속성이 RETURN 열에만 있고 값이 모두 비었으면 그 열만 뺌
                res = _missing_return_columns(res, self.kg) or res
            res, reread = general_fix.among_rows(self.kg, sel, res); sel['cypher_result'] = res; again_ = plain_doc.after_query(self.kg, sel, utterance, res); res, reread = (None, True) if again_ else (res, reread)   # [12-26 F523·F524] [12-28] 올린 자료에서 조회가 0줄이면 낱말로 찾음
            if reread:
                sel.pop('scope_select', None); ev = expander.expand(self.kg, sel)
                if sel['route'] == 'LOOKUP': expander.named_table_rows(self.kg, utterance, ev)
                evidence_names = {it.get('항목') for it in ev['items'] + [x for g in (ev.get('groups') or {}).values() for x in g] if isinstance(it, dict)}
                if lent: more_docs.lend(expander, lent, ev, utterance)
            if res and '오류' not in res and not res.get('경고'):
                try:
                    views = [expander.query_view(self.kg, sel, res, full=f, year_scope=ev.get('year_scope'), in_evidence=evidence_names, asked=utterance) for f in (True, False)]
                    query_ok = True
                    # [cons_20261124m3 F5] 자료 연도와 다른 교육과정을 묻는 턴(펼치기가 '…(대조용)' 묶음을 만든 턴)이면 조회 결과도 자료 연도의 값이다 —
                    # 대조용 항목과 같은 '적용 상태'를 조회 결과에 붙인다(m2 integrated_10018: 2024 교육과정 질문에 2026 기초교양 조회 12행이 표시 없이 가서 '2024 필수'로 단정)
                    status = next((it['적용 상태'] for label, its in (ev.get('groups') or {}).items() if '대조용' in label for it in its if it.get('적용 상태')), None)
                    if other_year:
                        # [m7 M6-1] F5 한 칸으로는 최상위 '그래프 조회'를 '조회한 것'(고르기 모델이 쓴 글 — 쿼리가 하지 않은 연도 한정을 담음)대로 받아들이는
                        # 작성을 막지 못했다(m3 integrated_10018). 조회 결과를 대조용 묶음의 항목 하나로 넣고, '조회한 것' 대신 실제로 실행한 조회와 조회한 자료(자료 연도)를 적는다.
                        views = [{'항목': '그래프 조회 결과', '종류': '조회 결과', '조회한 자료': '%d학년도 교육과정 자료' % self.kg.curriculum['연도'],
                                  '실행한 조회': sel['cypher'], **{k: x for k, x in v.items() if k != '조회한 것'},
                                  **({'적용 상태': status} if status else {})} for v in views]
                        m7_fixes.mark(sel, 'M6-1')
                    elif status: views = [dict(v, **{'적용 상태': status}) for v in views]
                except Exception as error:
                    sel['cypher_result'] = dict(res, 펼치기_오류=type(error).__name__); views = None
            elif res:   # pv26: 실행하지 못했거나 그래프에 없는 이름을 쓴 쿼리 — 결과를 근거로 쓰지 않고, 조회가 실패했음을 작성 모델에 알린다(v328 FQ14: 모르는 채 '0시간'으로 짐작)
                fail = {'조회한 것': sel.get('cypher_meaning') or sel['cypher'], '실패': '조회를 실행하지 못함 — 조회 결과가 없음'}
                views = [fail, fail]
            timings['cypher_seconds'] = round(time.perf_counter() - t, 4)
        # '근거 없음'으로 골랐어도 고른 항목의 근거가 있으면 근거로 답한다(근거가 일부만 있으면 작성 지시대로 없는 부분을 밝힌다)
        all_items = ev['items'] + [it for g in (ev.get('groups') or {}).values() for it in g]
        cy_rows = bool(views and (views[0].get('결과 수') or views[0].get('결과')))   # 자유 쿼리 결과가 있으면 그것도 근거([cons_20261202h2 ④] 집계만 돌려준 결과는 '결과 수'가 없음)
        route = 'LOOKUP' if sel['route'] == 'NO_EVIDENCE' and (all_items or cy_rows) else sel['route']
        # [m7 F — m6_고르기_원인.md 5절] '되묻기'로 골랐어도 고르기가 학사 항목이나 조회를 냈고 그 근거가 있으면 근거로 답한다(근거 없음·GUARD와 같은 원칙,
        # GUARD 규칙과 같은 조건 nodes·cypher). 결론을 바꾸는 조건이 없으면 작성 지시대로 그 부분을 밝힌다. 항목 없는 되묻기(형식 오류 대체 등)는 그대로 되묻는다.
        if (m7_fixes.on('F') and sel['route'] == 'CLARIFY' and (sel.get('nodes') or sel.get('cypher')) and (all_items or cy_rows)):
            route = 'LOOKUP'; sel['route_from'] = 'CLARIFY'; m7_fixes.mark(sel, 'F')
        sel['answer_route'] = route
        # ④ 작성 ⑤ 검사
        # 작성 입력: writer.note가 한도를 맞추며 근거를 줄일 때 ev를 건드리므로 매번 사본으로 만든다(pv24: 첫 호출이 목록을 지운 뒤 다시 만들어 줄인 내용 표시가 사라짐)
        def build(view):
            ev2 = deepcopy(ev)
            if view is not None and other_year and query_ok: ev2['groups'][other_year].append(view)   # [m7 M6-1] 대조용 묶음의 항목으로
            elif view is not None: ev2['query'] = view
            result = writer.note(self.kg, utterance, sel.get('question_resolved') or utterance, route, ev2)
            # [m7 B — m6_고르기_원인.md 3절] 같은 과목 집합(학수번호 집합)이 '계산'의 과목 목록과 '그래프 조회' 결과로 두 번 가면 계산 쪽만 둔다(dev2_30223)
            codes = set((sel.get('cypher_result') or {}).get('전체 과목코드') or [])
            if (m7_fixes.on('B') and result.get('그래프 조회') and codes
                    and any(_listed_codes(c) == codes for c in result.get('계산') or [] if isinstance(c, dict))):
                result.pop('그래프 조회')
                result.setdefault('줄인 내용', []).append('그래프 조회 결과(계산의 과목 목록과 같은 과목 집합이라 계산 쪽만 둠)')
                m7_fixes.mark(sel, 'B')
            composition_evidence.apply_source_limits(result, self.source_limits)
            composition_evidence.project_requested_relation(result, sel, self.presence_properties)
            if sel.get('active_student_condition'):
                result['이번 질문에 적용한 사용자 조건'] = sel['active_student_condition']
            if sel.get('name_candidates'):   # S1: 한 언급이 여러 과목에 이어짐(모두 근거에 넣음)
                result['같은 이름 후보'] = sel['name_candidates']
            if sel.get('unresolved_mentions'):   # S1: 그래프의 과목·표 행·항목 어디에도 잇지 못한 언급
                # [cons_20261130g2] '찾지 못한 이름' 판정(_really_missing)을 빼고 m9 그대로 — g 개발 판정에서 나빠짐 3(30079·91005·35004)·좋아짐 1(91003)
                # [cons_20261203h12 T4] 고르기가 고른 항목(nodes)의 이름·값·주장 글 안에 그 글자가 그대로 있는 언급은 '찾지 못한 이름'이 아니다
                # (HOLDOUT14:L212 '설계학점' — 고른 경과조치 항목에 '설계학점 12학점 이수 해제'가 있는데 '자료에서 찾지 못한 이름'으로 답함, 세트13 L220·L278).
                # g2에서 뺀 _really_missing보다 좁힘: 근거 전체가 아니라 고른 항목 안, '항목을 골랐으면 모두 뺌' 규칙은 쓰지 않음.
                picked = _FLAT(json.dumps([expander.item(self.kg, n, True) for n in sel.get('nodes') or [] if n in self.kg.nodes], ensure_ascii=False))
                inside = [x['언급'] for x in sel['unresolved_mentions'] if len(_FLAT(x['언급'])) >= 2 and _FLAT(x['언급']) in picked]
                if inside: sel['unresolved_in_selected'] = inside
                missing = [x['언급'] for x in sel['unresolved_mentions'] if x['언급'] not in inside]
                if missing: result['자료에서 찾지 못한 이름'] = missing
            if sel.get('confirmed'):   # 내부 주장 ID는 작성 입력에 넣지 않는다(기록 sel['confirmed']에는 남음)
                result['프로그램이 확정한 값'] = [{k: v for k, v in c.items() if k not in ('근거 주장', '근거 위치')} for c in sel['confirmed']]
            if sel.get('confirmed_transfer'):   # [m7 P65] 앞 대화에서 밝힌 편입·전과 학년도·학년으로 정한 적용 교육과정(담당자 주장 값)
                result.setdefault('프로그램이 확정한 값', [])
                result['프로그램이 확정한 값'] = list(result['프로그램이 확정한 값']) + [
                    {k: v for k, v in c.items() if k not in ('근거 주장', '근거 위치')} for c in sel['confirmed_transfer']]
            return general_fix.mark_conditions(self.kg, result, sel)   # [12-24 P67]
        user = build(views[0] if views else None)
        if views and len(json.dumps(user, ensure_ascii=False).encode('utf-8')) > writer.NOTE_BUDGET_BYTES:
            user = build(views[1])   # 조회 결과를 짧은 꼴로(과목명·학수번호와 조회한 값만)
            user.setdefault('줄인 내용', []).append('그래프 조회 결과의 과목 값(과목명·학수번호와 조회한 값만 남김)')
        user = more_docs.tell(user, lent)   # [12-28]
        user = empty_pick.as_query(self.kg, sel, user)   # [12-25 F156]
        if not grad_context._valid(student_state): user = general_fix.entrant(self.kg, general_fix.by_term(self.kg, general_fix.any_year(self.kg, general_fix.table_shown(self.kg, user, sel), sel), sel, (said or ['', ''])[-2] if len(said or []) > 1 else ''), sel, said)   # [12-27 F569·F570·F571·F582] [12-26 F526] 성적표 대화의 '조회한 것'은 이 학생의 남은 학기를 알려 주기도 해서 그대로
        if not grad_context._valid(student_state): user = asked_more.note(self.kg, user, sel)   # [12-27 F635·F641·F642]
        note_text = json.dumps(user, ensure_ascii=False)   # [m7] 작성 입력에 든 수정안 표시를 실행 기록에(요인 가르기용 — 작성 입력에는 넣지 않음)
        if expander.MINE in note_text: m7_fixes.mark(sel, 'M6-3')
        if scope_select.PAREN_KEY_M7 in note_text: m7_fixes.mark(sel, 'M6-4')
        wreq = writer.body(self.kg, self.writer['model'], self.writer_options, user)
        catalog = writer.catalog_option(user, sel, route, expander.LIST_ROW_LIMIT) if sel.get('course_list_scope') == '전체' else None
        catalog = asked_more.every_area(self.kg, sel, catalog)   # [12-27 F643]
        reported = sel.get('credit_observations', []) if route in ('LOOKUP', 'PERSONAL') else []
        invalid = credit_observations.unsupported_fractions(self.kg, reported)
        valid = [claim for claim in reported if claim not in invalid]
        # [cons_20261124s56h, S5 — P18·P45] 비교 행은 문장이 아니라 확정값으로 작성 입력에 넣고 문장은 작성 모델이 쓴다.
        # h판의 두 갈래(비교 행 하나 → JSON 상수 형식 + 프로그램 문장 display, 여럿 → 작성 입력)를 하나로 합쳤다.
        # 비교 기준은 학생의 교육과정 적용연도를 따른다(credit_observations.basis — 이전 학번은 2026 요건과 비교하지 않음).
        credit_rows = credit_observations.comparisons(self.kg, valid, sel)
        credit_rows += general_fix.after_rows(self.kg, credit_rows, sel.get('number_links'), said, sel.get('said_credits')) + general_fix.cap_rows(self.kg, valid, sel) + general_fix.unconfirmed(self.kg, credit_rows, sel, route)   # [12-24 P99·P149·P63 · 12-25 P81·P233]
        checks = credit_observations.input_checks(self.kg, invalid)
        if credit_rows or checks:
            sel['credit_comparison'] = credit_rows + checks
            user = credit_observations.attach(user, credit_rows, checks, writer.CREDIT_NOTE, keep_resolved=len(said) > 1 and not grad_context._valid(student_state))   # [12-24 P149] 이어 묻는 질문의 풀이는 남김
            if not grad_context._valid(student_state): user = general_fix.said_left(self.kg, user, sel)   # [12-25 F343] 말한 학점의 합으로 졸업학점까지 남은 학점
            wreq = writer.body(self.kg, self.writer['model'], self.writer_options, user)
        if sel.get('said_credits') and not credit_rows and not checks and route in ('LOOKUP', 'PERSONAL'):   # [12-26 F361] 숫자 없이 '교양이랑 전공은 다 채웠는데 졸업까지 몇 학점 남아?'
            user = general_fix.said_left(self.kg, user, sel); wreq = writer.body(self.kg, self.writer['model'], self.writer_options, user)
        student_state = grad_context.other_major(self.kg, sel, student_state, utterance)   # [12-25 P288]
        grad = grad_context.judged(self.kg, student_state) if grad_context.wanted_t(sel, route, student_state, utterance, full) else None   # [12-22 P262 t] 본인 기록·둘 다는 값표, 그 밖은 i판
        if route in ('SERVICE', 'PERSONAL') and not grad_context._valid(student_state): user = grad_context.service_guide(self.kg, user, route); wreq = writer.body(self.kg, self.writer['model'], self.writer_options, user)   # [12-25 F255]
        if route == 'CLARIFY' and not grad_context._valid(student_state): user = general_fix.areas_to_go(self.kg, user, sel); wreq = writer.body(self.kg, self.writer['model'], self.writer_options, user)   # [12-27 F583] '기초교양은 글쓰기랑 영어 빼고 다 끝냈습니다'만 말한 턴
        if route in ('LOOKUP', 'PERSONAL') and not grad_context._valid(student_state): user = general_fix.if_all_done(self.kg, general_fix.areas_to_go(self.kg, user, sel), sel, writer.CREDIT_NOTE); wreq = writer.body(self.kg, self.writer['model'], self.writer_options, user)   # [12-26 F535·F536] 성적표가 없는 대화만
        if route == 'SERVICE' and grad_context._valid(student_state): user = grad_context.service(user, grad_context.judged(self.kg, student_state)); wreq = writer.body(self.kg, self.writer['model'], self.writer_options, user)   # [12-25 F189]
        if grad:   # 본인 값표(grad_compute.table), 본인 기록이면 작성 입력은 질문 + 앞 대화 + 값표
            user, route = grad_context.attach_t(user, grad, route, writer.ROUTE_NOTE['PERSONAL'], sel, kg=self.kg, said=said, conversation_id=conversation_id, state=student_state, conversation=full)
            sel['answer_route'] = route
            sel['grad_judgment'] = grad[0].get('결론')
            if grad_context.no_catalog(sel): catalog = None   # [12-22 P262 u 2] 본인 기록이면 전체목록표시 선택지를 열지 않음
            wreq = writer.body(self.kg, self.writer['model'], self.writer_options, user)
        same_cell = True   # [12-28] 말로 더한 과목이 붙은 답은 묶어 보이지 않음
        if route in ('LOOKUP', 'PERSONAL', 'CLARIFY'):
            more = (said_courses.attach_more(self.kg, user, sel, [m['content'] for m in full if m['role'] == 'user'] + [utterance], student_state, grad_context.judged, asked_own) if grad else user) if grad_context._valid(student_state) else said_courses.attach(self.kg, user, sel, [m['content'] for m in full if m['role'] == 'user'] + [utterance], asked_own); more = said_courses.notice(self.kg, more, asked_own, bool(grad_context._valid(student_state)))   # [12-27 F585·F586]
            if more is not user: same_cell = set(more) - set(user) <= {'계산 기준 안내'} and more.get('물은 항목') == user.get('물은 항목'); user = more; wreq = writer.body(self.kg, self.writer['model'], self.writer_options, user)
        if (route in ('LOOKUP', 'PERSONAL', 'NO_EVIDENCE') or sel.get('묻는 것이 없는 말')) and attempt['contract_error'] is None:   # [12-28]
            real = (real_fix.own if grad or sel.get('묻는 것이 없는 말') else real_fix.note)(self.kg, user, sel, said) if grad or sel.get('묻는 것이 없는 말') or not grad_context._valid(student_state) else user
            real = real_fix.open_rest(real, *(() if grad_context._valid(student_state) else (self.kg, sel)))   # [12-28]
            if grad or not grad_context._valid(student_state): real = type_fix.write(self.kg, link_fix.write(self.kg, real, sel, said, grad), sel, said, grad)   # [12-28]
            real = stu_fix.write(self.kg, reach_fix.write(self.kg, real, sel, said, grad), sel, said, grad)   # [12-29]
            if sel.get('고침'): catalog = None   # [12-29] 프로그램이 답을 정했으면 전체 과목 목록을 대신 펼치지 않음
            if real is not user: user = real; wreq = writer.body(self.kg, self.writer['model'], self.writer_options, user)
        # [cons_20261125a P93·P105] 모든 칸(조회·숫자 비교·확정값)을 붙인 뒤에도 작성 입력 한도를 지킨다(답 자리 확보) — 한도 안이면 그대로
        if len(json.dumps(user, ensure_ascii=False).encode('utf-8')) > writer.NOTE_BUDGET_BYTES:
            user = writer.enforce_budget(user, ev.get('root_names')); wreq = writer.body(self.kg, self.writer['model'], self.writer_options, user)
        if grad:
            told_ = asked_more.cohort_credits(self.kg, user, sel, utterance)   # [12-27 F645]
            if told_ is not user: user = told_; wreq = writer.body(self.kg, self.writer['model'], self.writer_options, user)
            shaped = layout.write(self.kg, user, sel, said, grad, student_state) if same_cell else user   # [12-28]
            if shaped is not user: user = shaped; wreq = writer.body(self.kg, self.writer['model'], self.writer_options, user)
        named = general_fix.table_named(user)   # [12-27 F567] 항목 이름으로 찾는 일(성적표 값·입력 줄이기)이 끝난 뒤에
        if named is not user: user = named; wreq = writer.body(self.kg, self.writer['model'], self.writer_options, user)
        if catalog:
            writer.offer_catalog(wreq, own=grad_context.TABLE_KEY in user)   # [12-25 P283·P321]
            if grad_context.TABLE_KEY in user: wreq['options'] = dict(wreq['options'], num_predict=writer.CHOICE_TOKENS)
        first = None   # [12-24] 값 먼저 적기: 본인 값표가 든 질문만
        if NOTES and not catalog and grad_context.TABLE_KEY in user and (NOTES_RULE or grad_context.target(sel) in (grad_context.OWN, grad_context.BOTH)):   # [12-24] 규정으로 읽힌 질문은 값 먼저 적기를 쓰지 않음
            from . import notes_first as first
            wreq = dict(writer.body(self.kg, self.writer['model'], self.writer_options, first.put(user, grad_lists.brief(user, sel) or layout.on(user))), format=first.schema(grad_lists.brief(user, sel) or layout.on(user), grad_lists.own_list(user)))
        mine = grad_lists.own_list(user) if first else None
        if mine: wreq['options'] = dict(wreq['options'], num_predict=grad_lists.TOKENS)
        reader = first.Reader() if first else None   # [12-24 검사층-1] 적은 식의 결과를 검사에 넘김
        w_attempts, answer, problems = [], '', [{'kind': 'NOT_ATTEMPTED'}]
        t = time.perf_counter()
        # [cons_20261201g7 → cons_20261202h3 NR] 다시 쓰기 없앰(AGENTS 3절 2026-12-01 사용자 "없애자 다시쓰면 시간만 너무 늘어남 … 대답을 실패하면 실패했다고 하는게 낮지않냐").
        # 작성 1회: 검사 결과는 기록만 하고, 틀린 값·내부 정보·답 없음(writer.WITHHOLD)일 때만 답을 내보내지 않고 확인하지 못했다고 알린다(g7과 같은 동작).
        streaming = None if catalog else stream_attach(lambda text: grad_numbers.allow(writer.check(text, utterance, user, self.kg.curriculum['이름']), text, utterance, user, reader and reader.notes)   # [P262 y P295]
                                                       + answer_check.check(self.kg, text, utterance, user, route) + grad_verdict.check(text, grad, utterance, user, grad_context.target(sel), student_state, self.kg),
                                                       writer.WITHHOLD | grad_context.WITHHOLD, extract=lambda text: type_fix.paced(general_check.right_code(self.kg, general_fix.answer_names(reader.partial(text) if first else text, utterance), user), grad, user))
        for _ in range(1):
            try:
                answer, metrics, sha, sec = self._call(wreq, self.writer['model'], writer.STAGE)
            except Exception as error:
                from ..request_runtime import RequestStopped
                if isinstance(error, RequestStopped): raise
                problems = [{'kind': 'WRITER_CALL_FAILED', 'error': type(error).__name__}]
                w_attempts.append({'problems': problems}); break
            raw_answer = answer.strip()
            answer, include, problems = writer.catalog_choice(raw_answer) if catalog else (raw_answer, False, [])
            cut = metrics.get('done_reason') == 'length'
            if catalog and cut and grad_context.target(sel) not in (grad_context.OWN, grad_context.BOTH) and writer.listing(raw_answer, catalog): answer, include, cut, problems = '', True, False, []
            if first: sel['쓸 값과 계산'], answer, problems = first.parse(raw_answer)
            if mine and cut and grad_lists.copying(raw_answer, mine): answer, include, cut, problems = '', True, False, []
            if not include: answer = type_fix.paced(general_check.right_code(self.kg, general_fix.answer_names(answer, utterance), user), grad, user)   # [12-24 P46·P47] 조회용 칸 이름을 학생이 읽는 말로
            if not problems and not include:
                problems = grad_numbers.allow(writer.check(answer, utterance, user, self.kg.curriculum['이름']), answer, utterance, user, sel.get('쓸 값과 계산') if first else None)   # [P262 y P295]
                problems += answer_check.check(self.kg, answer, utterance, user, route)   # S6: 확정값·내부 정보·지시문·학생 값
                problems += grad_verdict.check(answer, grad, utterance, user, grad_context.target(sel), student_state, self.kg)   # [12-16] 엔진이 정하지 않은 졸업 가능 단정
            if include and mine: answer = grad_lists.show(mine)
            elif include and not problems:
                answer = '\n\n'.join('**' + group + '**  \n' + ', '.join(names)
                                     for group, names in catalog.items())
            if cut: problems.append({'kind': 'WRITER_OUTPUT_LIMIT_REACHED'})
            model_calls.append({'stage': writer.STAGE, 'metrics': metrics})
            w_attempts.append({'request_sha256': sha, 'response_content': raw_answer, 'display_text': answer,
                               'graph_list_rendered': include and not problems, 'problems': problems, 'seconds': round(sec, 3)})
        stream_detach(streaming)
        timings['write_seconds'] = round(time.perf_counter() - t, 3)
        withheld = [p for p in problems if p['kind'] in writer.WITHHOLD | grad_context.WITHHOLD]   # [g7] 내보내지 않는 문제만(나머지는 기록만)
        if not withheld and not include: answer = real_fix.after(answer, self.kg, user, sel, utterance)   # [12-28]
        if not withheld and grad and not include: answer = own_words.status(answer, user, sel, utterance)   # [12-27 F649]
        if not withheld and grad and grad_context.target(sel) in (grad_context.OWN, grad_context.BOTH): answer = grad_verdict.actual_line(answer, grad, self.kg, asked_own)   # [12-27 F634]
        if not withheld and grad: answer = grad_verdict.scope_line(answer, grad, self.kg, grad_context.target(sel))
        if not withheld and grad and not include: answer = own_words.cohort(answer, self.kg, user, sel, utterance)   # [12-27 F650]
        if not withheld and grad and grad_context.target(sel) in (grad_context.OWN, grad_context.BOTH) and not said_courses.asked_before(student_state, [m['content'] for m in full if m['role'] == 'user'] + [utterance]): answer = grad_verdict.offer_line(answer, grad, self.kg)   # [12-25 F239]
        if withheld and not grad and not catalog:   # [12-27 F644]
            kept = asked_more.without_wrong_line(answer, withheld, lambda x: [p for p in writer.check(x, utterance, user, self.kg.curriculum['이름']) + answer_check.check(self.kg, x, utterance, user, route) if p['kind'] in writer.WITHHOLD | grad_context.WITHHOLD])
            if kept: sel['뺀 문장'] = [h.get('문장') for p in withheld for h in p['values']]; answer, withheld = kept, []
        if not withheld and not grad and not include: answer = own_words.unseen(asked_more.closing(self.kg, sel, answer), sel)   # [12-27 F635·F641]
        fallback = bool(withheld)
        fact_text = writer.fallback_text(user)   # 기록용(graph_fact_text) — 학생에게는 내보내지 않음
        status = {'LOOKUP': 'ANSWERED', 'NO_EVIDENCE': 'NO_EVIDENCE', 'PERSONAL': 'PERSONAL_JUDGMENT_NOT_PROVIDED',
                  'CLARIFY': 'CLARIFICATION_ASKED', 'SERVICE': 'SERVICE_INFO', 'GUARD': 'SERVICE_INFO', 'OUT_OF_SCOPE': 'OUT_OF_SCOPE_NOTICE'}[route]
        credit_sources = {s for row in reported for s in expander.sources(self.kg.nodes[row['requirement']])}
        if conversation_id:   # [cons_20261125e P100] 이번 턴 뒤 대화 상태(본인 조건을 새로 말했거나 바꿨으면 갱신)
            new_state = dialog_state.update(self.kg, said_courses.restore(sel), state, previous + 1, grad_focus.own_year(received))   # [12-24 확인 F3]
            if grad_context._valid(student_state): grad_focus.settle(conversation_id, previous + 1, sel, utterance)   # [12-25 F284]
            if new_state: self.dialog[conversation_id] = new_state
            else: self.dialog.pop(conversation_id, None)
        return {'service_mode': 'LOCAL_GRAPH_V2_PROTOTYPE', 'answer_contract': CONTRACT, 'answer_status': status,
                'answer_text': (grad_verdict.notice(withheld, grad, self.kg) or writer.withheld_text(withheld)) if fallback else answer, 'graph_fact_text': fact_text,
                **grad_context.own_record(self.kg, sel, student_state, route),   # [12-22 P262 w] 답 아래 '내 기록'(이수 내역이 없으면 칸도 없음)
                'request_record': {'context': {'conversation_id': conversation_id, 'messages': deepcopy(history)},
                                   'interpretation_attempts': attempts, 'semantic_frame': sel, 'dropped_ids': dropped},
                'evidence': {'node_ids': ev['node_ids'],
                             'sources': sorted({s for it in all_items for s in it.get('출처', [])} | set(ev.get('year_scope_sources') or []) | credit_sources)},
                'answer_generation': {'contract': CONTRACT, 'writer_model': self.writer['model'], 'think': False, 'truncate': False,
                                      'system_sha256': hashlib.sha256(writer.system(self.kg).encode('utf-8')).hexdigest(), 'fact_note': user,
                                      'attempts': w_attempts, 'fallback_to_graph_fact_text': False, 'answer_withheld': withheld or None},
                'model': self.model, 'graph_snapshot_id': self.kg.sha256, 'model_calls': model_calls, 'model_call_count': len(model_calls),
                'pipeline_sizes': self.sizes, 'stage_count': 3, 'query_executed': (sel.get('cypher_result') or {}).get('실행'), 'stage_timings': timings,
                'backend_seconds': round(time.perf_counter() - began, 3),
                'model_failure_fallback': fallback, 'final_screen_measured': False}
