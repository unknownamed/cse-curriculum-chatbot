# 컴공 학사 길잡이 · 운영 배포본

2026학년도 국립창원대학교 컴퓨터공학과 단일전공 학생의 학사 질문에 답하는 챗봇의 운영 배포본입니다. 졸업학점, 교양·전공 이수 요건, 과목의 학점·이수구분·편성 학기, 이전 학번의 경과조치를 묻는 질문을 받습니다. 답의 근거는 교육과정 원문(19쪽)과 학사담당자 확인 답변뿐이며, 답 아래에서 근거가 된 지식그래프 항목과 원문 쪽수를 펼쳐 볼 수 있습니다.

모델은 로컬 오픈 모델(Qwen 27B, GGUF Q4_K_M) 하나를 연구실 GPU 서버에서 돌립니다. 외부 추론 API는 쓰지 않습니다.

![세 질문을 이어 묻고 답 아래 근거 지식그래프를 펼쳐 보는 화면](docs/demo.gif)

위 화면은 실제 배포본에 세 질문을 한 대화로 이어 물은 것입니다(편집 없음, 질문당 7~8초).

## 왜 벡터 검색이 아니라 지식그래프인가

문서를 잘라 비슷한 조각을 찾아 주는 일반 벡터 RAG는 "조각에 적힌 문장"은 잘 찾지만, 표 전체를 세거나 조건으로 거르거나 다른 출처의 규칙을 이어 붙이는 질문에서 틀리기 쉽습니다. 이 챗봇은 교육과정 원문과 담당자 답변을 **대상 → 관계 → 값 → 적용 조건 → 원문 위치**의 주장으로 옮긴 지식그래프(Neo4j, 항목 461개 · 관계 624개 · 주장 255개)를 만들고, 모델은 질문의 뜻을 읽어 항목을 고르고 답 문장을 쓰는 일만 하며, 세기·거르기·조건 잇기는 프로그램이 그래프에서 합니다.

| 화면의 질문 | 일반 벡터 RAG가 어려운 이유 | 이 챗봇이 한 일 |
| --- | --- | --- |
| 균형교양 자연과학기술의이해 영역에서 들을 수 있는 과목은 몇 개야? | 과목 42개가 교양 표 여러 쪽에 흩어져 있어, 상위 몇 조각만 가져오면 개수를 셀 수 없음 | 영역 항목에 `속함`으로 이어진 과목 42개를 그대로 세고, 펼치면 42개의 학수번호·학점·학기가 나옴 |
| 2019학번인데 나는 몇 년도 교육과정을 따라야 해? | 원문은 2026 교육과정뿐이라 "2026 기준"으로 답하기 쉬움. 이전 학번 규칙은 담당자 답변 여러 줄에 나뉘어 있음 | 프로그램이 학번 → 적용 교육과정을 먼저 확정(입학연도 교육과정, 2026 적용 불가)하고 담당자 답변 20~21줄을 근거로 붙임 |
| 그럼 2026학번이면? | 질문만으로는 무엇을 묻는지 알 수 없음 | 앞 대화의 대상(적용 교육과정·경과조치)을 이어받아 담당자 답변 268~269줄로 답함 |

답에 쓴 값이 근거에 없거나 확정값과 다르면 검사 단계가 답을 내보내지 않으므로, 그래프에 없는 숫자를 지어내지 않습니다.

## 답을 만드는 순서

| 단계 | 맡는 것 | 하는 일 |
| --- | --- | --- |
| ① 고르기 | 모델(Qwen) | 질문의 뜻, 언급한 과목·영역, 학번 같은 조건, 앞 대화의 지시어를 읽어 지식그래프 항목을 고름 |
| ② 확정 | 프로그램 | 조건이 분명할 때만 값을 정함 — 학번 → 적용 교육과정·경과조치, 학생이 말한 학점 ↔ 기준 학점 비교 |
| ③ 펼치기 | 프로그램 + Neo4j | 고른 항목의 값·조건·예외·원문 위치를 지식그래프에서 펼침 |
| ④ 작성 | 모델(같은 Qwen) | 펼친 근거와 확정값으로 답 문장만 씀 |
| ⑤ 검사 | 프로그램 | 근거 밖 숫자·학수번호, 확정값과 다른 값, 내부 정보 노출이면 답을 내보내지 않고 확인하지 못했다고 안내 |

