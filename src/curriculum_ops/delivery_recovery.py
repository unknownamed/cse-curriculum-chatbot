"""연결이 끊겨 못 받은 답을, 그 질문을 보낸 방문자에게만 다시 준다."""

import gzip
import hashlib
import json
import os
import time
from pathlib import Path
from uuid import uuid4


def identifiers(chat_id, request_id, user_id, assistant_id):
    ids = [chat_id, request_id, user_id, assistant_id]
    if any(not isinstance(v, str) or not 0 < len(v) <= 200 for v in ids) or user_id == assistant_id:
        return None
    return ids


def location(root, visitor_hash, ids):
    encoded = json.dumps(ids, ensure_ascii=False, separators=(',', ':')).encode()
    return Path(root) / 'reply_delivery' / visitor_hash / (hashlib.sha256(encoded).hexdigest() + '.json.gz')


KEEP_SECONDS = 24 * 3600  # 끊긴 답을 다시 주는 데 필요한 동안만(답 자체는 대화 저장소에 있음)


def forget(root, visitor_hash, chat_id=None, now=None):
    """지운 대화(chat_id)의 보관 사본과 KEEP_SECONDS가 지난 사본을 지운다. 이 방문자의 폴더만 본다."""
    folder, now, gone = Path(root) / 'reply_delivery' / visitor_hash, now or time.time(), 0
    for path in folder.glob('*.json.gz') if folder.is_dir() else ():
        try:
            old = now - path.stat().st_mtime > KEEP_SECONDS
            if old or (chat_id is not None and json.loads(gzip.decompress(path.read_bytes()))['ids'][0] == chat_id):
                path.unlink(missing_ok=True)
                gone += 1
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            continue
    return gone


def sweep(root, now=None):
    """모든 방문자 폴더에서 KEEP_SECONDS가 지난 사본과 쓰다 만 임시 파일을 지운다(다시 오지 않는 사람의 것까지). 서비스가 한 시간마다 부른다."""
    now, gone = now or time.time(), 0
    for path in (Path(root) / 'reply_delivery').glob('*/*'):
        try:
            if path.is_file() and now - path.stat().st_mtime > KEEP_SECONDS:
                path.unlink(missing_ok=True)
                gone += 1
        except OSError:
            continue
    return gone


def save_reply(root, visitor_hash, request, payload, store=None):
    msgs = request.get('message_ids') or {}
    ids = identifiers(request.get('chat_id'), request.get('request_id'), msgs.get('user'), msgs.get('assistant'))
    if not ids or not payload.get('answer_text'):
        return
    path = location(root, visitor_hash, ids)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.' + uuid4().hex + '.tmp')
    data = {'ids': ids, 'question': request['utterance'], 'public_reply': payload}
    try:
        temp.write_bytes(gzip.compress(json.dumps(data, ensure_ascii=False).encode(), compresslevel=1))
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    forget(root, visitor_hash)
    if (
        store is not None
    ):  # 답을 만드는 동안 지운 대화면 방금 쓴 사본도 지운다(쓴 뒤에 봐야 지우는 요청과 엇갈리지 않음)
        try:
            store.require(ids[0])
        except (KeyError, ValueError):
            path.unlink(missing_ok=True)


def retrieve(root, visitor_hash, store, ids, expected_question=None):
    if not ids:
        return None
    path = location(root, visitor_hash, ids)
    if not path.is_file():
        return None
    try:
        chat = store.get(ids[0], include_archives=False)
    except (KeyError, ValueError):
        return None
    messages = chat['snapshot']['messages'] if chat else []
    pair = next(
        ((a, b) for a, b in zip(messages, messages[1:]) if a.get('id') == ids[2] and b.get('id') == ids[3]), None
    )
    if not pair:
        return None
    user, reply = pair
    if (user.get('role'), reply.get('role')) != ('user', 'assistant') or any(
        m.get('request_id') != ids[1] for m in pair
    ):
        return None
    saved = json.loads(gzip.decompress(path.read_bytes()))
    if saved['ids'] == ids and saved['question'] == user['text'] and expected_question in (None, saved['question']):
        return saved['public_reply']
    return None
