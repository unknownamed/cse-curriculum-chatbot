"""Return a completed public reply only to the visitor and turn that submitted it."""
import gzip
import hashlib
import json
import os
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


def save_reply(root, visitor_hash, request, payload):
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
    pair = next(((a,b) for a,b in zip(messages, messages[1:]) if a.get('id') == ids[2] and b.get('id') == ids[3]), None)
    if not pair:
        return None
    user, reply = pair
    if (user.get('role'), reply.get('role')) != ('user','assistant') or any(m.get('request_id') != ids[1] for m in pair):
        return None
    saved = json.loads(gzip.decompress(path.read_bytes()))
    if saved['ids'] == ids and saved['question'] == user['text'] and expected_question in (None, saved['question']):
        return saved['public_reply']
    return None
