"""후보 검사(원문 대조·값 꼴)와 같은 대상 합치기, 승인된 후보 → 확장 층.

후보 두 가지
- claim: 모델이 쪽의 글·작은 표에서 뽑은 주장 {대상, 대상 종류, 관계, 세부, 값, 단위, 비교, 양상, 조건, 원문}
- course: 과목 편성표 한 행(모델은 칸 머리의 뜻만 정하고, 값은 프로그램이 그 행의 칸에서 그대로 옮김)
- claim 가운데 '해결'이 '원문이 정하지 않음'인 것: 모델이 뽑지 않고 관리자가 검토 화면에서 더한다. 값이 없고, 무엇을 정하지 않았는지('세부')와
  그 문서가 그 대상을 다루는 자리의 원문 인용이 있어야 한다.
검사(막는 문제 problems / 알림 warnings)는 프로그램이 한다. 막는 문제가 있는 후보는 승인할 수 없다(관리자가 고치면 다시 검사)."""

from copy import deepcopy
import re
import unicodedata

from . import ontology_spec as O
from . import tables as T
from .validate import CLAIM_KINDS, EXT_STATUS, SOURCE_KIND, SOURCE_ONLY, SOURCE_ONLY_STATUS

UNITS = ('학점', '과목', '회', '시간', '주', '학기', '점', '년', '명', '개')
COURSE_FIELDS = (
    '학수번호',
    '과목명',
    '영문명',
    '학점',
    '이론',
    '실기',
    '이수구분',
    '구분',
    '영역',
    '개설 학년',
    '개설 학기',
    '관련학과',
    '핵심역량',
    '주전공능력',
    '부전공능력',
)
# 과목표 칸 → 그래프 과목 노드의 원천 속성 ID(기본 그래프 c4의 과목표 칸과 같은 이름, neo4j_store.course_props가 이 ID로 읽음)
COURSE_PIDS = {
    '학수번호': 'COURSE_CODE',
    '과목명': 'COURSE_NAME',
    '영문명': 'ENGLISH_NAME',
    '학점': 'CATALOG_CREDITS',
    '이론': 'THEORY_LOAD',
    '실기': 'PRACTICAL_LOAD',
    '이수구분': 'CLASSIFICATION_SOURCE',
    '영역': 'GENERAL_AREA',
    '개설 학년': 'PLANNED_YEAR',
    '개설 학기': 'PLANNED_TERM',
    '핵심역량': 'CORE_COMPETENCY',
    '관련학과': 'RELATED_DEPARTMENT',
    '주전공능력': 'MAJOR_COMPETENCY_MAIN',
    '부전공능력': 'MAJOR_COMPETENCY_SECONDARY',
}
COURSE_LABELS = {
    '핵심역량': '핵심역량 [주]',
    '주전공능력': '전공능력 [주]',
    '부전공능력': '전공능력 [부]',
}  # 기본 그래프의 칸 이름
CODE = re.compile(r'\b[A-Z]{2,5}\d{3,5}\b')
from functools import lru_cache


def flat(s):
    """비교용 글자: 공백·줄바꿈을 모두 빼고 호환 정규화(NFKC)."""
    return _flat(str(s))


@lru_cache(maxsize=2048)  # 쪽 글 하나를 그 쪽의 후보마다 다시 다듬지 않게
def _flat(s):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', s))


UNITS = ('학점', '과목', '시간', '학기', '학년', '회', '주', '개', '명', '년', '점')
PUNCT = re.compile(r'[,\.·ㆍ․‧/\-–—()\[\]{}:;\'"“”‘’!?…<>〈〉「」『』]+')


def loose(s):
    """느슨한 대조용 글자: flat에서 문장부호까지 뺀다(PDF 글자 뽑기에서 쉼표·가운뎃점 위치가 인쇄와 어긋나는 일이 있음). 숫자·글자는 그대로."""
    return _loose(str(s))


@lru_cache(maxsize=2048)
def _loose(s):
    return PUNCT.sub('', flat(s.replace('\\n', '')))  # 표 행을 JSON 꼴로 보여 준 글의 '\\n'도 줄바꿈처럼 뺌


def grounded(part, page_text):
    """원문 대조: 'exact'(공백만 무시하고 그대로) · 'loose'(문장부호도 무시하면 그대로) · None(없음)."""
    if flat(part) in flat(page_text):
        return 'exact'
    if loose(part) and loose(part) in loose(page_text):
        return 'loose'
    return None


def name_key(s):
    """같은 대상 판정용 이름 열쇠: 공백·가운뎃점·괄호·문장부호를 빼고 로마 숫자를 아라비아 숫자로."""
    s = unicodedata.normalize('NFKC', str(s)).lower()
    s = s.translate(str.maketrans({'ⅰ': '1', 'ⅱ': '2', 'ⅲ': '3', 'ⅳ': '4', 'ⅴ': '5'}))
    return re.sub(r'[\s·ㆍ\.\,\(\)\[\]「」『』<>〈〉\-_/:;\'"~∼※*]+', '', s)


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(v) if float(v).is_integer() else v
    # '34학점 이상'·'2학점'처럼 수 뒤에 단위·비교 말만 붙은 값은 그 수로(비교 꼴은 '비교' 칸이 따로 가짐). 다른 글이 섞이면 수가 아님
    m = re.fullmatch(
        r'\s*(-?\d+(?:\.\d+)?)\s*(?:%s)?\s*(?:이상|이하|이내|미만|초과|까지)?\s*' % '|'.join(UNITS), str(v or '')
    )
    return (int(float(m[1])) if float(m[1]).is_integer() else float(m[1])) if m else None


