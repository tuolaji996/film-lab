'use strict';
const $ = id => document.getElementById(id);
const editor = $('editor'), drop = $('drop'), file = $('file'), upload = $('upload');
const preview = $('preview'), confirmDialog = $('confirm');
const rows = new Map();
const priority = ['gl', 'vk', 'fast', 'vsr'];
let source, activeRequest, pendingDelete, refreshId = 0;
let server = {}, connected, appliedRefresh = 0, modes = [];
let uploadStep, uploadPercent, errorText;

function error(message = '') {
  errorText = message;
  $('error').hidden = !message;
  $('error').textContent = typeof message === 'function' ? message() : message;
}

function renderServer() {
  const connection = $('connection');
  connection.textContent = t(connected === undefined ? 'connecting' : connected ? 'online' : 'offline');
  connection.classList.toggle('online', !!connected);
  const free = connected ? server.free_gb.toLocaleString(language, {maximumFractionDigits: 1}) : '—';
  $('storage').textContent = t('free', free);
}

function setModes() {
  const previous = $('mode').value;
  modes = priority.filter(id => !Array.isArray(server.modes) || server.modes.includes(id));
  $('mode').replaceChildren(...['auto', ...modes].map(id => new Option(t(id), id)));
  $('mode').value = modes.includes(previous) ? previous : 'auto';
}

function currentMode() {
  return $('mode').value === 'auto' ? modes[0] : $('mode').value;
}

function updateFolder() {
  const value = $('folder').value.trim().normalize('NFC');
  const valid = /^[\p{L}\p{N} _-]{0,64}$/u.test(value) && new Blob([value]).size <= 255;
  $('folder').setCustomValidity(valid ? '' : t('invalidFolder'));
  const root = server.storage || t('defaultFolder');
  $('root').textContent = valid && value ? root.replace(/\/$/, '') + '/' + value : root;
  return value;
}

function updateSettings() {
  const mode = currentMode();
  const noFace = server.face_available === false;
  $('face').disabled = noFace || !!activeRequest;
  if (noFace) $('face').checked = false;
  $('noFace').hidden = !noFace;
  $('faceWarning').hidden = !$('face').checked;
  $('faceWarning').textContent = t('faceTip') + (server.face_ready === false ? ' ' + t('faceFirstUse') : '');
  $('submit').disabled = !!activeRequest || !mode || !connected;
  const scale = editor.elements.scale.value;
  $('summary').textContent = (mode ? t($('mode').value) : t('unavailable')) +
    ' · ' + (scale === '4x' ? '4×' : scale);
  const engine = mode === 'gl' || mode === 'vk' ? (server.gpu || 'GPU') : '';
  const tip = mode === 'vsr' ? t('vsrTip') : mode === 'vk' ? t('vkTip') : '';
  $('device').textContent = [$('mode').value === 'auto' && mode && t(mode), engine, tip].filter(Boolean).join(' · ');
  $('device').hidden = !$('device').textContent;
  $('trial').textContent = t($('length').value === '60' ? 'longTrial' : 'trial');
  const whole = editor.elements.range.value === '0';
  $('startRow').hidden = !source || whole;
  $('start').disabled = $('startRow').hidden || !!activeRequest;
  $('folderRow').hidden = !source;
  $('folder').disabled = !source || !!activeRequest;
  $('notice').hidden = !source || whole;
  $('notice').textContent = t('previewTip');
  updateFolder();
}

function renderSource() {
  $('filename').textContent = source?.name || t('drop');
  $('description').textContent = source ? (source instanceof File
    ? t('selected', (source.size / 1e6).toLocaleString(language, {maximumFractionDigits: 2}))
    : t('reuseSource')) : 'MP4 · MOV · MKV · AVI';
  $('choose').textContent = t(source ? 'replace' : 'choose');
}

function chooseSource(item) {
  if (activeRequest) return;
  source = item;
  file.value = '';
  drop.classList.toggle('selected', !!source);
  $('start').value = 0;
  $('folder').value = source?.folder || '';
  renderSource();
  updateSettings();
  error();
}

drop.onclick = () => { if (!activeRequest) file.click(); };
file.onclick = e => e.stopPropagation();
file.onchange = () => { if (file.files[0]) chooseSource(file.files[0]); };
window.ondragover = e => e.preventDefault();
window.ondrop = e => e.preventDefault();
drop.ondragover = () => drop.classList.add('dragging');
drop.ondragleave = e => { if (!drop.contains(e.relatedTarget)) drop.classList.remove('dragging'); };
drop.ondrop = e => {
  drop.classList.remove('dragging');
  const files = e.dataTransfer.files;
  if (files.length === 1) chooseSource(files[0]);
  else error(() => t('pickOne'));
};
$('folder').oninput = updateFolder;
$('length').onchange = () => { editor.elements.range.value = '5'; };
editor.onchange = updateSettings;
editor.addEventListener('invalid', e => {
  if ($('advanced').contains(e.target)) $('advanced').open = true;
}, true);

