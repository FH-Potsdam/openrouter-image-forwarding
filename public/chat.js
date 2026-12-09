'use strict';

// ─── Config & key guard ─────────────────────────────────────────────────────

const BASE_PATH = CONFIG.BASE_PATH;
const API_KEY   = new URLSearchParams(location.search).get('key') ?? '';

if (!API_KEY) {
  document.body.innerHTML = `
    <div class="no-key-state">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
        <circle cx="12" cy="12" r="10"/><path d="M12 8v4m0 4h.01"/>
      </svg>
      <h2>${I18n.t('chat_no_key_title')}</h2>
      <p>
        ${I18n.t('chat_no_key_body')}<br>
        <code>?key=sk-or-…</code>
      </p>
    </div>`;
  throw new Error('No API key — halting init.');
}

function apiHeaders() {
  return { 'Content-Type': 'application/json', 'x-api-key': API_KEY };
}

// ─── DOM refs ───────────────────────────────────────────────────────────────

const modelSelect  = document.getElementById('chat-model');
const messagesEl   = document.getElementById('messages');
const chatInput    = document.getElementById('chat-input');
const sendBtn      = document.getElementById('btn-send');
const newConvBtn   = document.getElementById('btn-new-conversation');
const resetBtn     = document.getElementById('btn-reset');
const newChatBtn   = document.getElementById('btn-new-chat');
const chatListEl   = document.getElementById('chat-list');
const chatHeadingEl = document.getElementById('chat-heading');
const downloadBtn  = document.getElementById('btn-download');
const exportSettingsBtn  = document.getElementById('btn-export-settings');
const importSettingsBtn  = document.getElementById('btn-import-settings');
const importSettingsFile = document.getElementById('import-settings-file');
const speechBtn      = document.getElementById('btn-speech');
const speechSettings = document.getElementById('speech-settings');
const speechVoiceSelect = document.getElementById('chat-speech-voice');
const speechRateInput   = document.getElementById('chat-speech-rate');
const speechRateVal     = document.getElementById('chat-speech-rate-val');
const speechPitchInput  = document.getElementById('chat-speech-pitch');
const speechPitchVal    = document.getElementById('chat-speech-pitch-val');

// ─── Model loading ──────────────────────────────────────────────────────────

const FALLBACK_MODELS = [
  { id: 'openai/gpt-4o',                    name: 'GPT-4o' },
  { id: 'openai/gpt-4o-mini',               name: 'GPT-4o mini' },
  { id: 'anthropic/claude-opus-4',           name: 'Claude Opus 4' },
  { id: 'anthropic/claude-sonnet-4-5',       name: 'Claude Sonnet 4.5' },
  { id: 'google/gemini-2.0-flash-001',       name: 'Gemini 2.0 Flash' },
  { id: 'meta-llama/llama-3.3-70b-instruct', name: 'Llama 3.3 70B' },
  { id: 'mistralai/mistral-large',           name: 'Mistral Large' },
];

// `preferred` may be a single id or a list tried in order (first match wins).
function fillSelect(el, models, preferred) {
  const groups = {};
  for (const m of models) {
    const provider = m.id.split('/')[0];
    (groups[provider] ??= []).push(m);
  }
  el.innerHTML = '';
  for (const provider of Object.keys(groups).sort()) {
    const og = document.createElement('optgroup');
    og.label = provider;
    for (const m of groups[provider].sort((a, b) =>
        (a.name ?? a.id).localeCompare(b.name ?? b.id))) {
      const opt = document.createElement('option');
      opt.value = m.id;
      opt.textContent = m.name ?? m.id;
      og.appendChild(opt);
    }
    el.appendChild(og);
  }
  for (const id of [].concat(preferred)) {
    const hit = [...el.options].find(o => o.value === id);
    if (hit) { hit.selected = true; break; }
  }
  el.disabled = false;
}

fillSelect(modelSelect, FALLBACK_MODELS, 'openai/gpt-4o');

