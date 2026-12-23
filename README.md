# Claude Proxy

Proxy Anthropic-compatível com painel web para controlar IPs liberados.

## Como funciona

- O upstream (URL configurada no `.env`) só aceita 1 IP — o do seu servidor.
- O proxy injeta a chave real (`x-api-key`) e repassa `/v1/messages`, `/v1/models`, etc.
- O painel web controla a allowlist: só IPs liberados chamam a API.

## Rodar

```bash
cp .env.example .env   # ajuste UPSTREAM_API_KEY e ALLOWED_IPS
docker compose up -d --build
```

Acesse: `http://SEU_IP:8080`

## Usar com o Claude CLI

```bash
export ANTHROPIC_BASE_URL=http://SEU_IP:8080
export ANTHROPIC_API_KEY=qualquer-coisa
claude
```

## Testar

```bash
curl http://SEU_IP:8080/healthz
curl -X POST http://SEU_IP:8080/v1/messages \
  -H "x-api-key: qualquer" \
  -H "anthropic-version: 2023-06-01" \
  -H "content-type: application/json" \
  -d '{"model":"claude-sonnet-5-5","max_tokens":20,"messages":[{"role":"user","content":"Responda apenas: OK"}]}'
```

IP não liberado → `403` com mensagem de permissão.

> **Atenção (Docker):** com rede bridge, o container vê o IP do gateway
> (ex: `172.19.0.1`) em vez do IP real do cliente. Adicione esse IP no painel
> para testar localmente, ou use `network_mode: host` no VPS Linux para
> preservar o IP real do cliente.
