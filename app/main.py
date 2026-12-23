import ipaddress
import json
import os
import time
from collections import deque
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))
CONFIG_PATH = DATA_DIR / "config.json"

DEFAULT_CONFIG = {
    "upstream_url": os.getenv("UPSTREAM_BASE_URL", "https://upstream.example.com").rstrip("/"),
    "api_key": os.getenv("UPSTREAM_API_KEY", ""),
    "allowed_ips": [x.strip() for x in os.getenv("ALLOWED_IPS", "127.0.0.1,::1").split(",") if x.strip()],
    "proxy_enabled": True,
}

app = FastAPI(title="Claude Proxy Control")
logs: deque = deque(maxlen=100)


def load_config() -> dict:
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            merged = {**DEFAULT_CONFIG, **data}
            merged["upstream_url"] = str(merged.get("upstream_url") or DEFAULT_CONFIG["upstream_url"]).rstrip("/")
            merged["allowed_ips"] = list(merged.get("allowed_ips") or DEFAULT_CONFIG["allowed_ips"])
            merged["proxy_enabled"] = bool(merged.get("proxy_enabled", True))
            return merged
        except Exception:
            pass
    return dict(DEFAULT_CONFIG)


def save_config(cfg: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    tmp.replace(CONFIG_PATH)


def mask_key(key: str) -> str:
    if not key:
        return ""
    return "••••" + key[-4:] if len(key) >= 4 else "••••"


def is_allowed(ip_str: str, allowed) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    for entry in allowed:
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
    logs.appendleft({
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "method": method,
        "path": path,
        "ip": ip,
        "status": status,
        "detail": detail,
    })


class ConfigUpdate(BaseModel):
    upstream_url: str | None = None
    api_key: str | None = None  # vazio = mantém a atual
    proxy_enabled: bool | None = None


class IpAdd(BaseModel):
    ip: str


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.get("/api/config")
async def get_config():
    cfg = load_config()
    return {
        "upstream_url": cfg["upstream_url"],
        "api_key_masked": mask_key(cfg["api_key"]),
        "has_api_key": bool(cfg["api_key"]),
        "allowed_ips": cfg["allowed_ips"],
        "proxy_enabled": cfg["proxy_enabled"],
    }


@app.put("/api/config")
async def update_config(payload: ConfigUpdate):
    cfg = load_config()
    if payload.upstream_url is not None:
        cfg["upstream_url"] = payload.upstream_url.strip().rstrip("/")
    if payload.api_key:
        cfg["api_key"] = payload.api_key.strip()
    if payload.proxy_enabled is not None:
        cfg["proxy_enabled"] = payload.proxy_enabled
    save_config(cfg)
    return await get_config()


@app.get("/api/ips")
async def list_ips():
    return {"allowed_ips": load_config()["allowed_ips"]}


@app.post("/api/ips")
async def add_ip(payload: IpAdd):
    ip = payload.ip.strip()
    try:
        ipaddress.ip_network(ip, strict=False)
    except ValueError:
        return JSONResponse(status_code=400, content={"detail": f"IP/CIDR inválido: {ip}"})
    cfg = load_config()
    if ip not in cfg["allowed_ips"]:
        cfg["allowed_ips"].append(ip)
        save_config(cfg)
    return {"allowed_ips": cfg["allowed_ips"]}


@app.delete("/api/ips/{ip:path}")
async def remove_ip(ip: str):
    cfg = load_config()
    cfg["allowed_ips"] = [x for x in cfg["allowed_ips"] if x != ip]
    save_config(cfg)
    return {"allowed_ips": cfg["allowed_ips"]}


@app.post("/api/test")
async def test_upstream():
    cfg = load_config()
    if not cfg["api_key"]:
        return JSONResponse(status_code=400, content={"ok": False, "detail": "Defina a API key primeiro."})
    start = time.time()
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.get(
                f"{cfg['upstream_url']}/v1/models",
                headers={"x-api-key": cfg["api_key"], "anthropic-version": "2023-06-01"},
            )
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
async def get_logs():
    return {"logs": list(logs)}


@app.api_route("/v1/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
async def proxy(request: Request, rest: str):
    cfg = load_config()
    ip = client_ip(request)
    if not cfg["proxy_enabled"]:
        add_log(request.method, f"/v1/{rest}", ip, 503, "proxy desabilitado")
        return JSONResponse(status_code=503, content={"type": "error", "error": {"type": "api_error", "message": "Proxy desabilitado no painel"}})
    if not is_allowed(ip, cfg["allowed_ips"]):
        add_log(request.method, f"/v1/{rest}", ip, 403, "IP não liberado")
        return JSONResponse(
            status_code=403,
            content={"type": "error", "error": {"type": "permission_error", "message": f"IP {ip} não liberado"}},
        )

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


app.mount("/", StaticFiles(directory=str(Path(__file__).parent / "static"), html=True), name="static")
