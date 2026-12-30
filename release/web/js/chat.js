/* 대화 하나의 상태: 넣은 성적표(applied), 앞 대화 정보, 보내는 중인 질문. 저장은 하지 않는다. */
class ChatSession {
  constructor() {
    this.applied = null;
    this.context = {};
    this.clarification = null;
    this.revision = 0;
    this.serial = 0;
    this.active = null;
  }
  copy(value) {
    return value == null ? null : JSON.parse(JSON.stringify(value));
  }
  apply(state) {
    this.applied = this.copy(state);
    this.context = {};
    this.clarification = null;
    this.revision++;
    this.active = null;
  }
  beginQuery() {
    if (this.active) return null;
    const token = {
      serial: ++this.serial,
      revision: this.revision,
      state: this.copy(this.applied),
      context: this.copy(this.context),
      clarification: this.copy(this.clarification),
    };
    this.active = token;
    return token;
  }
  queryCurrent(token) {
    return this.active === token && token.revision === this.revision;
  }
  cancelQuery() {
    this.active = null;
  }
  finishQuery(token, context) {
    if (!this.queryCurrent(token)) return false;
    if (context) this.context = this.copy(context);
    this.active = null;
    return true;
  }
  acceptClarification(token, payload) {
    if (!this.queryCurrent(token)) return false;
    if (payload.clarification) this.clarification = this.copy(payload.clarification);
    else if (
      payload.decision ||
      (payload.clarification_resolution && payload.clarification_resolution.status !== 'UNANSWERED')
    )
      this.clarification = null;
    return true;
  }
  cancelClarification() {
    const generic = this.clarification?.ambiguity?.kind === 'EXCERPT_MEANING_V1';
    this.cancelQuery();
    this.clarification = null;
    this.serial++;
    if (generic)
      for (const key of ['last_course_id', 'last_source_subject_id', '_source_reference_snapshot_id'])
        delete this.context[key];
  }
}
function shouldSendEnter(event, composing) {
  return event.key === 'Enter' && !event.shiftKey && !event.isComposing && !composing && event.keyCode !== 229;
}
const session = new ChatSession();
const messages = document.getElementById('messages'),
  question = document.getElementById('question'),
  send = document.getElementById('send');
let queryController = null,
  pendingReply = null,
  composing = false,
  queryRequestId = null,
  queryPosted = false;
let runtimeWaiting = true,
  runtimeReadinessGeneration = 0,
  runtimeReadinessTimer = null,
  renderedConversationId = null;
let savedDeliveryCheck = null;
let restoringConversation = false,
  conversationBusy = true,
  saveTimer = null,
  currentGraphSnapshot = null,
  confirmedConditions = [],
  studentScopeNeedsReview = false,
  semanticQuestionPending = false;
