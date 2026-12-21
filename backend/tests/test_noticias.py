from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def test_noticias_exigem_login(client):
    assert client.get("/api/noticias").status_code == 401


def test_lista_com_capas_que_existem(client, leitura):
    nots = client.get("/api/noticias", headers=leitura).json()["noticias"]
    assert len(nots) >= 3
    assert [n["data"] for n in nots] == sorted((n["data"] for n in nots), reverse=True)
    for n in nots:
        assert "corpo" not in n
        assert (FRONTEND / n["capa"].removeprefix("/static/")).is_file(), n["capa"]


def test_materia_e_nao_encontrada(client, gestor):
    slug = client.get("/api/noticias", headers=gestor).json()["noticias"][0]["slug"]
    m = client.get(f"/api/noticias/{slug}", headers=gestor).json()
    assert m["corpo"] and {b["tipo"] for b in m["corpo"]} <= {"p", "h", "lista"}
    assert all(o["slug"] != slug for o in m["outras"])
    assert client.get("/api/noticias/nao-existe", headers=gestor).status_code == 404