(async () => {
  try {
    const res = await fetch(`${BASE_PATH}/api/models`, { headers: apiHeaders() });
    if (!res.ok) return;
    const data = await res.json();
    const textModels = (data?.data ?? []).filter(m =>
      m.architecture?.output_modalities?.includes('text') &&
      !m.architecture?.output_modalities?.includes('image')
    );
    // Keep a model the user already picked from the fallback list.
    if (textModels.length) fillSelect(modelSelect, textModels, [modelSelect.value, 'openai/gpt-4o']);
  } catch {
    // keep fallback list
  }
})();

// ─── Range slider live readouts ──────────────────────────────────────────────

for (const [id, valId] of [
  ['chat-temperature', 'chat-temperature-val'],
  ['chat-top-p',       'chat-top-p-val'],
  ['chat-freq-penalty','chat-freq-penalty-val'],
  ['chat-pres-penalty','chat-pres-penalty-val'],
]) {
  const slider = document.getElementById(id);
  const valEl  = document.getElementById(valId);
  slider.addEventListener('input', () => {
    valEl.textContent = parseFloat(slider.value).toFixed(2);
  });
}

// ─── Chat storage ────────────────────────────────────────────────────────────

const STORAGE_KEY = 'chatai_chats';

function genId() {
  return Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
}

function makeChat() {
  return { id: genId(), title: I18n.t('chat_new_chat'), history: [], createdAt: Date.now() };
}

function loadChatsFromStorage() {
  try { return JSON.parse(localStorage.getItem(STORAGE_KEY)) ?? []; } catch { return []; }
}

function saveChatsToStorage() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(chats));
}

let chats         = loadChatsFromStorage();
let currentChatId = null;
let history       = [];
let streaming     = false;

// ─── Sidebar + heading rendering ─────────────────────────────────────────────

const EDIT_ICON = `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round">
  <path d="M11 2.5l2.5 2.5L5.5 13H3v-2.5z"/><path d="M9.5 4l2.5 2.5"/>
</svg>`;

function makeEditButton(className, onClick) {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = className;
  btn.title = I18n.t('chat_rename_chat');
  btn.setAttribute('aria-label', I18n.t('chat_rename_chat'));
  btn.innerHTML = EDIT_ICON;
  btn.addEventListener('click', e => { e.stopPropagation(); onClick(); });
  return btn;
}

// Re-renders both the sidebar list and the heading above the settings, so a
// title change anywhere shows up everywhere.
function renderSidebar() {
  chatListEl.innerHTML = '';
  const sorted = [...chats].sort((a, b) => b.createdAt - a.createdAt);
  for (const chat of sorted) {
    const item = document.createElement('div');
    item.className = 'chat-item' + (chat.id === currentChatId ? ' active' : '');
    item.setAttribute('role', 'button');
    item.tabIndex = 0;

    const title = document.createElement('span');
    title.className = 'chat-item-title';
    title.textContent = chat.title;

    const edit = makeEditButton('chat-item-edit', () => beginRename(item, title, edit, chat, 'chat-item-input'));

    item.appendChild(title);
    item.appendChild(edit);
    item.addEventListener('click', () => switchToChat(chat.id));
    item.addEventListener('keydown', e => {
      if (e.target !== item) return;
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); switchToChat(chat.id); }
    });
    chatListEl.appendChild(item);
  }
  renderChatHeading();
}

function renderChatHeading() {
  chatHeadingEl.innerHTML = '';
  chatHeadingEl.classList.remove('editing');
  const chat = chats.find(c => c.id === currentChatId);
  if (!chat) return;

  const title = document.createElement('h1');
  title.className = 'chat-heading-title';
  title.id = 'chat-title';
  title.textContent = chat.title;

  const edit = makeEditButton('chat-heading-edit', () => beginRename(chatHeadingEl, title, edit, chat, 'chat-heading-input'));
  edit.id = 'btn-rename-chat';
  title.title = I18n.t('chat_rename_chat');
  title.addEventListener('click', () => beginRename(chatHeadingEl, title, edit, chat, 'chat-heading-input'));

  chatHeadingEl.appendChild(title);
  chatHeadingEl.appendChild(edit);
}

