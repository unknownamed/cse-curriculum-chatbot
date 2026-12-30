"""관리자가 올린 PDF를 답에 쓰게 하는 '확장 층'.

기본 그래프는 바꾸지 않는다. 승인한 내용만 PDF마다 층(layer)으로 저장하고, 답할 때는 '기본 그래프 + 켜진 층'을 합친
그래프를 교육과정(학과·연도·전공유형)마다 만들어 쓴다. 켜진 층이 하나도 없으면 기본 그래프 파일을 그대로 쓴다.

  tables.py·textread.py  표와 글을 원문 그대로 읽기
  extractor.py           PDF → 후보
  candidates.py          후보 검사와 같은 대상 합치기, 승인된 후보 → 층
  validate.py            온톨로지 명세 검사
  compose.py             기본 그래프 + 켜진 층 → 합친 그래프
  store.py               저장소: PDF·후보·승인·반영·빼기·기록
  serving.py             켜진 층이 바뀌면 답하는 Service를 바꿔 끼우기
  bindings.py            대화마다 어느 자료로 시작했는지
  admin_web.py·auth.py   관리자 화면의 경로와 로그인
"""
