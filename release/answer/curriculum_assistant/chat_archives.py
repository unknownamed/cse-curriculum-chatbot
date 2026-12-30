"""끝난 답의 근거 자료를 대화마다 압축해 보관한다. 받은 그대로 저장하고, 내용이 맞는지는 여기서 보지 않는다."""

from copy import deepcopy
import hashlib
import json
import zlib
import base64
import binascii

VERSION = 'CONTENT_HASH_V1'
REF = 'archive_sha256'
# Archives contain replayable evidence and can exceed the editable snapshot.
# Keep both decompression and transfer bounded; never discard old evidence.
MAX_BYTES = 64_000_000
MAX_COMPRESSED_BYTES = 12_000_000
WIRE_ENCODING = 'ZLIB_BASE64_V1'


def is_ref(value):
    return isinstance(value, dict) and set(value) == {REF}


def raw_bytes(blob):
    # The upload envelope has a smaller limit than stored legacy blobs. Old
    # poorly compressible archives up to 16MB must remain readable. zlib's
    # framing overhead for the bounded raw size fits within this allowance.
    if len(blob) > MAX_BYTES + 65536:
        raise ValueError('CHAT_ARCHIVE_COMPRESSED_SIZE_LIMIT')
    decoder = zlib.decompressobj()
    try:
        raw = decoder.decompress(blob, MAX_BYTES + 1)
    except zlib.error as error:
        raise ValueError('CHAT_ARCHIVE_INTEGRITY') from error
    if len(raw) > MAX_BYTES or not decoder.eof or decoder.unused_data:
        raise ValueError('CHAT_ARCHIVE_INTEGRITY')
    return raw


def decode(blob, identifier):
    raw = raw_bytes(blob)
    if hashlib.sha256(raw).hexdigest() != identifier:
        raise ValueError('CHAT_ARCHIVE_INTEGRITY')

    def reject(value):
        raise ValueError('CHAT_ARCHIVE_NONFINITE_NUMBER')

    value = json.loads(raw, parse_constant=reject)
    if not isinstance(value, dict):
        raise ValueError('CHAT_ARCHIVE_OBJECT_REQUIRED')
    return value


def pack(db, cid, snapshot, payloads):
    if payloads is None:
        payloads = {}
    if not isinstance(payloads, dict) or len(payloads) > 1000:
        raise ValueError('CHAT_ARCHIVE_PAYLOADS')
    prepared = {}
    for identifier, text in payloads.items():
        if isinstance(text, dict):
            if (
                set(text) != {'encoding', 'data'}
                or text['encoding'] != WIRE_ENCODING
                or not isinstance(text['data'], str)
            ):
                raise ValueError('CHAT_ARCHIVE_PAYLOAD_ENCODING')
            if len(text['data']) > 4 * ((MAX_COMPRESSED_BYTES + 2) // 3):
                raise ValueError('CHAT_ARCHIVE_COMPRESSED_SIZE_LIMIT')
            try:
                blob = base64.b64decode(text['data'], validate=True)
            except (ValueError, binascii.Error) as error:
                raise ValueError('CHAT_ARCHIVE_PAYLOAD_ENCODING') from error
            if len(blob) > MAX_COMPRESSED_BYTES:
                raise ValueError('CHAT_ARCHIVE_COMPRESSED_SIZE_LIMIT')
            raw = raw_bytes(blob)
        elif isinstance(text, str):
            raw = text.encode('utf-8')
        else:
            raise ValueError('CHAT_ARCHIVE_PAYLOAD_TEXT')
        if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != identifier:
            raise ValueError('CHAT_ARCHIVE_DIGEST_OR_SIZE')
        decode(zlib.compress(raw), identifier)
        prepared[identifier] = raw
    result = deepcopy(snapshot)
    used = set()
    for message in result['messages']:
        archive = message.get('archive')
        if archive is None:
            continue
        if is_ref(archive):
            identifier = archive[REF]
            if (
                not isinstance(identifier, str)
                or len(identifier) != 64
                or any(c not in '0123456789abcdef' for c in identifier)
            ):
                raise ValueError('CHAT_ARCHIVE_REFERENCE')
            raw = prepared.get(identifier)
        else:
            raw = json.dumps(
                archive, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False
            ).encode('utf-8')
            if len(raw) > MAX_BYTES:
                raise ValueError('CHAT_ARCHIVE_SIZE_LIMIT')
            identifier = hashlib.sha256(raw).hexdigest()
        if raw is not None:
            db.execute(
                'INSERT OR IGNORE INTO conversation_archives(conversation_id,sha256,body) VALUES(?,?,?)',
                (cid, identifier, zlib.compress(raw)),
            )
        row = db.execute(
            'SELECT body FROM conversation_archives WHERE conversation_id=? AND sha256=?', (cid, identifier)
        ).fetchone()
        if row is None:
            raise ValueError('CHAT_ARCHIVE_REFERENCE_NOT_IN_CONVERSATION')
        decode(row[0], identifier)
        message['archive'] = {REF: identifier}
        used.add(identifier)
    if set(prepared) - used:
        raise ValueError('CHAT_ARCHIVE_UNUSED_PAYLOAD')
    return result


def hydrate(db, cid, snapshot, *, include=True):
    ids = set()
    for message in snapshot['messages']:
        archive = message.get('archive')
        if not is_ref(archive):
            continue
        identifier = archive[REF]
        ids.add(identifier)
        if include:
            row = db.execute(
                'SELECT body FROM conversation_archives WHERE conversation_id=? AND sha256=?', (cid, identifier)
            ).fetchone()
            if row is None:
                raise ValueError('CHAT_ARCHIVE_REFERENCE_NOT_IN_CONVERSATION')
            message['archive'] = decode(row[0], identifier)
    return sorted(ids)
