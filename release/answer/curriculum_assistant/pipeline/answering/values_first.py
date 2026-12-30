"""이수 내역 표로 답하는 질문의 출력 형식: 답을 쓰기 전에 쓸 값과 계산을 먼저 적게 한다.

작성 모델 호출 하나에서 두 칸('쓸 값과 계산', '답')을 받고, 학생과 다음 질문의 앞 대화에는 '답' 칸만 나간다. 적은 줄은 실행 기록에만 남는다.
stages/compose.py가 put·schema로 요청을 만들고, stages/answer.py가 parse·Reader로 받은 글을 읽는다."""

import json

NOTES, ANS = '쓸 값과 계산', '답'
ORDER_KEY = '답하는 순서'
ORDER = '"쓸 값과 계산"에 먼저 적는다: 첫 줄에 이번 질문이 묻는 것, 다음 줄부터 그 답에 쓰는 값을 칸 이름과 함께 그대로 옮긴 것, 더하거나 빼거나 견주어야 하면 그 식과 결과, 마지막 줄에 결론. 그다음 "답"에 같은 결론을 첫 문장으로 쓴다. 묻는 것이 여러 항목이면(무엇이 모자란지, 무엇을 채웠는지) 항목마다 그 값과 부족한 학점·과목까지 답에 쓴다. 적어 둔 값과 어긋나는 문장은 쓰지 않고, 칸 이름이나 적어 두었다는 말은 답에 쓰지 않는다.'
SCHEMA = {
    'type': 'object',
    'additionalProperties': False,
    'required': ['쓸 값과 계산', '답'],
    'properties': {
        '쓸 값과 계산': {
            'type': 'array',
            'minItems': 2,
            'maxItems': 16,
            'items': {'type': 'string', 'minLength': 1, 'maxLength': 220},
        },
        '답': {'type': 'string', 'minLength': 1},
    },
}


# 들은 과목 전체를 보여 달라는 질문: 목록을 두 칸에 거듭 옮겨 쓰면 시간이 오래 걸려 앞 칸에는 세기만 적게 한다
LIST_ORDER = '"쓸 값과 계산"에는 이번 질문이 묻는 것과 과목 수·학점 합만 짧게 적고 과목 목록 전체를 옮기지 않는다(일부만 골라 답하는 질문이면 고른 과목만 적는다). 과목 목록은 "답"에 한 번만 쓴다. 칸 이름이나 적어 두었다는 말은 답에 쓰지 않는다.'
LIST_SCHEMA = dict(
    SCHEMA, properties=dict(SCHEMA['properties'], **{NOTES: dict(SCHEMA['properties'][NOTES], maxItems=3)})
)


def schema(listing, own=None):
    """출력 형식. listing: 과목 목록 전체를 답하는 질문인가, own: 들은 과목 전체({학기: 과목들}).
    모델은 앞 칸에 학기마다 한 줄씩 적고 적은 학기까지만 답에 쓰므로, 줄 수는 학기 수보다 넉넉히 두고 과목을 옮겨 적지 못하게 한 줄을 짧게 한다."""
    if not listing or not own:
        return LIST_SCHEMA if listing else SCHEMA
    notes = SCHEMA['properties'][NOTES]
    return dict(
        SCHEMA,
        properties=dict(
            SCHEMA['properties'],
            **{NOTES: dict(notes, maxItems=max(3, len(own) + 2), items=dict(notes['items'], maxLength=60))}
        ),
    )


def put(user, listing=False):
    """작성 입력에 답하는 순서를 더한 것."""
    return dict(user, **{ORDER_KEY: LIST_ORDER if listing else ORDER})


def parse(raw):
    """받은 글 → (적은 줄들, 답, 문제 목록)."""
    try:
        got = json.loads(raw)
        if isinstance(got, dict) and isinstance(got.get(ANS), str) and got[ANS].strip():
            return got.get(NOTES), got[ANS].strip(), []
    except (TypeError, ValueError):
        pass
    return None, '', [{'kind': 'CATALOG_OUTPUT_FORMAT'}]


class Reader:
    """한 답을 받는 동안 앞 칸(쓸 값과 계산)이 끝나면 notes에 기억해 미리보기 검사에 넘기고, 화면에는 '답' 칸만 낸다."""

    def __init__(self):
        self.notes = None

    def partial(self, text):
        """지금까지 받은 글에서 화면에 낼 답."""
        return partial(text, self)


def partial(text, reader=None):
    """받는 중인 글에서 '답' 칸의 지금까지 내용(아직 없으면 빈 글). 앞 칸의 내용은 reader.notes에만 둔다."""
    decoder = json.JSONDecoder()
    i = text.find('{') + 1
    try:
        while i:
            while text[i] in ' \n\t,':
                i += 1
            key, i = decoder.raw_decode(text, i)
            i = text.index(':', i) + 1
            while text[i] in ' \n\t':
                i += 1
            if key == ANS:
                break
            value, i = decoder.raw_decode(text, i)
            if reader is not None and key == NOTES:
                reader.notes = value
        else:
            return ''
        return _unescaped(text[i + 1 :] if text[i] == '"' else '')
    except (ValueError, IndexError):
        return ''


def _unescaped(body):
    """닫는 따옴표나 아직 덜 받은 \\ 글자 앞까지를 풀어 쓴 글."""
    out, k = [], 0
    while k < len(body) and body[k] != '"':
        if body[k] != '\\':
            out.append(body[k])
            k += 1
            continue
        n = 6 if body[k + 1 : k + 2] == 'u' else 2
        if n == 6 and body[k + 2 : k + 4].lower() in ('d8', 'd9', 'da', 'db'):
            n = 12  # 둘이 한 글자인 이모지 — 반쪽만 화면으로 보내면 오류가 난다
        if len(body) < k + n:
            break
        try:
            out.append(json.loads('"%s"' % body[k : k + n]))
        except ValueError:
            break
        k += n
    return ''.join(out)
