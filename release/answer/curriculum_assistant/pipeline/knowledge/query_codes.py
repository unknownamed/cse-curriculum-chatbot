"""조회 결과가 과목 한 열뿐일 때 그 학수번호를 모두 적어 둔다. 보여 주는 행 수로 자르기 전의 결과라 '몇 과목이야?'의 목록이 온전하다.
neo4j_store가 결과 꼴을 만들 때 부른다."""


def course_result_codes(columns, rows, incomplete, warnings):
    """결과의 학수번호 목록. 열이 하나가 아니거나, 끊겼거나, 경고가 있거나, 과목이 아닌 행·겹친 번호가 있으면 빈 목록."""
    if incomplete or warnings or len(columns) != 1:
        return []
    column = next(iter(columns))
    codes = []
    for record in rows:
        value = record.get(column)
        if not isinstance(value, dict) or not value.get('학수번호'):
            return []
        codes.append(value['학수번호'])
    return codes if len(set(codes)) == len(codes) else []