질문 하나에 모델 호출은 2번(고르기 1, 작성 1)입니다. 질문 하나의 처리 상한은 30초이며, 넘으면 생성을 끊고 안내합니다.

## 성능

개발에 쓰지 않은 숨긴 질문 세트를 원문 기준으로 채점한 결과입니다(판정은 LLM 판정자, 정답 기준은 실행 전에 원문과 담당자 답으로 정함).

| 항목 | 값 |
| --- | --- |
| 학사 질문 통과율 | 처음 본 세트17 **90.7%**, 세트16 87.4%(이전 판 81.7%) |
| 응답 시간 (서버 처리) | 평균 7.6초 · 중앙값 7.3초 · 95% 12.4초 이내 (137턴) |
| 긴 대화 | 앞 대화 20~29턴에서 평균 10.1초, 30턴까지 30초 초과 0 |
| 동시 접속 | 한 번에 하나씩 처리하고 나머지는 줄 세움(최대 20명, 300초) — 5명 동시면 마지막 답 약 42초 |
| 복구 | 웹 서비스가 죽으면 약 24초, 서버 모델이 죽으면 약 41초 안에 스스로 다시 준비. 웹 서비스가 살아 있는데 응답이 멈추면 60초 뒤 그 서비스만 다시 띄움 |

남은 대표 실패 유형은 줄임말을 과목으로 잇지 못하는 경우(예: "공수"), 한 대화창에 무관한 앞 대화가 섞일 때 학번 조건을 잘못 이어받는 경우입니다.

## 폴더 구조

```
operate.py                  진입점 — status · check · start · verify · stop
config/
  settings.example.json     설정 예시(복사해 config/settings.json으로)
src/curriculum_ops/         운영 코드
  prepare_operating.py        서버 조건 확인과 실행 설정 쓰기
  launch_operating.py         로컬 감시자를 분리된 프로세스로 기동
  operating_supervisor.py     로컬 감시자 — 웹 서비스·Neo4j·공개 터널을 띄우고 죽으면 다시 띄움
  operating_service.py        웹 서버 + 줄 세우기 + 시간 상한 + 모델·Neo4j 연결
  remote_operating_guard.py   GPU 서버 쪽 감시자 — llama-server를 띄우고 죽으면 다시 띄움
  verify_operating.py         떠 있는 운영 확인(실제 질문 1개·답 복구·방문자 격리·대화 다시 열기)
  web_watchdog.py             웹 멈춤 지킴이 — 웹이 60초 넘게 응답하지 않으면 그 서비스만 끝내 감시자가 다시 띄우게 함
  stop_operating.py, operating_status.py, operating_state.py, local_procs.py,
  neo4j_operating.py, delivery_recovery.py, public_display.py, common.py
release/                    답을 만드는 고정 릴리스 — 파일마다 해시를 pins.json에 고정
  answer/                     답 만들기 패키지(고르기·확정·펼치기·작성·검사)
  serving/llama_client.py     llama-server 연결(SSH 채널, 흘려받기, 시간 상한)
  graph/graph_v2.private.json 지식그래프(온톨로지 기반 주장·값·원문 위치)
  web/                        화면(대화 목록, 근거 그래프, 대기 표시, 답의 굵게·목록 표시)
  profile.json, pins.json, release.json
tests/test_offline.py       모델 없이 도는 시험
```

`release/`의 파일이 하나라도 바뀌면 `start`가 멈춥니다. 채점받은 판과 같은 파일로만 운영하기 위해서입니다.

## 준비물