const SELECTED_CHAT_KEY = 'curriculum.selected-chat.v1';
const storageStatus = document.getElementById('storage-status');
const recoverStorage = document.createElement('button');
recoverStorage.id = 'chat-recover';
recoverStorage.type = 'button';
recoverStorage.textContent = '현재 내용을 새 대화로 보관';
recoverStorage.hidden = true;
storageStatus.parentNode.append(recoverStorage);
async function chatAPI(path, options = {}) {
  const body = options.body
    ? { ...options.body, ...(currentGraphSnapshot ? { expected_snapshot_id: currentGraphSnapshot } : {}) }
    : null;
  const response = await fetch(path, {
    method: options.method || 'GET',
    headers: { 'Content-Type': 'application/json' },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(data.error || 'CHAT_STORAGE_FAILED');
    error.status = response.status;
    error.code = data.error;
    throw error;
  }
  return data;
}
const conversations = new ConversationClient(chatAPI, () => {
  storageStatus.textContent = conversations.error
    ? '저장하지 못했습니다 · 대화는 이 화면에 유지됩니다'
    : conversations.pending
      ? '이 PC에 저장 중…'
      : '이 PC에 저장됨 · 삭제 전까지 유지';
  recoverStorage.hidden = !conversations.error;
  const select = document.getElementById('chat-select');
  if (conversations.current) {
    const option = [...select.options].find((o) => o.value === conversations.current.id);
    if (option) option.textContent = conversations.current.title;
    sbTouch(conversations.current);
  }
});
function conversationSnapshot() {
  const rows = [...messages.querySelectorAll('.message')].map((node) => {
    const { browser_timing, ...answerArchive } = node._archive || {};
    const row = {
      id: node.dataset.messageId,
      role: node.classList.contains('user') ? 'user' : 'assistant',
      text: answerSource(node.querySelector('.answer')),
      pending: !!node._pending,
      delivery_uncertain: !!node._deliveryUncertain,
      request_id: node.dataset.requestId || null,
      archive: node._archive ? session.copy(answerArchive) : null,
    };
    if (browser_timing) row.browser_timing = session.copy(browser_timing);
    if (node._requestObservation) row.request_observation = session.copy(node._requestObservation);
    return row;
  });
  return {
    schema_version: 1,
    student_state: session.copy(session.applied),
    context: session.copy(session.context),
    draft: question.value,
    confirmed_conditions: session.copy(confirmedConditions),
    messages: rows,
  };
}
function conversationTitle(snapshot) {
  return (snapshot.messages.find((m) => m.role === 'user' && m.text)?.text || '새 대화').slice(0, 80);
}
function saveConversation() {
  clearTimeout(saveTimer);
  saveTimer = null;
  if (restoringConversation || !conversations.current) return Promise.resolve();
  const snapshot = conversationSnapshot();
  return conversations.save(snapshot, conversationTitle(snapshot)).catch((error) => {
    storageStatus.textContent =
      error.code === 'GRAPH_SNAPSHOT_CHANGED'
        ? '자료 버전 변경 · 저장을 보류하고 이 화면의 내용을 유지합니다'
        : error.status === 409
          ? '다른 창의 수정과 충돌했습니다 · 이 화면의 내용을 유지합니다'
          : '저장 실패 · 대화는 이 화면에 유지됩니다';
    throw error;
  });
}
function scheduleConversationSave() {
  if (restoringConversation || conversationBusy || runtimeWaiting || !conversations.current) return;
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => saveConversation().catch(() => {}), 250);
}
function contextCapacityNotice(reply, payload) {
  if (
    payload.answer_status !== 'CONVERSATION_CONTEXT_LIMIT' ||
    payload.context_limit?.contract !== 'CONVERSATION_CONTEXT_LIMIT_V1'
  )
    return false;
  const start = el('button', '새 대화에서 질문하기');
  start.type = 'button';
  start.className = 'context-limit-new-chat';
  start.addEventListener('click', () => document.getElementById('chat-new').click());
  reply.append(start);
  return true;
}
async function refreshConversations() {
  const list = await conversations.list(),
    select = document.getElementById('chat-select');
  select.replaceChildren();
  for (const row of list) {
    const option = el('option', row.title);
    option.value = row.id;
    select.append(option);
  }
  if (conversations.current) select.value = conversations.current.id;
  sbRender(list);
}
function clarificationCancelButton(reply, clarification) {
  const cancel = el('button', '이 질문 취소하고 새 질문');
  cancel.type = 'button';
  cancel.className = 'clarification-cancel';
  cancel.dataset.clarificationId = clarification.id;
  cancel.addEventListener('click', async () => {
    if (session.active || conversationBusy || runtimeWaiting || session.clarification?.id !== clarification.id) return;
    try {
      await conversations.cancelClarification();
      if (session.active || conversationBusy || runtimeWaiting) return;
      cancelPendingQuery();
      session.cancelClarification();
      question.placeholder = '새 질문을 입력하세요';
      cancel.disabled = true;
      await saveConversation();
      question.focus();
    } catch {
      storageStatus.textContent = '확인 질문 취소를 저장하지 못했습니다.';
    }
  });
  reply.append(cancel);
}
/* 화면이 준비되는 동안 쓴 글은 저장된 초안으로 덮지 않는다. */
function keepEarlyText(draft) {
  const form = document.getElementById('form'),
    typed = question.value.trim(),
    saved = (draft || '').trim();
  if (form.dataset.ready || !typed) return false;
  if (saved && saved !== typed) {
    question.value = saved + '\n' + question.value;
    delete form.dataset.early;
  }
  return true;
}
function releaseEarlySend() {
  const form = document.getElementById('form');
  if (form.dataset.ready) return;
  form.dataset.ready = '1';
  if (!form.dataset.early) return;
  delete form.dataset.early;
  if (conversationSnapshot().messages.length) {
    document.getElementById('request-status').textContent =
      '지난 대화가 열렸습니다. 이 대화에 이어서 물으려면 Enter를 누르세요.';
    return;
  }
  setTimeout(() => {
    if (question.value.trim()) form.requestSubmit();
  }, 0);
}
function restoreConversation(record) {
  // 지금 대화를 다시 읽을 때 보내는 중인 질문을 버리지 않는다.
  if (queryController && record.id === renderedConversationId) return;
  restoringConversation = true;
  try {
    cancelPendingQuery();
    confirmedConditions = session.copy(record.snapshot.confirmed_conditions);
    messages.querySelectorAll('.message').forEach((node) => node.remove());
    session.apply(record.snapshot.student_state);
    const sameGraph = record.graph_snapshot_id === currentGraphSnapshot;
    const studentGraph = record.snapshot.context._student_graph_snapshot_id || record.graph_snapshot_id;
    studentScopeNeedsReview = !!session.applied && studentGraph !== currentGraphSnapshot;
    session.context = sameGraph ? session.copy(record.snapshot.context) : {};
    if (session.applied) session.context._student_graph_snapshot_id = studentGraph;
    session.clarification = sameGraph ? session.copy(record.pending_clarification) : null;
    semanticQuestionPending = sameGraph && !!record.semantic_pending?.length;
    if (!keepEarlyText(record.snapshot.draft)) question.value = record.snapshot.draft;
    for (const item of record.snapshot.messages) {
      const reply = addMessage(
        item.role,
        item.pending ? '이전 요청의 완료 여부를 확인하지 못했습니다. 자동으로 다시 실행하지 않았습니다.' : item.text,
      );
      if (item.role === 'assistant' && !item.pending && item.archive?.payload) {
        formatAnswer(reply.querySelector('.answer'), item.text);
        understoodLine(reply, item.archive.payload);
        judgeHint(reply, item.archive.payload, item.archive.student_state);
      }
      reply.dataset.messageId = item.id;
      reply._archive = session.copy(item.archive);
      reply._deliveryUncertain = !!(item.pending || item.delivery_uncertain) && !item.archive;
      reply.dataset.requestId = item.request_id || '';
      if (reply._archive?.payload) {
        if (item.browser_timing) reply._archive.browser_timing = session.copy(item.browser_timing);
        answerTimingView(reply, reply._archive.payload, reply._archive.browser_timing);
        detailView(reply, reply._archive.payload);
      }
      restoreRequestObservation(reply, item, record.id);
      if (session.clarification && item.archive?.payload?.clarification?.id === session.clarification.id)
        clarificationCancelButton(reply, session.clarification);
    }
    document.getElementById('welcome').hidden = record.snapshot.messages.length > 0;
    question.placeholder =
      session.clarification || semanticQuestionPending ? '위 확인 질문에 답해 주세요' : '질문을 입력하세요';
    scheduleConversationSave();
    const notice = document.getElementById('restore-notice');
    notice.hidden = sameGraph && !studentScopeNeedsReview;
    notice.textContent = studentScopeNeedsReview
      ? '학사 자료가 새 판으로 바뀌었습니다. 이수 내역을 지우고 성적표를 다시 넣은 뒤 질문해 주세요.'
      : sameGraph
        ? ''
        : '학사 자료가 새 판으로 바뀌었습니다. 앞의 답은 예전 자료로 만든 것입니다.';
    renderedConversationId = record.id;
    try {
      localStorage.setItem(SELECTED_CHAT_KEY, record.id);
    } catch {}
  } finally {
    restoringConversation = false;
  }
}
async function changeConversation(action, { skipSave = false } = {}) {
  if (conversationBusy || session.active || runtimeWaiting) return;
  conversationBusy = true;
  clearTimeout(saveTimer);
  for (const id of ['chat-select', 'chat-new', 'send']) document.getElementById(id).disabled = true;
  try {
    cancelPendingQuery();
    if (!skipSave) {
      await saveConversation();
      await conversations.flush();
    }
    const record = await action();
    if (record) restoreConversation(record);
    await refreshConversations();
  } catch (error) {
    storageStatus.textContent = '대화를 바꾸지 못했습니다 · 현재 내용은 유지됩니다. ' + error.message;
    if (conversations.current) document.getElementById('chat-select').value = conversations.current.id;
  } finally {
    conversationBusy = false;
    for (const id of ['chat-select', 'chat-new', 'send']) document.getElementById(id).disabled = false;
    updateQueryControls();
    scheduleConversationSave();
    recoverSavedReplies();
  }
}
document.getElementById('chat-select').addEventListener('change', (event) => {
  const id = event.target.value;
  if (id === renderedConversationId) return;
  changeConversation(() => conversations.load(id));
});
document.getElementById('chat-new').addEventListener('click', () => {
  sbCloseDrawer();
  if (sbIsEmptyCurrent()) {
    question.focus();
    return;
  }
  changeConversation(() => {
    const snapshot = conversationSnapshot();
    return !conversations.current && (snapshot.messages.length || snapshot.student_state || snapshot.draft)
      ? conversations.preserveAsNew(snapshot, conversationTitle(snapshot))
      : sbFreshConversation();
  }).then(() => question.focus());
});
recoverStorage.addEventListener('click', () =>
  changeConversation(
    async () => {
      const snapshot = conversationSnapshot();
      currentGraphSnapshot = (await chatAPI('/api/health')).snapshot_id;
      return conversations.preserveAsNew(snapshot, conversationTitle(snapshot));
    },
    { skipSave: true },
  ),
);
async function initializeConversations() {
  for (const id of ['chat-select', 'chat-new']) document.getElementById(id).disabled = true;
  try {
    const health = await chatAPI('/api/health');
    currentGraphSnapshot = health.snapshot_id;
    if (health.grad_records === true)
      document.getElementById('gj-records').textContent =
        '시험판에서는 개선을 위해 이름·학번 없이 입학연도·과목·성적·판정 결과를 비공개로 보관합니다.';
    if (health.query_ready === true) runtimeWaiting = false;
    else waitForQueryReady();
    const rows = await conversations.list();
    let selected = null;
    try {
      selected = localStorage.getItem(SELECTED_CHAT_KEY);
    } catch {}
    const row = rows.find((r) => r.id === selected) || rows[0];
    const record = row ? await conversations.load(row.id) : await conversations.create();
    restoreConversation(record);
    await refreshConversations();
  } catch {
    waitForQueryReady();
    storageStatus.textContent = 'PC 저장소에 연결하지 못했습니다 · 현재 화면은 자동 저장되지 않습니다.';
  } finally {
    conversationBusy = false;
    for (const id of ['chat-select', 'chat-new', 'send']) document.getElementById(id).disabled = false;
    updateQueryControls();
    recoverSavedReplies();
    scheduleConversationSave();
  }
}
new MutationObserver(scheduleConversationSave).observe(messages, {
  subtree: true,
  childList: true,
  characterData: true,
});
window.addEventListener('beforeunload', (event) => {
  const snapshot = conversationSnapshot();
  if (
    conversations.dirty(snapshot) ||
    (!conversations.current && (snapshot.messages.length || snapshot.student_state || snapshot.draft))
  ) {
    event.preventDefault();
    event.returnValue = '';
  }
});
document
  .querySelectorAll('[data-close]')
  .forEach((button) => button.addEventListener('click', () => document.getElementById(button.dataset.close).close()));
