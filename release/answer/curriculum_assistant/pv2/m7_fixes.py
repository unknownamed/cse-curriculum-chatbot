"""[cons_20261124m7] m6 + 작성 근거 원인 고침(consolidation_20261124/m6_작성근거_원인.md 3절) — 요인 스위치.

ON에 든 수정안만 작동한다. 운영·실행은 기본값(모두 켬)으로 쓴다. 모델 없는 재생(consolidation_20261124/m7_replay)이
수정안 하나씩만 켜서 '어느 수정안이 어느 턴의 작성 입력을 바꾸는가'를 가르는 데 쓴다(CLAIM_DEDUPE와 같은 원인 가르기용 스위치).
  M6-1  자료 연도와 다른 교육과정을 묻는 턴의 그래프 조회 결과를 대조용 묶음의 항목으로(service.py) + 나2(scope_select.py)
  M6-2  연도 대조 경로가 고른 적용 교육과정 규정 가운데 이 학생과 겹치는 것을 근거 항목으로(expand.expand)
  M6-3  주장 조건 묶음에 '이 학생의 조건' 값과 순서(expand.claim_rows)
  M6-4  괄호 연도 칸 이름(expand.transition_row, scope_select 가2·가3)
  M6-6  조회 블록 '찾은 항목'이 근거에 이미 있는 항목을 되풀이하지 않음(expand.query_view, service.py)
  M6-7  고른 과목이 고른 묶음 안이어도 로드맵 배치·표시가 있으면 과목 항목을 남김(expand.expand)
고르기 층 원인(consolidation_20261124/m6_고르기_원인.md 5·2·4·3절 — 고르기 요청은 바꾸지 않는 것만):
  F  되묻기(CLARIFY)로 골랐어도 학사 항목·조회를 냈고 근거가 있으면 조회로 답함(service.py)
  A  질문 글의 'N학년 M학기' 짝 가운데 조회가 빠뜨린 하나를 더함(confirm.complete_term_filter)
  D  대화에 없는 학년을 건 조회는 실행하지 않음(confirm.unsupported_cypher_grades, service.py)
  B  같은 과목 집합이 '계산'과 '그래프 조회'로 두 번 가면 계산 쪽만(service.py)
실행 기록에는 작동한 수정안을 sel['m7_factors']에 남긴다(작성 입력에는 넣지 않음)."""
#   M6-2b 확정값의 '함께 적용되는 규칙'을 규정 이름만으로(confirm.resolve) — 사용자 2026-11-24 "이것도 하자"
#   P65   편입·전과 학년도·학년 → 그래프 담당자 주장의 적용 교육과정을 확정값으로(confirm.transfer_curriculum)
ALL = ('M6-1', 'M6-2', 'M6-3', 'M6-4', 'M6-6', 'M6-7', 'F', 'A', 'D', 'B', 'M6-2b', 'P65')
# [cons_20261124m8] M6-4 끔: 56번 좁은 확인에서 겨냥 턴(dev2_30017)을 못 고치고 typedev_91074를 나쁘게 함(0 좋아짐·1 나빠짐). 그래프 열림 주장 범위는 다음 그래프 개정(P87).
# [cons_20261124m9] F도 끔: 52번 운영 재생에서 pv76은 바르게 되물은 애매한 입력 3턴(ops34_9add8a57_01·ops34_5c756c7f_01·ops34_dd183165_01)을 조회로 보내 엉뚱하게 답함(P106). 개발 0/0, 인젝션 개발 +1(c07:1)이라 순손해.
ON = set(ALL) - {'M6-4', 'F'}


def on(name):
    return name in ON


def mark(sel, name):
    """작동한 수정안을 실행 기록(sel)에 남긴다 — 나빠진 턴을 요인별로 가를 때 쓴다."""
    if isinstance(sel, dict):
        got = sel.setdefault('m7_factors', [])
        if name not in got: got.append(name)
