"""[12-23 fix2] 이어 묻기 풀이 방법(sel/run_sel.py에서 잰 글자 그대로). 이수 내역이 있고 앞 대화가 있는 턴에만."""
FORM = 'K3'
PREV, DIFF, RES = '앞 질문이 물은 것', '이번에 바뀐 것', 'question_resolved'
NOTE = ('[출력 칸 "%s"·"%s"·"question_resolved"] "%s"에는 이번 질문이 잇는 앞 질문(보통 바로 앞 질문)이 무엇을 알려 달라고 했는지 한 구절로 적는다. 첫 질문이거나 잇는 것이 없으면 null. '
        '"%s"에는 이번 질문이 거기에서 대상·범위·조건·알고 싶은 것 가운데 무엇을 바꾸거나 더했는지 적는다. 주제가 새로 바뀌었으면 "새 질문". '
        'question_resolved는 이 둘을 합쳐, 바뀌지 않은 부분은 앞 질문 그대로 두고 이번 질문을 온전한 한 문장으로 쓴다.\n') % (PREV, DIFF, PREV, DIFF)
def recap(ms, last):
    """바로 앞 질문과 답(앞부분)을 이번 질문 글 바로 앞에 — 값은 만들지 않고 옮기기만."""
    q = next((m['content'] for m in reversed(ms) if m['role'] == 'user'), None); a = next((m['content'] for m in reversed(ms) if m['role'] == 'assistant'), None)
    if q is None: return last
    q = q.split(']\n', 1)[-1]; short = (a or '').strip(); short = short if len(short) <= 300 else short[:300] + '…'
    return '[바로 앞 질문] %s\n[바로 앞 답] %s\n\n[이번 질문] %s' % (q, short, last)



def shape(fmt):
    if FORM not in ('K1', 'K2', 'K3'): return fmt
    s = lambda n: {'type': 'string', 'minLength': 1, 'maxLength': n}
    props = dict(fmt['properties'], **{PREV: {'anyOf': [s(100), {'type': 'null'}]}, DIFF: s(100)}); order = list(fmt['required'])
    order = [PREV, DIFF] + ([RES] + [k for k in order if k != RES] if FORM in ('K1', 'K3') else order)
    return dict(fmt, required=order, properties={k: props[k] for k in order})


def text(messages, content, question):
    if FORM in ('K3', 'K4'): content = content[:len(content) - len(question)] + recap(messages, question)
    return content.replace('[출력 칸 "질문 대상"', NOTE + '[출력 칸 "질문 대상"', 1) if FORM in ('K1', 'K2', 'K3') else content