/* 보내기 단추와 서버 준비 상태. 화면에서 요청을 끊는 것과 서버가 앞 질문을 끝내는 것은 다르다. */
function updateQueryControls() {
  const blocked = conversationBusy || !!session.active || runtimeWaiting || !!savedDeliveryCheck,
    early = document.getElementById('form').dataset;
  send.disabled = blocked && !!early.ready;
  for (const id of ['chat-select', 'chat-new']) document.getElementById(id).disabled = blocked;
  recoverStorage.disabled = blocked;
  sbSetBusy(blocked);
  for (const button of messages.querySelectorAll('.clarification-cancel'))
    button.disabled = blocked || button.dataset.clarificationId !== session.clarification?.id;
  if (session.active) return;
  document.getElementById('request-status').textContent =
    runtimeWaiting && early.early
      ? '준비되면 바로 보냅니다…'
      : runtimeWaiting
        ? '이전 요청을 정리하고 있습니다. 준비되면 전송할 수 있습니다.'
        : session.clarification
          ? '조건 확인 답변 대기 · 취소 후 새 질문 가능'
          : semanticQuestionPending
            ? '조건 확인 답변 대기'
            : 'Enter 전송 · Shift+Enter 줄바꿈';
  if (!blocked) releaseEarlySend();
}
async function runtimeFetch(path, options = {}) {
  const controller = new AbortController(),
    deadline = setTimeout(() => controller.abort(), 5000);
  try {
    return await fetch(path, { ...options, signal: controller.signal });
  } finally {
    clearTimeout(deadline);
  }
}
function deliveryBinding(chatId, user, reply) {
  const requestId = reply.dataset.requestId;
  if (
    !chatId ||
    !requestId ||
    !user?.classList.contains('user') ||
    user.dataset.requestId !== requestId ||
    !user.dataset.messageId ||
    !reply.dataset.messageId
  )
    return null;
  return {
    chat_id: chatId,
    request_id: requestId,
    user_id: user.dataset.messageId,
    assistant_id: reply.dataset.messageId,
  };
}
async function readSavedAnswer(binding) {
  try {
    const response = await runtimeFetch('/api/recovered-answer?' + new URLSearchParams(binding), { cache: 'no-store' });
    if (!response.ok) return null;
    const payload = await response.json();
    return typeof payload?.answer_text === 'string' && payload.answer_text.trim() ? payload : null;
  } catch {
    return null;
  }
}
async function retrySavedAnswer(binding, stillCurrent) {
  if (!binding) return null;
  const deadline = performance.now() + 20000;
  while (stillCurrent()) {
    const payload = await readSavedAnswer(binding);
    if (!stillCurrent()) return null;
    if (payload) return payload;
    if (performance.now() >= deadline) return null;
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  return null;
}
async function recoverSavedReplies() {
  const row = conversations.current;
  if (!row || session.active || conversationBusy || savedDeliveryCheck) return;
  const replies = [...messages.querySelectorAll('.message.assistant')].filter(
    (reply) => reply._deliveryUncertain && !reply._archive,
  );
  if (!replies.length) return;
  const task = {};
  savedDeliveryCheck = task;
  updateQueryControls();
  let changed = false;
  try {
    for (const reply of replies) {
      const user = reply.previousElementSibling,
        binding = deliveryBinding(row.id, user, reply);
      if (!binding) continue;
      const payload = await readSavedAnswer(binding);
      if (conversations.current !== row || session.active || conversationBusy) return;
      if (!payload || !reply.isConnected || !reply._deliveryUncertain) continue;
      formatAnswer(reply.querySelector('.answer'), payload.answer_text);
      understoodLine(reply, payload);
      judgeHint(reply, payload, null);
      reply._pending = false;
      reply._deliveryUncertain = false;
      reply._archive = {
        payload,
        student_state: null,
        context: {},
        question: user.querySelector('.answer').textContent,
      };
      contextCapacityNotice(reply, payload);
      answerTimingView(reply, payload, null);
      detailView(reply, payload);
      if (reply === messages.querySelector('.message:last-of-type') && payload.clarification) {
        session.clarification = session.copy(payload.clarification);
        clarificationCancelButton(reply, session.clarification);
        question.placeholder = '위 확인 질문에 답해 주세요';
      }
      changed = true;
    }
  } finally {
    if (savedDeliveryCheck === task) {
      savedDeliveryCheck = null;
      updateQueryControls();
    }
    if (changed && conversations.current === row) scheduleConversationSave();
  }
}
window.addEventListener('online', recoverSavedReplies);
window.addEventListener('pageshow', (event) => {
  if (event.persisted) recoverSavedReplies();
});
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') recoverSavedReplies();
});
function waitForQueryReady(after = Promise.resolve()) {
  runtimeWaiting = true;
  const generation = ++runtimeReadinessGeneration;
  clearTimeout(runtimeReadinessTimer);
  updateQueryControls();
  const poll = async () => {
    try {
      await after;
      after = Promise.resolve();
      const response = await runtimeFetch('/api/health');
      const health = response.ok ? await response.json() : null;
      if (generation !== runtimeReadinessGeneration) return;
      if (health?.query_ready === true) {
        runtimeWaiting = false;
        runtimeReadinessTimer = null;
        updateQueryControls();
        await recoverSavedReplies();
        scheduleConversationSave();
        return;
      }
    } catch {} // 연결이 불확실하면 보내기를 풀지 않는다
    if (generation === runtimeReadinessGeneration) runtimeReadinessTimer = setTimeout(poll, 1000);
  };
  poll();
}
function cancelPendingQuery(reason = 'CONTEXT_CHANGED') {
  // 화면에는 취소 단추가 없다. 대화를 바꾸거나 닫을 때 정리하는 데만 쓴다.
  const stopReason = reason === 'CLIENT_TIMEOUT' ? 'CLIENT_TIMEOUT' : 'CONTEXT_CHANGED';
  const previousId = queryRequestId,
    previousController = queryController,
    previousPosted = queryPosted;
  session.cancelQuery();
  queryController = null;
  queryRequestId = null;
  queryPosted = false;
  if (previousPosted && previousId) {
    const cancelled = runtimeFetch('/api/cancel', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ request_id: previousId }),
    }).catch(() => {});
    waitForQueryReady(cancelled);
  }
  if (previousController) previousController.abort();
  if (pendingReply) {
    pendingReply._pending = false;
    pendingReply.querySelector('.answer').textContent =
      stopReason === 'CLIENT_TIMEOUT'
        ? '응답 대기 한도에 도달해 요청을 중단했습니다. 판정 결과를 채택하지 않았습니다.'
        : '요청 상태가 바뀌어 이전 응답의 반영을 중단했습니다.';
    pendingReply._recordRequestStop?.(stopReason);
    pendingReply = null;
  }
  updateQueryControls();
}
/* 좌측 대화 목록. 저장·불러오기·삭제는 기존 함수(changeConversation, conversations.*, chatAPI)를 그대로 쓴다. */
const SB_EMPTY_TITLE = '새 대화',
  SB_COLLAPSED_KEY = 'curriculum.sidebar.collapsed.v1';
const sbBody = document.body,
  sbSide = document.getElementById('sidebar'),
  sbList = document.getElementById('chat-list'),
  sbScrim = document.getElementById('sb-scrim'),
  sbOpenBtn = document.getElementById('sb-open');
const sbNarrow = window.matchMedia('(max-width: 899px)');
let sbRows = [],
  sbBusy = false,
  sbToastTimer = null;
const SB_TRASH =
  '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
