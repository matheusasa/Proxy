import React, { useEffect, useMemo, useState } from 'react'

const LS_KEY = 'claude_proxy_session'

function loadSession() {
  try { return JSON.parse(localStorage.getItem(LS_KEY) || 'null') } catch { return null }
}

export default function App() {
  const [session, setSession] = useState(loadSession)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [loginError, setLoginError] = useState('')
  const [config, setConfig] = useState(null)
  const [client, setClient] = useState(null)
  const [upstreamUrl, setUpstreamUrl] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [proxyEnabled, setProxyEnabled] = useState(true)
  const [newIp, setNewIp] = useState('')
  const [status, setStatus] = useState('')
  const [statusOk, setStatusOk] = useState(true)
  const [logs, setLogs] = useState([])
  const [showToken, setShowToken] = useState(false)
  const [tab, setTab] = useState('powershell')

  const baseUrl = useMemo(() => {
    if (session?.base_url) return session.base_url.replace(/\/$/, '')
    return window.location.origin.replace(/\/$/, '')
  }, [session])

  const token = client?.client_token || session?.token || ''

  async function api(path, options = {}) {
    const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) }
    if (session?.token) headers.Authorization = `Bearer ${session.token}`
    const r = await fetch(path, { ...options, headers })
    const data = await r.json().catch(() => ({}))
    if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`)
    return data
  }

  async function doLogin(e) {
    e?.preventDefault()
    setLoginError('')
    try {
      const data = await api('/api/login', { method: 'POST', body: JSON.stringify({ username, password }) })
      const sess = { token: data.token, base_url: data.base_url, username }
      setSession(sess)
      localStorage.setItem(LS_KEY, JSON.stringify(sess))
      setPassword('')
    } catch (err) {
      setLoginError(err.message || 'Falha no login')
    }
  }

  async function loadAll() {
    if (!session) return
    try {
      const [cfg, cli] = await Promise.all([
        api('/api/config'),
        api('/api/client'),
      ])
      setConfig(cfg)
      setClient(cli)
      setUpstreamUrl(cfg.upstream_url || '')
      setProxyEnabled(!!cfg.proxy_enabled)
      setApiKey('')
      await loadLogs()
    } catch (err) {
      setStatus('Erro ao carregar: ' + err.message)
      setStatusOk(false)
    }
  }

  async function loadLogs() {
    try {
      const data = await api('/api/logs')
      setLogs(data.logs || [])
    } catch { /* ignore */ }
  }

  useEffect(() => { if (session) loadAll() }, [session])

  const psSnippet = useMemo(() => {
    if (!baseUrl || !token) return ''
    return [
      `[Environment]::SetEnvironmentVariable("ANTHROPIC_BASE_URL", "${baseUrl}", "User")`,
      `[Environment]::SetEnvironmentVariable("ANTHROPIC_API_KEY", "${token}", "User")`,
      `[Environment]::SetEnvironmentVariable("ANTHROPIC_MODEL", "claude-sonnet-5-5", "User")`,
      `[Environment]::SetEnvironmentVariable("CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY", "1", "User")`,
      `[Environment]::SetEnvironmentVariable("CLAUDE_CODE_DISABLE_1M_CONTEXT", "0", "User")`,
      `[Environment]::SetEnvironmentVariable("CLAUDE_CODE_MAX_CONTEXT_TOKENS", "256000", "User")`,
      `[Environment]::SetEnvironmentVariable("CLAUDE_CODE_AUTO_COMPACT_WINDOW", "224000", "User")`,
      `[Environment]::SetEnvironmentVariable("ANTHROPIC_CUSTOM_MODEL_OPTION", "", "User")`,
      `[Environment]::SetEnvironmentVariable("ANTHROPIC_CUSTOM_MODEL_OPTION_NAME", "", "User")`,
      '',
      '# Abra um PowerShell novo para as variáveis valerem.',
    ].join('\n')
  }, [baseUrl, token])

  const bashSnippet = useMemo(() => {
    if (!baseUrl || !token) return ''
    return [
      `export ANTHROPIC_BASE_URL=${baseUrl}`,
      `export ANTHROPIC_API_KEY=${token}`,
      `export ANTHROPIC_MODEL=claude-sonnet-5-5`,
      `export CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=1`,
      `export CLAUDE_CODE_DISABLE_1M_CONTEXT=0`,
      `export CLAUDE_CODE_MAX_CONTEXT_TOKENS=256000`,
      `export CLAUDE_CODE_AUTO_COMPACT_WINDOW=224000`,
      `export ANTHROPIC_CUSTOM_MODEL_OPTION=""`,
      `export ANTHROPIC_CUSTOM_MODEL_OPTION_NAME=""`,
      `claude`,
    ].join('\n')
  }, [baseUrl, token])

  async function copyText(text, label) {
    await navigator.clipboard.writeText(text)
    setStatus(`${label} copiado!`)
    setStatusOk(true)
  }

  if (!session) {
    return (
      <div className="login-wrap">
        <div className="login-card">
          <h1>Claude Proxy</h1>
          <p className="muted">Painel de controle — entre para ver seu token e configuração.</p>
          <form onSubmit={doLogin}>
            <label>Usuário
              <input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="admin" autoComplete="username" />
            </label>
            <label>Senha
              <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" autoComplete="current-password" />
            </label>
            {loginError && <div className="status err">{loginError}</div>}
            <button className="primary" type="submit">Entrar</button>
          </form>
          <p className="hint">Senha padrão inicial: <code>admin123</code> — troque em <code>ADMIN_PASSWORD</code> no EasyPanel.</p>
        </div>
      </div>
    )
  }

  return (
    <div className="app">
      <header className="topbar">
        <div>
          <h1>Claude Proxy</h1>
          <p className="muted">Pass-through Anthropic <code>/v1/messages</code> com allowlist de IPs</p>
        </div>
        <div className="top-actions">
          <span className="badge">{session.username} · {baseUrl}</span>
          <button onClick={() => { setSession(null); localStorage.removeItem(LS_KEY) }}>Sair</button>
        </div>
      </header>

      <main>
        <section className="card hero">
          <h2>Seu acesso</h2>
          <p className="muted">Use este token como <code>ANTHROPIC_API_KEY</code>. O servidor injeta a chave real da upstream.</p>
          <div className="token-row">
            <code className="token">{showToken ? token : '••••••••••••••••'}</code>
            <button onClick={() => setShowToken(!showToken)}>{showToken ? 'Ocultar' : 'Mostrar'}</button>
            <button className="primary" onClick={() => copyText(token, 'Token')}>Copiar token</button>
          </div>
          {status && <div className={`status ${statusOk ? 'ok' : 'err'}`}>{status}</div>}
        </section>

        <section className="card">
          <h2>Como usar no Claude CLI</h2>
          <div className="tabs">
            <button className={tab === 'powershell' ? 'tab active' : 'tab'} onClick={() => setTab('powershell')}>PowerShell</button>
            <button className={tab === 'bash' ? 'tab active' : 'tab'} onClick={() => setTab('bash')}>Bash / Linux</button>
          </div>
          <pre>{tab === 'powershell' ? psSnippet : bashSnippet}</pre>
          <button className="primary" onClick={() => copyText(tab === 'powershell' ? psSnippet : bashSnippet, 'Snippet')}>Copiar snippet</button>
        </section>

        <section className="card">
          <h2>Upstream (API de origem)</h2>
          <label>Base URL
            <input value={upstreamUrl} onChange={(e) => setUpstreamUrl(e.target.value)} placeholder="https://upstream.example.com" />
          </label>
          <label>API Key <span className="hint">(deixe vazio para manter a atual)</span>
            <input type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder={config?.has_api_key ? `Atual: ${config.api_key_masked}` : 'Defina a chave'} />
          </label>
          <div className="row">
            <label className="check"><input type="checkbox" checked={proxyEnabled} onChange={(e) => setProxyEnabled(e.target.checked)} /> Proxy habilitado</label>
            <button className="primary" onClick={async () => {
              try {
                const payload = { upstream_url: upstreamUrl.trim(), proxy_enabled: proxyEnabled }
                if (apiKey.trim()) payload.api_key = apiKey.trim()
                const cfg = await api('/api/config', { method: 'PUT', body: JSON.stringify(payload) })
                setApiKey(''); setConfig(cfg); setStatus('Configuração salva.'); setStatusOk(true)
              } catch (e) { setStatus('Erro: ' + e.message); setStatusOk(false) }
            }}>Salvar</button>
            <button onClick={async () => {
              try {
                setStatus('Testando upstream...')
                const r = await api('/api/test', { method: 'POST' })
                setStatus(r.ok ? `OK — ${r.models_count} modelos, primeiro: ${r.first_model} (${r.latency_ms}ms)` : `Falha (${r.status}): ${r.detail || ''} (${r.latency_ms}ms)`)
                setStatusOk(!!r.ok)
              } catch (e) { setStatus('Erro: ' + e.message); setStatusOk(false) }
            }}>Testar conexão</button>
          </div>
        </section>

        <section className="card">
          <h2>IPs liberados</h2>
          <p className="hint">Apenas esses IPs podem chamar <code>/v1/messages</code>. Aceita IP único ou CIDR (ex: <code>192.168.1.0/24</code>).</p>
          <div className="row">
            <input value={newIp} onChange={(e) => setNewIp(e.target.value)} placeholder="203.0.113.10 ou 203.0.113.0/24" />
            <button className="primary" onClick={async () => {
              if (!newIp.trim()) return
              try {
                const data = await api('/api/ips', { method: 'POST', body: JSON.stringify({ ip: newIp.trim() }) })
                setNewIp(''); setConfig((c) => ({ ...c, allowed_ips: data.allowed_ips })); setStatus(`IP ${newIp} adicionado.`); setStatusOk(true)
              } catch (e) { setStatus('Erro: ' + e.message); setStatusOk(false) }
            }}>Adicionar IP</button>
          </div>
          <ul className="ip-list">
            {(config?.allowed_ips || []).map((ip) => (
              <li key={ip}><code>{ip}</code>
                <button onClick={async () => {
                  try {
                    const data = await api(`/api/ips/${encodeURIComponent(ip)}`, { method: 'DELETE' })
                    setConfig((c) => ({ ...c, allowed_ips: data.allowed_ips })); setStatus(`IP ${ip} removido.`); setStatusOk(true)
                  } catch (e) { setStatus('Erro: ' + e.message); setStatusOk(false) }
                }}>Remover</button>
              </li>
            ))}
            {(!config?.allowed_ips || config.allowed_ips.length === 0) && <li className="hint">Nenhum IP liberado.</li>}
          </ul>
        </section>

        <section className="card">
          <div className="row space-between">
            <h2 style={{ margin: 0 }}>Requisições recentes</h2>
            <button onClick={loadLogs}>Atualizar</button>
          </div>
          <div className="logs">
            {logs.length === 0 && <p className="hint">Nenhuma requisição ainda.</p>}
            {logs.map((l, i) => (
              <div key={i} className="log">
                <span>{l.time}</span><b>{l.method}</b><code>{l.path}</code><span>{l.ip}</span>
                <span className={l.status < 300 ? 'st-ok' : 'st-err'}>{l.status}</span>
                {l.detail && <span className="hint">{l.detail}</span>}
              </div>
            ))}
          </div>
        </section>
      </main>
    </div>
  )
}
