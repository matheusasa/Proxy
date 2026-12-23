import hashlib
import ipaddress
import os
import secrets
import time
from collections import deque

import httpx
import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://claude:claude-proxy-2026@claude-proxy-db:5432/claudeproxy")
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")

app = FastAPI(title="Claude Proxy API")
logs: deque = deque(maxlen=100)


def get_conn():
    return psycopg.connect(DATABASE_URL, connect_timeout=10)


def hash_password(password: str, salt: str | None = None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()
    return digest, salt


def verify_password(password: str, digest: str, salt: str) -> bool:
    calc, _ = hash_password(password, salt)
    return secrets.compare_digest(calc, digest)


def init_db():
    for attempt in range(30):
        try:
            with get_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        CREATE TABLE IF NOT EXISTS settings (
                            id SERIAL PRIMARY KEY,
                            upstream_url TEXT NOT NULL,
                            api_key TEXT NOT NULL DEFAULT '',
                            proxy_enabled BOOLEAN NOT NULL DEFAULT TRUE,
                            allowed_ips TEXT[] NOT NULL DEFAULT '{}',
                            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
                        );
                        CREATE TABLE IF NOT EXISTS users (
                            id SERIAL PRIMARY KEY,
                            username TEXT UNIQUE NOT NULL,
                            password_hash TEXT NOT NULL,
                            salt TEXT NOT NULL,
                            client_token TEXT UNIQUE NOT NULL,
                            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                        );
                        CREATE TABLE IF NOT EXISTS request_logs (
                            id SERIAL PRIMARY KEY,
                            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                            method TEXT NOT NULL,
                            path TEXT NOT NULL,
                            ip TEXT NOT NULL,
                            status INT NOT NULL,
                            detail TEXT NOT NULL DEFAULT ''
                        );
                    """)
                    cur.execute("SELECT COUNT(*) FROM settings")
                    if cur.fetchone()[0] == 0:
                        cur.execute(
                            "INSERT INTO settings (upstream_url, api_key, proxy_enabled, allowed_ips) VALUES (%s, %s, %s, %s)",
                            (os.getenv("UPSTREAM_BASE_URL", "https://upstream.example.com").rstrip("/"),
                             os.getenv("UPSTREAM_API_KEY", ""),
                             True,
                             [x.strip() for x in os.getenv("ALLOWED_IPS", "127.0.0.1,::1").split(",") if x.strip()]),
                        )
                    cur.execute("SELECT COUNT(*) FROM users WHERE username = %s", (ADMIN_USERNAME,))
                    if cur.fetchone()[0] == 0:
                        digest, salt = hash_password(ADMIN_PASSWORD)
                        cur.execute(
                            "INSERT INTO users (username, password_hash, salt, client_token) VALUES (%s, %s, %s, %s)",
                            (ADMIN_USERNAME, digest, salt, "proxy-" + secrets.token_urlsafe(24)),
                        )
                conn.commit()
            return
        except Exception as e:
            print(f"DB init attempt {attempt+1}/30 failed: {e}", flush=True)
            time.sleep(2)
    raise RuntimeError("Banco de dados indisponível após 30 tentativas")


@app.on_event("startup")
def startup():
    init_db()


def get_setting():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT upstream_url, api_key, proxy_enabled, allowed_ips FROM settings ORDER BY id LIMIT 1")
            row = cur.fetchone()
            if not row:
                return {"upstream_url": "https://upstream.example.com", "api_key": "", "proxy_enabled": True, "allowed_ips": []}
            return {"upstream_url": row[0], "api_key": row[1], "proxy_enabled": bool(row[2]), "allowed_ips": list(row[3] or [])}


def save_setting(upstream_url=None, api_key=None, proxy_enabled=None, allowed_ips=None):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT upstream_url, api_key, proxy_enabled, allowed_ips FROM settings ORDER BY id LIMIT 1")
            row = cur.fetchone()
            if not row:
                cur.execute("INSERT INTO settings (upstream_url, api_key, proxy_enabled, allowed_ips) VALUES (%s,%s,%s,%s)",
                            (upstream_url or "https://upstream.example.com", api_key or "", bool(proxy_enabled) if proxy_enabled is not None else True, allowed_ips or []))
            else:
                cur.execute("UPDATE settings SET upstream_url=%s, api_key=%s, proxy_enabled=%s, allowed_ips=%s, updated_at=now() WHERE id=%s",
                            (upstream_url if upstream_url is not None else row[0],
                             api_key if api_key is not None else row[1],
                             bool(proxy_enabled) if proxy_enabled is not None else row[2],
                             allowed_ips if allowed_ips is not None else row[3],
                             row[0] if False else 1))
            conn.commit()


def mask_key(key: str) -> str:
    return "••••" + key[-4:] if key and len(key) >= 4 else "••••"


def is_allowed(ip_str: str, allowed) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    for entry in allowed or []:
        try:
            if "/" in entry:
                if ip in ipaddress.ip_network(entry, strict=False):
                    return True
            elif ip == ipaddress.ip_address(entry):
                return True
        except ValueError:
            continue
    return False


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def add_log(method: str, path: str, ip: str, status: int, detail: str = ""):
    logs.appendleft({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "method": method, "path": path, "ip": ip, "status": status, "detail": detail})
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO request_logs (method, path, ip, status, detail) VALUES (%s,%s,%s,%s,%s)",
                            (method, path, ip, status, detail))
                cur.execute("DELETE FROM request_logs WHERE id NOT IN (SELECT id FROM request_logs ORDER BY id DESC LIMIT 100)")
            conn.commit()
    except Exception:
        pass


class LoginPayload(BaseModel):
    username: str
    password: str


class ConfigUpdate(BaseModel):
    upstream_url: str | None = None
    api_key: str | None = None
    proxy_enabled: bool | None = None


class IpAdd(BaseModel):
    ip: str


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.post("/api/login")
async def login(payload: LoginPayload, request: Request):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT password_hash, salt, client_token FROM users WHERE username = %s", (payload.username,))
            row = cur.fetchone()
    if not row or not verify_password(payload.password, row[0], row[1]):
        return JSONResponse(status_code=401, content={"detail": "Usuário ou senha incorretos"})
    return {"ok": True, "token": row[2], "username": payload.username, "base_url": str(request.base_url).rstrip("/")}


@app.get("/api/client")
async def client_info(request: Request):
    token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT username, client_token FROM users WHERE client_token = %s", (token,))
            row = cur.fetchone()
    if not row:
        return JSONResponse(status_code=401, content={"detail": "Não autenticado"})
    cfg = get_setting()
    return {
        "base_url": str(request.base_url).rstrip("/"),
        "client_token": row[1],
        "username": row[0],
        "upstream_url": cfg["upstream_url"],
        "proxy_enabled": cfg["proxy_enabled"],
        "allowed_ips": cfg["allowed_ips"],
    }


@app.get("/api/config")
async def get_config(request: Request):
    token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE client_token = %s", (token,))
            if not cur.fetchone():
                return JSONResponse(status_code=401, content={"detail": "Não autenticado"})
    cfg = get_setting()
    return {
        "upstream_url": cfg["upstream_url"],
        "api_key_masked": mask_key(cfg["api_key"]),
        "has_api_key": bool(cfg["api_key"]),
        "allowed_ips": cfg["allowed_ips"],
        "proxy_enabled": cfg["proxy_enabled"],
    }


@app.put("/api/config")
async def update_config(payload: ConfigUpdate, request: Request):
    token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE client_token = %s", (token,))
            if not cur.fetchone():
                return JSONResponse(status_code=401, content={"detail": "Não autenticado"})
    cfg = get_setting()
    if payload.upstream_url is not None:
        cfg["upstream_url"] = payload.upstream_url.strip().rstrip("/")
    if payload.api_key:
        cfg["api_key"] = payload.api_key.strip()
    if payload.proxy_enabled is not None:
        cfg["proxy_enabled"] = payload.proxy_enabled
    save_setting(upstream_url=cfg["upstream_url"], api_key=cfg["api_key"], proxy_enabled=cfg["proxy_enabled"], allowed_ips=cfg["allowed_ips"])
    return await get_config(request)


@app.get("/api/ips")
async def list_ips(request: Request):
    return {"allowed_ips": get_setting()["allowed_ips"]}


@app.post("/api/ips")
async def add_ip(payload: IpAdd, request: Request):
    ip = payload.ip.strip()
    try:
        ipaddress.ip_network(ip, strict=False)
    except ValueError:
        return JSONResponse(status_code=400, content={"detail": f"IP/CIDR inválido: {ip}"})
    cfg = get_setting()
    if ip not in cfg["allowed_ips"]:
        cfg["allowed_ips"].append(ip)
        save_setting(allowed_ips=cfg["allowed_ips"])
    return {"allowed_ips": cfg["allowed_ips"]}


@app.delete("/api/ips/{ip:path}")
async def remove_ip(ip: str, request: Request):
    cfg = get_setting()
    cfg["allowed_ips"] = [x for x in cfg["allowed_ips"] if x != ip]
    save_setting(allowed_ips=cfg["allowed_ips"])
    return {"allowed_ips": cfg["allowed_ips"]}


@app.post("/api/test")
async def test_upstream(request: Request):
    cfg = get_setting()
    if not cfg["api_key"]:
        return JSONResponse(status_code=400, content={"ok": False, "detail": "Defina a API key primeiro."})
    start = time.time()
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.get(f"{cfg['upstream_url']}/v1/models", headers={"x-api-key": cfg["api_key"], "anthropic-version": "2023-06-01"})
        latency = round((time.time() - start) * 1000)
        if r.status_code == 200:
            try:
                data = r.json()
                models = data.get("data") or data.get("models") or []
                first = models[0].get("id") or models[0].get("model") if models else None
                return {"ok": True, "status": 200, "latency_ms": latency, "models_count": len(models), "first_model": first}
            except Exception:
                return {"ok": True, "status": 200, "latency_ms": latency, "detail": "Respondeu 200, mas corpo não é JSON de modelos."}
        return {"ok": False, "status": r.status_code, "latency_ms": latency, "detail": r.text[:300]}
    except Exception as e:
        return {"ok": False, "status": 0, "latency_ms": round((time.time() - start) * 1000), "detail": str(e)}


@app.get("/api/logs")
async def get_logs(request: Request):
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT to_char(created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS'), method, path, ip, status, detail FROM request_logs ORDER BY id DESC LIMIT 20")
                rows = cur.fetchall()
        return {"logs": [{"time": r[0], "method": r[1], "path": r[2], "ip": r[3], "status": r[4], "detail": r[5]} for r in rows]}
    except Exception:
        return {"logs": list(logs)}


@app.api_route("/v1/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
async def proxy(request: Request, rest: str):
    cfg = get_setting()
    ip = client_ip(request)
    if not cfg["proxy_enabled"]:
        add_log(request.method, f"/v1/{rest}", ip, 503, "proxy desabilitado")
        return JSONResponse(status_code=503, content={"type": "error", "error": {"type": "api_error", "message": "Proxy desabilitado no painel"}})
    if not is_allowed(ip, cfg["allowed_ips"]):
        add_log(request.method, f"/v1/{rest}", ip, 403, "IP não liberado")
        return JSONResponse(status_code=403, content={"type": "error", "error": {"type": "permission_error", "message": f"IP {ip} não liberado"}})

    url = f"{cfg['upstream_url']}/v1/{rest}"
    if request.url.query:
        url += f"?{request.url.query}"
    headers = {
        "x-api-key": cfg["api_key"],
        "anthropic-version": request.headers.get("anthropic-version", "2023-06-01"),
        "accept": request.headers.get("accept", "*/*"),
    }
    if request.headers.get("anthropic-beta"):
        headers["anthropic-beta"] = request.headers["anthropic-beta"]
    if request.headers.get("content-type"):
        headers["content-type"] = request.headers["content-type"]

    try:
        client = httpx.AsyncClient(timeout=httpx.Timeout(600.0, connect=30.0))
        req = client.build_request(request.method, url, headers=headers, content=await request.body())
        resp = await client.send(req, stream=True)
    except Exception as e:
        add_log(request.method, f"/v1/{rest}", ip, 502, str(e))
        return JSONResponse(status_code=502, content={"type": "error", "error": {"type": "api_error", "message": str(e)}})

    async def stream():
        try:
            async for chunk in resp.aiter_bytes():
                yield chunk
        finally:
            await resp.aclose()
            await client.aclose()

    add_log(request.method, f"/v1/{rest}", ip, resp.status_code)
    return StreamingResponse(stream(), status_code=resp.status_code, media_type=resp.headers.get("content-type", "application/json"))
