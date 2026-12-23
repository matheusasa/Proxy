const $ = (id) => document.getElementById(id);

async function api(path, options = {}) {
  const r = await fetch(path, { headers: { 'Content-Type': 'application/json' }, ...options });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);
  return data;
}

function showStatus(msg, ok = true) {
  const el = $('status');
  el.textContent = msg;
  el.className = 'status ' + (ok ? 'ok' : 'err');
}

async function loadConfig() {
  try {
    const cfg = await api('/api/config');
    $('upstream_url').value = cfg.upstream_url || '';
    $('api_key').value = '';
    $('api_key').placeholder = cfg.has_api_key ? `Atual: ${cfg.api_key_masked}` : 'Defina a chave';
    $('proxy_enabled').checked = !!cfg.proxy_enabled;
    renderIps(cfg.allowed_ips || []);
  } catch (e) {
    showStatus('Erro ao carregar config: ' + e.message, false);
  }
}

function renderIps(ips) {
  const ul = $('ip_list');
  ul.innerHTML = '';
  if (!ips.length) {
    ul.innerHTML = '<li class="hint">Nenhum IP liberado.</li>';
    return;
  }
  ips.forEach((ip) => {
    const li = document.createElement('li');
    li.innerHTML = `<code>${ip}</code>`;
    const btn = document.createElement('button');
    btn.textContent = 'Remover';
    btn.onclick = async () => {
      try {
        const data = await api(`/api/ips/${encodeURIComponent(ip)}`, { method: 'DELETE' });
        renderIps(data.allowed_ips);
        showStatus(`IP ${ip} removido.`);
      } catch (e) { showStatus('Erro: ' + e.message, false); }
    };
    li.appendChild(btn);
    ul.appendChild(li);
  });
}

async function loadLogs() {
  try {
    const data = await api('/api/logs');
    const el = $('logs');
    if (!data.logs?.length) { el.innerHTML = '<p class="hint">Nenhuma requisição ainda.</p>'; return; }
    el.innerHTML = data.logs.map(l =>
      `<div class="log"><span>${l.time}</span> <b>${l.method}</b> <code>${l.path}</code> <span>${l.ip}</span> <span class="st-${l.status < 300 ? 'ok' : 'err'}">${l.status}</span> ${l.detail ? `<span class="hint">${l.detail}</span>` : ''}</div>`
    ).join('');
  } catch (e) { $('logs').innerHTML = `<p class="hint">Erro: ${e.message}</p>`; }
}

$('save').addEventListener('click', async () => {
  try {
    const payload = {
      upstream_url: $('upstream_url').value.trim(),
      proxy_enabled: $('proxy_enabled').checked,
    };
    if ($('api_key').value.trim()) payload.api_key = $('api_key').value.trim();
    const cfg = await api('/api/config', { method: 'PUT', body: JSON.stringify(payload) });
    $('api_key').value = '';
    $('api_key').placeholder = `Atual: ${cfg.api_key_masked}`;
    showStatus('Configuração salva.');
  } catch (e) { showStatus('Erro ao salvar: ' + e.message, false); }
});

$('test').addEventListener('click', async () => {
  try {
    showStatus('Testando upstream...');
    const r = await api('/api/test', { method: 'POST' });
    showStatus(r.ok ? `OK — ${r.models_count} modelos, primeiro: ${r.first_model} (${r.latency_ms}ms)` : `Falha (${r.status}): ${r.detail || ''} (${r.latency_ms}ms)`, r.ok);
  } catch (e) { showStatus('Erro no teste: ' + e.message, false); }
});

$('add_ip').addEventListener('click', async () => {
  const ip = $('new_ip').value.trim();
  if (!ip) return;
  try {
    const data = await api('/api/ips', { method: 'POST', body: JSON.stringify({ ip }) });
    $('new_ip').value = '';
    renderIps(data.allowed_ips);
    showStatus(`IP ${ip} adicionado.`);
  } catch (e) { showStatus('Erro: ' + e.message, false); }
});

$('new_ip').addEventListener('keydown', (e) => { if (e.key === 'Enter') $('add_ip').click(); });
$('refresh_logs').addEventListener('click', loadLogs);

loadConfig();
loadLogs();