def _num_text(v):
    return str(int(v)) if float(v).is_integer() else str(v)


def typed_value(rel, v):
    """관계의 값 꼴(ontology REL)대로 값을 바꾼다. 못 바꾸면 (None, 문제)."""
    kind = O.REL.get(rel)
    if kind == '수':
        n = _num(v)
        return (n, None) if n is not None else (None, '값이 수가 아님')
    if kind == '참거짓':
        if isinstance(v, bool):
            return v, None
        t = str(v).strip()
        if t in ('true', '참', '예', '있음'):
            return True, None
        if t in ('false', '거짓', '아니오', '없음'):
            return False, None
        return None, '값이 참거짓이 아님'
    if kind == '글':
        t = (', '.join(map(str, v)) if isinstance(v, list) else str(v if v is not None else '')).strip()
        return (t, None) if t else (None, '값이 비었음')
    if kind == '목록':
        items = [
            str(x).strip()
            for x in (v if isinstance(v, list) else re.split(r'\s*[,·]\s*', str(v or '')))
            if str(x).strip()
        ]
        return (items, None) if items else (None, '값 목록이 비었음')
    if kind in ('노드', '노드목록'):
        items = [str(x).strip() for x in (v if isinstance(v, list) else [v]) if x is not None and str(x).strip()]
        if not items:
            return None, '값이 비었음'
        return (items[0] if kind == '노드' else items), None  # 이름 — 층을 만들 때 항목 ID로 잇는다
    return None, '이 관계는 확장 추출에서 쓰지 않음(값 꼴 %s)' % kind


OPEN = '원문이 정하지 않음'
ROWS_MARK = '――― (같은 쪽, 표 행) ―――'  # extractor.parse_pdf가 쪽 글자 뒤에 표 행 글자를 덧붙일 때 쓰는 구분 줄(앞쪽이 인쇄된 글)
ROW_QUOTE = re.compile(r'^\s*\d+행\s*:|\[\s*(?:null|")')
UPPER_WORDS = re.compile('이내|이하|까지|초과|미만|최대|상한')
LOWER_WORDS = re.compile('이상|최소|하한')


def is_open(d):
    return d.get('해결') == OPEN


def from_table_row(quote, page_text=None):
    """인용이 인쇄된 문장이 아니라 표 행에서 온 것인가: 모델에 보여 준 표 꼴('7행: [...]')이거나, 쪽의 인쇄 글에는 없고 표 행을 이은 글에만 있음."""
    if ROW_QUOTE.search(str(quote)):
        return True
    if not page_text or ROWS_MARK not in page_text:
        return False
    printed = page_text.split(ROWS_MARK, 1)[0]
    return grounded(quote, printed) is None and grounded(quote, page_text) is not None


RELATION_WARN = '관계 확인 — '  # 이 머리의 알림이 있는 후보는 한꺼번에 승인하지 않는다(store.review_bulk)


def needs_look(cand):
    return any(w.startswith(RELATION_WARN) for w in cand['warnings'])


def _relation_warnings(d):
    """관계와 인용·단위가 어긋나 보이면 알린다. PDF 글자 차례가 섞여 수와 말이 떨어져 있을 수 있어 막지는 않고, 어느 수에 붙은 말인지 원문 그림으로 보게 한다."""
    rel, quote, out = d.get('관계'), flat(d.get('원문') or ''), []
    if O.REL.get(rel) != '수':
        return out
    if str(rel).startswith('최소'):
        hit = sorted(set(UPPER_WORDS.findall(quote)))
        if hit:
            out.append(
                "'%s' 후보인데 인용에 상한을 뜻하는 말(%s)이 있음 — 이 수가 상한이면 관계를 '인정 상한'으로 고치거나 지우세요"
                % (rel, ', '.join(hit))
            )
    elif rel == '인정 상한' and not UPPER_WORDS.search(quote) and LOWER_WORDS.search(quote):
        out.append("'인정 상한' 후보인데 인용에는 하한을 뜻하는 말만 있음 — 관계를 확인하세요")
    want = (
        '학점'
        if str(rel).endswith('학점') or rel == '인정 상한'
        else '과목' if '과목수' in str(rel) else '회' if str(rel).endswith('횟수') else None
    )
    unit = d.get('단위') or next(
        (
            m[1]
            for m in [
                re.fullmatch(
                    r'\s*-?[\d.]+\s*(%s)\s*(?:이상|이하|이내|미만|초과|까지)?\s*' % '|'.join(UNITS),
                    str(d.get('값') or ''),
                )
            ]
            if m
        ),
        None,
    )
    if want and unit and unit != want and not (want == '과목' and unit == '개'):
        out.append("관계 '%s'의 단위는 %s인데 후보의 단위는 %s" % (rel, want, unit))
    return [RELATION_WARN + w for w in out]