// Swaps titleEl for a text field. Enter/blur saves, Escape cancels, an empty
// name keeps the old one; either way the list and heading are re-rendered.
function beginRename(container, titleEl, editBtn, chat, inputClass) {
  const input = document.createElement('input');
  input.type = 'text';
  input.className = inputClass;
  input.value = chat.title;
  input.setAttribute('aria-label', I18n.t('chat_rename_chat'));
  titleEl.replaceWith(input);
  editBtn.hidden = true;
  container.classList.add('editing');

  let done = false;
  const finish = save => {
    if (done) return;
    done = true;
    const value = input.value.trim();
    if (save && value) {
      chat.title = value;
      saveChatsToStorage();
    }
    renderSidebar();
  };

  input.addEventListener('click', e => e.stopPropagation());
  input.addEventListener('keydown', e => {
    e.stopPropagation();
    if (e.key === 'Enter')  { e.preventDefault(); finish(true); }
    if (e.key === 'Escape') { e.preventDefault(); finish(false); }
  });
  input.addEventListener('blur', () => finish(true));
  input.focus();
  input.select();
}

// ─── Chat management ─────────────────────────────────────────────────────────

function flushCurrentHistory() {
  const chat = chats.find(c => c.id === currentChatId);
  if (chat) chat.history = [...history];
}

