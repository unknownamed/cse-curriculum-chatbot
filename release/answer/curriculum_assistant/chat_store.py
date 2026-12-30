"""대화를 이 PC의 SQLite에 저장한다. 저장된 대화는 학사 근거로 쓰지 않는다.

고칠 때는 그 대화가 있고 화면이 아는 판 번호가 지금 것과 같아야 한다. 그래서 늦게 도착한 저장이
지운 대화를 되살리거나 새 내용을 옛 내용으로 덮지 않는다.
"""

from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import UUID, uuid4
import sqlite3
from . import chat_archives, semantic_chat_turns

MAX_BYTES = 16_000_000


class RevisionConflict(ValueError):
    pass


def conversation_id(value):
    if not isinstance(value, str):
        raise ValueError("CHAT_ID_REQUIRED")
    try:
        parsed = UUID(value)
    except (ValueError, AttributeError) as error:
        raise ValueError("CHAT_ID_INVALID") from error
    if str(parsed) != value:
        raise ValueError("CHAT_ID_INVALID")
    return value


def encode_snapshot(data, *, check_size=True):
    if (
        not isinstance(data, dict)
        or type(data.get("schema_version")) is not int
        or data.get("schema_version") != 1
        or set(data) != {"schema_version", "student_state", "context", "messages", "draft", "confirmed_conditions"}
        or data["student_state"] is not None
        and not isinstance(data["student_state"], dict)
        or not isinstance(data["context"], dict)
        or not isinstance(data["messages"], list)
        or not isinstance(data["draft"], str)
        or not isinstance(data["confirmed_conditions"], list)
    ):
        raise ValueError("CHAT_SNAPSHOT_SCHEMA")
    for message in data["messages"]:
        if (
            not isinstance(message, dict)
            or not isinstance(message.get("id"), str)
            or not message["id"]
            or message.get("role") not in {"user", "assistant"}
            or not isinstance(message.get("text"), str)
            or "archive" in message
            and message["archive"] is not None
            and not isinstance(message["archive"], dict)
            or "pending" in message
            and type(message["pending"]) is not bool
        ):
            raise ValueError("CHAT_MESSAGE_SCHEMA")
        if 'delivery_uncertain' in message and type(message['delivery_uncertain']) is not bool:
            raise ValueError('CHAT_MESSAGE_SCHEMA')
    if len({message["id"] for message in data["messages"]}) != len(data["messages"]):
        raise ValueError("CHAT_MESSAGE_ID_COLLISION")
    # Keep recorded facts/verification flags exactly as supplied. Persistence
    # itself does not verify them or promote them to graph facts/confirmed input.
    text = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if check_size and len(text.encode("utf-8")) > MAX_BYTES:
        raise ValueError("CHAT_SNAPSHOT_SIZE_LIMIT")
    return text


def empty_snapshot():
    return {
        "schema_version": 1,
        "student_state": None,
        "context": {},
        "messages": [],
        "draft": "",
        "confirmed_conditions": [],
    }


class ChatStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS conversations(
                id TEXT PRIMARY KEY, title TEXT NOT NULL, revision INTEGER NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                graph_snapshot_id TEXT NOT NULL, snapshot TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS pending_clarifications(
                id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL UNIQUE
                    REFERENCES conversations(id) ON DELETE CASCADE,
                record TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS clarification_events(
                id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL
                    REFERENCES conversations(id) ON DELETE CASCADE,
                pending_id TEXT NOT NULL, created_at TEXT NOT NULL, record TEXT NOT NULL)""")
            db.execute('''CREATE TABLE IF NOT EXISTS conversation_archives(
                conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                sha256 TEXT NOT NULL,body BLOB NOT NULL,PRIMARY KEY(conversation_id,sha256))''')
            semantic_chat_turns.install(db)

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        return db

    def create(self, *, title="새 대화", graph_snapshot_id):
        self._metadata(title, graph_snapshot_id)
        cid = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO conversations VALUES (?,?,?,?,?,?,?)",
                (cid, title, 0, now, now, graph_snapshot_id, encode_snapshot(empty_snapshot())),
            )
        return self.get(cid)

    @staticmethod
    def _metadata(title, graph_snapshot_id):
        if not isinstance(title, str) or not title.strip() or len(title) > 200:
            raise ValueError("CHAT_TITLE_INVALID")
        if (
            not isinstance(graph_snapshot_id, str)
            or len(graph_snapshot_id) != 64
            or any(c not in "0123456789abcdef" for c in graph_snapshot_id)
        ):
            raise ValueError("CHAT_GRAPH_SNAPSHOT_INVALID")

    def list(self):
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT id,title,revision,created_at,updated_at,graph_snapshot_id FROM conversations ORDER BY updated_at DESC,id"
            ).fetchall()
        return [dict(row) for row in rows]

    def get(self, cid, *, include_archives=True):
        conversation_id(cid)
        with closing(self._connect()) as db:
            db.execute('BEGIN')
            row = db.execute("SELECT * FROM conversations WHERE id=?", (cid,)).fetchone()
            pending = db.execute('SELECT record FROM pending_clarifications WHERE conversation_id=?', (cid,)).fetchone()
            events = db.execute(
                'SELECT id,pending_id,created_at,record FROM clarification_events WHERE conversation_id=? ORDER BY created_at,id',
                (cid,),
            ).fetchall()
            if row is not None:
                snapshot = json.loads(row['snapshot'])
                snapshot = semantic_chat_turns.reconcile(db, cid, snapshot)
                archive_ids = chat_archives.hydrate(db, cid, snapshot, include=include_archives)
                semantic_public = semantic_chat_turns.public_head(db, cid)
        if row is None:
            raise KeyError("CHAT_NOT_FOUND")
        result = dict(row)
        result['snapshot'] = snapshot
        result['archive_storage'] = chat_archives.VERSION
        result['archive_ids'] = archive_ids
        result['archive_upload_encoding'] = chat_archives.WIRE_ENCODING
        result.update(semantic_public)
        result["pending_clarification"] = json.loads(pending[0])['public'] if pending else None
        if events:
            result['clarification_events'] = []
            snapshot = result['snapshot']
            messages = {m['id']: m for m in snapshot['messages']}
            for event in events:
                data = json.loads(event['record'])
                ids = data.get('message_ids') or {}
                result['clarification_events'].append(
                    {
                        'id': event['id'],
                        'pending_id': event['pending_id'],
                        'created_at': event['created_at'],
                        'action': data['action'],
                        'actual_utterance': data['actual_utterance'],
                    }
                )
                user = messages.get(ids.get('user'))
                assistant = messages.get(ids.get('assistant'))
                if (
                    user
                    and user['role'] == 'user'
                    and user['text'] == data['actual_utterance']
                    and assistant
                    and assistant['role'] == 'assistant'
                    and (
                        assistant.get('pending')
                        or assistant.get('delivery_uncertain')
                        and assistant.get('archive') is None
                    )
                ):
                    outcome = data['outcome']
                    assistant.update(
                        text=outcome['answer_text'],
                        pending=False,
                        archive={
                            'payload': outcome,
                            'student_state': data['student_state'],
                            'context': data['context_before'],
                            'question': data['actual_utterance'],
                        },
                    )
                    if 'delivery_uncertain' in assistant:
                        assistant['delivery_uncertain'] = False
                    if (
                        snapshot['messages'][-1]['id'] == assistant['id']
                        and result['graph_snapshot_id'] == data['graph_snapshot_id']
                        and json.dumps(
                            [snapshot['student_state'], snapshot['context']], sort_keys=True, allow_nan=False
                        )
                        == json.dumps([data['student_state'], data['context_before']], sort_keys=True, allow_nan=False)
                    ):
                        snapshot['context'] = data['context_after']
        return result

    def require(self, cid):
        conversation_id(cid)
        with closing(self._connect()) as db:
            if db.execute('SELECT id FROM conversations WHERE id=?', (cid,)).fetchone() is None:
                raise KeyError('CHAT_NOT_FOUND')

    def save(
        self,
        cid,
        *,
        expected_revision,
        title,
        graph_snapshot_id,
        snapshot,
        archive_payloads=None,
        return_archive_refs=False,
    ):
        conversation_id(cid)
        self._metadata(title, graph_snapshot_id)
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError("CHAT_REVISION_REQUIRED")
        encode_snapshot(snapshot, check_size=False)
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT revision FROM conversations WHERE id=?", (cid,)).fetchone()
            if row is None:
                raise KeyError("CHAT_NOT_FOUND")
            if row[0] != expected_revision:
                raise RevisionConflict("CHAT_REVISION_CONFLICT")
            packed = chat_archives.pack(db, cid, snapshot, archive_payloads)
            packed = semantic_chat_turns.reconcile(db, cid, packed)
            if not packed['messages']:
                db.execute('DELETE FROM conversation_archives WHERE conversation_id=?', (cid,))
            text = encode_snapshot(packed)
            db.execute(
                "UPDATE conversations SET title=?,revision=revision+1,updated_at=?,graph_snapshot_id=?,snapshot=? WHERE id=?",
                (title, now, graph_snapshot_id, text, cid),
            )
            saved = dict(db.execute('SELECT * FROM conversations WHERE id=?', (cid,)).fetchone())
            saved['snapshot'] = json.loads(saved['snapshot'])
            saved['archive_storage'] = chat_archives.VERSION
            saved['archive_upload_encoding'] = chat_archives.WIRE_ENCODING
            saved['archive_ids'] = chat_archives.hydrate(db, cid, saved['snapshot'], include=not return_archive_refs)
            saved.update(semantic_chat_turns.public_head(db, cid))
            pending = db.execute('SELECT record FROM pending_clarifications WHERE conversation_id=?', (cid,)).fetchone()
            saved['pending_clarification'] = json.loads(pending[0])['public'] if pending else None
        return saved

    def put_pending(self, cid, key, record, event=None):
        conversation_id(cid)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT id FROM conversations WHERE id=?", (cid,)).fetchone() is None:
                raise KeyError("CHAT_NOT_FOUND")
            if db.execute("SELECT id FROM pending_clarifications WHERE conversation_id=?", (cid,)).fetchone():
                raise RevisionConflict("CHAT_CLARIFICATION_ALREADY_PENDING")
            db.execute(
                "INSERT INTO pending_clarifications VALUES (?,?,?)",
                (key, cid, json.dumps(record, ensure_ascii=False, allow_nan=False)),
            )
            if event is not None:
                self._record_event(db, cid, key, event)

    def _record_event(self, db, cid, key, event):
        ids = event.get('message_ids')
        if ids is not None:
            snapshot = json.loads(db.execute('SELECT snapshot FROM conversations WHERE id=?', (cid,)).fetchone()[0])
            messages = {m['id']: m for m in snapshot['messages']}
            user = messages.get(ids.get('user'))
            assistant = messages.get(ids.get('assistant'))
            if (
                not user
                or user['role'] != 'user'
                or user['text'] != event['actual_utterance']
                or not assistant
                or assistant['role'] != 'assistant'
                or not assistant.get('pending')
            ):
                raise RevisionConflict('CHAT_CLARIFICATION_MESSAGES_NOT_SAVED')
        db.execute(
            'INSERT INTO clarification_events VALUES (?,?,?,?,?)',
            (
                str(uuid4()),
                cid,
                key,
                datetime.now(timezone.utc).isoformat(),
                json.dumps(event, ensure_ascii=False, allow_nan=False),
            ),
        )

    def transition_pending(self, cid, key, binding, new_record, event, *, expected_record=None):
        conversation_id(cid)
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute(
                'SELECT record FROM pending_clarifications WHERE conversation_id=? AND id=?', (cid, key)
            ).fetchone()
            if row is None:
                raise ValueError('CLARIFICATION_EXPIRED_OR_UNKNOWN')
            if json.loads(row[0])['binding'] != binding:
                raise ValueError('CLARIFICATION_CONTEXT_CHANGED')
            if expected_record is not None and json.dumps(
                json.loads(row[0]), sort_keys=True, allow_nan=False
            ) != json.dumps(expected_record, sort_keys=True, allow_nan=False):
                raise RevisionConflict('CLARIFICATION_PENDING_CHANGED')
            self._record_event(db, cid, key, event)
            if new_record is None:
                db.execute('DELETE FROM pending_clarifications WHERE conversation_id=? AND id=?', (cid, key))
            else:
                db.execute(
                    'UPDATE pending_clarifications SET id=?,record=? WHERE conversation_id=? AND id=?',
                    (new_record['public']['id'], json.dumps(new_record, ensure_ascii=False, allow_nan=False), cid, key),
                )

    def clarification_events(self, cid):
        conversation_id(cid)
        with closing(self._connect()) as db:
            rows = db.execute(
                'SELECT id,pending_id,created_at,record FROM clarification_events WHERE conversation_id=? ORDER BY created_at,id',
                (cid,),
            ).fetchall()
        return [{**dict(row), 'record': json.loads(row['record'])} for row in rows]

    def pending_for(self, cid):
        conversation_id(cid)
        with closing(self._connect()) as db:
            row = db.execute("SELECT record FROM pending_clarifications WHERE conversation_id=?", (cid,)).fetchone()
        return json.loads(row[0])["public"] if row else None

    def get_pending(self, cid, key):
        conversation_id(cid)
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT record FROM pending_clarifications WHERE conversation_id=? AND id=?", (cid, key)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def discard_pending(self, cid, key=None, *, erase_events=False):
        conversation_id(cid)
        with closing(self._connect()) as db, db:
            row = db.execute(
                'SELECT id,record FROM pending_clarifications WHERE conversation_id=?'
                + (' AND id=?' if key is not None else ''),
                (cid, key) if key is not None else (cid,),
            ).fetchone()
            if row and not erase_events:
                pending = json.loads(row['record'])
                if pending['public']['ambiguity'].get('kind') == 'EXCERPT_MEANING_V1':
                    self._record_event(
                        db,
                        cid,
                        row['id'],
                        {
                            'action': 'CANCEL',
                            'actual_utterance': '',
                            'message_ids': None,
                            'original_question': pending['text'],
                            'pending': pending['public'],
                            'explicit_user_action': True,
                        },
                    )
            if key is None:
                db.execute("DELETE FROM pending_clarifications WHERE conversation_id=?", (cid,))
            else:
                db.execute("DELETE FROM pending_clarifications WHERE conversation_id=? AND id=?", (cid, key))
            if erase_events:
                db.execute('DELETE FROM clarification_events WHERE conversation_id=?', (cid,))
                db.execute('DELETE FROM semantic_chat_turns WHERE conversation_id=?', (cid,))
                db.execute('DELETE FROM semantic_failed_turns WHERE conversation_id=?', (cid,))

    def delete(self, cid):
        conversation_id(cid)
        with closing(self._connect()) as db, db:
            deleted = db.execute("DELETE FROM conversations WHERE id=?", (cid,)).rowcount
        return deleted == 1
