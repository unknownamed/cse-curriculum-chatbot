"""질문이 가리킨 요건·영역마다의 값: 기준, 지금 이수한 것, 모자란 학점, 지금 듣는 과목을 모두 통과했을 때.

'물은 항목'의 '요건' 칸이 된다(question_focus.focus). RequirementCells가 칸을 차례로 만들고, build가 그 차례를 정한다."""

import re

from . import judging, my_record, requirement_values
from .course_record_text import names
from .credits_left import IF_CLAUSE, supposes, to_go
from .open_requirements import mark_taking

# 묶는 요건 → 그 안의 요건. 묶는 요건을 물으면 그 안에서 채워지지 않은 요건도 함께 준다
PARTS = {
    '기초교양 학점': ('미래설계', 'AI융합기초', '열린사고와표현', '글로벌의사소통'),
    '균형교양 학점': ('균형교양 영역',),
    '전공필수 학점': ('전공필수 과목',),
}
PARTS['교양 학점'] = (
    '기초교양 학점',
    *PARTS['기초교양 학점'],
    '균형교양 학점',
    *PARTS['균형교양 학점'],
    '교양 잔여학점',
)
PARTS['전공 학점'] = ('전공필수 학점', *PARTS['전공필수 학점'], '전공선택 학점')

OPEN_KEY = '이 요건 안에서 아직 채워지지 않은 것'
TO_TAKE_KEY = '앞으로 더 들어야 하는 학점'
CAP = '교양 인정 상한'
WIDER = '확대교양'
# 이미 채웠을 때 더 들어야 하는 학점이 0이라고 적는 요건
MAY_BE_ZERO = (
    '기초교양 학점',
    '균형교양 학점',
    '전공 학점',
    '전공필수 학점',
    '전공선택 학점',
    '교양 잔여학점',
    '졸업 잔여학점',
)


def more_said(text):
    """'세 과목 더', '6학점 더', '3학점짜리 두 개 더' → 더 듣겠다는 학점(과목은 3학점으로 셈). 말하지 않았으면 0, 읽지 못하면 None."""
    from ..rules import credit_rules

    text = str(text or '')
    if not re.search(r'더|추가', text):
        return 0

    def number(word):
        return credit_rules.COUNT.get(word) or (int(word) if str(word).isdigit() else None)

    count_words = r'(\d{1,2}|%s|몇)' % '|'.join(sorted(credit_rules.COUNT, key=len, reverse=True))
    credits = re.search(r'(\d{1,2})\s*학점\s*(짜리|씩)?', text)
    courses = re.search(count_words + r'\s*(?:과목|개|강의)', text)
    if credits and courses and (credits[2] or int(credits[1]) <= 3):
        return int(credits[1]) * number(courses[1]) if number(courses[1]) else None
    if credits:
        return int(credits[1]) if len(re.findall(r'\d{1,2}\s*학점', text)) == 1 else None
    if courses:
        return 3 * number(courses[1]) if number(courses[1]) else None
    return 0


def _credits_in(text):
    """'12학점 이상' → 12. 없으면 0."""
    return int((re.search(r'(\d+)\s*학점', str(text or '')) or [0, 0])[1])


def _names_courses(sel):
    """빠진 과목의 이름이 답이 되는 질문인가(부족한 것·충족 여부·과목 목록, 전공필수의 과목 수·이수 여부)."""
    from .course_lists import wanted

    return wanted(sel) or any(
        isinstance(row, dict)
        and (
            row.get('연산') in ('부족한 것', '충족 여부', '전체 판정')
            or row.get('연산') in ('과목 수', '이수 여부')
            and str(row.get('항목') or '').startswith('전공필수')
        )
        for row in sel.get('물은 것') or []
    )


def _without_basis(row):
    """작성 모델에 주지 않는 칸을 뺀 판정 줄."""
    return {k: v for k, v in row.items() if k not in ('근거', '확정한 것')}


