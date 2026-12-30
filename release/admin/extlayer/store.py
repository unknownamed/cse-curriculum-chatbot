"""확장 저장소(상태 폴더 안, 저장소·공개 묶음에 넣지 않음).

<root>/registry.json {'generation': n, 'live': 켜진 버전 ID, 'active': [켜진 버전의 확장 ID…]} — 답변 쪽은 generation이 바뀌면 그 버전으로 바꿔 낀다
<root>/versions/<V0000>/version.json 그래프 버전(지우지 않음): 번호·만든 시각·사람·사유·바탕 버전·켜진 PDF 목록(층 해시)·교육과정별 그래프 파일과 SHA256
<root>/versions/<V0000>/layers/<확장 ID>.json 그 버전이 쓴 층 사본(고정 — 나중에 후보를 고쳐도 옛 버전은 그대로)
<root>/graphs/<교육과정>.<sha16>.json 버전이 쓰는 합친 그래프(내용 해시 이름, 지우지 않음). 기본 교육과정에 층이 없으면 기본 그래프 파일 그대로(V0000 = 기본)
버전 동작: 반영 = 지금 버전의 PDF들 + 이 PDF로 새 버전 · PDF별 빼기 = 지금 버전에서 그 PDF만 뺀 새 버전 · 되돌리기 = 옛 버전을 그대로 다시 켬(새 버전 안 만듦)
<root>/audit.jsonl 기록 한 줄씩: 언제·누가·무엇을(확장 ID·후보 ID·바꾼 값)
<root>/<확장 ID>/meta.json 문서 이름·파일·SHA256·쪽 수·범위·교육과정 줄·상태·추출 진행·추출 기록 요약
<root>/<확장 ID>/source.pdf 올린 PDF 그대로
<root>/<확장 ID>/pages/pN.png·pN.txt 검토 화면용 쪽 그림과 쪽 글자
<root>/<확장 ID>/candidates.json 추출 후보(상태: pending·approved·deleted, 고친 기록)
<root>/<확장 ID>/tables.json 표 목록(읽은 방법·격자·읽지 못한 까닭)과 다 읽지 못한 글
<root>/<확장 ID>/layer.json 마지막으로 반영할 때 만든 층(버전에는 사본이 들어감)
상태: uploaded → extracting → extracted(검토 중), 실패면 failed. 답변에 쓰이는지는 켜진 버전에 그 PDF가 있는지로 정한다(옛 'applied'·'removed'도 검토 상태로 읽음)
"""

from copy import deepcopy
import hashlib, json, os, re, secrets, threading, time
import unicodedata
from pathlib import Path

from . import candidates as C
from . import compose
from . import tables as T
from .validate import check_layer
from .yielding import ExtractionCancelled

PDF_MAX_BYTES = 100 * 1024 * 1024  # 쪽 수 제한은 없음(파일 크기만 — 공개 주소로 보낼 수 있는 크기)
EDITABLE_CLAIM = ('대상', '대상 종류', '관계', '세부', '값', '단위', '비교', '양상', '조건', '원문')
EDITABLE_COURSE = C.COURSE_FIELDS


def page_numbers(said, total):
    """'265-269'·'3, 265~269' → 쪽 번호 목록(문서 차례). 학과마다 몇 쪽씩 든 두꺼운 편람에서 그 학과의 쪽만 쓴다."""
    out = set()
    said = re.sub(
        r'(?<=\d)\s*(?:쪽|페이지|p\.?)', '', unicodedata.normalize('NFKC', str(said)).lower()
    )  # '265-269 쪽'·'265∼269'·'265,'
    for part in filter(None, re.split(r'[,\s]+', re.sub(r'\s*[-~–—〜∼]\s*', '-', said.strip()))):
        m = re.fullmatch(r'(\d{1,5})(?:-(\d{1,5}))?', part)
        if not m:
            raise ValueError('PAGES_FORMAT')
        a, b = int(m[1]), int(m[2] or m[1])
        if a > b:
            raise ValueError('PAGES_REVERSED:%s' % part)
        if a < 1 or b > total:
            raise ValueError('PAGES_OUT_OF_DOCUMENT:%d' % total)
        out |= set(range(a, b + 1))
    if not out:
        raise ValueError('PAGES_FORMAT')
    return sorted(out)


def _write(path, data):
    path = Path(path)
    tmp = path.with_name(path.name + '.%s.tmp' % secrets.token_hex(4))
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    _patient(lambda: os.replace(tmp, path))


_FILES = threading.RLock()