function renderHistoryIntoMessages(chatHistory) {
  downloadBtn.disabled = chatHistory.length === 0;
  messagesEl.innerHTML = '';
  if (chatHistory.length === 0) {
    messagesEl.innerHTML = `<div class="empty-state">${I18n.t('chat_empty_state')}</div>`;
    return;
  }
  for (const msg of chatHistory) {
    const wrap   = document.createElement('div');
    const bubble = document.createElement('div');
    wrap.className   = `message ${msg.role}`;
    bubble.className = 'message-bubble';
    if (msg.role === 'user') {
      bubble.textContent = msg.content;
    } else {
      bubble.innerHTML = renderMarkdown(msg.content);
    }
    wrap.appendChild(bubble);
    messagesEl.appendChild(wrap);
  }
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function switchToChat(id) {
  if (id === currentChatId) return;
  stopSpeaking();
  flushCurrentHistory();
  saveChatsToStorage();
  const chat = chats.find(c => c.id === id);
  if (!chat) return;
  currentChatId = chat.id;
  history = [...chat.history];
  renderHistoryIntoMessages(chat.history);
  renderSidebar();
  chatInput.focus();
}

function startNewChat() {
  stopSpeaking();
  flushCurrentHistory();
  const chat = makeChat();
  chats.unshift(chat);
  saveChatsToStorage();
  currentChatId = chat.id;
  history = [];
  renderHistoryIntoMessages([]);
  renderSidebar();
  chatInput.focus();
}

// ─── Speech output (Web Speech API) ──────────────────────────────────────────

const SPEECH_STORAGE_KEY = 'chatai_speech_enabled';
const SPEECH_VOICE_KEY   = 'chatai_speech_voice';
const SPEECH_RATE_KEY    = 'chatai_speech_rate';
const SPEECH_PITCH_KEY   = 'chatai_speech_pitch';
const speechSupported = 'speechSynthesis' in window;
let speechEnabled = speechSupported && localStorage.getItem(SPEECH_STORAGE_KEY) === 'true';

function updateSpeechBtn() {
  speechBtn.classList.toggle('active', speechEnabled);
  speechBtn.setAttribute('aria-pressed', String(speechEnabled));
}

function stopSpeaking() {
  if (speechSupported) window.speechSynthesis.cancel();
}

// Picks a sensible default: a voice matching the UI language, preferring
// ones whose name suggests a higher-quality engine (OS-provided, not ours).
function pickDefaultVoice(voices) {
  const lang = I18n.LANG.toLowerCase();
  const matchesLang = v => v.lang.toLowerCase().startsWith(lang);
  return voices.find(v => matchesLang(v) && /enhanced|premium|natural/i.test(v.name))
      ?? voices.find(matchesLang)
      ?? null;
}

function populateVoiceSelect() {
  if (!speechSupported) return;
  const voices = window.speechSynthesis.getVoices();
  if (!voices.length) return;

  const stored = localStorage.getItem(SPEECH_VOICE_KEY) ?? '';
  speechVoiceSelect.innerHTML = '';

  const defaultOpt = document.createElement('option');
  defaultOpt.value = '';
  defaultOpt.textContent = I18n.t('chat_speech_voice_default');
  speechVoiceSelect.appendChild(defaultOpt);

  for (const v of [...voices].sort((a, b) => a.name.localeCompare(b.name))) {
    const opt = document.createElement('option');
    opt.value = v.name;
    opt.textContent = `${v.name} (${v.lang})`;
    speechVoiceSelect.appendChild(opt);
  }

  if (stored && [...speechVoiceSelect.options].some(o => o.value === stored)) {
    speechVoiceSelect.value = stored;
  } else {
    const preferred = pickDefaultVoice(voices);
    if (preferred) speechVoiceSelect.value = preferred.name;
  }
}

function getSelectedVoice() {
  if (!speechSupported) return null;
  const name = speechVoiceSelect.value;
  if (!name) return null;
  return window.speechSynthesis.getVoices().find(v => v.name === name) ?? null;
}

function speak(text) {
  if (!speechEnabled) return;
  const plain = new DOMParser().parseFromString(renderMarkdown(text), 'text/html')
    .body.textContent.trim();
  if (!plain) return;
  stopSpeaking();
  const utterance = new SpeechSynthesisUtterance(plain);
  const voice = getSelectedVoice();
  if (voice) {
    utterance.voice = voice;
    utterance.lang  = voice.lang;
  } else {
    utterance.lang = I18n.LANG;
  }
  utterance.rate  = parseFloat(speechRateInput.value)  || 1;
  utterance.pitch = parseFloat(speechPitchInput.value) || 1;
  window.speechSynthesis.speak(utterance);
}

if (!speechSupported) {
  speechBtn.hidden = true;
  speechSettings.hidden = true;
} else {
  updateSpeechBtn();
  speechBtn.addEventListener('click', () => {
    speechEnabled = !speechEnabled;
    localStorage.setItem(SPEECH_STORAGE_KEY, String(speechEnabled));
    updateSpeechBtn();
    if (!speechEnabled) stopSpeaking();
  });

  const storedRate  = parseFloat(localStorage.getItem(SPEECH_RATE_KEY));
  const storedPitch = parseFloat(localStorage.getItem(SPEECH_PITCH_KEY));
  if (!Number.isNaN(storedRate))  speechRateInput.value  = storedRate;
  if (!Number.isNaN(storedPitch)) speechPitchInput.value = storedPitch;
  speechRateVal.textContent  = parseFloat(speechRateInput.value).toFixed(2);
  speechPitchVal.textContent = parseFloat(speechPitchInput.value).toFixed(2);

  speechRateInput.addEventListener('input', () => {
    speechRateVal.textContent = parseFloat(speechRateInput.value).toFixed(2);
    localStorage.setItem(SPEECH_RATE_KEY, speechRateInput.value);
  });
  speechPitchInput.addEventListener('input', () => {
    speechPitchVal.textContent = parseFloat(speechPitchInput.value).toFixed(2);
    localStorage.setItem(SPEECH_PITCH_KEY, speechPitchInput.value);
  });
  speechVoiceSelect.addEventListener('change', () => {
    localStorage.setItem(SPEECH_VOICE_KEY, speechVoiceSelect.value);
  });

  populateVoiceSelect();
  window.speechSynthesis.addEventListener('voiceschanged', populateVoiceSelect);
}

// ─── Init ────────────────────────────────────────────────────────────────────

{
  const sorted = [...chats].sort((a, b) => b.createdAt - a.createdAt);
  if (sorted.length > 0) {
    const first = sorted[0];
    currentChatId = first.id;
    history = [...first.history];
    renderHistoryIntoMessages(first.history);
    renderSidebar();
  } else {
    startNewChat();
  }
}

// ─── Markdown rendering ──────────────────────────────────────────────────────

marked.use({ breaks: true, gfm: true });

function renderMarkdown(text) {
  return DOMPurify.sanitize(marked.parse(text));
}

// ─── Message rendering ───────────────────────────────────────────────────────

function scrollBottom() {
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function clearEmptyState() {
  messagesEl.querySelector('.empty-state')?.remove();
}

function createBubble(role) {
  clearEmptyState();
  const wrap   = document.createElement('div');
  const bubble = document.createElement('div');
  wrap.className   = `message ${role}`;
  bubble.className = 'message-bubble';
  wrap.appendChild(bubble);
  messagesEl.appendChild(wrap);
  scrollBottom();
  return bubble;
}

function showTyping() {
  clearEmptyState();
  const wrap = document.createElement('div');
  wrap.id = 'typing-indicator';
  wrap.className = 'message assistant';
  wrap.innerHTML = '<div class="message-bubble">'
    + '<div class="typing-dots"><span></span><span></span><span></span></div>'
    + '</div>';
  messagesEl.appendChild(wrap);
  scrollBottom();
}

function removeTyping() {
  document.getElementById('typing-indicator')?.remove();
}

function showChatError(msg) {
  const wrap   = document.createElement('div');
  const bubble = document.createElement('div');
  wrap.className   = 'message error';
  bubble.className = 'message-bubble';
  bubble.textContent = msg;
  wrap.appendChild(bubble);
  messagesEl.appendChild(wrap);
  scrollBottom();
}

// ─── System prompt composition ───────────────────────────────────────────────

function buildSystemPrompt() {
  const role     = document.getElementById('chat-system-role').value.trim();
  const tonality = document.getElementById('chat-system-tonality').value.trim();
  const task     = document.getElementById('chat-system-task').value.trim();

  const sections = [];
  if (role)     sections.push(`# Role\n${role}`);
  if (tonality) sections.push(`# Tonality\n${tonality}`);
  if (task)     sections.push(`# Task\n${task}`);

  return sections.join('\n\n');
}

// ─── Settings export / import ────────────────────────────────────────────────

function buildSettingsExport() {
  const maxTokens = document.getElementById('chat-max-tokens').value.trim();
  const topK      = document.getElementById('chat-top-k').value.trim();
  const seed      = document.getElementById('chat-seed').value.trim();

  return {
    name:     document.getElementById('chat-system-name').value.trim(),
    role:     document.getElementById('chat-system-role').value.trim(),
    tonality: document.getElementById('chat-system-tonality').value.trim(),
    task:     document.getElementById('chat-system-task').value.trim(),
    model:              modelSelect.value,
    temperature:        parseFloat(document.getElementById('chat-temperature').value),
    top_p:              parseFloat(document.getElementById('chat-top-p').value),
    frequency_penalty:  parseFloat(document.getElementById('chat-freq-penalty').value),
    presence_penalty:   parseFloat(document.getElementById('chat-pres-penalty').value),
    max_tokens:         maxTokens ? parseInt(maxTokens, 10) : null,
    top_k:              topK ? parseInt(topK, 10) : null,
    seed:               seed ? parseInt(seed, 10) : null,
  };
}

function applySettingsImport(data) {
  document.getElementById('chat-system-name').value     = data.name ?? '';
  document.getElementById('chat-system-role').value     = data.role ?? '';
  document.getElementById('chat-system-tonality').value = data.tonality ?? '';
  document.getElementById('chat-system-task').value     = data.task ?? '';

  if (data.model) {
    let opt = [...modelSelect.options].find(o => o.value === data.model);
    if (!opt) {
      opt = document.createElement('option');
      opt.value       = data.model;
      opt.textContent = data.model;
      modelSelect.appendChild(opt);
    }
    modelSelect.value = data.model;
  }

  const sliders = [
    ['chat-temperature',  'chat-temperature-val',  data.temperature,       1],
    ['chat-top-p',        'chat-top-p-val',        data.top_p,             1],
    ['chat-freq-penalty', 'chat-freq-penalty-val', data.frequency_penalty, 0],
    ['chat-pres-penalty', 'chat-pres-penalty-val', data.presence_penalty,  0],
  ];
  for (const [id, valId, value, fallback] of sliders) {
    const v = (typeof value === 'number' && !Number.isNaN(value)) ? value : fallback;
    document.getElementById(id).value          = v;
    document.getElementById(valId).textContent = v.toFixed(2);
  }

  document.getElementById('chat-max-tokens').value = data.max_tokens ?? '';
  document.getElementById('chat-top-k').value      = data.top_k ?? '';
  document.getElementById('chat-seed').value       = data.seed ?? '';
}

// ─── Build request body ──────────────────────────────────────────────────────

function buildRequestBody(userContent) {
  const systemPrompt = buildSystemPrompt();
  const messages     = [];
  if (systemPrompt) messages.push({ role: 'system', content: systemPrompt });
  messages.push(...history);
  messages.push({ role: 'user', content: userContent });

  const body = {
    model:             modelSelect.value,
    messages,
    stream:            true,
    temperature:       parseFloat(document.getElementById('chat-temperature').value),
    top_p:             parseFloat(document.getElementById('chat-top-p').value),
    frequency_penalty: parseFloat(document.getElementById('chat-freq-penalty').value),
    presence_penalty:  parseFloat(document.getElementById('chat-pres-penalty').value),
  };

  const maxTokens = document.getElementById('chat-max-tokens').value.trim();
  const topK      = document.getElementById('chat-top-k').value.trim();
  const seed      = document.getElementById('chat-seed').value.trim();

  if (maxTokens) body.max_tokens = parseInt(maxTokens, 10);
  if (topK)      body.top_k      = parseInt(topK, 10);
  if (seed)      body.seed       = parseInt(seed, 10);

  return body;
}

// ─── SSE helpers ─────────────────────────────────────────────────────────────

function extractError(status, body) {
  const msg = body?.error?.message
    ?? (typeof body?.error === 'string' ? body.error : null)
    ?? body?.message
    ?? null;
  if (status === 401) return I18n.t('chat_err_401');
  if (status === 402) return I18n.t('chat_err_402');
  if (status === 429) return I18n.t('chat_err_429');
  return msg ?? `${I18n.t('err_unexpected_prefix')}${status}).`;
}

async function consumeSSE(response, onChunk) {
  const reader  = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split('\n');
    buffer = lines.pop();
    for (const line of lines) {
      if (!line.startsWith('data: ')) continue;
      const payload = line.slice(6).trim();
      if (payload === '[DONE]') return;
      let parsed;
      try { parsed = JSON.parse(payload); } catch { continue; }
      if (parsed.error) throw new Error(extractError(parsed.error.code ?? 0, parsed));
      const delta = parsed.choices?.[0]?.delta?.content;
      if (delta) onChunk(delta);
    }
  }
}

// ─── Send ─────────────────────────────────────────────────────────────────────

async function sendMessage() {
  const content = chatInput.value.trim();
  if (!content || streaming) return;

  streaming        = true;
  sendBtn.disabled = true;

  chatInput.value        = '';
  chatInput.style.height = 'auto';

  // Auto-title the chat from its first user message
  if (history.length === 0) {
    const chat = chats.find(c => c.id === currentChatId);
    if (chat && chat.title === I18n.t('chat_new_chat')) {
      chat.title = content.length > 30 ? content.slice(0, 30) + '…' : content;
      renderSidebar();
    }
  }

  createBubble('user').textContent = content;
  showTyping();

  try {
    const res = await fetch(`${BASE_PATH}/api/chat`, {
      method:  'POST',
      headers: apiHeaders(),
      body:    JSON.stringify(buildRequestBody(content)),
    });

    removeTyping();

    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(extractError(res.status, data));
    }

    const bubble = createBubble('assistant');
    let assistantContent = '';

    await consumeSSE(res, chunk => {
      assistantContent += chunk;
      bubble.innerHTML = renderMarkdown(assistantContent);
      scrollBottom();
    });

    history.push({ role: 'user',      content });
    history.push({ role: 'assistant', content: assistantContent });
    downloadBtn.disabled = false;
    speak(assistantContent);

    const chat = chats.find(c => c.id === currentChatId);
    if (chat) { chat.history = [...history]; saveChatsToStorage(); }

  } catch (err) {
    removeTyping();
    showChatError(err.message);
  } finally {
    streaming        = false;
    sendBtn.disabled = false;
    chatInput.focus();
  }
}

