"""대화마다 어느 교육과정·어느 그래프로 시작했는지 적어 둔다.

- 대화의 첫 질문에서 정한다: 교육과정 = 학생이 고른 것, 그래프 = 그때 답변에 쓰던 그 교육과정의 그래프 해시.
- 그 뒤 질문은 적어 둔 교육과정으로 답한다(같은 대화에 두 교육과정의 답이 섞이지 않게). 다른 교육과정은 새 대화에서 고른다.
- 그 교육과정의 그래프 해시가 달라졌거나(반영·빼기·되돌리기) 그 교육과정이 없어졌으면 이어 답하지 않는다.
  판 번호가 아니라 그 교육과정의 그래프 해시로 본다 — 다른 학과 PDF만 바뀌었거나 같은 버전으로 되돌아왔으면 앞 대화의 내용이 그대로 맞으므로 막지 않는다.
- 적어 둔 것이 없는데 앞 대화가 있으면 이 기능이 들어가기 전의 대화다 → 기본 교육과정·기본 그래프로 시작한 것으로 본다(그때는 그것뿐이었음).
질문·답 글은 적지 않는다(방문자 해시, 대화 번호, 교육과정 ID, 그래프 해시, 판 번호, 시각)."""

from contextlib import closing
from pathlib import Path
import sqlite3
import time

CHANGED_TEXT = (
    '이 대화를 시작한 뒤 답변에 쓰는 학사 자료가 바뀌었습니다. 앞에서 안내한 내용이 지금 자료와 다를 수 있어 이어서 답하지 않았습니다. '
    '새 대화에서 질문해 주세요. 이전 대화는 대화 목록에서 다시 볼 수 있습니다.'
)


class Bindings:
    def __init__(self, path, base_id, base_sha):
        self.path, self.base = Path(path), {'curriculum_id': base_id, 'graph_sha256': base_sha, 'generation': None}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._db()) as db, db:
            db.execute(
                'CREATE TABLE IF NOT EXISTS conversations(visitor TEXT NOT NULL, chat TEXT NOT NULL, curriculum_id TEXT NOT NULL, '
                'graph_sha256 TEXT NOT NULL, generation INTEGER, at REAL NOT NULL, PRIMARY KEY(visitor, chat))'
            )

    def _db(self):
        return sqlite3.connect(self.path, timeout=5)

    def _run(self, sql, args=()):
        try:
            with closing(self._db()) as db, db:
                return db.execute(sql, args).fetchone()
        except sqlite3.Error as error:
            raise OSError('CONVERSATION_BINDING_STORE') from error  # 서비스의 저장소 오류 안내로(답을 짐작해 내지 않음)

    def get(self, visitor, chat):
        row = self._run(
            'SELECT curriculum_id, graph_sha256, generation FROM conversations WHERE visitor=? AND chat=?',
            (visitor, chat),
        )
        return dict(zip(('curriculum_id', 'graph_sha256', 'generation'), row)) if row else None

    def forget(self, visitor, chat):
        self._run('DELETE FROM conversations WHERE visitor=? AND chat=?', (visitor, chat))

    def choose(self, visitor, chat, history, wanted, view):
        """이 질문에 쓸 (보기, 바뀜 안내가 필요한가). view(교육과정 ID) → {'service','curriculum_id','graph_sha256','generation'} 또는 None.
        history: 앞 메시지가 있는가. 앞이 비었으면(첫 질문) 고른 교육과정으로 새로 적는다."""
        if chat is None:
            return view(wanted) or view(None), False
        if not history:
            v = view(wanted) or view(None)
            self._run(
                'INSERT OR REPLACE INTO conversations VALUES (?,?,?,?,?,?)',
                (visitor, chat, v['curriculum_id'], v['graph_sha256'], v['generation'], time.time()),
            )
            return v, False
        bound = self.get(visitor, chat) or self.base
        v = view(bound['curriculum_id'])
        if v is None:
            return view(None), True
        return v, v['graph_sha256'] != bound['graph_sha256']
