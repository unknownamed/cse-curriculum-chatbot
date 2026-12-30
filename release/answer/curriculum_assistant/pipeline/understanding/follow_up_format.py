"""이수 내역이 있는 대화에서 이어 묻는 질문의 고르기 입력. 질문을 풀어 쓰기 전에 '앞 질문이 물은 것'과 '이번에 바뀐 것'을 먼저 적게 한다.
'그럼 전공은?'처럼 앞 질문의 일부만 바꾼 질문을 온전한 한 문장으로 풀게 하려는 것이다. selection.request가 부른다."""

PREV, DIFF, RES = '앞 질문이 물은 것', '이번에 바뀐 것', 'question_resolved'
NOTE = (
    '[출력 칸 "%s"·"%s"·"question_resolved"] "%s"에는 이번 질문이 잇는 앞 질문(보통 바로 앞 질문)이 무엇을 알려 달라고 했는지 한 구절로 적는다. 첫 질문이거나 잇는 것이 없으면 null. '
    '"%s"에는 이번 질문이 거기에서 대상·범위·조건·알고 싶은 것 가운데 무엇을 바꾸거나 더했는지 적는다. 주제가 새로 바뀌었으면 "새 질문". '
    'question_resolved는 이 둘을 합쳐, 바뀌지 않은 부분은 앞 질문 그대로 두고 이번 질문을 온전한 한 문장으로 쓴다.\n'
) % (PREV, DIFF, PREV, DIFF)


def shape(fmt):
    """출력 형식의 맨 앞에 두 칸과 질문 풀이를 둔다."""
    text = {'type': 'string', 'minLength': 1, 'maxLength': 100}
    properties = dict(fmt['properties'], **{PREV: {'anyOf': [text, {'type': 'null'}]}, DIFF: text})
    order = [PREV, DIFF, RES] + [k for k in fmt['required'] if k != RES]
    return dict(fmt, required=order, properties={k: properties[k] for k in order})


def text(messages, content, question):
    """이번 질문 글 앞에 바로 앞 질문과 답을 되풀이해 붙이고, 안내글에 두 칸을 적는 요령을 넣는다."""
    content = content[: len(content) - len(question)] + _recap(messages, question)
    return content.replace('[출력 칸 "질문 대상"', NOTE + '[출력 칸 "질문 대상"', 1)


def _recap(messages, question):
    """바로 앞 질문과 답(앞부분 300자)을 옮긴 글."""
    asked = next((m['content'] for m in reversed(messages) if m['role'] == 'user'), None)
    answer = next((m['content'] for m in reversed(messages) if m['role'] == 'assistant'), None)
    if asked is None:
        return question
    asked = asked.split(']\n', 1)[-1]  # '[3번째 질문]' 머리를 뗌
    short = (answer or '').strip()
    if len(short) > 300:
        short = short[:300] + '…'
    return '[바로 앞 질문] %s\n[바로 앞 답] %s\n\n[이번 질문] %s' % (asked, short, question)