// ─── Event listeners ──────────────────────────────────────────────────────────

newChatBtn.addEventListener('click', startNewChat);
sendBtn.addEventListener('click', sendMessage);

chatInput.addEventListener('keydown', e => {
  if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
    e.preventDefault();
    sendMessage();
  }
});

chatInput.addEventListener('input', function () {
  this.style.height = 'auto';
  this.style.height = Math.min(this.scrollHeight, 160) + 'px';
});

newConvBtn.addEventListener('click', startNewChat);

// ─── Reset (delete all chats) ─────────────────────────────────────────────────

function resetAllChats() {
  stopSpeaking();
  chats = [];
  currentChatId = null;
  history = [];
  startNewChat();
}

function openResetModal() {
  const overlay = document.createElement('div');
  overlay.className = 'modal-overlay';
  overlay.innerHTML = `
    <div class="privacy-modal" role="dialog" aria-modal="true" aria-labelledby="reset-title">
      <div class="privacy-modal-icon">
        <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round">
          <path d="M2.5 4h11M6 4V2.5h4V4M4 4l.7 9.5h6.6L12 4M6.75 6.5v4.5M9.25 6.5v4.5"/>
        </svg>
      </div>
      <h2 id="reset-title">${I18n.t('chat_reset_title')}</h2>
      <p>${I18n.t('chat_reset_body')}</p>
      <div class="modal-highlight">
        <p>${I18n.t('chat_reset_export_hint')}</p>
        <button type="button" class="btn-secondary btn-block" id="reset-download-all">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8">
            <path d="M10 3v10m0 0l-4-4m4 4l4-4M4 16h12" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
          <span>${I18n.t('chat_reset_download_all')}</span>
        </button>
      </div>
      <div class="modal-btn-row">
        <button type="button" class="btn-secondary" id="reset-cancel">${I18n.t('chat_reset_cancel')}</button>
        <button type="button" class="btn-primary" id="reset-confirm">${I18n.t('chat_reset_confirm')}</button>
      </div>
    </div>
  `;
  const close = () => {
    overlay.remove();
    document.removeEventListener('keydown', onKey);
    resetBtn.focus();
  };
  const onKey = e => { if (e.key === 'Escape') close(); };
  overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
  document.addEventListener('keydown', onKey);
  document.body.appendChild(overlay);
  overlay.querySelector('#reset-cancel').addEventListener('click', close);
  const downloadAllBtn = overlay.querySelector('#reset-download-all');
  flushCurrentHistory();
  downloadAllBtn.disabled = !chats.some(c => c.history.length > 0);
  downloadAllBtn.addEventListener('click', downloadAllChatsText);
  overlay.querySelector('#reset-confirm').addEventListener('click', () => {
    close();
    resetAllChats();
  });
  overlay.querySelector('#reset-cancel').focus();
}