def _patient(work, seconds=3.0):
    """윈도우는 누가 읽는 파일을 바꿔 쓰지 못한다(PermissionError) — 관리자 화면이 상태를 읽는 순간 추출이 상태를 적다 실패하던 것.
    이 프로세스 안에서는 잠금으로 번갈아 하고, 다른 프로그램(백신 등)이 잡고 있으면 잠깐씩 쉬며 다시 한다."""
    until = time.monotonic() + seconds
    while True:
        try:
            with _FILES:
                return work()
        except PermissionError:
            if time.monotonic() > until:
                raise
            time.sleep(0.01)


def _read(path, default=None):
    path = Path(path)
    return _patient(lambda: json.loads(path.read_text(encoding='utf-8')) if path.exists() else default)


class Store:
    def __init__(self, root, base_graph_path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.base_path = Path(base_graph_path)
        self.base = json.loads(self.base_path.read_bytes())
        self.lock = threading.RLock()
        self.cancels = {}  # 도는 추출: 확장 ID → 멈춤 표시
        self.base_sha = hashlib.sha256(self.base_path.read_bytes()).hexdigest()
        with self.lock:
            reg = _read(self.root / 'registry.json')
            if not (self.root / 'versions' / 'V0000' / 'version.json').exists():
                self._new_version('system', 'base', {}, None, '기본 그래프(확장 없음)')
            if reg is None:
                _write(self.root / 'registry.json', {'generation': 0, 'live': 'V0000', 'active': []})
            elif 'live' not in reg:  # 버전 이전 저장소: 켜진 층이 있으면 그 층들로 버전을 하나 만들어 켬
                layers = {
                    i: _read(self._dir(i) / 'layer.json')
                    for i in reg['active']
                    if (self._dir(i) / 'layer.json').exists()
                }
                v = (
                    self._new_version('system', 'migrate', layers, 'V0000', '버전 도입 전 켜져 있던 층')
                    if layers
                    else self.version('V0000')
                )
                _write(
                    self.root / 'registry.json',
                    {
                        'generation': reg['generation'] + 1,
                        'live': v['id'],
                        'active': [e['id'] for e in v['extensions']],
                    },
                )
            self._new_base()
            # 서비스가 내려가며 끊긴 추출(상태가 '추출 중'으로 남음)은 실패로 바로잡아 다시 추출할 수 있게 한다(이 Store가 막 만들어졌으니 도는 추출은 없음)
            for d in self.root.iterdir():
                m = _read(d / 'meta.json') if d.is_dir() else None
                if m and m.get('status') == 'extracting':
                    m.update(
                        status='failed',
                        progress=None,
                        extraction={'error': 'INTERRUPTED: 추출 중 서비스가 다시 시작됨 — 다시 추출하세요'},
                    )
                    _write(d / 'meta.json', m)
                    self.audit('system', 'extract_failed', m['id'], error='INTERRUPTED')

    def _new_base(self):
        """서비스의 새 판이 다른 기본 그래프를 쓰면, 켜 둔 버전에는 옛 기본 그래프의 해시가 적혀 있어 열리지 않고(VERSION_GRAPH_HASH_MISMATCH)
        켜 둔 PDF가 학생 화면에서 말없이 빠졌다. 켜 둔 PDF들의 층을 새 기본 그래프 위에 다시 얹은 버전을 만들어 켠다.
        새 기본 그래프와 맞지 않는 층은 빼고 까닭을 남긴다(관리자가 그 PDF를 다시 반영하면 새 기본 그래프에 맞춰 층을 새로 만든다)."""
        live = self.live_version()
        if live['base_graph']['sha256'] == self.base_sha:
            return
        kept, lost = {}, {}
        for e, layer in zip(live['extensions'], self.version_layers(live)):
            try:
                probs = check_layer(
                    layer, compose.compose(self.base, list(kept.values()) + [layer], layer['curriculum']['id'])
                )
            except Exception as error:
                probs = ['%s: %s' % (type(error).__name__, str(error)[:200])]
            if probs:
                lost[e['id']] = {'title': e['title'], 'problems': [str(p)[:200] for p in probs[:3]]}
            else:
                kept[e['id']] = layer
        note = (
            '기본 그래프가 바뀜'
            + ('' if not live['extensions'] else ' — 켜 둔 PDF %d개를 새 기본 그래프에 다시 얹음' % len(kept))
            + (
                ', 새 기본 그래프와 맞지 않아 뺀 PDF: %s(다시 반영하세요)'
                % ', '.join(x['title'] for x in lost.values())
                if lost
                else ''
            )
        )
        v = self._new_version('system', 'base_changed', kept, live['id'], note)
        reg = self._go_live(v)
        self.audit(
            'system',
            'base_changed',
            None,
            version=v['id'],
            previous=live['id'],
            generation=reg['generation'],
            extensions=list(kept),
            dropped=lost,
        )

    # 읽기
    def registry(self):
        return _read(self.root / 'registry.json')

    def meta(self, ext_id):
        m = _read(self._dir(ext_id) / 'meta.json')
        if m is None:
            raise KeyError('EXTENSION_NOT_FOUND')
        return m

    # 그래프 버전
    def version(self, vid):
        if not (isinstance(vid, str) and vid.startswith('V') and vid[1:].isdigit()):
            raise KeyError('VERSION_NOT_FOUND')
        v = _read(self.root / 'versions' / vid / 'version.json')
        if v is None:
            raise KeyError('VERSION_NOT_FOUND')
        return v

    def versions(self):
        live = self.registry()['live']
        out = []
        for d in sorted((self.root / 'versions').iterdir()):
            v = _read(d / 'version.json')
            if v:
                out.append(dict(v, live=v['id'] == live))
        return out

    def live_version(self):
        return self.version(self.registry()['live'])

    def version_layers(self, v):
        return [_read(self.root / 'versions' / v['id'] / 'layers' / ('%s.json' % e['id'])) for e in v['extensions']]

    def _new_version(self, user, reason, layers, based_on, note=''):
        """layers: {확장 ID: 층}(차례 유지). 합친 그래프를 만들어 파일·해시를 적고 버전 폴더에 층 사본을 둔다. 켜지는 않는다."""
        vdir = self.root / 'versions'
        vdir.mkdir(exist_ok=True)
        number = 1 + max([int(d.name[1:]) for d in vdir.iterdir() if d.name[1:].isdigit()] or [-1])
        vid = 'V%04d' % number
        ordered = list(layers.values())
        paths = compose.write_views(self.base_path, ordered, self.root / 'graphs')
        graphs = {}
        for cid, path in paths.items():
            if Path(path) == self.base_path:
                graphs[cid] = {'file': 'BASE', 'sha256': self.base_sha}
            else:
                graphs[cid] = {'file': Path(path).name, 'sha256': hashlib.sha256(Path(path).read_bytes()).hexdigest()}
        v = {
            'id': vid,
            'number': number,
            'created_at': time.time(),
            'created_at_text': time.strftime('%Y-%m-%d %H:%M:%S'),
            'created_by': user,
            'reason': reason,
            'note': note,
            'based_on': based_on,
            'base_graph': {'file': self.base_path.name, 'sha256': self.base_sha},
            'extensions': [
                {
                    'id': i,
                    'title': l['title'],
                    'curriculum_id': l['curriculum']['id'],
                    'layer_sha256': compose.layer_digest(l),
                }
                for i, l in layers.items()
            ],
            'graphs': graphs,
            'curricula': compose.curricula(self.base, ordered),
        }
        d = vdir / vid
        (d / 'layers').mkdir(parents=True)
        for i, l in layers.items():
            _write(d / 'layers' / ('%s.json' % i), l)
        _write(d / 'version.json', v)
        return v

    def _go_live(self, v):
        reg = self.registry()
        reg = {'generation': reg['generation'] + 1, 'live': v['id'], 'active': [e['id'] for e in v['extensions']]}
        _write(self.root / 'registry.json', reg)
        return reg

    def rollback(self, user, vid):
        """되돌리기: 옛 버전을 그대로 다시 켠다(새 버전을 만들지 않음, 그 버전의 그래프 파일·해시를 확인)."""
        with self.lock:
            v = self.version(vid)
            before = self.registry()['live']
            if vid == before:
                raise ValueError('ALREADY_LIVE')
            self._check_graphs(v)
            reg = self._go_live(v)
        self.audit(
            user,
            'rollback',
            None,
            version=vid,
            previous=before,
            generation=reg['generation'],
            extensions=[e['id'] for e in v['extensions']],
        )
        return reg

    def _check_graphs(self, v):
        for cid, g in v['graphs'].items():
            path = self.base_path if g['file'] == 'BASE' else self.root / 'graphs' / g['file']
            if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != g['sha256']:
                raise ValueError('VERSION_GRAPH_HASH_MISMATCH:%s:%s' % (v['id'], cid))

    def candidates(self, ext_id):
        return _read(self._dir(ext_id) / 'candidates.json', [])

    def tables(self, ext_id):
        """추출이 남긴 표 목록(읽은 방법·읽지 못한 까닭)과 다 읽지 못한 글. 옛 추출에는 없으니 빈 목록."""
        return _read(self._dir(ext_id) / 'tables.json', {'tables': [], 'unread': []})

    def left(self, ext_id):
        """표에도 글 후보에도 들지 않은 원문 글. 지금 후보로 다시 센다. 옛 추출에는 자리 기록이 없어 빈 목록."""
        doc = self.tables(ext_id)
        return T.leftover(doc.get('source') or [], doc['tables'], self.candidates(ext_id))[0]

    def list(self):
        reg = self.registry()
        out = []
        for d in sorted(self.root.iterdir()):
            if d.is_dir() and (d / 'meta.json').exists():
                m = _read(d / 'meta.json')
                cs = _read(d / 'candidates.json', [])
                m['counts'] = {s: sum(c['status'] == s for c in cs) for s in ('pending', 'approved', 'deleted')}
                m['active'] = m['id'] in reg['active']
                if m['status'] in ('applied', 'removed'):
                    m['status'] = 'extracted'  # 버전 이전 상태 이름
                out.append(m)
        return sorted(out, key=lambda m: m['created_at'])

    def active_layers(self):
        return self.version_layers(self.live_version())

    def audit_tail(self, n=200):
        p = self.root / 'audit.jsonl'
        if not p.exists():
            return []
        return [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines()[-n:]]

    def _dir(self, ext_id):
        if not (isinstance(ext_id, str) and ext_id.isalnum() and len(ext_id) <= 40):
            raise KeyError('EXTENSION_NOT_FOUND')
        return self.root / ext_id

    def audit(self, user, action, ext_id=None, **detail):
        line = {
            'at': time.strftime('%Y-%m-%d %H:%M:%S'),
            'ts': time.time(),
            'user': user,
            'action': action,
            'ext_id': ext_id,
            **detail,
        }
        with self.lock, (self.root / 'audit.jsonl').open('a', encoding='utf-8') as f:
            f.write(json.dumps(line, ensure_ascii=False) + '\n')

    # 올리기
    def upload(self, user, filename, data, scope):
        if len(data) > PDF_MAX_BYTES:
            raise ValueError('PDF_TOO_LARGE')
        if not data.startswith(b'%PDF-'):
            raise ValueError('NOT_A_PDF')
        said = str(scope.get('쪽') or '').strip()
        if len(said) > 2000:
            raise ValueError('PAGES_FORMAT')  # 잘라 쓰면 고르지 않은 쪽이 들어감
        doc_name, apart = str(scope.get('문서') or '').strip()[:40], bool(scope.get('따로'))
        plus = bool(scope.get('더하기'))  # 기존 자료에 더하기: 기본 그래프는 그대로 두고 따로 만든 그래프를 함께 찾아봄
        if plus:
            doc_name = doc_name or Path(filename).stem.strip()[:40] or 'PDF'
        if doc_name:
            scope = dict(scope, 학과=doc_name, 연도=str(scope.get('연도') or time.strftime('%Y')), 전공유형='문서')
        year = re.fullmatch(
            r'((?:19|20)\d\d)\s*(?:학년도|년도|년)?(?:\s*교육\s*과정)?', str(scope.get('연도') or '').strip()
        )
        if not year:
            raise ValueError('SCOPE_REQUIRED')
        scope = {
            '학과': str(scope.get('학과') or '').strip()[:40],
            '연도': int(year[1]),
            '전공유형': str(scope.get('전공유형') or '').strip()[:20],
        }
        if doc_name:
            scope['문서'] = doc_name
        if apart:
            scope['따로'] = True
        if plus:
            scope['더하기'] = True
        if not scope['학과'] or not scope['전공유형'] or not 1990 <= scope['연도'] <= 2100:
            raise ValueError('SCOPE_REQUIRED')
        import pymupdf

        try:
            doc = pymupdf.open(stream=data, filetype='pdf')
            pages = doc.page_count
        except Exception:
            raise ValueError('PDF_UNREADABLE')
        if doc.needs_pass:
            raise ValueError('PDF_LOCKED')
        numbers, whole, kept = (
            page_numbers(said, pages) if said else None,
            pages,
            data,
        )  # 고른 쪽의 번호(원본 PDF의 쪽 차례)
        if numbers:
            pages = len(numbers)
        if pages < 1:
            raise ValueError('PDF_UNREADABLE')
        if numbers:
            doc.select([n - 1 for n in numbers])
            kept = doc.tobytes(garbage=3, deflate=True)
        ext_id = 'E' + time.strftime('%Y%m%d%H%M%S') + secrets.token_hex(2)
        title = Path(filename).stem.strip()[:80] or ext_id
        if numbers:
            title = '%s(%s)' % (title, scope['학과'])  # 같은 편람에서 학과마다 골라 올리면 이름이 겹침
        d = self._dir(ext_id)
        d.mkdir()
        (d / 'source.pdf').write_bytes(kept)
        meta = {
            'id': ext_id,
            'title': title,
            'filename': Path(filename).name[:120],
            'sha256': hashlib.sha256(data).hexdigest(),
            'bytes': len(data),
            'pages': pages,
            'scope': scope,
            'curriculum': compose.curriculum_entry(scope, title, self.base),
            'status': 'uploaded',
            'created_by': user,
            'created_at': time.time(),
            'progress': None,
            'extraction': None,
            **({'page_numbers': numbers, 'whole_pages': whole} if numbers else {}),
        }
        _write(d / 'meta.json', meta)
        self.audit(
            user,
            'upload',
            ext_id,
            filename=meta['filename'],
            sha256=meta['sha256'],
            pages=pages,
            **({'page_numbers': numbers} if numbers else {}),
            scope=scope,
            curriculum_id=meta['curriculum']['id'],
        )
        return meta

    def update_meta(self, ext_id, **values):
        with self.lock:
            m = self.meta(ext_id)
            m.update(values)
            _write(self._dir(ext_id) / 'meta.json', m)
            return m

    def page_text(self, ext_id, page):
        p = self._dir(ext_id) / 'pages' / ('p%d.txt' % int(page))
        return p.read_text(encoding='utf-8') if p.exists() else ''

    # 추출(무거움: 서비스가 따로 실이 돌린다)
    def extract(self, user, ext_id, llm, table_mode='program', claims_on=True, text_mode=False):
        """학생 질문이 먼저다: llm이 YieldingLLM이면 질문이 올 때 비켰다가 그 쪽을 다시 하고, 그 상태(기다리는 까닭·양보 횟수)를 progress에 적는다.
        관리자가 멈추면(cancel_extract) 추출 전 상태로 돌아간다(앞서 뽑아 둔 후보와 검토는 그대로)."""
        from . import extractor

        if table_mode not in extractor.TABLE_MODES:
            raise ValueError('TABLE_MODE')
        with self.lock:
            m = self.meta(ext_id)
            if m['status'] == 'extracting':
                raise ValueError('EXTRACTION_NOT_ALLOWED_IN_STATE:' + m['status'])
            if ext_id in self.registry()['active']:
                raise ValueError('EXTRACTION_NOT_ALLOWED_WHILE_LIVE')
            before = {'status': m['status'], 'extraction': m.get('extraction')}
            stop = self.cancels[ext_id] = threading.Event()
            self.update_meta(
                ext_id, status='extracting', progress={'stage': '파싱', 'done': 0, 'total': m['pages']}, extraction=None
            )
        self.audit(user, 'extract_start', ext_id, table_mode=table_mode, claims_on=claims_on)
        began = time.time()
        shown = {'stage': '파싱', 'done': 0, 'total': m['pages']}

        def progress(**p):
            if stop.is_set():
                raise ExtractionCancelled('CANCELLED')
            shown.update(p)
            shown['updated'] = time.time()
            self.update_meta(ext_id, progress=dict(shown))

        def waiting(
            **w,
        ):  # waiting: 'STUDENT'(학생 질문 먼저) · 'MODEL'(모델 준비 중) · None(다시 추출 중), yields, waited(초)
            shown.update(w)
            shown['updated'] = time.time()
            self.update_meta(ext_id, progress=dict(shown))

        if hasattr(llm, 'bind'):
            llm.bind(waiting, stop.is_set)
        try:
            d = self._dir(ext_id)
            pages = extractor.parse_pdf(
                d / 'source.pdf', d / 'pages', numbers=m.get('page_numbers'), text_mode=text_mode, progress=progress
            )
            cands, log = extractor.run(
                pages,
                m['title'],
                dict(m['scope'], 학과='', 전공유형='') if m['scope'].get('문서') else m['scope'],
                llm,
                progress=progress,
                table_mode=table_mode,
                claims_on=claims_on,
                text_mode=text_mode,
            )
            stats = dict(getattr(llm, 'stats', None) or {})
            if stats:
                log['yielding'] = stats
            _write(d / 'candidates.json', cands)
            _write(
                d / 'tables.json', {'tables': log.pop('tables'), 'unread': log['unread'], 'source': log.pop('source')}
            )
            _write(d / 'extraction_log.json', log)
            summary = {
                'seconds': round(time.time() - began, 1),
                'calls': len(log['calls']),
                'errors': len(log['errors']),
                'claims': sum(c['type'] == 'claim' for c in cands),
                'courses': sum(c['type'] == 'course' for c in cands),
                'texts': sum(c['type'] == 'text' for c in cands),
                'table_rows': sum(bool(c.get('table')) for c in cands),
                'tables': len(self.tables(ext_id)['tables']),
                'tables_unread': sum(t['kind'] == '읽지 못함' for t in self.tables(ext_id)['tables']),
                'text_unread': len(log['unread']),
                'chars': {k: sum(p[k] for p in log['places']) for k in ('쪽', '표', '글 후보', '읽지 않은 글')},
                'blocked': sum(bool(c['problems']) for c in cands),
                'table_mode': table_mode,
                'claims_on': claims_on,
            }
            if stats:
                summary.update(yields=stats['yields'], waited=round(stats['waited_seconds'], 1))
            self.update_meta(ext_id, status='extracted', progress=None, extraction=summary)
            self.audit(user, 'extract_done', ext_id, **summary)
        except ExtractionCancelled:
            self.update_meta(ext_id, status=before['status'], progress=None, extraction=before['extraction'])
            self.audit(
                user, 'extract_cancelled', ext_id, seconds=round(time.time() - began, 1), page_stage=shown.get('stage')
            )
        except Exception as error:
            self.update_meta(
                ext_id,
                status='failed',
                progress=None,
                extraction={'error': '%s: %s' % (type(error).__name__, str(error)[:300])},
            )
            self.audit(user, 'extract_failed', ext_id, error=type(error).__name__)
            raise
        finally:
            with self.lock:
                if self.cancels.get(ext_id) is stop:
                    del self.cancels[ext_id]

    def cancel_extract(self, user, ext_id):
        self.meta(ext_id)
        with self.lock:
            stop = self.cancels.get(ext_id)
            if stop is None:
                raise ValueError('NOT_EXTRACTING')
            stop.set()
        self.audit(user, 'extract_cancel', ext_id)

    # 검토: 승인·지우기·되살리기·고치기
    def review(self, user, ext_id, cid, action, data=None):
        with self.lock:
            m = self.meta(ext_id)
            if m['status'] not in ('extracted', 'applied', 'removed'):
                raise ValueError('REVIEW_NOT_ALLOWED_IN_STATE:' + m['status'])
            cs = self.candidates(ext_id)
            c = next((x for x in cs if x['cid'] == cid), None)
            if c is None:
                raise KeyError('CANDIDATE_NOT_FOUND')
            before = deepcopy(c['data'])
            if action == 'edit':
                if c['type'] == 'text':
                    raise ValueError('TEXT_AS_PRINTED')
                allowed = EDITABLE_CLAIM if c['type'] == 'claim' else EDITABLE_COURSE
                if not isinstance(data, dict) or set(data) - set(allowed):
                    raise ValueError('EDIT_FIELDS')
                c['data'].update(data)
                if (
                    c['type'] == 'course'
                    and isinstance(c['data'].get('학점'), str)
                    and c['data']['학점'].strip().isdigit()
                ):
                    c['data']['학점'] = int(c['data']['학점'])
                C.recheck(c, self.page_text(ext_id, c['page']))
                c['edited'] = True
                if c['status'] == 'approved' and c['problems']:
                    c['status'] = 'pending'
            elif action == 'approve':
                C.recheck(c, self.page_text(ext_id, c['page']))
                if c['problems']:
                    raise ValueError('CANDIDATE_HAS_PROBLEMS')
                clash = C.conflicts(c, cs)
                if clash:
                    raise ValueError('CONFLICTS_WITH_APPROVED:' + ','.join(clash))
                c['status'] = 'approved'
            elif action == 'delete':
                c['status'] = 'deleted'
            elif action == 'restore':
                c['status'] = 'pending'
            else:
                raise ValueError('UNKNOWN_ACTION')
            c['history'].append({'at': time.time(), 'user': user, 'action': action})
            _write(self._dir(ext_id) / 'candidates.json', cs)
        self.audit(
            user,
            'candidate_' + action,
            ext_id,
            cid=cid,
            before=before if action == 'edit' else None,
            after=c['data'] if action == 'edit' else None,
        )
        return c

    def add_open(self, user, ext_id, page, data):
        """관리자가 '원문이 정하지 않음' 주장을 후보로 더한다(모델은 이 꼴을 뽑지 않음). 다른 후보처럼 승인해야 반영에 들어간다."""
        fields = ('대상', '대상 종류', '관계', '세부', '조건', '원문')
        with self.lock:
            m = self.meta(ext_id)
            if m['status'] not in ('extracted', 'applied', 'removed'):
                raise ValueError('REVIEW_NOT_ALLOWED_IN_STATE:' + m['status'])
            if not isinstance(data, dict) or set(data) - set(fields):
                raise ValueError('OPEN_FIELDS')
            page = int(page)
            if page not in (m.get('page_numbers') or range(1, m['pages'] + 1)):
                raise ValueError('PAGE_OUT_OF_DOCUMENT')
            d = {k: str(data.get(k) or '').strip() for k in fields if k != '조건'}
            d.update(
                {'조건': [str(x).strip() for x in data.get('조건') or [] if str(x).strip()], '값': None, '해결': C.OPEN}
            )
            cs = self.candidates(ext_id)
            n = 1 + max([int(c['cid'][1:]) for c in cs if c['cid'].startswith('m')], default=0)
            c = C.recheck(
                {
                    'type': 'claim',
                    'page': page,
                    'data': d,
                    'cid': 'm%04d' % n,
                    'status': 'pending',
                    'added_by_admin': True,
                    'history': [{'at': time.time(), 'user': user, 'action': 'add'}],
                },
                self.page_text(ext_id, page),
            )
            if c['problems']:
                raise ValueError('OPEN_CLAIM_PROBLEMS:' + ' / '.join(c['problems']))
            cs.append(c)
            _write(self._dir(ext_id) / 'candidates.json', cs)
        self.audit(user, 'candidate_add', ext_id, cid=c['cid'], after=d)
        return c

    def review_table(self, user, ext_id, page, index, action, title=None, hr=None, hc=None):
        """표째로: 승인(막힘·관계 확인 알림이 있는 줄은 남김)·삭제·되살리기, 제목 고치기, 관리자가 정한 머리 줄 수·줄 이름 칸 수로 다시 읽기(그 표의 후보만 새로 만든다)."""
        with self.lock:
            m = self.meta(ext_id)
            if m['status'] not in ('extracted', 'applied', 'removed'):
                raise ValueError('REVIEW_NOT_ALLOWED_IN_STATE:' + m['status'])
            doc = self.tables(ext_id)
            tb = next((t for t in doc['tables'] if (t['page'], t['index']) == (page, index)), None)
            if tb is None:
                raise KeyError('TABLE_NOT_FOUND')
            cs = self.candidates(ext_id)
            own = lambda c: c['page'] == page and (c.get('table') or {}).get('index') == index
            done = []
            if action in ('approve', 'delete', 'restore'):
                for c in cs:
                    if not own(c):
                        continue
                    if action == 'approve' and (
                        c['status'] != 'pending' or c['problems'] or C.needs_look(c) or C.conflicts(c, cs)
                    ):
                        continue
                    want = {'approve': 'approved', 'delete': 'deleted', 'restore': 'pending'}[action]
                    if c['status'] == want or action == 'restore' and c['status'] != 'deleted':
                        continue
                    c['status'] = want
                    done.append(c['cid'])
            elif action == 'title':
                title = T.clean(title)
                if not title:
                    raise ValueError('TABLE_TITLE_REQUIRED')
                tb['title'] = title
                for c in cs:
                    if own(c):
                        c['data']['대상'] = title
                        c['edited'] = True
                        C.recheck(c, self.page_text(ext_id, page))
                        done.append(c['cid'])
            elif action == 'read':
                if tb['kind'] == '과목 편성표':
                    raise ValueError('TABLE_IS_CATALOG')
                rd = T.redo(tb, title or tb['title'], int(hr), int(hc))
                tb.update(title=rd['title'], hr=rd['hr'], hc=rd['hc'], kind='줄·칸 그대로', why=None, read_by=user)
                cs = [c for c in cs if not own(c)]
                n = 1 + max([int(c['cid'][1:]) for c in cs if c['cid'].startswith('a')], default=0)
                for i, c in enumerate(T.row_claims(dict(tb, read=rd), page, index, m['scope'])):
                    c.update(cid='a%04d' % (n + i), status='pending', history=[])
                    cs.append(C.recheck(c, self.page_text(ext_id, page)))
                    done.append(c['cid'])
            else:
                raise ValueError('UNKNOWN_ACTION')
            for c in cs:
                if c['cid'] in done:
                    c['history'].append({'at': time.time(), 'user': user, 'action': 'table_' + action})
            _write(self._dir(ext_id) / 'candidates.json', cs)
            if action in ('title', 'read'):
                _write(self._dir(ext_id) / 'tables.json', doc)
        self.audit(
            user,
            'table_' + action,
            ext_id,
            page=page,
            index=index,
            title=tb['title'],
            hr=tb['hr'] if action == 'read' else None,
            hc=tb['hc'] if action == 'read' else None,
            count=len(done),
        )
        return done

    def review_bulk(self, user, ext_id, action, page=None, kind=None):
        """한 쪽(또는 전체)의 후보를 한꺼번에: 승인은 막는 문제·부딪침이 없는 대기 후보만. '관계 확인' 알림이 있는 후보는 하나씩 보고 승인하게 남긴다."""
        done = []
        for c in self.candidates(ext_id):
            if (page is None or c['page'] == page) and (kind is None or c['type'] == kind):
                if (
                    action == 'approve'
                    and c['status'] == 'pending'
                    and not c['problems']
                    and not C.needs_look(c)
                    and not C.conflicts(c, self.candidates(ext_id))
                    or action == 'delete'
                    and c['status'] != 'deleted'
                ):
                    self.review(user, ext_id, c['cid'], action)
                    done.append(c['cid'])
        return done

    def approve_all(self, user, ext_id):
        """자동으로 넣기: 막히지 않고 확인할 알림이 없는 대기 후보를 한 번에 승인한다. 기록은 한 줄. 반환 (넣은 수, 남긴 수)."""
        with self.lock:
            if self.meta(ext_id)['status'] != 'extracted':
                raise ValueError('REVIEW_NOT_ALLOWED_IN_STATE')
            cs = self.candidates(ext_id)
            done = 0
            for c in cs:
                if c['status'] != 'pending' or c['problems'] or C.needs_look(c):
                    continue
                c['status'] = 'approved'
                c['history'].append({'at': time.time(), 'user': user, 'action': 'auto_approve'})
                done += 1
            left = sum(c['status'] == 'pending' for c in cs)
            _write(self._dir(ext_id) / 'candidates.json', cs)
        self.audit(user, 'auto_approve', ext_id, count=done, left=left)
        return done, left

    # 반영·빼기
    def apply(self, user, ext_id):
        """반영: 지금 버전의 PDF들 + 이 PDF(승인 후보로 새로 만든 층)로 새 버전을 만들어 켠다(이미 켜져 있으면 새 층으로 바꿈)."""
        with self.lock:
            m = self.meta(ext_id)
            if m['status'] not in ('extracted', 'applied', 'removed'):
                raise ValueError('APPLY_NOT_ALLOWED_IN_STATE:' + m['status'])
            cs = self.candidates(ext_id)
            if not any(c['status'] == 'approved' for c in cs):
                raise ValueError('NOTHING_APPROVED')
            text = {}
            for c in cs:
                if c['status'] == 'approved':
                    text.setdefault(c['page'], self.page_text(ext_id, c['page']))
                    C.recheck(c, text[c['page']])
                    if c['problems']:
                        raise ValueError('APPROVED_CANDIDATE_HAS_PROBLEMS:' + c['cid'])
            cid = m['curriculum']['id']
            live = self.live_version()
            kept = {e['id']: l for e, l in zip(live['extensions'], self.version_layers(live)) if e['id'] != ext_id}
            view = compose.compose(self.base, list(kept.values()), cid) or (
                self.base if cid == compose.base_curriculum_id(self.base) else {'nodes': [], 'edges': [], 'claims': []}
            )
            layer, notes = C.build_layer(m, cs, view, user, time.time(), page_text=lambda page: text.get(page) or '')
            trial = compose.compose(self.base, list(kept.values()) + [layer], cid)
            probs = check_layer(layer, trial)
            if probs:
                raise ValueError('LAYER_SPEC_PROBLEMS:' + json.dumps(probs[:5], ensure_ascii=False)[:400])
            _write(self._dir(ext_id) / 'layer.json', layer)
            v = self._new_version(user, 'apply', dict(kept, **{ext_id: layer}), live['id'], '반영: %s' % m['title'])
            reg = self._go_live(v)
            self.update_meta(
                ext_id,
                applied_at=time.time(),
                applied_by=user,
                layer_counts={
                    'nodes': len(layer['nodes']),
                    'merged_into_existing': len(layer['node_facts']),
                    'edges': len(layer['edges']),
                    'claims': len(layer['claims']),
                },
                apply_notes=notes,
            )
        self.audit(
            user,
            'apply',
            ext_id,
            version=v['id'],
            generation=reg['generation'],
            layer_sha256=compose.layer_digest(layer),
            nodes=len(layer['nodes']),
            claims=len(layer['claims']),
            merged=sorted(layer['node_facts']),
            notes=notes,
        )
        return reg

    def remove(self, user, ext_id):
        """PDF별 빼기: 지금 버전에서 그 PDF만 뺀 나머지 PDF들로 새 버전을 만들어 켠다(옛 버전은 그대로 남아 되돌릴 수 있음)."""
        with self.lock:
            m = self.meta(ext_id)
            live = self.live_version()
            if ext_id not in [e['id'] for e in live['extensions']]:
                raise ValueError('NOT_ACTIVE')
            kept = {e['id']: l for e, l in zip(live['extensions'], self.version_layers(live)) if e['id'] != ext_id}
            v = self._new_version(user, 'remove', kept, live['id'], 'PDF 빼기: %s' % m['title'])
            reg = self._go_live(v)
            self.update_meta(ext_id, removed_at=time.time(), removed_by=user)
        self.audit(user, 'remove', ext_id, version=v['id'], generation=reg['generation'], remaining=list(kept))
        return reg

    def views(self):
        """(generation, {교육과정 id: 그래프 파일 경로}, 교육과정 목록) — 켜진 버전의 그래프 파일(해시 확인)."""
        with self.lock:
            reg = self.registry()
            v = self.version(reg['live'])
            self._check_graphs(v)
            paths = {
                cid: (self.base_path if g['file'] == 'BASE' else self.root / 'graphs' / g['file'])
                for cid, g in v['graphs'].items()
            }
            return reg['generation'], paths, v['curricula']
