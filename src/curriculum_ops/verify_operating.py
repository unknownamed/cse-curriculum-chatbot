"""운영 확인: 표시한 대화 하나로 실제 질문 1개, 같은 턴 답 복구, 다른 방문자 격리, 대화 다시 불러오기.
사용: verify_operating.py [--local] (operate.py verify가 부름. --local: 공개 터널 없이 이 PC 주소로)
결과: 상태 폴더의 verify.private.json(주소는 넣지 않음 — 주소는 상태 폴더 supervisor.private.json에만)"""

from http.cookiejar import CookieJar
import json
from pathlib import Path
from time import perf_counter
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPCookieProcessor, Request
from uuid import uuid4

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import PREPARED  # noqa: E402

info = json.loads(PREPARED.read_bytes())
supervisor = json.loads((Path(info['state_root']) / 'supervisor.private.json').read_bytes())
import sys

base = (
    'http://127.0.0.1:%d' % info['local_port'] if '--local' in sys.argv else supervisor['public_url']
)  # --local: 공개 터널 없이 띄웠을 때
cookie_client = build_opener(HTTPCookieProcessor(CookieJar()))


def call(path, body=None, visitor=cookie_client):
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    with visitor.open(Request(base + path, data=data, headers={'Content-Type': 'application/json'}), timeout=120) as r:
        return json.loads(r.read())


ready = call('/api/service-readiness')
assert (
    ready['version'] == info['version']
    and ready['persistent']
    and ready['model_ready']
    and ready['deployment_id'] == info['deployment_id']
)
with cookie_client.open(base + '/', timeout=20) as page:
    assert '/api/recovered-answer?' in page.read().decode()
snap = ready['graph_snapshot_id']
chat = call('/api/chats', {'title': '서비스 연결 확인', 'expected_snapshot_id': snap})
cid = chat['id']
user, bot, rid = (str(uuid4()) for _ in range(3))
q = '선배가 공수 꼭 들으라던데 어떤 과목이야?'
state = chat['snapshot']
state['messages'].extend(
    [
        dict(id=user, role='user', text=q, request_id=rid),
        dict(id=bot, role='assistant', text='', pending=True, request_id=rid),
    ]
)
path = '/api/chats/' + cid
saved = call(path, dict(expected_revision=chat['revision'], title=chat['title'], snapshot=state))
start = perf_counter()
answer = call(
    '/api/query',
    dict(
        request_id=rid,
        expected_snapshot_id=snap,
        chat_id=cid,
        utterance=q,
        message_ids=dict(user=user, assistant=bot),
        context={},
        use_local_llm=True,
    ),
)
elapsed = perf_counter() - start
assert answer.get('answer_text') and not answer.get('error')
delivery = '/api/recovered-answer?' + urlencode(dict(chat_id=cid, request_id=rid, user_id=user, assistant_id=bot))
restored = call(delivery)
assert restored['answer_text'] == answer['answer_text'] and restored['public_projection'] == answer['public_projection']
try:
    call(delivery, visitor=build_opener(HTTPCookieProcessor(CookieJar())))
except HTTPError as e:
    assert e.code == 404
else:
    raise AssertionError('Visitor isolation failed')
state['messages'][-1].update(
    text=answer['answer_text'],
    pending=False,
    archive=dict(payload=answer, question=q, context=state['context'], student_state=state['student_state']),
)
call(path, dict(expected_revision=saved['revision'], title=chat['title'], snapshot=state))
assert call(path)['snapshot']['messages'][-1]['text'] == answer['answer_text']
receipt = dict(
    version=ready['version'],
    deployment_id=ready['deployment_id'],
    model_ready=True,
    persistent=True,
    request_id=rid,
    chat_id=cid,
    actual_question=q,
    actual_answer=answer['answer_text'],
    model_calls=answer.get('model_call_count'),
    status=answer.get('answer_status'),
    seconds=elapsed,
    backend_seconds=answer.get('backend_seconds'),
    same_visitor_recovered=True,
    other_visitor_http=404,
    chat_reload=True,
    abbreviation_resolved='공업수학' in answer['answer_text'],
)
(Path(info['state_root']) / 'verify.private.json').write_text(
    json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf8'
)
print(json.dumps(receipt, ensure_ascii=False))
