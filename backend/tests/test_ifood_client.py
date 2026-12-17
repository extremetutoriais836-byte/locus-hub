import httpx

from app.ifood import client as cli


def test_headers_sobrevivem_ao_retry_e_token_usa_expires_in(monkeypatch):
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    cli._token_cache.token = None
    vistos = []
    chamadas = {"n": 0}

    def handler(req: httpx.Request):
        if req.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"accessToken": "tk", "expiresIn": 10800})
        vistos.append(req.headers.get("x-teste"))
        chamadas["n"] += 1
        if chamadas["n"] < 3:
            return httpx.Response(503)
        return httpx.Response(200, json={"ok": True})

    c = cli.IfoodCatalogo(httpx.Client(base_url="https://x", transport=httpx.MockTransport(handler)))
    assert c._req("GET", "/algo", headers={"x-teste": "1"}) == {"ok": True}
    assert vistos == ["1", "1", "1"]
    restante = cli._token_cache.expira_em - cli.time.time()
    assert 10700 < restante <= 10800
