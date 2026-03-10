const API = '';

let selectedModel = 'qwen2.5:3b';
let isLoading = false;

// ── Init ──────────────────────────────────────────────────────────────────

document.addEventListener('DOMContentLoaded', () => {
  checkHealth();
  loadModels();
  loadDocuments();
  setupUploadZone();
  autoResizeTextarea();
  setInterval(checkHealth, 15000);
});

// ── Health Check ──────────────────────────────────────────────────────────

async function checkHealth() {
  const dot = document.getElementById('statusDot');
  const text = document.getElementById('statusText');
  dot.className = 'status-dot loading';
  text.textContent = 'Connecting…';

  try {
    const res = await fetch(`${API}/api/health`);
    const data = await res.json();

    if (data.neo4j) {
      dot.className = 'status-dot ok';
      const modelCount = data.ollama_models.length;
      text.textContent = `Neo4j OK · ${modelCount} model${modelCount !== 1 ? 's' : ''} ready`;
    } else {
      dot.className = 'status-dot err';
      text.textContent = 'Neo4j not connected';
    }
  } catch {
    dot.className = 'status-dot err';
    text.textContent = 'Backend offline';
  }
}

// ── Models ────────────────────────────────────────────────────────────────

async function loadModels() {
  try {
    const res = await fetch(`${API}/api/models`);
    const data = await res.json();
    renderModels(data.models);
  } catch {
    document.getElementById('modelSelector').innerHTML =
      '<div class="model-loading">Failed to load models</div>';
  }
}

function renderModels(models) {
  const container = document.getElementById('modelSelector');
  container.innerHTML = '';

  models.forEach(model => {
    const el = document.createElement('div');
    el.className = `model-option ${model.id === selectedModel ? 'active' : ''} ${!model.ready ? 'inactive' : ''}`;
    el.dataset.id = model.id;
    el.innerHTML = `
      <div class="model-dot"></div>
      <div class="model-name">${model.label}</div>
      <div class="model-status ${model.ready ? 'ready' : ''}">${model.ready ? 'ready' : 'pull first'}</div>
    `;

    if (model.ready) {
      el.addEventListener('click', () => selectModel(model.id));
    }

    container.appendChild(el);
  });

  updateActiveBadge();
}

function selectModel(modelId) {
  selectedModel = modelId;
  document.querySelectorAll('.model-option').forEach(el => {
    el.classList.toggle('active', el.dataset.id === modelId);
  });
  updateActiveBadge();
}

function updateActiveBadge() {
  const badge = document.getElementById('activeBadge');
  const labels = {
    'qwen2.5:3b': 'Qwen 2.5 · 3B',
    'gemma2:2b': 'Gemma 2 · 2B'
  };
  badge.textContent = labels[selectedModel] || selectedModel;
}

// ── Documents ─────────────────────────────────────────────────────────────

async function loadDocuments() {
  try {
    const res = await fetch(`${API}/api/documents`);
    const data = await res.json();
    renderDocuments(data.documents);
  } catch {
    console.error('Failed to load documents');
  }
}

function renderDocuments(docs) {
  const list = document.getElementById('documentsList');
  const count = document.getElementById('docCount');
  count.textContent = docs.length;

  if (docs.length === 0) {
    list.innerHTML = '<div class="empty-docs">No documents indexed</div>';
    return;
  }

  list.innerHTML = '';
  docs.forEach(doc => {
    const ext = doc.filename.split('.').pop().toUpperCase();
    const icons = { PDF: '📄', DOCX: '📝', TXT: '📃' };
    const icon = icons[ext] || '📁';

    const el = document.createElement('div');
    el.className = 'doc-item';
    el.innerHTML = `
      <div class="doc-icon">${icon}</div>
      <div class="doc-info">
        <div class="doc-name" title="${doc.filename}">${doc.filename}</div>
        <div class="doc-meta">${doc.chunks} chunks · Graph RAG</div>
      </div>
      <button class="doc-delete" onclick="deleteDocument('${doc.id}', '${doc.filename}')" title="Delete">×</button>
    `;
    list.appendChild(el);
  });
}

async function deleteDocument(docId, filename) {
  if (!confirm(`Delete "${filename}"?\nThis will remove it from the knowledge base.`)) return;

  try {
    const res = await fetch(`${API}/api/documents/${docId}`, { method: 'DELETE' });
    if (res.ok) {
      showUploadStatus(`Deleted "${filename}"`, 'success');
      loadDocuments();
    } else {
      showUploadStatus('Failed to delete document', 'error');
    }
  } catch {
    showUploadStatus('Network error', 'error');
  }
}

// ── Upload ────────────────────────────────────────────────────────────────