- Windows PC: Python 3.12와 `pip install -r requirements.txt`, Neo4j Community 5.26 설치 폴더와 Java 21, 공개 주소가 필요하면 cloudflared
- GPU 서버(Linux, SSH): llama.cpp 빌드의 `llama-server`, Qwen GGUF(`settings.model.blob`의 sha256), GPU 한 장에 약 22GB
- 교육과정 원문 PDF `2026년도 교육과정(컴퓨터공학과).pdf` — 저장소에 넣지 않았습니다. sha256이 `release/profile.json`의 `source_document_sha256`과 같아야 합니다.
- 서버 접속 모듈: 접속 정보를 저장소에 두지 않기 위해, 아래 두 함수를 가진 `.py` 파일을 직접 만들어 `settings.local_tools.inventory`에 경로를 적습니다.

```python
import os, paramiko

def connection():
    """연결된 paramiko.SSHClient를 첫 값으로 돌려준다."""
    client = paramiko.SSHClient()
    client.load_system_host_keys()
    client.connect(os.environ['LAB_HOST'], username=os.environ['LAB_USER'], key_filename=os.environ['LAB_KEY'])
    return (client,)

def execute(client, command, timeout=12):
    _, out, err = client.exec_command(command, timeout=timeout)
    code = out.channel.recv_exit_status()
    return {'command': command, 'stdout': out.read().decode('utf-8', 'replace'), 'stderr': err.read().decode('utf-8', 'replace'), 'exit': code}
```

## 설정하고 띄우기

`config/settings.example.json`을 `config/settings.json`으로 복사하고 `<...>` 자리를 채웁니다. 서버 운영 폴더(`remote.root`)는 `/var/tmp` 바로 아래에 두고, 모델 GGUF를 `models/blobs/<blob>`에 둡니다.

```powershell
python operate.py check 2
```

```powershell
python operate.py start 2
```

```powershell
python operate.py verify --local
```

| 할 일 | 명령 |
| --- | --- |
| 그 GPU로 운영할 수 있는지(읽기 전용) | `python operate.py check <GPU>` |
| 띄우기 | `python operate.py start <GPU>` — 공개 주소까지: `--public` |
| 상태 | `python operate.py status` |
| 확인 | `python operate.py verify --local` / 공개 주소로: `python operate.py verify` |
| 멈추기 | `python operate.py stop` (`--local-only`, `--remote-only`) |
| 시험 | `python -m unittest discover -s tests` |

`start`는 그 GPU의 여유가 모델 점유와 다른 사용자 몫(약 1GB)을 합친 것보다 클 때만 올립니다. 한 번 올리면 다른 프로세스가 나중에 GPU를 써도 내리지 않고, 모델이나 감시자가 죽으면 다시 띄웁니다. 멈추는 것은 `stop`뿐이며, 다른 사용자의 프로세스는 건드리지 않습니다.

## 이 배포본에 넣지 않은 것

운영 기록 저장(질문별 기록·수집기), 개발용 점검 도구, 릴리스 만들기 도구, 개발 문서는 개발 저장소에만 있습니다. 이 배포본의 `settings.service.records`는 `false`입니다.

## 자료와 라이선스

코드는 MIT 라이선스입니다. `release/graph/`의 지식그래프는 국립창원대학교 2026학년도 컴퓨터공학과 교육과정 원문과 학사담당자 확인 답변에서 옮긴 학사 자료로, MIT 라이선스 대상이 아닙니다. 이 챗봇의 답은 안내용이며, 학사 결정은 학과·학사 담당 부서의 공지를 따라야 합니다.

개발에는 Claude Code와 OpenAI Codex를 사용했습니다.

## 바뀐 내용

- **v1.1.0 (h15b2)**: 답에 쓰인 `**굵게**`와 `*` 목록을 화면에서 굵은 글씨·목록으로 보여 줍니다(답 글자와 복사·저장 내용은 그대로). 웹 멈춤 지킴이를 더했습니다. 답을 만드는 코드는 v1.0.0과 같은 글자라 답은 같습니다.
- **v1.0.0 (h15b)**: 첫 공개.