function busy(request) {
  activeRequest = request;
  for (const field of editor.elements) field.disabled = !!request;
  for (const row of rows.values()) row.querySelector('.reuse').disabled = !!request;
  drop.classList.toggle('busy', !!request);
  editor.classList.toggle('busy', !!request);
  upload.hidden = !request;
  updateSettings();
}

function showUpload(step, percent) {
  uploadStep = step;
  uploadPercent = percent;
  upload.querySelector('span').textContent = t(step, percent);
}

editor.onsubmit = event => {
  event.preventDefault();
  if (activeRequest || !connected || !currentMode()) return;
  if (!source) return file.click();
  const fresh = source instanceof File;
  if (fresh && source.size > server.upload_bytes) {
    return error(() => translateMessage('空間不足，需保留至少 2 GiB', 'failed'));
  }
  const params = new URLSearchParams({
    mode: currentMode(), face: $('face').checked,
    scale: editor.elements.scale.value, duration: editor.elements.range.value === '0' ? '0' : $('length').value,
    start: $('start').disabled ? 0 : $('start').value, folder: updateFolder()
  });
  if (fresh) params.set('name', source.name);
  const url = fresh ? '/api/jobs' : '/api/jobs/' + encodeURIComponent(source.id) + '/reuse';
  const request = new XMLHttpRequest();
  request.open('POST', url + '?' + params);
  request.responseType = 'json';
  request.setRequestHeader('Content-Type', 'application/octet-stream');
  const progress = upload.querySelector('progress');
  showUpload(fresh ? 'prepare' : 'creating');
  progress.removeAttribute('value');
  $('abort').hidden = !fresh;
  request.upload.onprogress = e => {
    if (e.lengthComputable && e.total) {
      progress.value = 100 * e.loaded / e.total;
      showUpload('uploading', Math.floor(progress.value));
    }
  };
  request.upload.onload = () => {
    showUpload('creating');
    $('abort').hidden = true;
  };
  request.onload = () => {
    busy(null);
    if (request.status < 200 || request.status >= 300) {
      return error(() => translateMessage(request.response?.detail, 'failed'));
    }
    chooseSource(null);
    refresh();
    $('jobs').scrollIntoView({block:'nearest'});
  };
  request.onerror = () => { busy(null); error(() => t('uploadFailed')); };
  request.onabort = () => busy(null);
  error();
  busy(request);
  request.send(fresh ? source : null);
};
$('abort').onclick = () => activeRequest?.abort();

function showPreview(job, path) {
  preview.querySelector('b').textContent = job.name;
  preview.querySelector('video').src = path + '/video';
  preview.showModal();
}
preview.querySelector('button').onclick = () => preview.close();
preview.onclose = () => {
  const video = preview.querySelector('video');
  video.pause();
  video.removeAttribute('src');
  video.load();
};
function removeJob(job) {
  pendingDelete = job;
  confirmDialog.querySelector('p').textContent = t('deletePrompt', job.name);
  confirmDialog.returnValue = '';
  confirmDialog.showModal();
}
confirmDialog.onclose = async () => {
  if (confirmDialog.returnValue !== 'delete') return;
  const id = pendingDelete.id;
  try {
    const response = await fetch('/api/jobs/' + encodeURIComponent(id), {method:'DELETE'});
    if (!response.ok) {
      const data = await response.json();
      return error(() => translateMessage(data.detail, 'deleteFailed'));
    }
    if (source?.id === id) chooseSource(null);
    refresh();
  } catch {
    error(() => t('deleteFailed'));
  }
};

function createRow(job) {
  const path = '/api/jobs/' + encodeURIComponent(job.id);
  const row = document.createElement('article');
  row.setAttribute('aria-label', job.name);
  row.innerHTML = '<div class="info"><b></b><p class="meta"></p><p class="state"></p><progress max="100" data-aria="progress"></progress></div>' +
    '<div class="actions"><button class="play" data-i18n="preview"></button><a download data-i18n="download"></a>' +
    '<button class="reuse" data-i18n="reuse"></button><button class="delete" data-i18n="remove"></button></div>';
  localize(row);
  row.querySelector('b').textContent = job.name;
  row.querySelector('.play').onclick = () => showPreview(job, path);
  row.querySelector('a').href = path + '/download';
  row.querySelector('.reuse').onclick = () => {
    chooseSource(job);
    editor.scrollIntoView({block:'center'});
  };
  row.querySelector('.delete').onclick = () => removeJob(job);
  return row;
}

