# Claude Proxy

Proxy Anthropic-compatível com painel web React, back-end FastAPI e Postgres.

## Arquitetura

- `backend/` — FastAPI (porta 8080): proxy `/v1/*`, login, config, IPs, logs
- `frontend/` — React + Vite (porta 80 via nginx): painel com login, token e snippets
- `db` — Postgres 16: settings, users, request_logs

## Rodar local

```bash
cp .env.example .env   # ajuste senhas e upstream
docker compose up -d --build
```

Acesse: `http://localhost/` (front) e `http://localhost:8080/healthz` (API)

Login padrão inicial: `admin` / `admin123` — troque `ADMIN_PASSWORD` no `.env`.

## Deploy no EasyPanel

Serviços (projeto `pedro-teste`):
- `claude-proxy-db` — Postgres 16
- `api` — backend FastAPI (Dockerfile em `backend/`), porta 8082
- `front` — React (Dockerfile em `frontend/`), porta 8081

O front faz proxy de `/api` e `/v1` para o back via hostname do serviço.
O `front` usa resolução lazy do hostname `api` (nginx `resolver 127.0.0.11`),
então o container sobe mesmo antes do `api` estar pronto.

## Usar com o Claude CLI

```bash
export ANTHROPIC_BASE_URL=http://SEU_IP_OU_HOST
export ANTHROPIC_API_KEY=<token-do-painel>
export ANTHROPIC_MODEL=claude-sonnet-5-5
claude
```

O painel gera o snippet PowerShell/Bash já parametrizado com a URL real e o seu token.
