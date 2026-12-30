/* 대화를 서버에 저장하고 불러온다. 화면 그리기와 학사 판단은 하지 않는다. */
class ConversationClient {
  constructor(api, changed = () => {}) {
    this.api = api;
    this.changed = changed;
    this.current = null;
    this.chain = Promise.resolve();
    this.generation = 0;
    this.pending = 0;
    this.error = null;
  }
  copy(value) {
    return JSON.parse(JSON.stringify(value));
  }
  serialize(value) {
    return JSON.stringify(value, (_key, item) =>
      item && typeof item === 'object' && !Array.isArray(item)
        ? Object.fromEntries(
            Object.keys(item)
              .sort()
              .map((key) => [key, item[key]]),
          )
        : item,
    );
  }
  row(result) {
    return {
      id: result.id,
      revision: result.revision,
      title: result.title,
      saved: this.serialize(result.snapshot),
      archiveStorage: result.archive_storage,
      archiveEncoding: result.archive_upload_encoding,
      knownArchives: new Set(result.archive_ids || []),
      archiveCache: new Map(),
    };
  }
  async archiveWire(text, row) {
    if (row.archiveEncoding !== 'ZLIB_BASE64_V1' || typeof CompressionStream === 'undefined') return text;
    const raw = new TextEncoder().encode(text);
    if (raw.length < 1000000) return text;
    const stream = new Blob([raw]).stream().pipeThrough(new CompressionStream('deflate'));
    const bytes = new Uint8Array(await new Response(stream).arrayBuffer());
    let binary = '';
    for (let i = 0; i < bytes.length; i += 32768) binary += String.fromCharCode(...bytes.subarray(i, i + 32768));
    const data = btoa(binary);
    return data.length < raw.length ? { encoding: 'ZLIB_BASE64_V1', data } : text;
  }
  async archivePayload(snapshot, row) {
    if (row.archiveStorage !== 'CONTENT_HASH_V1') return { snapshot };
    const packed = this.copy(snapshot),
      payloads = {};
    for (const message of packed.messages) {
      if (!message.archive) continue;
      const text = this.serialize(message.archive),
        previous = row.archiveCache.get(message.id);
      let identifier = previous?.text === text ? previous.identifier : null;
      if (!identifier) {
        const bytes = new TextEncoder().encode(text),
          hash = await globalThis.crypto.subtle.digest('SHA-256', bytes);
        identifier = Array.from(new Uint8Array(hash), (x) => x.toString(16).padStart(2, '0')).join('');
        row.archiveCache.set(message.id, { text, identifier });
      }
      message.archive = { archive_sha256: identifier };
      if (!row.knownArchives.has(identifier)) payloads[identifier] = await this.archiveWire(text, row);
    }
    return { snapshot: packed, archive_payloads: payloads };
  }
  async list() {
    return (await this.api('/api/chats')).conversations;
  }
  async flush() {
    await this.chain;
    if (this.error) throw this.error;
  }
  save(snapshot, title) {
    const row = this.current;
    if (!row || row.closed) return Promise.resolve();
    const data = this.copy(snapshot),
      text = this.serialize(data);
    this.pending++;
    this.changed();
    const job = this.chain
      .then(async () => {
        if (row.closed) return;
        if (this.error) throw this.error;
        if (row.saved === text && row.title === title) return;
        const packed = await this.archivePayload(data, row);
        if (row.closed) return;
        const saved = await this.api('/api/chats/' + row.id, {
          method: 'POST',
          body: {
            expected_revision: row.revision,
            title,
            ...packed,
          },
        });
        for (const identifier of saved.archive_ids || []) row.knownArchives.add(identifier);
        row.revision = saved.revision;
        row.title = saved.title;
        row.saved = text;
      })
      .catch((error) => {
        this.error = error;
        throw error;
      })
      .finally(() => {
        this.pending--;
        this.changed();
      });
    this.chain = job.catch(() => {});
    return job;
  }
  async load(id) {
    const generation = ++this.generation;
    await this.flush();
    const result = await this.api('/api/chats/' + id);
    if (generation !== this.generation) return null;
    this.current = this.row(result);
    this.error = null;
    this.changed();
    return this.copy(result);
  }
  async create() {
    const generation = ++this.generation;
    await this.flush();
    const result = await this.api('/api/chats', { method: 'POST', body: {} });
    if (generation !== this.generation) return null;
    this.current = this.row(result);
    this.error = null;
    this.changed();
    return this.copy(result);
  }
  async remove() {
    const row = this.current;
    if (!row) return;
    ++this.generation;
    row.closed = true;
    await this.chain;
    try {
      await this.api('/api/chats/' + row.id, { method: 'DELETE' });
    } catch (error) {
      row.closed = false;
      this.error = error;
      this.changed();
      throw error;
    }
    if (this.current === row) {
      this.current = null;
      this.error = null;
    }
    this.changed();
  }
  async cancelClarification({ eraseEvents = false } = {}) {
    if (this.current)
      await this.api('/api/chats/' + this.current.id + '/clarification/cancel', {
        method: 'POST',
        body: eraseEvents ? { erase_events: true } : {},
      });
  }
  async preserveAsNew(snapshot, title) {
    await this.chain;
    const result = await this.api('/api/chats', { method: 'POST', body: { title } });
    this.current = this.row(result);
    this.error = null;
    await this.save(snapshot, title);
    return this.load(result.id);
  }
  dirty(snapshot) {
    return !!this.current && (this.pending > 0 || this.current.saved !== this.serialize(snapshot));
  }
}
if (typeof module !== 'undefined') module.exports = { ConversationClient };