def _check_open(d, page_text):
    probs, warns = [], []
    if not str(d.get('대상') or '').strip():
        probs.append('대상 이름이 비었음')
    if d.get('대상 종류') not in CLAIM_KINDS:
        probs.append('대상 종류가 명세에 없음: %s' % d.get('대상 종류'))
    if d.get('관계') not in O.REL:
        probs.append('관계가 명세에 없음: %s' % d.get('관계'))
    if not str(d.get('세부') or '').strip():
        probs.append('무엇을 정하지 않았는지(세부)가 비었음')
    if d.get('값') is not None:
        probs.append("'원문이 정하지 않음'에는 값을 둘 수 없음")
    quote = str(d.get('원문') or '')
    if len(flat(quote)) < 2:
        probs.append('이 대상을 다루는 자리의 원문 인용이 없음')
    elif grounded(quote, page_text) is None:
        probs.append('원문 인용이 그 쪽 글자에 그대로 없음')
    for t in d.get('조건') or []:
        if flat(t) and grounded(t, page_text) is None:
            warns.append('조건 이름이 원문에 그대로 없음: %s' % t)
    return probs, warns


def claim_key(d):
    return name_key(d.get('대상') or ''), d.get('관계'), name_key(d.get('세부') or '')


def conflicts(cand, cands):
    """같은 대상·관계·세부를 하나는 '정함', 하나는 '원문이 정하지 않음'으로 승인하려는 다른 승인 후보의 번호들."""
    if cand['type'] != 'claim':
        return []
    k = claim_key(cand['data'])
    return [
        c['cid']
        for c in cands
        if c['type'] == 'claim'
        and c['cid'] != cand['cid']
        and c['status'] == 'approved'
        and claim_key(c['data']) == k
        and is_open(c['data']) != is_open(cand['data'])
    ]


def check_claim(d, page_text):
    """주장 후보 하나 검사: (problems, warnings)."""
    if is_open(d):
        return _check_open(d, page_text)
    probs, warns = [], []
    if not str(d.get('대상') or '').strip():
        probs.append('대상 이름이 비었음')
    if d.get('대상 종류') not in CLAIM_KINDS:
        probs.append('대상 종류가 명세에 없음: %s' % d.get('대상 종류'))
    if d.get('관계') not in O.REL:
        probs.append('관계가 명세에 없음: %s' % d.get('관계'))
    if d.get('양상', '사실') not in O.MODES:
        probs.append('양상이 명세에 없음')
    if d.get('비교', '같음') not in O.CMPS:
        probs.append('비교가 명세에 없음')
    if d.get('단위') not in (None, '') + UNITS:
        probs.append('단위가 정해 둔 목록에 없음')
    quote = str(d.get('원문') or '')
    g = grounded(quote, page_text) if len(flat(quote)) >= 2 else None
    if len(flat(quote)) < 2:
        probs.append('원문 인용이 없음')
    elif g is None:
        probs.append('원문 인용이 그 쪽 글자에 그대로 없음')
    elif g == 'loose':
        warns.append('원문 인용이 문장부호 차이만 빼고 그 쪽 글자와 같음')
    if d.get('관계') in O.REL:
        v, p = typed_value(d['관계'], d.get('값'))
        if p:
            probs.append(p)
        elif O.REL[d['관계']] == '수' and _num_text(v) not in quote.replace(',', ''):
            probs.append('수 값 %s가 원문 인용에 없음' % _num_text(v))
        elif O.REL[d['관계']] in ('글', '목록', '노드', '노드목록'):
            items = (
                d['값'] if isinstance(d.get('값'), list) else v if isinstance(v, list) else [v]
            )  # 목록으로 낸 글 값은 항목마다 대조
            missing = [x for x in items if grounded(x, page_text) is None]
            if missing:
                warns.append('값의 글자가 원문에 그대로 없음(풀어 쓴 값): ' + ', '.join(missing[:3]))
    for t in d.get('조건') or []:
        if flat(t) and grounded(t, page_text) is None:
            warns.append('조건 이름이 원문에 그대로 없음: %s' % t)
    return probs, warns + _relation_warnings(d)


def check_course(d, page_text):
    probs, warns = [], []
    if not CODE.fullmatch(str(d.get('학수번호') or '')):
        probs.append('학수번호 꼴이 아님')
    if not str(d.get('과목명') or '').strip():
        probs.append('과목명이 비었음')
    if not isinstance(d.get('학점'), int) or isinstance(d.get('학점'), bool):
        probs.append('학점이 정수가 아님')
    if not d.get('이수구분') and not d.get('구분'):
        probs.append('이수구분·구분이 모두 비었음')
    for k in ('학수번호', '과목명'):
        if d.get(k) and grounded(d[k], page_text) is None:
            probs.append('%s 글자가 그 쪽에 없음' % k)
    if str(d.get('학수번호') or '').startswith('N'):
        probs.append('학수번호 첫 글자 N은 지금 고르기 메뉴 규칙(N: 머리)과 겹침')
    return probs, warns