function sbCurrentId() {
  return conversations.current?.id || renderedConversationId;
}
function sbIsEmptyRow(row) {
  return (row.title || '') === SB_EMPTY_TITLE;
}
function sbIsEmptyCurrent() {
  return !!conversations.current && !session.active && conversationSnapshot().messages.length === 0;
}
function sbGroup(iso) {
  const t = new Date(iso);
  if (Number.isNaN(t.getTime())) return '이전';
  const day = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime(),
    diff = Math.round((day(new Date()) - day(t)) / 86400000);
  return diff <= 0
    ? '오늘'
    : diff === 1
      ? '어제'
      : diff < 7
        ? '지난 7일'
        : diff < 30
          ? '지난 30일'
          : `${t.getFullYear()}년 ${t.getMonth() + 1}월`;
}
function sbRender(list) {
  if (list) sbRows = list.map((r) => ({ ...r }));
  const current = sbCurrentId(),
    rows = sbRows.filter((r) => !sbIsEmptyRow(r));
  sbList.replaceChildren();
  if (!rows.length) {
    sbList.append(el('p', '대화를 시작하면 여기에 보관됩니다', 'sb-empty'));
    return;
  }
  let group = null,
    ul = null;
  for (const row of rows) {
    const g = sbGroup(row.updated_at);
    if (g !== group) {
      group = g;
      sbList.append(el('h2', g, 'sb-group'));
      ul = el('ul', undefined, 'sb-items');
      sbList.append(ul);
    }
    const li = el('li', undefined, 'sb-item'),
      open = el('button', row.title || SB_EMPTY_TITLE, 'sb-link'),
      del = el('button', undefined, 'sb-del');
    open.type = 'button';
    open.title = row.title || '';
    open.dataset.id = row.id;
    del.type = 'button';
    del.innerHTML = SB_TRASH;
    del.setAttribute('aria-label', `‘${row.title}’ 대화 삭제`);
    del.title = '삭제';
    if (row.id === current) {
      li.classList.add('current');
      open.setAttribute('aria-current', 'page');
    }
    open.disabled = del.disabled = sbBusy;
    open.addEventListener('click', () => sbOpen(row.id));
    del.addEventListener('click', (event) => {
      event.stopPropagation();
      sbDelete(row.id, row.title);
    });
    li.append(open, del);
    ul.append(li);
  }
}
/* 저장 콜백마다: 지금 대화의 제목이 바뀌었으면(첫 질문) 고침 */
function sbTouch(current) {
  let row = sbRows.find((r) => r.id === current.id);
  if (!row) {
    row = { id: current.id, title: current.title, updated_at: new Date().toISOString() };
    sbRows.unshift(row);
  }
  if (row.title === current.title) return;
  row.title = current.title;
  sbRender();
}
/* 질문을 보낼 때: 지금 대화를 맨 위(오늘)로 */
function sbBump() {
  const id = conversations.current?.id;
  if (!id) return;
  let row = sbRows.find((r) => r.id === id);
  if (!row) {
    row = { id, title: conversations.current.title };
  }
  row.updated_at = new Date().toISOString();
  sbRows = [row, ...sbRows.filter((r) => r.id !== id)];
  sbRender();
}
function sbSetBusy(blocked) {
  sbBusy = blocked;
  sbSide.classList.toggle('busy', blocked);
  sbList.querySelectorAll('button').forEach((b) => {
    b.disabled = blocked;
  });
  document.getElementById('chat-new-mini').disabled = blocked;
}
async function sbFreshConversation() {
  const rows = await conversations.list(),
    empty = rows.find((r) => sbIsEmptyRow(r) && r.id !== conversations.current?.id);
  return empty ? conversations.load(empty.id) : conversations.create();
}
function sbOpen(id) {
  sbCloseDrawer();
  if (id === renderedConversationId) {
    question.focus();
    return;
  }
  changeConversation(() => conversations.load(id));
}
function sbToast(text) {
  const box = document.getElementById('toast');
  box.textContent = text;
  box.hidden = false;
  clearTimeout(sbToastTimer);
  sbToastTimer = setTimeout(() => {
    box.hidden = true;
  }, 3200);
}
function sbConfirm(title, description, accept) {
  const head = document.getElementById('confirm-title'),
    button = document.getElementById('confirm-accept'),
    old = [head.textContent, button.textContent];
  head.textContent = title;
  button.textContent = accept;
  button.classList.add('danger');
  return askConfirmation(description).finally(() => {
    [head.textContent, button.textContent] = old;
    button.classList.remove('danger');
  });
}
async function sbDelete(id, title) {
  if (conversationBusy || session.active || runtimeWaiting) return;
  if (!(await sbConfirm('대화 삭제', `‘${title}’ 대화를 삭제할까요? 삭제한 대화는 되돌릴 수 없습니다.`, '삭제')))
    return;
  const forget = () => {
    try {
      if (localStorage.getItem(SELECTED_CHAT_KEY) === id) localStorage.removeItem(SELECTED_CHAT_KEY);
    } catch {}
  };
  if (id === conversations.current?.id) {
    await changeConversation(
      async () => {
        await conversations.remove();
        forget();
        return sbFreshConversation();
      },
      { skipSave: true },
    );
  } else {
    try {
      await chatAPI('/api/chats/' + encodeURIComponent(id), { method: 'DELETE' });
      forget();
    } catch {
      sbToast('대화를 삭제하지 못했습니다. 잠시 뒤 다시 시도해 주세요.');
      return;
    }
    sbRows = sbRows.filter((r) => r.id !== id);
    sbRender();
  }
  sbToast('대화를 삭제했습니다');
}
/* 넓은 화면: 접기·펴기(기억). 좁은 화면: 서랍 */
function sbIsCollapsed() {
  try {
    return localStorage.getItem(SB_COLLAPSED_KEY) === '1';
  } catch {
    return false;
  }
}
function sbApplyLayout() {
  const narrow = sbNarrow.matches;
  sbBody.classList.toggle('sb-collapsed', !narrow && sbIsCollapsed());
  if (!narrow) sbCloseDrawer(true);
  sbOpenBtn.setAttribute(
    'aria-expanded',
    String(narrow ? sbBody.classList.contains('sb-open') : !sbBody.classList.contains('sb-collapsed')),
  );
  sbSide.inert = narrow ? !sbBody.classList.contains('sb-open') : sbBody.classList.contains('sb-collapsed');
}
function sbOpenDrawer() {
  sbBody.classList.add('sb-open');
  sbScrim.hidden = false;
  sbSide.inert = false;
  sbOpenBtn.setAttribute('aria-expanded', 'true');
  (sbList.querySelector('[aria-current]') || document.getElementById('chat-new')).focus({ preventScroll: true });
}
function sbCloseDrawer(silent) {
  if (!sbBody.classList.contains('sb-open')) return;
  sbBody.classList.remove('sb-open');
  sbScrim.hidden = true;
  sbOpenBtn.setAttribute('aria-expanded', 'false');
  if (sbNarrow.matches) sbSide.inert = true;
  if (!silent) sbOpenBtn.focus({ preventScroll: true });
}
sbOpenBtn.addEventListener('click', () => {
  if (sbNarrow.matches) {
    sbOpenDrawer();
    return;
  }
  try {
    localStorage.setItem(SB_COLLAPSED_KEY, '0');
  } catch {}
  sbApplyLayout();
  document.getElementById('chat-new').focus({ preventScroll: true });
});
document.getElementById('sb-close').addEventListener('click', () => {
  if (sbNarrow.matches) {
    sbCloseDrawer();
    return;
  }
  try {
    localStorage.setItem(SB_COLLAPSED_KEY, '1');
  } catch {}
  sbApplyLayout();
  sbOpenBtn.focus({ preventScroll: true });
});
sbScrim.addEventListener('click', () => sbCloseDrawer());
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && sbBody.classList.contains('sb-open') && !document.querySelector('dialog[open]'))
    sbCloseDrawer();
});
document.getElementById('chat-new-mini').addEventListener('click', () => document.getElementById('chat-new').click());
sbNarrow.addEventListener('change', sbApplyLayout);
sbApplyLayout();