function updateRow(row, job) {
  const done = job.status === 'done', running = job.status === 'running';
  const info = [
    job.mode === 'fast' ? t('fastName') : priority.includes(job.mode) ? t(job.mode) : t('auto'),
    job.face ? t('face') : '',
    job.scale === '4x' ? '4×' : job.scale,
    job.duration ? t('span', job.start, job.duration) : t('whole'),
    job.folder
  ];
  row.querySelector('.meta').textContent = info.filter(Boolean).join(' · ');
  const state = row.querySelector('.state, .failed');
  state.className = job.status === 'error' ? 'failed' : 'state';
  const details = [done ? t('done') : running && job.engine === job.detail
    ? t('running') : translateMessage(job.detail, job.status)];
  const fetching = running && /^face_download(?::\d+)?$/.test(job.detail);
  if (running && !fetching) {
    details.push(Math.floor(job.progress || 0) + '%');
    const total = job.seconds * job.fps;
    if (job.frames >= 8 && total > job.frames && job.elapsed > 10) {
      const left = Math.ceil((total / job.frames - 1) * job.elapsed / 60);
      if (left > 1) details.push(t('eta', (left >= 60 ? t('hours', Math.floor(left/60)) + ' ' : '') + t('minutes', left%60)));
    }
  }
  if (done) {
    details.push(job.width + ' × ' + job.height, t('seconds', job.seconds.toLocaleString(language, {maximumFractionDigits: 2})));
    if (job.face) details.push(job.faces ? t('enhancements', job.faces) : t('noFaces'));
  }
  if ((running || done) && job.elapsed > 0) {
    const minutes = Math.floor(job.elapsed / 60);
    details.push(t('elapsed', (minutes ? t('minutes', minutes) + ' ' : '') + t('seconds', Math.floor(job.elapsed % 60))));
  }
  state.textContent = details.filter(Boolean).join(' · ');
  row.querySelector('progress').hidden = !running;
  const bar = row.querySelector('progress');
  if (fetching && !job.detail.includes(':')) bar.removeAttribute('value');
  else bar.value = fetching ? Number(job.detail.split(':')[1]) : job.progress || 0;
  row.querySelector('.play').hidden = row.querySelector('a').hidden = !done;
  row.querySelector('.reuse').disabled = !!activeRequest;
}

function renderJobs(jobs) {
  $('count').textContent = jobs.length;
  $('empty').hidden = jobs.length > 0;
  const ids = new Set(jobs.map(j => j.id));
  for (const [id, row] of rows) {
    if (!ids.has(id)) { row.remove(); rows.delete(id); }
  }
  let previous = $('empty');
  for (const job of jobs) {
    if (!rows.has(job.id)) rows.set(job.id, createRow(job));
    const row = rows.get(job.id);
    updateRow(row, job);
    if (previous.nextElementSibling !== row) previous.after(row);
    previous = row;
  }
}

function localize(root) {
  for (const el of root.querySelectorAll('[data-i18n]')) el.textContent = t(el.dataset.i18n);
  for (const el of root.querySelectorAll('[data-aria]')) el.setAttribute('aria-label', t(el.dataset.aria));
}

function renderLanguage() {
  document.documentElement.lang = language;
  document.title = 'Film Lab · ' + t('title');
  $('language').value = language;
  $('folder').placeholder = t('optional');
  localize(document);
  setModes();
  renderServer();
  renderSource();
  updateSettings();
  renderJobs(server.jobs || []);
  if (activeRequest) showUpload(uploadStep, uploadPercent);
  if (errorText) error(errorText);
}
$('language').onchange = () => {
  language = $('language').value;
  try { localStorage.setItem('film-lab-language', language); } catch { /* Optional preference. */ }
  renderLanguage();
};

async function refresh() {
  const id = ++refreshId;
  try {
    const response = await fetch('/api/jobs', {cache:'no-store'});
    if (!response.ok) throw new Error('offline');
    const data = await response.json();
    if (id < appliedRefresh) return;
    appliedRefresh = id;
    const modesChanged = JSON.stringify(server.modes) !== JSON.stringify(data.modes);
    server = data;
    connected = true;
    if (modesChanged) setModes();
    renderJobs(server.jobs);
  } catch {
    if (id < appliedRefresh) return;
    appliedRefresh = id;
    connected = false;
  }
  updateSettings();
  renderServer();
}
renderLanguage();
refresh();
setInterval(refresh, 2000);