def check_table_row(d, t, page_text):
    """프로그램이 읽은 표 한 줄: 값·줄 이름이 있어야 하고, 칸 글자가 그 쪽에 있어야 한다. 뜻은 붙이지 않으므로 관계·단위는 보지 않는다."""
    probs, warns = [], []
    if not str(d.get('대상') or '').strip():
        probs.append('표 제목이 비었음')
    if d.get('대상 종류') not in CLAIM_KINDS:
        probs.append('대상 종류가 명세에 없음: %s' % d.get('대상 종류'))
    if d.get('관계') not in (T.RELATION, T.NOTE_RELATION):
        probs.append("표에서 온 줄의 관계는 '%s'·'%s'만" % (T.RELATION, T.NOTE_RELATION))
    if not str(d.get('값') or '').strip():
        probs.append('값이 비었음')
    if t.get('row') is not None and not d.get('세부'):
        warns.append(RELATION_WARN + '줄 이름이 비어 있음')
    parts = [
        x
        for x in re.split(r'\s\|\s|\s/\s|:\s', str(d.get('값') or '')) + str(d.get('세부') or '').split(T.PATH)
        if x.strip() and x.strip() != T.BLANK
    ]
    gone = [
        x
        for x in dict.fromkeys(parts)
        if t.get('row') is not None
        and grounded(x, page_text) is None
        and any(grounded(y, page_text) is None for y in re.split(r'[\s,]+', x) if loose(y))
    ]
    changed = t.get('cells') is not None and str(d.get('값') or '').strip() != T.value_text(
        t['cells']
    )  # 관리자가 값을 고친 줄: 쪽에 없는 글자는 막는다
    if gone:
        (probs if changed else warns).append('쪽 글자에 그대로 없는 글: ' + ', '.join(gone[:3]))
    return probs, warns


def recheck(cand, page_text):
    d = cand['data']
    if cand['type'] == 'text':  # 프로그램이 쪽에서 그대로 옮긴 글
        cand['problems'], cand['warnings'] = ([] if str(d.get('원문') or '').strip() else ['글이 비었음']), []
        return cand
    if cand.get('table'):
        cand['problems'], cand['warnings'] = check_table_row(d, cand['table'], page_text)
        return cand
    cand['problems'], cand['warnings'] = (check_claim if cand['type'] == 'claim' else check_course)(d, page_text)
    return cand


# 같은 대상 합치기(entity resolution)
def name_index(nodes):
    """이름 열쇠 → 노드 ID들(같은 교육과정 보기의 항목·과목). 과목은 학수번호로도."""
    idx = {}
    for n in nodes:
        idx.setdefault(name_key(n['name']), []).append(n['id'])
        if n['kind'] == '과목' and (n.get('attrs') or {}).get('code'):
            idx.setdefault(name_key(n['attrs']['code']), []).append(n['id'])
    return idx


def resolve_name(name, kind, idx, nodes_by_id):
    """이름(과 종류)으로 기존 항목 하나를 찾는다. 같은 이름 열쇠가 하나뿐이거나 종류까지 같은 것이 하나뿐일 때만(애매하면 새 항목)."""
    ids = idx.get(name_key(name)) or []
    if len(set(ids)) == 1:
        return ids[0]
    same = sorted({i for i in ids if nodes_by_id[i]['kind'] == kind})
    return same[0] if len(same) == 1 else None


# 승인된 후보 → 확장 층
def _fact(label, value, page, meta, layer_id, quote=None, pid=None, subject=None, status=EXT_STATUS):
    return {
        'label': label,
        'value': value,
        'status': status,
        'source': {
            'document': SOURCE_KIND,
            'document_label': meta['title'],
            'document_sha256': meta['sha256'],
            'page': page,
            'subject_id': subject or '%s:p%d' % (layer_id, page),
            'property_id': pid,
            'quote': quote,
        },
    }


def printed_years(v):
    """인쇄된 개설 학년 → 학년 목록('3,4' → [3, 4], '전' → 모두). 모르는 표기는 빈 목록(인쇄 글자는 따로 그대로 둔다)."""
    s = flat(v or '').replace('학년', '')
    if s in ('전', '전체', '모든'):
        return [1, 2, 3, 4]
    parts = re.split(r'[,.·/~\-]', s)
    if not parts or not all(re.fullmatch(r'[1-6]', x) for x in parts):
        return []
    return (
        list(range(int(parts[0]), int(parts[1]) + 1))
        if len(parts) == 2 and re.search(r'[~\-]', s)
        else [int(x) for x in parts]
    )


def printed_terms(v):
    """인쇄된 개설 학기 → 학기 목록('1,2' → [1, 2], '계절'·'하계동계' → ['계절']). 모르는 표기는 빈 목록."""
    s = flat(v or '').replace('학기', '')
    if re.fullmatch(r'(계절(수업)?|하계|동계|여름|겨울|[,.·/])+', s):
        return ['계절']
    parts = re.split(r'[,.·/]', s)
    return [int(x) for x in parts] if all(re.fullmatch(r'[12]', x) for x in parts) else []