resetBtn.addEventListener('click', openResetModal);

// ─── Conversation export (text / JSON) ────────────────────────────────────────

function currentSettings() {
  const maxTokens = document.getElementById('chat-max-tokens').value.trim();
  const topK      = document.getElementById('chat-top-k').value.trim();
  const seed      = document.getElementById('chat-seed').value.trim();
  return {
    model:              modelSelect.value,
    systemPrompt:       buildSystemPrompt(),
    temperature:        parseFloat(document.getElementById('chat-temperature').value),
    top_p:              parseFloat(document.getElementById('chat-top-p').value),
    frequency_penalty:  parseFloat(document.getElementById('chat-freq-penalty').value),
    presence_penalty:   parseFloat(document.getElementById('chat-pres-penalty').value),
    max_tokens:         maxTokens ? parseInt(maxTokens, 10) : null,
    top_k:              topK ? parseInt(topK, 10) : null,
    seed:               seed ? parseInt(seed, 10) : null,
  };
}

function exportMessages(settings) {
  const messages = [];
  if (settings.systemPrompt) messages.push({ role: 'system', content: settings.systemPrompt });
  messages.push(...history);
  return messages;
}

function buildTextExport(chat = chats.find(c => c.id === currentChatId), chatHistory = history) {
  const settings = currentSettings();

  const lines = [];
  for (const msg of chatHistory) {
    lines.push(`${msg.role === 'user' ? 'Human' : 'AI'}: ${msg.content}`);
    lines.push('');
  }
  lines.push('---');
  lines.push('Metadata');
  lines.push(`Title: ${chat?.title ?? ''}`);
  lines.push(`Date: ${new Date().toISOString()}`);
  lines.push(`Model: ${settings.model}`);
  lines.push(`System prompt: ${settings.systemPrompt || '(none)'}`);
  lines.push(`Temperature: ${settings.temperature}`);
  lines.push(`Top P: ${settings.top_p}`);
  lines.push(`Frequency penalty: ${settings.frequency_penalty}`);
  lines.push(`Presence penalty: ${settings.presence_penalty}`);
  lines.push(`Max tokens: ${settings.max_tokens ?? '(model default)'}`);
  lines.push(`Top K: ${settings.top_k ?? '(disabled)'}`);
  lines.push(`Seed: ${settings.seed ?? '(random)'}`);
  return lines.join('\n');
}

