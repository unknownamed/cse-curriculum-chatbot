"""기본 교육과정(2026 컴퓨터공학과 단일전공)에서만 쓰는 함수의 표시.
관리자가 올린 자료에는 졸업요건 항목이 없을 수 있어, 그 항목을 전제로 셈하는 함수는 건너뛴다."""

import functools


def base_only(otherwise=lambda *a: None):
    """관리자가 올린 자료로 답할 때는 함수를 부르지 않고 otherwise(인자들)를 돌려준다. 기본 자료에서는 원래 함수 그대로."""

    def wrap(run):
        @functools.wraps(run)
        def call(*a, **k):
            kg = next((x for x in a if hasattr(x, 'curriculum')), None) or k.get('kg')
            return otherwise(*a) if kg is not None and kg.curriculum.get('추가 자료') else run(*a, **k)

        return call

    return wrap


def unchanged(at):
    """at번째 인자를 바꾸지 않고 그대로 돌려준다."""
    return lambda *a: a[at]