def _course_node(c, meta, layer_id, cid):
    d = c['data']
    page = c['page']
    part = '전공' if str(d.get('이수구분') or d.get('구분') or '').startswith('전공') else '교양'
    load = lambda v: (
        None
        if v in (None, '')
        else (
            {'amount': int(re.match(r'\d+', str(v))[0]), 'unit': 'WEEK'}
            if '주' in str(v)
            else {'amount': _num(v), 'unit': 'HOUR'} if _num(v) is not None else None
        )
    )
    values = {
        '학수번호': d['학수번호'],
        '과목명': d['과목명'],
        '영문명': d.get('영문명'),
        '학점': d['학점'],
        '이론': load(d.get('이론')),
        '실기': load(d.get('실기')),
        '이수구분': d.get('이수구분') or d.get('구분'),
        '영역': d.get('영역'),
        '개설 학년': d.get('개설 학년'),
        '개설 학기': d.get('개설 학기'),
        '관련학과': d.get('관련학과'),
        **{
            f: (
                [x for x in re.split(r'\s*(?:(?<![A-Za-z])/|/(?![A-Za-z])|[·․ㆍ])\s*', d[f]) if x and x != '-']
                if d.get(f)
                else None
            )
            for f in ('핵심역량', '주전공능력', '부전공능력')
        },
    }
    subject = '%s:p%d:%s' % (layer_id, page, d['학수번호'])
    facts = [
        _fact(COURSE_LABELS.get(k, k), v, page, meta, layer_id, pid=COURSE_PIDS[k], subject=subject)
        for k, v in values.items()
        if v not in (None, '', [])
    ]
    attrs = {
        'name_printed': d['과목명'],
        'marks': list(d.get('표시') or []),
        'part': part,
        'page': page,
        'code': d['학수번호'],
        'english': d.get('영문명'),
        'credits': d['학점'],
        'classification': d.get('이수구분') or d.get('구분'),
        'year': d.get('개설 학년'),
        'term': d.get('개설 학기'),
        'area': d.get('영역'),
        'related_department': d.get('관련학과'),
        'years': printed_years(d.get('개설 학년')),
        'terms': printed_terms(d.get('개설 학기')),
    }
    return {
        'id': 'C.' + d['학수번호'],
        'kind': '과목',
        'name': d['과목명'],
        'topic': 'COURSE',
        'scope': 'IN',
        'missing': False,
        'src': [['EXT', layer_id, page]],
        'facts': facts,
        'confirmations': [],
        'staff_quotes': [],
        'members': [],
        'attrs': attrs,
        'applies': [cid],
    }


OUTSIDE_VALUE = (
    '범위 밖 학생의 기준값이라 넣지 않음'  # 답 코드(pipeline/knowledge/evidence_expander.py OOS_VALUE)와 같은 글자
)


_TOTAL = re.compile(r'총계|합계|계')
_SUBTOTAL = re.compile(r'.*(?:소계|합계|총계|=계)|계')


def split_kinds(rows):
    """한 구분이 위 묶음을 달리해 여러 줄로 나뉜 표(전공 > 최소 전공 > 전공선택 24, 전공 > 심화 전공 > 전공선택 33)에서 그 구분의 총계를 더한 값.
    '전선만 다 합치면 몇 학점이야?'에 첫 줄의 24만 답함 — 원문 줄은 그대로 두고, 승인한 줄의 총계 칸만 더한 프로그램 계산을 따로 둔다. rows = 승인된(범위 안) 표 줄 후보.
    묶음마다 줄의 합이 그 표의 소계(묶음만의 값이나 위에서부터 쌓은 값)와 맞을 때만 — 최소 전공 줄이 모두 빈칸인데 소계는 45인 학과(2026 편람 267쪽)는 나눔을 알 수 없어 더하지 않는다."""
    tables, subs, out = {}, {}, []
    for c in rows:
        t = c['table']
        path = [flat(x) for x in str(c['data'].get('세부') or '').split(' > ')]
        if t.get('outside') or t.get('row') is None or len(path) < 3:
            continue
        cells = (
            [x.split(': ', 1) for x in str(c['data']['값']).split(' | ')] if c.get('edited') else t.get('cells') or []
        )
        total = [str(x[1]).strip() for x in cells if len(x) == 2 and _TOTAL.fullmatch(flat(x[0]))]
        if len(total) != 1:
            continue
        n = (
            _num(total[0])
            if re.fullmatch(r'\d+(?:\.\d+)?', total[0])
            else None if total[0] in (T.BLANK, '-', '') else False
        )
        key = (c['page'], t.get('index'), c['data']['대상'])
        if _SUBTOTAL.fullmatch(path[-1]):
            subs[key, tuple(path[:-1])] = n
            continue
        tables.setdefault(key, []).append((path, str(c['data']['세부']).split(' > '), n, c['cid']))
    for key, found in tables.items():
        page, _i, name = key
        groups, run, agree = {}, {}, {}
        for path, _w, n, _cid in found:
            run.setdefault(path[0], {}).setdefault(tuple(path[:-1]), []).append(n or 0)
        for top in run.values():
            upto = 0
            for mid, ns in top.items():
                upto += sum(ns)
                agree[mid] = subs.get((key, mid)) in (sum(ns), upto)
        for path, words, n, cid in found:
            groups.setdefault((path[0], path[-1]), []).append((path, words, n, cid))
        for (_top, _leaf), xs in groups.items():
            if (
                len(xs) < 2
                or len({tuple(x[0]) for x in xs}) < len(xs)
                or any(x[2] is False for x in xs)
                or not any(x[2] for x in xs)
                or not all(agree[tuple(x[0][:-1])] for x in xs)
            ):
                continue
            unit = '학점' if '학점' in name else ''
            got = [x for x in xs if x[2] is not None]
            void = [x for x in xs if x[2] is None]
            mid = lambda x: ' '.join(x[1][1:-1])
            text = (
                ' + '.join('%s %s%s' % (mid(x), _num_text(x[2]), unit) for x in got)
                + (' = %s%s' % (_num_text(sum(x[2] for x in got)), unit) if len(got) > 1 else '')
                + (' (%s의 %s 총계 칸은 비어 있음)' % ('·'.join(mid(x) for x in void), xs[0][1][-1]) if void else '')
            )
            label = (
                xs[0][1][-1]
                if sum(k[1] == xs[0][0][-1] for k in groups) == 1
                else '%s %s' % (xs[0][1][0], xs[0][1][-1])
            )
            out.append(
                {
                    'page': page,
                    '표': name,
                    '구분': label,
                    '글': text,
                    '합': '%s%s' % (_num_text(sum(x[2] for x in got)), unit),
                    '줄': xs,
                }
            )
    return out


