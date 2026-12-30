"""답 자료에서 화면에 보일 것만 고른다. 전체 자료는 방문자별 저장소에만 남는다."""

import hashlib, json


def public_display(payload):
    """Preserve the existing Graph/archive UI; omit only local/private metadata."""
    private = {
        'source_file',
        'source_path',
        'file_path',
        'local_path',
        'database_path',
        'snapshot_path',
        'document_path',
        'runtime_root',
        'model_path',
        'source_bundle',
        'resource_manifest',
        'inventory_path',
        'password',
        'passwd',
        'secret',
        'authorization',
        'credential',
        'api_key',
        'access_token',
    }

    def display(value):
        if isinstance(value, dict):
            return {str(k): display(v) for k, v in value.items() if str(k).lower() not in private}
        if isinstance(value, list):
            return [display(v) for v in value]
        return value

    result = display(payload)
    result['public_projection'] = {
        'contract': 'PUBLIC_DISPLAY_FROM_PRIVATE_VERIFIED_PAYLOAD_V1',
        'private_payload_sha256': hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
        ).hexdigest(),
        'local_metadata_omitted': True,
        'original_receipt_applies_to_private_audit_payload': True,
    }
    return result