function formatAnswer(box, text) {
  // 답 글자는 그대로 두고 화면에서만 그린다: **굵게**, <br>, `글자`, *기울임*, * / - 목록, 1. 번호 목록, # 제목, | 표 |. HTML은 해석하지 않고 글자 노드로만 만든다.
  text = String(text ?? '');
  box.textContent = '';
  const el = (tag, cls) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    return n;
  };
  // 굵게 **…**(안에 * 하나는 허용), 줄바꿈 <br>, `글자`, 기울임 *…*(별 안쪽 바로 옆이 글자일 때만 — 별표(*)·“○○○*”처럼 기호로 쓴 *는 그대로 둠)
  const inline = (node, line) => {
    const re = /\*\*(?:[^*\n]|\*(?!\*))+?\*\*|<br\s*\/?>|`[^`\n]+`|\*[^\s*)\]][^*\n]*?\*/gi;
    let last = 0,
      m;
    while ((m = re.exec(line))) {
      const t = m[0],
        i = m.index;
      if (t[0] === '*' && t[1] !== '*') {
        const prev = line[i - 1] || ' ',
          next = line[i + t.length] || ' ';
        if (
          /[\p{L}\p{N}*]/u.test(prev) ||
          (/[\p{L}\p{N}*]/u.test(next) && !/[\p{Script=Hangul}]/u.test(next)) ||
          !/[\p{L}\p{N}]/u.test(t[1]) ||
          !/[\p{L}\p{N}.)!?:]/u.test(t[t.length - 2])
        ) {
          re.lastIndex = i + 1;
          continue;
        }
      }
      if (i > last) node.append(document.createTextNode(line.slice(last, i)));
      if (t[0] === '<') node.append(el('br'));
      else if (t.startsWith('**')) {
        const b = el('strong');
        inline(b, t.slice(2, -2));
        node.append(b);
      } else if (t[0] === '`') {
        const c = el('span', 'answer-code');
        c.textContent = t.slice(1, -1);
        node.append(c);
      } else {
        const e = el('em');
        inline(e, t.slice(1, -1));
        node.append(e);
      }
      last = i + t.length;
    }
    if (last < line.length) node.append(document.createTextNode(line.slice(last)));
  };
  const cells = (line) =>
    line
      .trim()
      .replace(/^\|/, '')
      .replace(/\|$/, '')
      .split('|')
      .map((c) => c.trim());
  const isRule = (line) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line);
  const lines = text.split('\n').map((l) => l.replace(/\s+$/, ''));
  let buffer = [];
  const flush = () => {
    while (buffer.length && !buffer[0].trim()) buffer.shift();
    while (buffer.length && !buffer[buffer.length - 1].trim()) buffer.pop();
    if (buffer.length) {
      const span = el('span', 'answer-p');
      inline(span, buffer.join('\n'));
      if (box.lastChild) box.append(document.createTextNode('\n'));
      box.append(span);
    }
    buffer = [];
  };
  const block = (node) => {
    flush();
    box.append(node);
  };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && isRule(lines[i + 1])) {
      // 표: 머리 줄 + 구분 줄 + 본문 줄
      const wrap = el('div', 'answer-table-wrap'),
        table = el('table', 'answer-table'),
        head = el('thead'),
        body = el('tbody'),
        hr = el('tr');
      for (const c of cells(line)) {
        const th = el('th');
        inline(th, c);
        hr.append(th);
      }
      head.append(hr);
      i++;
      while (i + 1 < lines.length && /^\s*\|.*\|\s*$/.test(lines[i + 1])) {
        i++;
        const tr = el('tr');
        for (const c of cells(lines[i])) {
          const td = el('td');
          inline(td, c);
          tr.append(td);
        }
        body.append(tr);
      }
      table.append(head, body);
      wrap.append(table);
      block(wrap);
      continue;
    }
    const bullet = line.match(/^\s*[*\-•]\s+(.+)$/),
      num = line.match(/^\s*(\d+)[.)]\s+(.+)$/);
    if (bullet || num) {
      const tag = bullet ? 'ul' : 'ol';
      let list = box.lastChild;
      if (buffer.some((l) => l.trim()) || !list || list.tagName !== tag.toUpperCase()) {
        list = el(tag, 'answer-list');
        if (num && num[1] !== '1') list.start = +num[1];
        block(list);
      }
      buffer = [];
      const li = el('li');
      inline(li, bullet ? bullet[1] : num[2]);
      list.append(li);
      continue;
    }
    const heading = line.match(/^\s*#{1,4}\s+(.+)$/);
    if (heading) {
      const h = el('span', 'answer-h');
      inline(h, heading[1].replace(/^\*\*(.+)\*\*$/, '$1'));
      block(h);
      continue;
    }
    if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(line)) continue; // 가로줄은 그리지 않음
    buffer.push(line);
  }
  flush();
  box._fmt = { raw: text, shown: box.textContent };
}
function answerSource(box) {
  return box?._fmt && box._fmt.shown === box.textContent ? box._fmt.raw : box?.textContent || '';
}
function askConfirmation(description) {
  if (session.active || conversationBusy || runtimeWaiting) {
    const b = document.getElementById('toast');
    if (b) {
      b.textContent = '답을 받거나 저장하는 중입니다. 잠시 뒤 다시 눌러 주세요.';
      b.hidden = false;
      setTimeout(() => (b.hidden = true), 3500);
    }
    return Promise.resolve(false);
  } // 바쁠 때 눌러도 아무 말이 없던 것
  const panel = document.getElementById('confirm-panel');
  document.getElementById('confirm-description').textContent = description;
  panel.showModal();
  return new Promise((resolve) => {
    const finish = (value) => {
      panel.close();
      panel.oncancel = null;
      resolve(value);
    };
    document.getElementById('confirm-accept').onclick = () => finish(true);
    document.getElementById('confirm-cancel').onclick = () => finish(false);
    panel.oncancel = (event) => {
      event.preventDefault();
      finish(false);
    };
  });
}
async function applyStudent(state) {
  if (session.active || conversationBusy || runtimeWaiting) return false;
  if (
    session.applied &&
    !(await askConfirmation(
      '지금 넣은 성적표를 새 성적표로 바꿉니다. 두 성적표를 합치지 않으며, 앞의 대화와 답은 그대로 둡니다.',
    ))
  )
    return false;
  if (session.clarification) await conversations.cancelClarification();
  if (session.active || conversationBusy || runtimeWaiting) return false;
  cancelPendingQuery();
  session.apply(state);
  studentScopeNeedsReview = false;
  if (state) session.context._student_graph_snapshot_id = currentGraphSnapshot;
  document.getElementById('restore-notice').hidden = true;
  scheduleConversationSave();
  return true;
}
question.addEventListener('compositionstart', () => {
  composing = true;
});
question.addEventListener('compositionend', () => {
  composing = false;
});
question.addEventListener('keydown', (event) => {
  if (shouldSendEnter(event, composing)) {
    event.preventDefault();
    document.getElementById('form').requestSubmit();
  }
});
question.addEventListener('input', () => {
  question.style.height = 'auto';
  question.style.height = Math.min(question.scrollHeight, 140) + 'px';
});
document.querySelectorAll('[data-question]').forEach((button) =>
  button.addEventListener('click', () => {
    question.value = button.dataset.question;
    question.focus();
  }),
);
document.getElementById('latest').addEventListener('click', () => {
  messages.scrollTop = messages.scrollHeight;
  document.getElementById('latest').hidden = true;
});
messages.addEventListener('scroll', () => {
  if (messages.scrollHeight - messages.scrollTop - messages.clientHeight < 100)
    document.getElementById('latest').hidden = true;
});
function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = String(text);
  if (cls) node.className = cls;
  return node;
}
function addMessage(role, content) {
  const follow = messages.scrollHeight - messages.scrollTop - messages.clientHeight < 100;
  document.getElementById('welcome').hidden = true;
  const wrap = el('article', undefined, 'message ' + role);
  wrap.dataset.messageId = crypto.randomUUID();
  wrap.append(el('div', role === 'user' ? '나' : '교육과정 조교', 'role'), el('div', content, 'answer'));
  messages.append(wrap);
  if (follow)
    requestAnimationFrame(() => {
      messages.scrollTop = messages.scrollHeight;
    });
  else document.getElementById('latest').hidden = false;
  return wrap;
}
function section(root, title) {
  const box = el('div', undefined, 'section');
  box.append(el('h3', title));
  root.append(box);
  return box;
}
function line(root, text) {
  root.append(el('div', text, 'line'));
}
// 답 아래의 시작·완료 시간과 '단계별 시간'
function answerTimingView(wrap, payload, timing) {
  const box = el('div', undefined, 'reply-context');
  const total = el('p', answerTimingText(payload, timing));
  box.append(total);
  const det = el('details');
  det.append(el('summary', '단계별 시간'));
  box.append(det);
  det.addEventListener('toggle', () => {
    if (!det.open || det.dataset.loaded) return;
    det.dataset.loaded = '1';
    stageTimeBars(det, payload, timing);
  });
  wrap.append(box);
  return total;
}
function stageTimeBars(det, payload, timing) {
  const st = payload.stage_timings || {},
    num = (v) => Number.isFinite(v) && v >= 0,
    f = (v, d = 2) => (num(v) ? v.toFixed(d) + '초' : '-'),
    comma = (n) => (Number.isFinite(n) ? Number(n).toLocaleString('ko-KR') : '?');
  const box = el('div', undefined, 'tm');
  det.append(box);
  // ① 서버 안에서 단계별로 걸린 시간 (막대 길이 = 전체 대비)
  const parts = [
    ['질문 이해', '모델이 질문의 뜻을 읽고 찾을 항목을 고름', ['rewrite_seconds', 'selection_seconds']],
    ['근거 찾기', '프로그램이 조건을 확정하고 지식그래프에서 근거를 꺼냄', ['expand_seconds', 'cypher_seconds']],
    ['답 쓰기', '모델이 찾은 근거로 답 문장을 씀', ['write_seconds']],
  ];
  const known = new Set(parts.flatMap((p) => p[2])),
    total = payload.backend_seconds;
  const rows = parts.map(([name, desc, keys]) => [
    name,
    desc,
    keys.filter((k) => num(st[k])).reduce((a, k) => a + st[k], 0),
  ]);
  Object.keys(st)
    .filter((k) => !known.has(k) && num(st[k]))
    .forEach((k) => rows.push([k, '', st[k]]));
  const used = rows.reduce((a, r) => a + r[2], 0);
  if (num(total) && total >= used) rows.push(['검사·마무리', '답을 검사하고 보낼 준비', total - used]);
  const s1 = el('div');
  s1.append(el('h4', '서버에서 걸린 시간'));
  const span = num(total) && total > 0 ? total : Math.max(used, 0.001);
  rows.forEach(([name, desc, sec]) => {
    const r = el('div', undefined, 'tm-row'),
      label = el('div', name);
    if (desc) label.append(el('small', desc));
    const bar = el('div', undefined, 'tm-bar'),
      fill = el('i');
    fill.style.width = Math.min(100, Math.max(sec > 0 ? 1.5 : 0, (sec / span) * 100)) + '%';
    bar.append(fill);
    r.append(label, bar, el('div', f(sec), 'tm-sec'));
    s1.append(r);
  });
  if (num(total)) {
    const t = el('div', undefined, 'tm-total');
    t.append(el('span', '합계'), el('span', f(total)));
    s1.append(t);
  }
  box.append(s1);
  // ② 모델이 읽고 쓴 양
  const calls = payload.model_calls || [];
  if (calls.length) {
    const s2 = el('div');
    s2.append(el('h4', '모델이 읽고 쓴 양'));
    const table = el('table'),
      head = el('tr');
    ['단계', '읽은 양', '쓴 양', '쓰는 속도'].forEach((h, i) => head.append(el('th', h, i ? 'n' : '')));
    table.append(head);
    const names = { SEMANTIC_QUERY: '질문 이해', ANSWER_COMPOSITION: '답 쓰기' },
      notes = [];
    calls.forEach((c) => {
      const m = c.metrics || {},
        sec = (ns) => (Number.isFinite(ns) ? ns / 1e9 : NaN),
        tr = el('tr');
      const rate =
        Number.isFinite(m.eval_duration) && m.eval_duration > 0 && m.eval_count
          ? (m.eval_count / (m.eval_duration / 1e9)).toFixed(0) + '토큰/초'
          : '-';
      tr.append(
        el('td', c.step === 'REWRITE' ? '질문 풀어 쓰기' : names[c.stage] || c.stage),
        el('td', `${comma(m.prompt_eval_count)}토큰 · ${f(sec(m.prompt_eval_duration))}`, 'n'),
        el('td', `${comma(m.eval_count)}토큰 · ${f(sec(m.eval_duration))}`, 'n'),
        el('td', rate, 'n'),
      );
      table.append(tr);
      if (m.prompt_eval_cached_count)
        notes.push(
          `${names[c.stage] || c.stage}: 매번 같은 공통 지시문 ${comma(m.prompt_eval_cached_count)}토큰은 미리 읽어 둔 것을 다시 써서 읽은 양에서 빠짐`,
        );
      if (m.p227_regenerated)
        notes.push(
          `${names[c.stage] || c.stage}: 같은 글자가 반복돼 ${comma(m.p227_aborted_tokens)}토큰에서 끊고 한 번 다시 씀`,
        );
    });
    s2.append(table);
    notes
      .concat(['토큰은 모델이 글을 나눠 읽는 단위입니다(한글 한두 글자 정도).'])
      .forEach((n) => s2.append(el('div', n, 'tm-note')));
    box.append(s2);
  }
}
const WAIT_STEPS = [
  ['sel', '질문 이해', '질문을 이해하고 있습니다'],
  ['find', '근거 찾기', '교육과정 자료에서 근거를 찾고 있습니다'],
  ['write', '답 쓰기', '찾은 근거로 답을 쓰고 있습니다'],
];
function startWaiting(reply) {
  const bubble = reply.querySelector('.answer');
  if (!bubble) return;
  bubble.textContent = '';
  const box = el('div', undefined, 'wait-box');
  box.setAttribute('role', 'status');
  box.setAttribute('aria-live', 'polite');
  const queue = el('div', '', 'wait-q');
  queue.hidden = true;
  box.append(queue);
  const rows = WAIT_STEPS.map(([k, label]) => {
    const r = el('div', undefined, 'wait-row');
    r.dataset.k = k;
    r.append(el('span', '', 'wait-ic'), el('span', label, 'wait-label'), el('span', '', 'wait-sec'));
    box.append(r);
    return r;
  });
  const time = el('div', '', 'wait-total');
  time.hidden = true;
  box.append(time); // 전체 경과 초는 단계별 초와 겹쳐 보이지 않게 둠
  const msg = el('span', '질문을 보내고 있습니다');
  msg.hidden = true;
  box.append(msg); // msg: 화면 읽기 프로그램용
  bubble.append(box);
  reply._wait = {
    box,
    queue,
    rows,
    time,
    msg,
    base: 0,
    at: performance.now(),
    sent: performance.now(),
    idx: -1,
    starts: [],
    done: [],
  };
  markWaiting(reply._wait, -1, null);
  clearInterval(reply._waitTick);
  reply._waitTick = setInterval(() => {
    const w = reply._wait;
    if (!reply._pending || !w || !w.box.isConnected) {
      clearInterval(reply._waitTick);
      return;
    }
    paintWaiting(w);
  }, 100);
}
function waitNow(w) {
  return w.base + (performance.now() - w.at) / 1000;
}
function markWaiting(w, idx, sel) {
  const now = waitNow(w);
  if (idx > w.idx) {
    for (let i = Math.max(w.idx, 0); i < idx; i++) {
      if (w.done[i] === undefined)
        w.done[i] =
          i === 0 && Number.isFinite(sel?.wall_seconds) ? sel.wall_seconds : Math.max(0, now - (w.starts[i] ?? now));
    }
    if (idx >= 0 && w.starts[idx] === undefined) w.starts[idx] = now;
    w.idx = idx;
  }
  if (idx < 0) {
    w.idx = -1;
    w.starts = [];
    w.done = [];
  }
  if (idx >= 0) w.msg.textContent = WAIT_STEPS[idx][2];
  paintWaiting(w);
}
function paintWaiting(w) {
  const now = waitNow(w);
  w.rows.forEach((r, i) => {
    r.classList.toggle('done', w.idx >= 0 && i < w.idx);
    r.classList.toggle('active', i === w.idx);
    r.querySelector('.wait-sec').textContent =
      i < w.idx && Number.isFinite(w.done[i])
        ? `${w.done[i].toFixed(1)}초`
        : i === w.idx && w.starts[i] !== undefined
          ? `${Math.max(0, now - w.starts[i]).toFixed(1)}초`
          : '';
  });
  w.time.textContent = `보낸 지 ${((performance.now() - w.sent) / 1000).toFixed(1)}초`;
}
function updateWaiting(reply, progress) {
  if (!reply._wait || !reply._wait.box.isConnected) startWaiting(reply);
  const w = reply._wait;
  if (!w) return;
  if (Number.isFinite(progress.elapsed_seconds)) {
    w.base = progress.elapsed_seconds;
    w.at = performance.now();
  }
  if (progress.stage === 'QUEUED') {
    w.queue.hidden = false;
    const est = Math.ceil(progress.estimated_wait_seconds || 0);
    w.queue.textContent = `다른 분의 질문 ${progress.queue_ahead}건을 먼저 처리하고 있어요 · ${est > 1 ? `약 ${est}초 뒤 시작` : '곧 시작'}`;
    w.msg.textContent = w.queue.textContent;
    markWaiting(w, -1, null);
    return;
  }
  w.queue.hidden = true;
  const calls = progress.calls || [],
    sel = calls.filter((c) => c.stage === 'SEMANTIC_QUERY').pop(),
    wr = calls.find((c) => c.stage === 'ANSWER_COMPOSITION');
  const idx = wr ? 2 : sel && sel.status === 'COMPLETED' ? 1 : 0;
  markWaiting(w, idx, sel);
}
/* 앞 대화가 있는 질문만: 모델이 이해한 질문을 답 위에. 답 글과 다음 질문의 앞 대화에는 들어가지 않는다. */
function understoodText(payload) {
  const r = payload?.request_record,
    f = r?.semantic_frame || {};
  if (
    !(r?.context?.messages || []).length ||
    !f.question_resolved ||
    ['GUARD', 'SERVICE'].includes(f.answer_route || f.route)
  )
    return '';
  let t = String(f.question_resolved)
    .trim()
    .replace(
      /\s*(?:를|을)?\s*(?:묻고 있다|묻는다|묻는 것이다|묻는 질문이다|묻는 것|질문하고 있다|질문한다|확인하고자 한다)[.\s]*$/,
      '',
    )
    .replace(/^(?:해당 |이 )?학생(?:이|은) /, '')
    .trim();
  return t.length >= 4 && t.length <= 160 ? t : '';
}
function leansOnEarlier(reply) {
  const u = reply.previousElementSibling,
    q = u?.classList.contains('user') ? (u.querySelector('.answer')?.textContent || '').trim() : '';
  return (
    !!q &&
    (q.replace(/\s/g, '').length <= 12 ||
      /그것|그거|그건|그게|그걸|그럼|그러면|그렇게|그\s|그중|거기|여기|이\s?중|이거|이건|이게|저거|저\s(?!는|도)|아까|앞에|위에|방금|처음에|둘\s?다|둘\s?중|나머지|^(?:또|왜|아니|근데)/.test(
        q,
      ))
  );
}
function understoodLine(reply, payload) {
  reply.querySelector(':scope > .understood')?.remove();
  const t = understoodText(payload),
    a = reply.querySelector(':scope > .answer');
  if (!t || !a || !leansOnEarlier(reply)) return;
  const p = el('p', undefined, 'understood');
  p.append(el('b', '이렇게 이해했어요: '), document.createTextNode(t));
  a.before(p);
}
/* 이수 내역 없이 본인의 졸업 여부를 물은 답 아래에만: 성적표를 넣으면 요건마다 대조한다는 안내. 답 글과 다음 질문의 앞 대화에는 들어가지 않는다. */
function judgeHint(reply, payload, state) {
  reply.querySelector(':scope > .judge-hint')?.remove();
  const f = payload?.request_record?.semantic_frame || {},
    a = reply.querySelector(':scope > .answer');
  if (!a || state || (f.answer_route || f.route) !== 'PERSONAL') return;
  const p = el('p', undefined, 'judge-hint'),
    b = el('button', '졸업 요건 확인', 'secondary');
  b.type = 'button';
  b.addEventListener('click', () => document.getElementById('grad-open').click());
  p.append(
    document.createTextNode('2026학번 컴퓨터공학과 단일전공이면 성적표를 넣어 졸업요건마다 대조해 볼 수 있습니다. '),
    b,
  );
  a.after(p);
}
/* 보낸 질문을 화면 맨 위에: 앞 답을 읽느라 위에 있어도 새 질문과 진행이 보이고, 답이 길어져도 처음부터 읽힌다(답 칸의 최소 높이로 자리를 만든 뒤 맨 아래로). */
function showTurn(user, reply) {
  for (const r of messages.querySelectorAll('.message.assistant')) r.style.minHeight = '';
  const c = getComputedStyle(messages),
    room =
      messages.clientHeight - user.offsetHeight - (parseFloat(c.rowGap) || 0) - (parseFloat(c.paddingBottom) || 0) - 16;
  reply.style.minHeight = Math.max(0, room) + 'px';
  messages.scrollTop = messages.scrollHeight;
  document.getElementById('latest').hidden = true;
}
function showPartialAnswer(reply, text) {
  if (reply._partial === text) return;
  reply._partial = text;
  reply._firstTextAt ??= performance.now();
  const bubble = reply.querySelector('.answer');
  if (!bubble) return;
  clearInterval(reply._waitTick);
  reply._wait = null;
  formatAnswer(bubble, text);
  const tail = el('div', '답을 쓰고 있습니다…', 'wait-streaming');
  tail.setAttribute('role', 'status');
  bubble.append(tail);
}
function answerTimingText(payload, timing) {
  const end = timing?.dom_ready_ms,
    first = timing?.first_text_ms ?? end; // 글이 한 번에 나온 답은 시작과 완료가 같다
  if (Number.isFinite(end) && Number.isFinite(first) && !timing.visibility_lost)
    return `답변 시작 ${(first / 1000).toFixed(1)}초 · 완료 ${(end / 1000).toFixed(1)}초${timing.queued ? ' (차례를 기다린 시간 포함)' : ''}`;
  const seconds = payload?.backend_seconds;
  return Number.isFinite(seconds) && seconds >= 0 ? `질문 처리시간 ${seconds.toFixed(2)}초` : '질문 처리시간 미측정';
}
/* 답 아래에 붙이는 것: 성적표를 넣은 대화의 '내 기록' 표와 지식그래프 근거. */
function detailView(wrap, payload) {
  // 뒤에 읽는 파일의 함수라, 아직 없으면 건너뛴다
  window.gjRecord?.(wrap, payload);
  const card = window.kgEvidenceCard?.(wrap, payload);
  const context = wrap.querySelector(':scope > .reply-context');
  if (card && context) wrap.insertBefore(card, context);
}

