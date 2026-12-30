"""로컬 모델에 요청 하나를 보낸다."""

import hashlib
import json
import re
import time
from collections import namedtuple

Result = namedtuple('Result', 'content metrics sha256 seconds')

_HALF_EMOJI = re.compile(
    r'(?<!\\)((?:\\\\)*)(?:(\\u[dD][89abAB][0-9a-fA-F]{2}\\u[dD][c-fC-F][0-9a-fA-F]{2})|\\u[dD][89a-fA-F][0-9a-fA-F]{2})'
)


def whole_text(text):
    """모델이 이모지를 반쪽만 쓰면 그 답은 저장할 수 없다. 짝이 없는 반쪽만 지운다."""
    if not isinstance(text, str):
        return text
    if '\\u' in text:
        text = _HALF_EMOJI.sub(lambda m: m[1] + (m[2] or ''), text)
    return re.sub('[\ud800-\udfff]', '', text)


def send(service, request, model, stage):
    wire = json.dumps(request, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    began = time.perf_counter()
    raw, metrics = service.transport(wire, model=model, profile=service.profile, stage=stage)
    return Result(
        whole_text(raw['message']['content']),
        dict(metrics),
        hashlib.sha256(wire).hexdigest(),
        time.perf_counter() - began,
    )