function setupUploadZone() {
  const zone = document.getElementById('uploadZone');
  const input = document.getElementById('fileInput');

  zone.addEventListener('dragover', e => {
    e.preventDefault();
    zone.classList.add('dragover');
  });

  zone.addEventListener('dragleave', () => zone.classList.remove('dragover'));

  zone.addEventListener('drop', e => {
    e.preventDefault();
    zone.classList.remove('dragover');
    uploadFiles(e.dataTransfer.files);
  });

  input.addEventListener('change', () => uploadFiles(input.files));
}

async function uploadFiles(files) {
  if (!files || files.length === 0) return;
  for (const file of files) {
    await uploadSingleFile(file);
  }
  loadDocuments();
}

async function uploadSingleFile(file) {
  showUploadStatus(`Uploading ${file.name}…`, 'loading');

  const formData = new FormData();
  formData.append('file', file);

  try {
    const res = await fetch(`${API}/api/upload`, {
      method: 'POST',
      body: formData
    });

    const data = await res.json();

    if (res.ok) {
      showUploadStatus(`✅ ${data.message}`, 'success');
    } else {
      showUploadStatus(`❌ ${data.detail || 'Upload failed'}`, 'error');
    }
  } catch {
    showUploadStatus('❌ Network error during upload', 'error');
  }
}

function showUploadStatus(msg, type) {
  const el = document.getElementById('uploadStatus');
  el.textContent = msg;
  el.className = `upload-status ${type}`;
  el.classList.remove('hidden');

  if (type !== 'loading') {
    setTimeout(() => el.classList.add('hidden'), 4000);
  }
}

// ── Chat ──────────────────────────────────────────────────────────────────

function handleKey(e) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
}

async function sendMessage() {
  if (isLoading) return;

  const input = document.getElementById('queryInput');
  const query = input.value.trim();
  if (!query) return;

  input.value = '';
  input.style.height = 'auto';
  isLoading = true;

  const sendBtn = document.getElementById('sendBtn');
  sendBtn.disabled = true;

  const welcome = document.querySelector('.welcome');
  if (welcome) welcome.style.display = 'none';

  appendMessage('user', query);
  const thinkingId = appendThinking();

  try {
    const res = await fetch(`${API}/api/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query, model: selectedModel })
    });

    const data = await res.json();
    removeThinking(thinkingId);

    if (res.ok) {
      appendAssistantMessage(data);
    } else {
      appendMessage('assistant', `❌ Error: ${data.detail || 'Something went wrong'}`);
    }
  } catch {
    removeThinking(thinkingId);
    appendMessage('assistant', '❌ Could not reach the backend. Is FastAPI running?');
  }

  isLoading = false;
  sendBtn.disabled = false;
  input.focus();
}

function appendMessage(role, text) {
  const messages = document.getElementById('messages');
  const el = document.createElement('div');
  el.className = `message ${role}`;
  el.innerHTML = `
    <div class="msg-label">${role === 'user' ? 'YOU' : 'ASSISTANT'}</div>
    <div class="msg-bubble">${escapeHtml(text)}</div>
  `;
  messages.appendChild(el);
  scrollToBottom();
  return el;
}

function appendAssistantMessage(data) {
  const messages = document.getElementById('messages');
  const el = document.createElement('div');
  el.className = 'message assistant';

  const sourcesHtml = data.sources && data.sources.length > 0
    ? `<div class="msg-sources">
        ${data.sources.map(s => `<span class="source-tag">📎 ${escapeHtml(s)}</span>`).join('')}
        <span class="model-tag">via ${escapeHtml(data.model_label || data.model)}</span>
       </div>`
    : `<div class="msg-sources"><span class="model-tag">via ${escapeHtml(data.model_label || data.model)}</span></div>`;

  el.innerHTML = `
    <div class="msg-label">ASSISTANT · ${data.chunks_used || 0} CHUNKS RETRIEVED</div>
    <div class="msg-bubble">${escapeHtml(data.answer)}</div>
    ${sourcesHtml}
  `;

  messages.appendChild(el);
  scrollToBottom();
}

function appendThinking() {
  const messages = document.getElementById('messages');
  const id = 'thinking-' + Date.now();
  const el = document.createElement('div');
  el.className = 'message assistant';
  el.id = id;
  el.innerHTML = `
    <div class="msg-label">ASSISTANT</div>
    <div class="thinking"><span></span><span></span><span></span></div>
  `;
  messages.appendChild(el);
  scrollToBottom();
  return id;
}

function removeThinking(id) {
  const el = document.getElementById(id);
  if (el) el.remove();
}

function scrollToBottom() {
  const messages = document.getElementById('messages');
  messages.scrollTop = messages.scrollHeight;
}

function escapeHtml(text) {
  if (!text) return '';
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/\n/g, '<br/>');
}

function autoResizeTextarea() {
  const textarea = document.getElementById('queryInput');
  textarea.addEventListener('input', () => {
    textarea.style.height = 'auto';
    textarea.style.height = Math.min(textarea.scrollHeight, 140) + 'px';
  });
}