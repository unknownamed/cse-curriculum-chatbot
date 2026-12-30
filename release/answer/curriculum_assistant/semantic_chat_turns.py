"""서버가 만든 답과 대화 상태를 한 번에 저장한다. 화면에서 고칠 수 있는 초안과는 따로 둔다.

답의 근거 자료와 다음 상태를 SQLite 트랜잭션 하나로 넣는다. 저장했다고 해서 학생이 쓴 말이 학사 사실이 되지는 않는다.
"""

from contextlib import closing
from copy import deepcopy
import hashlib, json, zlib
from . import chat_archives
from .source_graph import digest


def _browser_archive_equal(left, right):
    """JSON numbers share one JS type; retain exact server archive on success.

    A browser renders 72.0 as 72. This representation equivalence applies only
    to returned archive comparison, never input/state proof digests. Booleans
    remain distinct from numbers and all keys, strings and values must match."""
    if type(left) in (int, float) and type(right) in (int, float):
        return left == right
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(_browser_archive_equal(left[k], right[k]) for k in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(_browser_archive_equal(a, b) for a, b in zip(left, right))
    return left == right


def install(db):
    db.execute('''CREATE TABLE IF NOT EXISTS semantic_chat_turns(
        conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        request_id TEXT NOT NULL, sequence INTEGER NOT NULL, graph_snapshot_id TEXT NOT NULL,
        input_revision INTEGER NOT NULL, commit_revision INTEGER NOT NULL,
        input_sha256 TEXT NOT NULL, context_sha256 TEXT NOT NULL,
        user_id TEXT NOT NULL, assistant_id TEXT NOT NULL, question TEXT NOT NULL,
        answer_text TEXT NOT NULL, archive_sha256 TEXT NOT NULL,
        state_sha256 TEXT NOT NULL, state_body BLOB NOT NULL,
        PRIMARY KEY(conversation_id,request_id),UNIQUE(conversation_id,sequence))''')
    db.execute('''CREATE TABLE IF NOT EXISTS semantic_failed_turns(
        conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        request_id TEXT NOT NULL,user_id TEXT NOT NULL,assistant_id TEXT NOT NULL,
        question TEXT NOT NULL,error_code TEXT NOT NULL,PRIMARY KEY(conversation_id,request_id))''')


def rows(db, cid):
    return db.execute('SELECT * FROM semantic_chat_turns WHERE conversation_id=? ORDER BY sequence', (cid,)).fetchall()


def _archive(db, cid, identifier):
    row = db.execute(
        'SELECT body FROM conversation_archives WHERE conversation_id=? AND sha256=?', (cid, identifier)
    ).fetchone()
    if row is None:
        raise ValueError('SEMANTIC_CHAT_ARCHIVE_MISSING')
    return chat_archives.decode(row[0], identifier)


def reconcile(db, cid, snapshot):
    """Recover pending deliveries; reject rewriting a completed server answer."""
    from .chat_store import RevisionConflict

    value = deepcopy(snapshot)
    messages = value['messages']
    positions = {m['id']: i for i, m in enumerate(messages)}
    previous = -1
    for row in rows(db, cid):
        left = positions.get(row['user_id'])
        right = positions.get(row['assistant_id'])
        if left is None or right != left + 1 or left <= previous:
            raise RevisionConflict('SEMANTIC_CHAT_HISTORY_CHANGED')
        user = messages[left]
        reply = messages[right]
        previous = right
        if (
            user['role'] != 'user'
            or user['text'] != row['question']
            or user.get('request_id') != row['request_id']
            or reply['role'] != 'assistant'
            or reply.get('request_id') != row['request_id']
        ):
            raise RevisionConflict('SEMANTIC_CHAT_MESSAGE_BINDING')
        pending = reply.get('pending') or reply.get('delivery_uncertain') and reply.get('archive') is None
        if not pending and reply['text'] != row['answer_text']:
            raise RevisionConflict('SEMANTIC_CHAT_ANSWER_CHANGED')
        supplied = reply.get('archive')
        if not pending and supplied is not None and supplied != {chat_archives.REF: row['archive_sha256']}:
            actual = _archive(db, cid, row['archive_sha256'])
            incoming = (
                _archive(db, cid, supplied[chat_archives.REF]) if chat_archives.is_ref(supplied) else deepcopy(supplied)
            )
            actual = deepcopy(actual)
            # RequestRuntime appends timing after commit. It is not academic
            # evidence and must not alter the committed answer/record/state.
            for item in (actual, incoming):
                if isinstance(item.get('payload'), dict):
                    item['payload'].pop('request_metrics', None)
                    item['payload'].pop('delivery_recovery', None)
            if not _browser_archive_equal(actual, incoming):
                raise RevisionConflict('SEMANTIC_CHAT_ARCHIVE_CHANGED')
        reply.update(
            text=row['answer_text'],
            pending=False,
            delivery_uncertain=False,
            archive={chat_archives.REF: row['archive_sha256']},
        )
    return value


def public_head(db, cid):
    row = db.execute(
        'SELECT * FROM semantic_chat_turns WHERE conversation_id=? ORDER BY sequence DESC LIMIT 1', (cid,)
    ).fetchone()
    if row is None:
        return {'semantic_revision': 0, 'semantic_pending': []}
    state = chat_archives.decode(row['state_body'], row['state_sha256'])['next_state']
    return {
        'semantic_revision': row['sequence'],
        'semantic_pending': (
            []
            if state is None or state['status'] != 'SUSPENDED'
            else [{'input_field': p['input_field'], 'reason': p['reason']} for p in state.get('pending_inputs', [])]
        ),
    }


def _identity(request):
    rid = request.get('request_id')
    ids = request.get('message_ids')
    if (
        not isinstance(rid, str)
        or not rid
        or len(rid) > 200
        or not isinstance(ids, dict)
        or set(ids) != {'user', 'assistant'}
        or ids['user'] == ids['assistant']
        or any(not isinstance(v, str) or not v or len(v) > 200 for v in ids.values())
    ):
        raise ValueError('SEMANTIC_CHAT_REQUEST_IDENTITY')
    if any(k in request for k in ('semantic_state', 'next_state', 'semantic_revision')):
        raise ValueError('SEMANTIC_CHAT_CLIENT_STATE_FORBIDDEN')
    return rid, ids


def _binding(db, snapshot, request, graph_id):
    from .server import conversation_before_request
    from .chat_store import RevisionConflict

    if digest(request.get('student_state')) != digest(snapshot['student_state']) or digest(
        request.get('context') or {}
    ) != digest(snapshot['context']):
        raise RevisionConflict('SEMANTIC_CHAT_UNSAVED_CONTEXT')
    visible = conversation_before_request(snapshot, request)
    omitted = []
    filtered = deepcopy(snapshot)
    for failed in db.execute(
        'SELECT f.* FROM semantic_failed_turns f WHERE conversation_id=? AND request_id!=? '
        'AND NOT EXISTS(SELECT 1 FROM semantic_chat_turns t WHERE t.conversation_id=f.conversation_id AND t.request_id=f.request_id)',
        (request['chat_id'], request['request_id']),
    ).fetchall():
        pair = [m for m in filtered['messages'] if m['id'] in {failed['user_id'], failed['assistant_id']}]
        if (
            len(pair) == 2
            and pair[0]['role'] == 'user'
            and pair[0]['text'] == failed['question']
            and all(m.get('request_id') == failed['request_id'] for m in pair)
        ):
            omitted.append(failed['request_id'])
            filtered['messages'] = [
                m for m in filtered['messages'] if m['id'] not in {failed['user_id'], failed['assistant_id']}
            ]
    history = conversation_before_request(filtered, request)
    context = {'student_state': snapshot['student_state'], 'context': snapshot['context']}
    value = {
        'chat_id': request['chat_id'],
        'request_id': request['request_id'],
        'message_ids': request['message_ids'],
        'question': request['utterance'],
        'graph_snapshot_id': graph_id,
        'visible_history': visible,
        'history': history,
        **context,
        'confirmed_conditions': snapshot['confirmed_conditions'],
    }
    return digest(value), digest(context), history, omitted


def prepare(store, request, graph):
    from .chat_store import conversation_id, RevisionConflict

    cid = conversation_id(request.get('chat_id'))
    rid, ids = _identity(request)
    saved = store.get(cid, include_archives=False)
    with closing(store._connect()) as db:
        committed = db.execute(
            'SELECT * FROM semantic_chat_turns WHERE conversation_id=? AND request_id=?', (cid, rid)
        ).fetchone()
        head = db.execute(
            'SELECT * FROM semantic_chat_turns WHERE conversation_id=? ORDER BY sequence DESC LIMIT 1', (cid,)
        ).fetchone()
        if committed is not None:
            if (
                committed['question'] != request.get('utterance')
                or committed['user_id'] != ids['user']
                or committed['assistant_id'] != ids['assistant']
                or committed['graph_snapshot_id'] != graph.snapshot_id
                or committed['context_sha256']
                != digest({'student_state': request.get('student_state'), 'context': request.get('context') or {}})
            ):
                raise RevisionConflict('SEMANTIC_CHAT_RETRY_CHANGED')
            return {'recovered_payload': _archive(db, cid, committed['archive_sha256'])['payload']}
        if (
            saved['graph_snapshot_id'] != graph.snapshot_id
            or head is not None
            and head['graph_snapshot_id'] != graph.snapshot_id
        ):
            raise RevisionConflict('SEMANTIC_CHAT_GRAPH_REVIEW_REQUIRED')
        binding, context_hash, history, omitted = _binding(db, saved['snapshot'], request, graph.snapshot_id)
        state = None
        reset = None
        if head is not None:
            if head['context_sha256'] != context_hash:
                reset = 'STUDENT_OR_CONTEXT_CHANGED_PRIOR_ASSUMPTIONS_CLEARED'
            else:
                state = chat_archives.decode(head['state_body'], head['state_sha256'])['next_state']
                if state is not None and state['next_history'] != history:
                    raise RevisionConflict('SEMANTIC_CHAT_HISTORY_CHANGED')
    return {
        'conversation_id': cid,
        'request_id': rid,
        'message_ids': deepcopy(ids),
        'question': request['utterance'],
        'input_revision': saved['revision'],
        'semantic_revision': 0 if head is None else head['sequence'],
        'input_sha256': binding,
        'context_sha256': context_hash,
        'graph_snapshot_id': graph.snapshot_id,
        'conversation': history,
        'state': state,
        'student_state': deepcopy(saved['snapshot']['student_state']),
        'context': deepcopy(saved['snapshot']['context']),
        'reset_reason': reset,
        'omitted_failed_request_ids': omitted,
    }


def commit(store, prepared, request, payload, next_state):
    from .chat_store import RevisionConflict, encode_snapshot

    cid = prepared['conversation_id']
    rid = prepared['request_id']
    wrapper = {
        'payload': deepcopy(payload),
        'student_state': prepared['student_state'],
        'context': prepared['context'],
        'question': prepared['question'],
    }
    # Original dictionary order affects the exact request schema bytes. Keep
    # the raw replay record order; canonical digests still check its values.
    state_raw = json.dumps(
        {'next_state': next_state}, ensure_ascii=False, separators=(',', ':'), allow_nan=False
    ).encode('utf-8')
    if len(state_raw) > chat_archives.MAX_BYTES:
        raise ValueError('SEMANTIC_CHAT_STATE_SIZE_LIMIT')
    state_hash = hashlib.sha256(state_raw).hexdigest()
    with closing(store._connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        current = db.execute('SELECT * FROM conversations WHERE id=?', (cid,)).fetchone()
        if current is None:
            raise KeyError('CHAT_NOT_FOUND')
        if current['graph_snapshot_id'] != prepared['graph_snapshot_id']:
            raise RevisionConflict('SEMANTIC_CHAT_GRAPH_CHANGED')
        snapshot = reconcile(db, cid, json.loads(current['snapshot']))
        latest = (
            db.execute('SELECT MAX(sequence) FROM semantic_chat_turns WHERE conversation_id=?', (cid,)).fetchone()[0]
            or 0
        )
        if latest != prepared['semantic_revision']:
            raise RevisionConflict('SEMANTIC_CHAT_HEAD_CHANGED')
        try:
            binding, context_hash, _, _ = _binding(db, snapshot, request, prepared['graph_snapshot_id'])
        except ValueError as error:
            raise RevisionConflict('SEMANTIC_CHAT_INPUT_CHANGED') from error
        if binding != prepared['input_sha256'] or context_hash != prepared['context_sha256']:
            raise RevisionConflict('SEMANTIC_CHAT_INPUT_CHANGED')
        # Browser revision may have advanced for a draft/title only. All
        # inference-relevant input is checked again inside this transaction.
        archive_raw = json.dumps(wrapper, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
        archive_hash = hashlib.sha256(archive_raw.encode('utf-8')).hexdigest()
        protected = {
            'schema_version': 1,
            'student_state': None,
            'context': {},
            'messages': [
                {
                    'id': 'archive',
                    'role': 'assistant',
                    'text': payload['answer_text'],
                    'archive': {chat_archives.REF: archive_hash},
                }
            ],
            'draft': '',
            'confirmed_conditions': [],
        }
        packed = chat_archives.pack(db, cid, protected, {archive_hash: archive_raw})
        archive_id = packed['messages'][0]['archive'][chat_archives.REF]
        ids = prepared['message_ids']
        db.execute(
            'INSERT INTO semantic_chat_turns VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
            (
                cid,
                rid,
                latest + 1,
                prepared['graph_snapshot_id'],
                prepared['input_revision'],
                current['revision'],
                binding,
                context_hash,
                ids['user'],
                ids['assistant'],
                prepared['question'],
                payload['answer_text'],
                archive_id,
                state_hash,
                zlib.compress(state_raw),
            ),
        )
        # No browser revision is consumed; the answer/state event is immutable
        # and overlays the persisted pending pair on read or subsequent save.
        encode_snapshot(reconcile(db, cid, snapshot))
    return {'semantic_revision': latest + 1, 'conversation_id': cid, 'request_id': rid}


def failed(store, prepared, code):
    """Only real server failures may be omitted from semantic interpretation.

    The visible messages stay in the conversation and the prior state stays
    intact. No failed turn is invented as a successful assistant response."""
    cid = prepared['conversation_id']
    ids = prepared['message_ids']
    with closing(store._connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT id FROM conversations WHERE id=?', (cid,)).fetchone() is None:
            return
        db.execute(
            'INSERT OR REPLACE INTO semantic_failed_turns VALUES (?,?,?,?,?,?)',
            (cid, prepared['request_id'], ids['user'], ids['assistant'], prepared['question'], code),
        )