def _same_row(c, s):
    """다른 표의 이 줄이 같은 나눔을 칸으로 가졌나 — 칸 이름이 '전공 최소전공 전공 선택'(줄 이름 전체)이거나 '전공 심화 전공'(그 묶음에 이 구분 하나뿐일 때의 앞부분). 값이 총계와 같으면 True, 다르면 False, 그런 칸이 없으면 None."""
    cells = {flat(a): str(b).strip() for a, b in (c['table'].get('cells') or []) if a}
    same = True
    for path, _w, n, _cid in s['줄']:
        tops = dict.fromkeys(
            (path[0], re.sub(r'\(.*?\)', '', path[0]))
        )  # '전공(공예)' 아래의 줄도 다른 표의 '전공 …' 칸과 견줌
        got = next(
            (cells[k] for top in tops for k in (''.join([top] + path[1:]), ''.join([top] + path[1:-1])) if k in cells),
            None,
        )
        if got is None:
            return None
        m = re.fullmatch(r'(\d+(?:\.\d+)?)\s*(?:\(.*\))?', got)  # '30 (URP 포함)'
        same = same and (got in (T.BLANK, '-', '') if n is None else bool(m) and float(m[1]) == float(n))
    return same


def _table_rows(rows, node_for, claims, vnodes, meta, short, notes=None):
    """승인된 표 줄 → '칸 값' 주장. 올린 범위와 다른 전공유형·학과의 줄은 '적용되지 않는' 따로 된 항목에 값 없이 둔다(컴공판이 범위 밖 학생 값을 가리는 방식과 같음)."""
    k, hints = 0, {}
    for c in rows:
        d, t, page = c['data'], c['table'], c['page']
        out = bool(t.get('outside'))
        nid = node_for(
            d['대상'] + (' — %s 학생에게 적용되지 않는 줄' % meta['curriculum']['전공유형'] if out else ''),
            d['대상 종류'],
            page,
            '0행: 표',
        )  # 표 행 인용 → 출처(문서·쪽)만 남는다
        n = vnodes[nid]
        if n['topic'] == 'EXT.' + meta['id']:
            if out:
                n['applies'] = []
                n['attrs']['outside_scope'] = True
            h = hints.setdefault(
                nid, {'over': t.get('over'), 'corner': t.get('corner'), 'rows': [], 'cols': [], 'content': []}
            )
            if t.get('row') is not None:
                h['rows'].append(d.get('세부') or '')
                if not out:
                    h['cols'] += [a for a, _b in t.get('cells') or [] if a]
                    h['content'].append(
                        (d.get('세부') or '', [d['값']] if c.get('edited') else [b for _a, b in t.get('cells') or []])
                    )  # 고친 줄은 고친 값으로
        k += 1
        claims.append(
            {
                'id': '%s#x%s%03d' % (nid, short, k),
                '대상': [nid],
                '관계': d['관계'],
                '값': OUTSIDE_VALUE if out else str(d['값']).strip(),
                '해결': '정함',
                '근거': [[SOURCE_KIND, page, '%s %d쪽' % (meta['title'], page)]],
                **({'세부': d['세부']} if d.get('세부') else {}),
            }
        )
    for s in split_kinds(rows):
        also = [
            (c, _same_row(c, s))
            for c in rows
            if not c.get('edited')
            and not c['table'].get('outside')
            and c['table'].get('row') is not None
            and c['data']['대상'] != s['표']
        ]
        if any(
            x is False for _c, x in also
        ):  # 두 표의 값이 서로 다름(2026 편람 산업디자인학과: 배분표 15, 기본이수표 19) — 어느 쪽도 고르지 않음
            if notes is not None:
                notes.append(
                    {
                        '후보': '+'.join(x[3] for x in s['줄']),
                        '알림': '%s: 표마다 값이 달라 합을 넣지 않음 (%s: %s)' % (s['구분'], s['표'], s['글']),
                    }
                )
            continue
        mine = [(node_for(s['표'], '설명', s['page'], '0행: 표'), '%s 합계' % s['구분'])] + [
            (
                node_for(c['data']['대상'], c['data']['대상 종류'], c['page'], '0행: 표'),
                '%s — %s 합계' % (c['data']['세부'], s['구분']),
            )
            for c, x in also
            if x
        ]
        for nid, what in mine:
            k += 1
            claims.append(
                {
                    'id': '%s#x%s%03d' % (nid, short, k),
                    '대상': [nid],
                    '관계': T.RELATION,
                    '값': '%s %s — %s' % (s['구분'], s['합'], s['글']),
                    '해결': '정함',
                    '근거': [[SOURCE_KIND, s['page'], '%s %d쪽' % (meta['title'], s['page'])]],
                    '세부': what + '(프로그램이 %s의 총계 칸을 더한 값)' % s['표'],
                }
            )
        if notes is not None:
            notes.append(
                {
                    '후보': '+'.join(x[3] for x in s['줄']),
                    '알림': '프로그램이 더한 값을 함께 넣음: %s = %s' % (s['구분'], s['글']),
                }
            )
    for nid, h in hints.items():
        vnodes[nid]['attrs']['menu_hint'] = T.menu_hint(
            h['over'],
            h['corner'],
            [x for x in dict.fromkeys(h['rows']) if x],
            list(dict.fromkeys(h['cols'])),
            T.content_hint(h['content'], len(hints)),
        )
    return k


