def course_result_codes(columns, rows, incomplete, warnings):
    """Record only complete single-column course-node projections before display pagination."""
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