function buildJsonExport() {
  const chat     = chats.find(c => c.id === currentChatId);
  const settings = currentSettings();
  return JSON.stringify({
    title:       chat?.title ?? '',
    created_at:  chat ? new Date(chat.createdAt).toISOString() : new Date().toISOString(),
    exported_at: new Date().toISOString(),
    model:       settings.model,
    system_prompt: settings.systemPrompt || null,
    parameters: {
      temperature:       settings.temperature,
      top_p:             settings.top_p,
      frequency_penalty: settings.frequency_penalty,
      presence_penalty:  settings.presence_penalty,
      max_tokens:        settings.max_tokens,
      top_k:             settings.top_k,
      seed:              settings.seed,
    },
    messages: exportMessages(settings),
  }, null, 2);
}

function slugify(str) {
  const s = (str ?? '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40);
  return s || 'chat';
}

async function shareOrDownload(filename, content, mimeType) {
  try {
    const file = new File([content], filename, { type: mimeType });
    if (navigator.canShare && navigator.canShare({ files: [file] })) {
      await navigator.share({ files: [file], title: filename });
      return;
    }
  } catch (err) {
    if (err?.name === 'AbortError') return;
  }
  const blob = new Blob([content], { type: mimeType });
  const url  = URL.createObjectURL(blob);
  const a    = document.createElement('a');
  a.href     = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function downloadChatText() {
  const chat = chats.find(c => c.id === currentChatId);
  shareOrDownload(`${slugify(chat?.title)}.txt`, buildTextExport(), 'text/plain');
}

// All chats with messages in one text file (sidebar order), separated by a
// line of 20 dashes.
function buildAllChatsTextExport() {
  flushCurrentHistory();
  return [...chats]
    .sort((a, b) => b.createdAt - a.createdAt)
    .filter(c => c.history.length > 0)
    .map(c => buildTextExport(c, c.history))
    .join('\n\n' + '-'.repeat(20) + '\n\n');
}

function downloadAllChatsText() {
  const date = new Date().toISOString().slice(0, 10);
  shareOrDownload(`all-chats-${date}.txt`, buildAllChatsTextExport(), 'text/plain');
}

// JSON export is not wired to the UI at the moment (the download button
// exports plain text directly), but is kept for future use.
function downloadChatJson() {
  const chat = chats.find(c => c.id === currentChatId);
  shareOrDownload(`${slugify(chat?.title)}.json`, buildJsonExport(), 'application/json');
}

downloadBtn.addEventListener('click', () => {
  if (downloadBtn.disabled) return;
  downloadChatText();
});

// ─── Settings export / import ────────────────────────────────────────────────

exportSettingsBtn.addEventListener('click', () => {
  const settings = buildSettingsExport();
  shareOrDownload(`${slugify(settings.name)}.json`, JSON.stringify(settings, null, 2), 'application/json');
});

importSettingsBtn.addEventListener('click', () => importSettingsFile.click());

importSettingsFile.addEventListener('change', async () => {
  const file = importSettingsFile.files[0];
  importSettingsFile.value = '';
  if (!file) return;
  try {
    const data = JSON.parse(await file.text());
    applySettingsImport(data);
  } catch {
    alert(I18n.t('chat_import_settings_error'));
  }
});

// ─── Info toggles ───────────────────────────────────────────────────────────
// Click toggles an inline info box between the label and the form control —
// works the same with touch and mouse, and needs no viewport positioning.

document.querySelectorAll('.info-icon').forEach(icon => {
  const info = icon.closest('.field-label-row').nextElementSibling;
  icon.addEventListener('click', () => {
    const open = icon.getAttribute('aria-expanded') === 'true';
    icon.setAttribute('aria-expanded', String(!open));
    info.hidden = open;
  });
});