// 보낸 뒤 진행 표시가 화면에 나오기까지의 시간. 탭이 숨어 있으면 실제로 그려진 때는 알 수 없다.
function requestObservationView(reply, observation) {
  if (observation.outcome === 'COMPLETED' || reply._requestObservationDetails) return;
  const labels = {
    HTTP_ERROR: '오류 안내',
    MODEL_TECH_FAILURE: '모델 오류 안내',
    NETWORK_ERROR: '연결 오류 안내',
    USER_CANCELLED: '요청 취소',
    CLIENT_TIMEOUT: '대기 시간 초과',
  };
  const details = el('details');
  const title = labels[observation.outcome] || '처리 결과';
  details.append(el('summary', title + '까지 ' + (observation.dom_ready_ms / 1000).toFixed(2) + '초'));
  const phases = [
    ['post_started_ms', '요청 전송 시작'],
    ['headers_received_ms', '응답 헤더 도착'],
    ['response_received_ms', '응답 본문 수신 완료'],
    ['dom_ready_ms', '대화창에 결과 반영'],
  ];
  for (const [key, label] of phases) {
    if (Number.isFinite(observation[key]))
      details.append(el('p', label + ' · ' + (observation[key] / 1000).toFixed(3) + '초'));
  }
  if (observation.visibility_lost)
    details.append(el('p', '화면이 가려진 동안에도 대화창에 반영된 시각을 기록했습니다.'));
  details.append(el('p', '요청 ID · ' + observation.request_id));
  reply.append(details);
  reply._requestObservationDetails = details;
}
function storeRequestObservation(reply, observation) {
  reply._requestObservation = observation;
  requestObservationView(reply, observation);
}
function restoreRequestObservation(reply, item, chatId) {
  const observation = item.request_observation;
  if (
    !observation ||
    observation.contract !== 'SUBMIT_TO_REQUEST_STATUS_DOM_V1' ||
    observation.chat_id !== chatId ||
    observation.request_id !== item.request_id ||
    !Number.isFinite(observation.dom_ready_ms) ||
    observation.dom_ready_ms < 0
  )
    return;
  reply._requestObservation = session.copy(observation);
  requestObservationView(reply, observation);
}