class RequirementCells:
    """요건마다의 칸(rows). left: 남은 학점을 물은 말인가, picked: 질문이 가리킨 그래프 항목."""

    def __init__(self, kg, sel, result, courses, after, spoken, picked, left):
        self.kg, self.sel, self.result, self.courses, self.after = kg, sel, result, courses, after
        self.spoken, self.picked, self.left = spoken, picked, left
        self.rows = {}
        self.judged = result.get('결론') != '판정하지 않음'
        self.engine = {r['요건']: r for r in result.get('요건별') or []}
        self.later = {r['요건']: r for r in (after[0].get('요건별') or [])} if after else {}
        self.rules = judging.Rules(kg)
        cap = kg.by_role('credit_cap')
        self.cap = kg.nodes[cap]['attrs'].get('value') if cap else None
        self.outside = requirement_values.outside_major(kg, courses)
        self.names_courses = _names_courses(sel)

    # 칸 하나
    def add(self, name, with_row=True):
        """요건 하나의 칸. with_row가 아니면 판정 줄 없이 과목 수와 학점만 적는다."""
        self._cell(
            name,
            requirement_values._picked(self.courses, name),
            requirement_values._picked(self.after[1], name) if self.after else None,
            self.engine.get(name) if self.judged and with_row else None,
        )

    def _cell(self, name, taken, taken_after, row=None):
        """요건 하나의 칸: 지금, 들은 과목, 지금 듣는 과목을 모두 통과했을 때."""
        cell = {'지금': self._row_text(name, row) if row else self._count_text(taken)}
        if not self.judged:
            cell['판정'] = why_not_judged(self.result)
        if names(taken):
            cell['들은 과목'] = names(taken)
        if self.after:
            cell[requirement_values.PASS_ALL_KEY] = (
                self._after_text(name) if row and name in self.later else self._count_text(taken_after)
            )
        self._add_major_notes(cell, name)
        if row and '잔여' in name and row.get('부족'):
            cell[TO_TAKE_KEY] = '%s학점("%s"은 요건 이름이지 남은 학점이라는 뜻이 아님)' % (row['부족'], name)
        inner = self._open_parts(name)
        if inner:
            cell[OPEN_KEY] = inner
        elif self.judged and row and self._asks_zero_left(name, row):
            cell[TO_TAKE_KEY] = self._zero_left(name, row)
        self.rows[name] = cell

    @staticmethod
    def _count_text(courses):
        return '%d과목 %s학점' % (requirement_values._count(courses), requirement_values._credits(courses))

    def _row_text(self, name, row):
        """판정 줄 하나. 빠진 과목 가운데 지금 듣는 것을 표시한다."""
        from .compact_table import _row

        text = _row(requirement_values._missing_credits(self.kg, _without_basis(row)))
        return mark_taking(text, row, self.later.get(name) if self.names_courses else None)

    def _after_text(self, name):
        """지금 듣는 과목을 모두 통과했을 때의 줄. 기준은 '지금' 칸에 있어 뺀다."""
        from .compact_table import _row

        row = {k: v for k, v in self.later[name].items() if k not in ('근거', '확정한 것', '설명')}
        return _row(row).split(' | ', 1)[1]

    def _add_major_notes(self, cell, name):
        """전공 요건에 붙는 설명: 전공으로 세지 않은 과목, 졸업학점에 들어가는 학점, 최소전공·심화전공의 몫."""
        if self.outside and name.startswith('전공'):
            cell[requirement_values.OUTSIDE_KEY] = ', '.join(
                '%s %s학점(성적표 %s)' % (x['과목명'], judging._num(x.get('학점') or 0), x['성적표'])
                for x in self.outside
            )
        if self.judged and name in ('졸업학점', '전공 학점'):
            cell['졸업학점에 들어가는 학점'] = (
                '전공은 들은 학점 모두(전공 인정 상한은 원문에 없음), 교양은 %s학점까지, 자유선택은 들은 학점 모두'
                % self.cap
            )
        if self.judged and name == '전공선택 학점':
            electives = self.rules.credit_req(self.rules.a('최소전공 전공선택'))
            split = [x['세부'] for x in self.rules.opens(electives, '구성 과목')]
            if split:
                cell['최소전공·심화전공 몫'] = (
                    split[0] + ' — 원문이 정하지 않아 나눠 세지 않고 둘을 합친 기준으로만 견줌'
                )

    def _open_parts(self, name):
        """묶는 요건 안에서 아직 채워지지 않은 요건."""
        if not self.judged:
            return {}
        return {
            part: self._row_text(part, self.engine[part])
            for part in PARTS.get(name, ())
            if part in self.engine and self.engine[part]['결과'] != '충족'
        }

    def _asks_zero_left(self, name, row):
        """이미 채운 요건에 '비었어?', '얼마나 남았어?'라고 물었는가."""
        return (
            row.get('결과') == '충족'
            and not row.get('부족')
            and name in MAY_BE_ZERO
            and re.search(
                r'비었|비어|비는|부족|모자|남[았은는]|덜\s*(?:들|채)|더\s*(?:들(?!은|었)|채|필요|해야)', self.spoken
            )
        )

    @staticmethod
    def _zero_left(name, row):
        """모자란 학점이 없을 때의 글."""
        text = '0학점 — 이미 채움'
        if '잔여' in name:
            found = [re.search(r'\d+', str(row.get(k) or '')) for k in ('학생', '기준')]
            if all(found) and int(found[0][0]) > int(found[1][0]):
                text += '(기준보다 %d학점 많음)' % (int(found[0][0]) - int(found[1][0]))
        return text

    # 칸을 만드는 차례
    def build(self, has_course):
        """→ {요건: 칸}. has_course: 과목을 이름으로 짚은 질문인가."""
        self._add_picked()
        self._add_cap()
        self._note_over_standard()
        self._add_areas()
        self._drop_repeated_parts()
        if self.judged and self.left:
            self._put_whole_first()
        self._note_whole_left()
        if not self.picked and not has_course:
            self._add_asked()
        if self.judged and not has_course:
            self._add_total()
        self._note_total_taken()
        return self.rows

    def _put_first(self, name):
        """그 요건을 맨 앞으로 옮긴다."""
        self.rows = {name: self.rows.pop(name), **self.rows}

    def _add_picked(self):
        """질문이 가리킨 항목의 요건."""
        for name, ids in my_record.row_ids(self.kg).items():
            if set(ids) & self.picked and (not self.judged or name in self.engine):
                self.add(name)

    def _add_cap(self):
        """교양 인정 상한. 상한을 넘긴 학생이 교양 요건을 물었을 때도 준다."""
        if not self.judged or self.cap is None or CAP in self.rows:
            return
        results = [self.result] + ([self.after[0]] if self.after else [])
        over = any(((r.get('학점 합계') or {}).get('교양 이수') or 0) > self.cap for r in results)
        if not (self.kg.by_role('credit_cap') in self.picked or over and any('교양' in name for name in self.rows)):
            return
        cell = {'기준': '교양은 %s학점까지 졸업학점에 인정' % self.cap, '지금': self._cap_room(self.result)}
        if self.after:
            cell[requirement_values.PASS_ALL_KEY] = self._cap_room(self.after[0])
        self.rows[CAP] = cell

    def _cap_room(self, result):
        """상한까지 남은 학점이나 넘긴 학점. 더 듣겠다는 학점을 말했으면('교양 세 과목 더 들어도 상관없어?') 더한 뒤의 값."""
        num, cap, plus = judging._num, self.cap, more_said(self.spoken)
        taken = (result.get('학점 합계') or {}).get('교양 이수') or 0
        room = num(cap - taken)
        if plus and taken <= cap:
            total = taken + plus
            return '교양 %s학점 이수 | 말한 %s학점을 더하면 %s학점 | %s' % (
                taken,
                num(plus),
                num(total),
                (
                    '상한을 넘지 않아 모두 졸업학점으로 인정'
                    if total <= cap
                    else '상한을 %s학점 넘음 — 넘긴 만큼은 졸업학점에 들어가지 않음. 앞으로 %s학점까지만 인정'
                    % (num(total - cap), room)
                ),
            )
        if taken > cap:
            verdict = '상한을 넘긴 %s학점은 졸업학점에 넣지 않음' % num(taken - cap)
        elif re.search(r'넘|초과|상한|많이|상관', self.spoken or ''):
            fine = plus == 0 and re.search(r'상관|괜찮|문제', self.spoken or '') and cap - taken >= 3
            verdict = ('상관없음 — ' if fine else '') + (
                '상한을 넘지 않음 — 앞으로 %s학점까지는 더 들어도 모두 졸업학점으로 인정' % room
            )
        else:
            verdict = '상한까지 %s학점 남음' % room
        return '교양 %s학점 이수 | 졸업학점으로 인정 %s학점 | %s' % (taken, num(min(taken, cap)), verdict)

    def _note_over_standard(self):
        """'균형 12 넘친 건 어디로 가?' — 기준을 넘긴 기초·균형교양 학점은 교양 잔여학점으로 센다(교양 상한을 넘지 않았을 때)."""
        if not self.judged or not re.search(r'넘|초과|남는', self.spoken or ''):
            return
        sums, rest = self.result.get('학점 합계') or {}, self.engine.get('교양 잔여학점') or {}
        if not rest or self.cap is None or (sums.get('교양 이수') or 0) > self.cap:
            return
        for name, part in (('기초교양 학점', '기초교양'), ('균형교양 학점', '균형교양')):
            standard = _credits_in((self.engine.get(name) or {}).get('기준'))
            over = (sums.get(part) or 0) - standard
            if name in self.rows and standard and over > 0:
                self.rows[name]['기준을 넘긴 학점'] = (
                    '%s학점 — 없어지지 않고 교양 잔여학점(기준 %s)으로 셈. 지금 교양 잔여학점 %s, %s'
                    % (
                        judging._num(over),
                        rest.get('기준'),
                        rest.get('학생'),
                        '부족 %s학점' % judging._num(rest['부족']) if rest.get('부족') else rest.get('결과'),
                    )
                )

    def _courses_in_area(self, courses, area, group, areas):
        """그 영역의 과목. 판정과 같은 방법으로 영역을 잇는다."""
        rules, out = self.rules, []
        for course in requirement_values._picked(courses, group):
            found = rules.course_area.get(course.get('학수번호'))
            if found not in areas:
                found = rules.area.get(judging._n(judging._sub(course.get('이수구분')) or ''))
            if found == area:
                out.append(course)
        return out

    def _add_areas(self):
        """질문이 가리킨 균형교양·확대교양의 영역과 확대교양 전체."""
        for group, item in (('균형교양', '균형교양 학점'), (WIDER, WIDER)):
            areas = self.kg.targets(self.rules.a(group), '구성')
            for area in areas:
                if area in self.picked:
                    self._cell(
                        self.kg.nodes[area]['name'],
                        self._courses_in_area(self.courses, area, item, areas),
                        self._courses_in_area(self.after[1], area, item, areas) if self.after else None,
                    )
        if self.rules.a(WIDER) in self.picked:
            self.add(WIDER, with_row=False)
        general = self.engine.get('교양 학점')
        if self.judged and WIDER in self.rows and general and '교양 학점' not in self.rows:
            self.rows[WIDER]['확대교양만의 최소 학점'] = '없음 — 교양 학점에 함께 셈. 지금 교양 학점: %s' % ', '.join(
                (
                    '기준 %s' % general.get('기준'),
                    '학생 %s' % general.get('학생'),
                    (
                        '부족 %s학점(기초·균형·확대 어느 교양으로든 채움)' % judging._num(general['부족'])
                        if general.get('부족')
                        else '충족'
                    ),
                )
            )

    def _drop_repeated_parts(self):
        """따로 칸이 있는 요건은 묶는 요건 안에서 되풀이하지 않는다."""
        for cell in self.rows.values():
            if OPEN_KEY in cell:
                cell[OPEN_KEY] = {k: v for k, v in cell[OPEN_KEY].items() if k not in self.rows}
                if not cell[OPEN_KEY]:
                    del cell[OPEN_KEY]

    def _put_whole_first(self):
        """'교양 몇 학점 남아?'가 요건 이름 '교양 잔여학점'으로 이어졌으면, 남은 학점 전체를 재는 요건을 앞에 둔다."""
        for part, whole in (('교양 잔여학점', '교양 학점'), ('졸업 잔여학점', '졸업학점')):
            if part in self.rows and whole not in self.rows and whole in self.engine:
                self.add(whole)
                self._put_first(whole)
                self.rows[whole][TO_TAKE_KEY] = to_go(self.result, self.engine, whole)

    def _note_whole_left(self):
        """요건 이름에서 '남은 학점'으로 되돌린 질문의 남은 학점. 가정이나 이번 학기 뒤를 물은 말이면 적지 않는다."""
        whole = self.sel.get('남은 전체')
        if (
            not self.judged
            or whole not in self.rows
            or whole not in self.engine
            or TO_TAKE_KEY in self.rows[whole]
            or IF_CLAUSE.search(self.spoken or '')
            or any(isinstance(asked, dict) and supposes(asked) for asked in self.sel.get('물은 것') or [])
        ):
            return
        lacking = OPEN_KEY in self.rows[whole] or self.engine[whole].get('부족')
        self.rows[whole][TO_TAKE_KEY] = to_go(self.result, self.engine, whole) if lacking else '0학점 — 이미 채움'

    def _add_asked(self):
        """고른 항목·과목이 하나도 없으면 고르기가 '물은 것'에 적은 요건."""
        # '2025년부터'처럼 때를 정한 질문의 답은 전체 합이 아니다
        dated = re.search(r'\d\s*(?:년|학기)', str(self.sel.get('question_resolved') or ''))
        for asked in self.sel.get('물은 것') or []:
            name = asked.get('항목') if isinstance(asked, dict) else None
            if name == '전체' and asked.get('연산') in ('학점', '과목 수') and not dated:
                name = '졸업학점'
            if not name or name in self.rows:
                continue
            if name == WIDER or name not in requirement_values.EXTRA_ITEMS and (not self.judged or name in self.engine):
                self.add(name)

    def _add_total(self):
        """'그러면 총 학점?'"""
        from ..rules import requirement_rules

        if (
            '졸업학점' in self.engine
            and '졸업학점' not in self.rows
            and len(self.rows) < my_record.MAX_ROWS
            and re.search(r'(?:총|전체)\s*(?:이수|인정|취득)?\s*학점|졸업\s*학점', self.spoken)
            and all(name == '졸업학점' for name, _i in requirement_rules.said_requirements(self.kg, self.spoken))
        ):
            self.add('졸업학점')
            self._put_first('졸업학점')

    def _note_total_taken(self):
        """'총학점 몇이야?' — 교양 상한을 넘겨 졸업학점에 들어가지 않는 학점이 있으면 취득한 총학점도 함께."""
        sums = self.result.get('학점 합계') or {}
        cut = (sums.get('교양 이수') or 0) - (sums.get('교양 인정') or 0)
        if (
            self.judged
            and cut > 0
            and '졸업학점' in self.rows
            and sums.get('인정 학점') is not None
            and re.search(
                r'(?:총|전체)\s*(?:이수|취득)?\s*학점|(?:이수|취득|들은|딴)\S{0,2}\s*(?:총\s*)?학점|학점\s*(?:총|전부|다\s*합)|몇\s*학점\S{0,2}\s*(?:들었|땄|이수했|취득했)',
                self.spoken,
            )
            and not re.search(
                r'[1-4]\s*학년|학기|방학|퍼센트|프로(?![그젝])|%|비율|교양|전공|전필|전선|자유|기초|균형|확대|기교|균교|확교|영역',
                self.spoken,
            )
        ):
            self.rows['졸업학점']['취득한 총학점과 그 가운데 인정되는 학점'] = (
                '취득한 총학점 %s학점, 졸업학점으로 인정되는 것은 %s학점(교양은 %s학점까지만 인정되어 %s학점은 들어가지 않음)'
                % tuple(judging._num(v) for v in (sums['인정 학점'] + cut, sums['인정 학점'], sums['교양 인정'], cut))
            )


def why_not_judged(result):
    """이 학생을 판정하지 않는 까닭."""
    reasons = (result.get('범위') or {}).get('판정하지 않는 이유') or []
    return '판정하지 않음(%s) — 기준과 견주지 않음' % '; '.join(reasons)
