"""운영 전용 Neo4j(이 PC 안, 127.0.0.1) 준비. 개발용 Neo4j(127.0.0.1:7687·7474)는 건드리지 않는다.

왜 따로 두는가: 서비스는 조회 요청마다 Neo4j의 그래프가 자기 그래프와 같은지 확인하고 다르면 전부 지우고 다시 올린다(pipeline/knowledge/neo4j_store.ensure_loaded).
개발 실행(다른 판의 그래프)과 같은 Neo4j를 쓰면 서로 그래프를 지우고 올리게 되고, 개발용 프로세스가 꺼지면 운영 조회도 끊긴다.

사용: neo4j_operating.py setup 개발용 설치 폴더의 프로그램 파일만(데이터·로그 제외) 운영 폴더로 복사하고 포트를 바꾼 설정을 쓴다. 이미 있으면 설정만 확인.
      neo4j_operating.py command 감시자가 쓰는 실행 명령·환경값을 JSON으로 출력(실행하지 않음)
프로세스를 띄우고 다시 올리는 것은 operating_supervisor.py가 한다(console 방식 — 윈도우 서비스로 등록하지 않음)."""

from pathlib import Path
import json, shutil, sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import SETTINGS, setting_path  # noqa: E402

N = SETTINGS['neo4j']
SOURCE = setting_path(N['source'])  # 이 PC의 Neo4j 설치(읽기만)
HOME = setting_path(N['home'])  # 운영 전용 사본(영문 경로 — 한글 경로에서는 설정 파일을 못 읽음)
BOLT, HTTP = N['bolt_port'], N['http_port']
JAVA = setting_path(N['java'])
OVERRIDE = {
    'server.bolt.listen_address': '127.0.0.1:%d' % BOLT,
    'server.http.listen_address': '127.0.0.1:%d' % HTTP,
    'server.default_listen_address': '127.0.0.1',
    'dbms.security.auth_enabled': 'false',
    'dbms.usage_report.enabled': 'false',
    'server.windows_service_name': 'neo4j-operating-not-installed',
}


def describe():
    return {
        'home': str(HOME),
        'uri': 'bolt://127.0.0.1:%d' % BOLT,
        'bolt_port': BOLT,
        'http_port': HTTP,
        'java': str(JAVA),
        'argv': [
            str(JAVA),
            '-cp',
            str(HOME / 'lib') + '/*',
            '-Dbasedir=' + str(HOME),
            'org.neo4j.server.startup.Neo4jCommand',
            'console',
        ],
        'env': {'NEO4J_HOME': str(HOME), 'NEO4J_CONF': str(HOME / 'conf')},
    }


def setup():
    assert SOURCE.is_dir() and JAVA.is_file()
    if not HOME.exists():
        HOME.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(
            SOURCE,
            HOME,
            ignore=lambda d, names: [n for n in names if Path(d) == SOURCE and n in ('data', 'logs', 'run')],
        )
        for name in ('data', 'logs', 'run'):
            (HOME / name).mkdir(exist_ok=True)
    conf = HOME / 'conf/neo4j.conf'
    lines = [l for l in conf.read_text(encoding='utf-8').splitlines() if l.split('=', 1)[0].strip() not in OVERRIDE]
    lines += ['', '# 운영 전용 인스턴스(neo4j_operating.py setup이 씀): 개발용과 다른 포트, 127.0.0.1만'] + [
        '%s=%s' % kv for kv in OVERRIDE.items()
    ]
    conf.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    got = dict(
        l.split('=', 1) for l in conf.read_text(encoding='utf-8').splitlines() if '=' in l and not l.startswith('#')
    )
    assert all(got.get(k) == v for k, v in OVERRIDE.items())
    return dict(describe(), setup='OK')


if __name__ == '__main__':
    print(json.dumps(setup() if sys.argv[1:] == ['setup'] else describe(), ensure_ascii=False))