def build_layer(meta, cands, view, approved_by, now, page_text=lambda page: ''):
    """승인된 후보로 층을 만든다. view = 이 층을 붙일 교육과정의 지금 보기(기본 그래프 + 먼저 켜진 층, 이 층 제외).
    page_text(쪽): 대조용 쪽 글자(인용이 표 행에서 왔는지 볼 때). 반환 (layer, notes). 같은 이름 열쇠·종류의 대상은 한 항목으로 합치고, 보기에 같은 항목이 있으면 그 항목에 붙인다.
    """
    layer_id, cid = meta['id'], meta['curriculum']['id']
    short = layer_id[-4:].upper()
    vnodes = {n['id']: n for n in view['nodes']}
    idx = name_index(view['nodes'])
    nodes, node_facts, edges, claims, notes = [], {}, [], [], []
    new_by_key = {}

    def node_for(name, kind, page, quote):
        """이름 → 항목 ID(보기의 기존 항목 또는 이 층의 새 항목). 인쇄된 문장의 인용은 그 항목의 '규정 원문' 값으로 쌓는다.
        표 행에서 온 인용은 쌓지 않고 출처(문서·쪽)만 남긴다(칸을 이은 글이 작성 근거에 섞이던 것. 주장과 그 근거 위치는 그대로)."""
        hit = resolve_name(name, kind, idx, vnodes)
        if hit is None:
            key = (kind, name_key(name))
            if key not in new_by_key:
                nid = 'X%s.%03d' % (short, len(new_by_key) + 1)
                new_by_key[key] = nid
                n = {
                    'id': nid,
                    'kind': kind,
                    'name': name.strip(),
                    'topic': 'EXT.' + layer_id,
                    'src': [['EXT', layer_id, page]],
                    'scope': 'IN',
                    'missing': False,
                    'attrs': {},
                    'facts': [],
                    'confirmations': [],
                    'staff_quotes': [],
                    'members': [],
                    'applies': [cid],
                }
                nodes.append(n)
                vnodes[nid] = n
                idx.setdefault(name_key(name), []).append(nid)
            hit = new_by_key[key]
        if quote:
            target = vnodes[hit]['facts'] if hit in {n['id'] for n in nodes} else node_facts.setdefault(hit, [])
            if from_table_row(quote, page_text(page)):
                if not any(f['source']['page'] == page for f in target):
                    target.append(
                        _fact(
                            SOURCE_ONLY,
                            '%s %d쪽' % (meta['title'], page),
                            page,
                            meta,
                            layer_id,
                            status=SOURCE_ONLY_STATUS,
                        )
                    )
                return hit
            same = next((f for f in target if f['source']['page'] == page and f['label'] == '규정 원문'), None)
            q = re.sub(r'\s+', ' ', quote).strip()
            if same is None:
                target.append(_fact('규정 원문', q, page, meta, layer_id, quote=q))
            elif q not in same['value']:
                same['value'] = same['value'] + ' ' + q
                same['source']['quote'] = same['value']
        return hit

    # 과목: 보기에 같은 학수번호가 이미 있으면 넣지 않는다(기본 그래프 값은 고치지 않음 — 다른 값이면 알림)
    for c in [c for c in cands if c['type'] == 'course' and c['status'] == 'approved']:
        node = _course_node(c, meta, layer_id, cid)
        if node['id'] in vnodes:
            old = vnodes[node['id']]['attrs']
            diff = [
                k for k in ('credits', 'classification', 'year', 'term') if str(old.get(k)) != str(node['attrs'].get(k))
            ]
            notes.append(
                {
                    '후보': c['cid'],
                    '알림': '이미 있는 과목이라 넣지 않음' + (' — 값 다름: ' + ', '.join(diff) if diff else ''),
                }
            )
            continue
        nodes.append(node)
        vnodes[node['id']] = node
        idx.setdefault(name_key(node['name']), []).append(node['id'])
        idx.setdefault(name_key(node['attrs']['code']), []).append(node['id'])
    # 주장
    settled_or_open = {}  # 보기에 이미 있는 주장: (항목, 관계, 세부) → 주장들
    for old in view.get('claims') or []:
        for t in old['대상']:
            settled_or_open.setdefault((t, old['관계'], name_key(old.get('세부') or '')), []).append(old)
    k = 0
    k = _table_rows(
        [c for c in cands if c.get('table') and c['status'] == 'approved'], node_for, claims, vnodes, meta, short, notes
    )
    for c in [c for c in cands if c['type'] == 'claim' and not c.get('table') and c['status'] == 'approved']:
        d = c['data']
        page = c['page']
        target = node_for(d['대상'], d['대상 종류'], page, d.get('원문'))
        for old in settled_or_open.get((target, d['관계'], name_key(d.get('세부') or '')), []):
            if (old.get('해결') == OPEN) == is_open(d):
                continue
            if is_open(d):
                raise ValueError('OPEN_BUT_ALREADY_SETTLED:%s:%s' % (c['cid'], old['id']))
            notes.append(
                {
                    '후보': c['cid'],
                    '알림': "지금 그래프에는 같은 것이 '원문이 정하지 않음'으로 있음(%s) — 두 문서의 범위를 확인하세요"
                    % old['id'],
                }
            )
        if is_open(d):
            k += 1
            conds = [node_for(x, '조건', page, None) for x in d.get('조건') or [] if str(x).strip()]
            claim = {
                'id': '%s#x%s%03d' % (target, short, k),
                '대상': [target],
                '관계': d['관계'],
                '값': None,
                '해결': OPEN,
                '근거': [[SOURCE_KIND, page, '%s %d쪽' % (meta['title'], page)]],
                '세부': d['세부'],
            }
            if conds:
                claim['조건'] = conds
            claims.append(claim)
            continue
        value, problem = typed_value(d['관계'], d.get('값'))
        if problem:
            raise ValueError('APPROVED_CANDIDATE_INVALID:%s:%s' % (c['cid'], problem))
        if O.REL[d['관계']] == '노드':
            value = node_for(value, '설명', page, None)
        elif O.REL[d['관계']] == '노드목록':
            value = [node_for(x, '설명', page, None) for x in value]
        conds = [node_for(x, '조건', page, None) for x in d.get('조건') or [] if str(x).strip()]
        k += 1
        claim = {
            'id': '%s#x%s%03d' % (target, short, k),
            '대상': [target],
            '관계': d['관계'],
            '값': value,
            '해결': '정함',
            '근거': [[SOURCE_KIND, page, '%s %d쪽' % (meta['title'], page)]],
        }
        if O.REL[d['관계']] == '수':
            if d.get('단위'):
                claim['단위'] = d['단위']
            claim['비교'] = d.get('비교') or '같음'
        if d.get('양상'):
            claim['양상'] = d['양상']
        if conds:
            claim['조건'] = conds
        if d.get('세부'):
            claim['세부'] = d['세부']
        claims.append(claim)
    for i, c in enumerate(
        [c for c in cands if c['type'] == 'text' and c['status'] == 'approved']
    ):  # 원문 그대로의 글: 제목이 이름, 글이 값
        d = c['data']
        nid = 'X%s.T%03d' % (short, i + 1)
        up = [x for x in d['위 제목'] if x]
        facts = [_fact('설명문', d['원문'], c['page'], meta, layer_id)] + [
            _fact(SOURCE_ONLY, '%s %d쪽' % (meta['title'], p), p, meta, layer_id, status=SOURCE_ONLY_STATUS)
            for p in c['pages'][1:]
        ]
        n = {
            'id': nid,
            'kind': '설명',
            'name': d['제목'],
            'topic': 'EXT.' + layer_id,
            'src': [['EXT', layer_id, p] for p in c['pages']],
            'scope': 'IN',
            'missing': False,
            'attrs': {'menu_hint': ('위 제목: %s / ' % ' > '.join(up) if up else '') + '내용: ' + d['메뉴']},
            'facts': facts,
            'confirmations': [],
            'staff_quotes': [],
            'members': [],
            'applies': [cid],
        }
        nodes.append(n)
        vnodes[nid] = n
    # 과목 → 같은 이름의 영역 항목(속함): 과목 목록·세기 조회가 그 영역에서 되도록(이름이 정확히 같을 때만)
    for n in nodes:
        if n['kind'] == '과목':
            for label in (n['attrs'].get('area'), n['attrs'].get('classification')):
                hit = (
                    next((i for i in idx.get(name_key(label or ''), []) if vnodes[i]['kind'] == '영역'), None)
                    if label
                    else None
                )
                if hit:
                    edges.append(
                        {
                            'type': '속함',
                            'src_node': n['id'],
                            'dst_node': hit,
                            'src': [['EXT', layer_id, n['attrs']['page']]],
                        }
                    )
                    break
    layer = {
        'contract': 'PDF_EXTENSION_LAYER_V1',
        'layer_id': layer_id,
        'title': meta['title'],
        'document': {
            'filename': meta['filename'],
            'sha256': meta['sha256'],
            'pages': max(meta.get('page_numbers') or [meta['pages']]),
        },
        'curriculum': deepcopy(meta['curriculum']),
        'topic': {'id': 'EXT.' + layer_id, 'parent': None, 'name': '추가 자료: ' + meta['title']},
        'nodes': nodes,
        'node_facts': node_facts,
        'edges': edges,
        'claims': claims,
        'approved_candidates': [c['cid'] for c in cands if c['status'] == 'approved'],
        'approved_by': approved_by,
        'applied_at': now,
    }
    return layer, notes