document.getElementById('form').addEventListener('submit', async (event) => {
  const submittedAt = performance.now();
  event.preventDefault();
  const text = question.value.trim();
  if (!text || composing || session.active || conversationBusy || runtimeWaiting || savedDeliveryCheck) return;
  if (studentScopeNeedsReview) {
    document.getElementById('restore-notice').hidden = false;
    return;
  }
  const token = session.beginQuery();
  if (!token) return;
  let visibilityLost = document.visibilityState !== 'visible',
    finishFrames = null;
  const onVisibility = () => {
    if (document.visibilityState !== 'visible') {
      visibilityLost = true;
      if (finishFrames) finishFrames();
    }
  };
  document.addEventListener('visibilitychange', onVisibility);
  const userMessage = addMessage('user', text);
  question.value = '';
  question.style.height = 'auto';
  send.disabled = true;
  document.getElementById('request-status').textContent = '응답을 기다리고 있습니다…';
  const reply = addMessage('assistant', '질문을 확인하고 있습니다…');
  reply._pending = true;
  startWaiting(reply);
  showTurn(userMessage, reply);
  sbBump();
  pendingReply = reply;
  const controller = new AbortController();
  queryController = controller;
  const requestId = crypto.randomUUID();
  queryRequestId = requestId;
  queryPosted = false;
  updateQueryControls();
  reply.dataset.requestId = requestId;
  userMessage.dataset.requestId = requestId;
  const observation = {
    contract: 'SUBMIT_TO_REQUEST_STATUS_DOM_V1',
    request_id: requestId,
    chat_id: conversations.current?.id || null,
    submitted_at_utc: new Date().toISOString(),
    post_started_ms: null,
    headers_received_ms: null,
    response_received_ms: null,
    dom_ready_ms: null,
    outcome: null,
    http_status: null,
    visibility_lost: visibilityLost,
    physical_paint_confirmed: false,
    academic_success_implied: false,
    measurement_kind: 'APPLICATION_REQUEST',
  };
  const recordStatus = (outcome) => {
    if (observation.outcome) return;
    observation.outcome = outcome;
    observation.dom_ready_ms = performance.now() - submittedAt;
    observation.visibility_lost = visibilityLost || document.visibilityState !== 'visible';
    storeRequestObservation(reply, observation);
    if (outcome === 'USER_CANCELLED' || outcome === 'CLIENT_TIMEOUT') saveConversation().catch(() => {});
  };
  reply._recordRequestStop = recordStatus;
  let polling = false;
  const poll = setInterval(async () => {
    if (polling || queryController !== controller) return;
    polling = true;
    try {
      const response = await fetch('/api/request/' + requestId, { signal: controller.signal });
      if (response.ok && queryController === controller) {
        const progress = await response.json();
        observation.last_progress = progress;
        if (progress.stage === 'QUEUED') reply._queued = true;
        const stages = {
          INPUT: '질문 확인',
          S: '원문 범위 확인',
          P: '입력 해석',
          M: '의미 해석',
          FULL: '원문과 입력 대조',
          GRAPH_AND_RULES: '그래프 조회·규칙 계산',
          VERIFY: '결과 검증',
          SEMANTIC_QUERY: '질문 이해',
          ANSWER_COMPOSITION: '답 쓰기',
        };
        if (reply._pending) {
          if (progress.partial_text) showPartialAnswer(reply, progress.partial_text);
          else if (!reply._partial) updateWaiting(reply, progress);
        }
        document.getElementById('request-status').textContent =
          progress.stage === 'QUEUED'
            ? `다른 사용자의 질문에 답하는 중입니다 · 앞에 ${progress.queue_ahead}건 · 약 ${Math.ceil(progress.estimated_wait_seconds || 1)}초 뒤 답변을 시작합니다 (대기 ${progress.elapsed_seconds.toFixed(0)}초째)`
            : `${stages[progress.stage] || '처리 중'} · ${progress.elapsed_seconds.toFixed(1)}초 / ${progress.budget_seconds}초 · 모델 ${progress.model_call_count}회`;
      }
    } catch {
    } finally {
      polling = false;
    }
  }, 300);
  const clientDeadline = setTimeout(() => {
    if (queryController === controller) cancelPendingQuery('CLIENT_TIMEOUT');
  }, 155000);
  try {
    await saveConversation();
    if (!session.queryCurrent(token)) return;
    const postStartedMs = performance.now() - submittedAt;
    observation.post_started_ms = postStartedMs;
    observation.chat_id = conversations.current?.id || observation.chat_id;
    const binding = deliveryBinding(observation.chat_id, userMessage, reply);
    let responseOK,
      payload,
      recovered = false;
    queryPosted = true;
    try {
      const response = await fetch('/api/query', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        signal: controller.signal,
        body: JSON.stringify({
          request_id: requestId,
          ...(currentGraphSnapshot ? { expected_snapshot_id: currentGraphSnapshot } : {}),
          ...(conversations.current ? { chat_id: conversations.current.id } : {}),
          ...(token.state ? { student_state: token.state } : {}),
          ...(token.clarification ? { clarification_id: token.clarification.id } : {}),
          utterance: text,
          message_ids: { user: userMessage.dataset.messageId, assistant: reply.dataset.messageId },
          context: token.context,
          use_local_llm: true,
          ...(window.__curriculumId ? { curriculum_id: window.__curriculumId } : {}),
        }),
      });
      observation.headers_received_ms = performance.now() - submittedAt;
      observation.http_status = response.status;
      responseOK = response.ok;
      payload = await response.json();
    } catch (error) {
      if (error.name === 'AbortError' || controller.signal.aborted) throw error;
      clearInterval(poll);
      reply.querySelector('.answer').textContent = '연결이 끊겨 서버에 저장된 답을 확인하고 있습니다…';
      payload = await retrySavedAnswer(binding, () => !controller.signal.aborted && session.queryCurrent(token));
      if (!payload) throw error;
      responseOK = true;
      recovered = true;
    }
    const responseReceivedMs = performance.now() - submittedAt;
    if (!session.queryCurrent(token)) return;
    observation.response_received_ms = responseReceivedMs;
    reply._pending = false;
    reply._archive = {
      payload,
      student_state: session.copy(token.state),
      context: session.copy(token.context),
      question: text,
    };
    if (
      payload.error === 'REQUEST_BUSY' ||
      payload.error === 'REQUEST_CANCELLED' ||
      payload.error === 'REQUEST_BUDGET_EXCEEDED'
    )
      waitForQueryReady();
    if (!responseOK) {
      const missing = payload.detail === 'StudentState is required for personal credit and graduation decisions';
      reply.querySelector('.answer').textContent =
        payload.answer_text ||
        (missing
          ? '개인별 이수학점·졸업 요건은 학생 이수정보를 적용한 뒤 계산할 수 있습니다. 과목·일반 교육과정 기준은 성적표 없이도 질문할 수 있습니다.'
          : `입력 확인 필요: ${payload.detail || payload.error}`);
      recordStatus('HTTP_ERROR');
      session.finishQuery(token);
      return;
    }
    // 답마다 물었을 때의 입력과 받은 근거를 그대로 붙여 둔다.
    const snapshot = payload;
    formatAnswer(reply.querySelector('.answer'), snapshot.answer_text || '판정 결과가 없습니다.');
    understoodLine(reply, snapshot);
    judgeHint(reply, snapshot, token.state);
    if (contextCapacityNotice(reply, snapshot)) {
      recordStatus('CONTEXT_LENGTH_LIMIT');
      session.finishQuery(token);
      return;
    }
    session.acceptClarification(token, snapshot);
    if (snapshot.answer_contract === 'COMPACT_CATALOG_SERVICE_V1')
      semanticQuestionPending = !!snapshot.pending_input_questions?.length;
    if (snapshot.clarification) {
      clarificationCancelButton(reply, snapshot.clarification);
      question.placeholder = '위 확인 질문에 답해 주세요';
    } else if (semanticQuestionPending) question.placeholder = '위 확인 질문에 답해 주세요';
    else if (!session.clarification) question.placeholder = '질문을 입력하세요';
    reply.dataset.studentRevision = String(token.revision);
    reply.dataset.decisionId = snapshot.decision?.decision_id || '';
    reply.append(
      el(
        'p',
        `${snapshot.decision?.intent === 'WHAT_IF' ? '가상 이수 결과 · 실제 이수정보는 변경하지 않았습니다. · ' : ''}${token.state ? (token.state.contract === 'GRAD_STATE_V1' ? '이 대화에 넣은 이수 내역을 참고한 답' : '답변 당시 학생 상태 ' + (token.state.student_state_id || 'ID 미확인')) : ''}${snapshot.authority?.ruleset ? ' · RuleSet v' + snapshot.authority.ruleset.ruleset_version : ''}`,
        'reply-context',
      ),
    );
    const technicalFailure =
      !!snapshot.failure_code ||
      snapshot.model_failure_fallback === true ||
      !!(snapshot.request_metrics?.status && snapshot.request_metrics.status !== 'COMPLETED');
    const timing =
      !recovered && !technicalFailure && snapshot.answer_text && snapshot.request_metrics?.status === 'COMPLETED'
        ? {
            contract: 'SUBMIT_TO_ANSWER_V2',
            post_started_ms: postStartedMs,
            response_received_ms: responseReceivedMs,
            first_text_ms: reply._firstTextAt ? reply._firstTextAt - submittedAt : null,
            queued: !!reply._queued,
            dom_ready_ms: null,
            total_ms: null,
            visibility_lost: visibilityLost,
          }
        : null;
    const timingLabel = answerTimingView(reply, snapshot, timing);
    if (token.clarification)
      confirmedConditions.push({
        question: session.copy(token.clarification),
        user_message_id: userMessage.dataset.messageId,
        answer_text: text,
        status: snapshot.clarification_resolution
          ? snapshot.clarification
            ? 'FURTHER_QUESTION_PENDING'
            : snapshot.clarification_resolution.status === 'ANSWERED'
              ? 'MEANING_REVIEWED'
              : 'REPLY_NOT_CONFIRMED'
          : snapshot.decision
            ? 'EXECUTED_AFTER_REVIEW'
            : 'REPLY_RECORDED_NOT_CONFIRMED',
        decision_id: snapshot.decision?.decision_id || null,
      });
    detailView(reply, snapshot);
    recordStatus(
      technicalFailure
        ? 'MODEL_TECH_FAILURE'
        : snapshot.request_metrics?.status === 'COMPLETED'
          ? 'COMPLETED'
          : 'STATUS_RETURNED',
    );
    if (timing) {
      timing.dom_ready_ms = performance.now() - submittedAt;
      reply._archive.browser_timing = timing;
      timingLabel.textContent = answerTimingText(snapshot, timing);
    }
    if (technicalFailure) {
      session.finishQuery(token);
      return;
    }
    await new Promise((resolve) => {
      finishFrames = resolve;
      if (visibilityLost) {
        resolve();
        return;
      }
      requestAnimationFrame(() => requestAnimationFrame(resolve));
    });
    finishFrames = null;
    if (!session.queryCurrent(token) || queryController !== controller) return;
    if (timing) {
      timing.visibility_lost = visibilityLost || document.visibilityState !== 'visible';
      if (!timing.visibility_lost) timing.total_ms = performance.now() - submittedAt;
      timingLabel.textContent = answerTimingText(snapshot, timing);
    }
    session.finishQuery(token, snapshot.interpretation?.context);
  } catch (error) {
    if (session.queryCurrent(token)) {
      reply._deliveryUncertain = queryPosted && error.name !== 'AbortError';
      if (queryPosted) waitForQueryReady();
      reply.querySelector('.answer').textContent =
        error.name === 'AbortError'
          ? '요청을 취소했습니다.'
          : reply._deliveryUncertain
            ? '연결이 끊겨 응답을 받지 못했습니다. 연결이 복구되면 서버에 저장된 답을 확인합니다.'
            : '질문을 전송하기 전에 연결이 끊겼습니다.';
      recordStatus(error.name === 'AbortError' ? 'USER_CANCELLED' : 'NETWORK_ERROR');
      session.finishQuery(token);
    }
  } finally {
    document.removeEventListener('visibilitychange', onVisibility);
    clearInterval(poll);
    clearTimeout(clientDeadline);
    if (queryController === controller) {
      reply._pending = false;
      queryController = null;
      queryRequestId = null;
      queryPosted = false;
      pendingReply = null;
      updateQueryControls();
      if (!reply._deliveryUncertain) saveConversation().catch(() => {});
    }
  }
});
scheduleConversationSave();
question.addEventListener('input', scheduleConversationSave);
initializeConversations();
