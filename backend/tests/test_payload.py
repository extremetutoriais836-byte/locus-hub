import pytest

from app.ifood.payload import PayloadIncompleto, montar_put_item


def raw_exemplo():
    return {
        "item": {"id": "it-1", "productId": "pr-1", "status": "AVAILABLE", "price": {"value": 20.0},
                 "contextModifiers": [{"catalogContext": "WHITELABEL", "price": {"value": 18.0}}]},
        "products": [{"id": "pr-1", "name": "Acai 500ml", "description": "antigo", "optionGroups": [{"id": "og-1"}]},
                     {"id": "pr-2", "name": "Granola"}],
        "optionGroups": [{"id": "og-1", "name": "Adicionais", "optionIds": ["op-1"]}],
        "options": [{"id": "op-1", "productId": "pr-2", "price": {"value": 2.0},
                     "contextModifiers": [{"catalogContext": "WHITELABEL", "price": {"value": 1.9}}]}],
    }


def test_editar_nome_preserva_complementos_e_canais():
    raw = raw_exemplo()
    p = montar_put_item(raw, nome="Acai 500ml turbinado", descricao="novo")
    assert p["products"][0]["name"] == "Acai 500ml turbinado"
    assert p["products"][0]["description"] == "novo"
    assert p["item"]["contextModifiers"] == raw["item"]["contextModifiers"]
    assert p["optionGroups"] == raw["optionGroups"]
    assert p["options"] == raw["options"]
    assert p["products"][1] == raw["products"][1]
    # nao muta o original
    assert raw["products"][0]["name"] == "Acai 500ml"


def test_recusa_raw_incompleto():
    raw = raw_exemplo()
    del raw["optionGroups"]
    with pytest.raises(PayloadIncompleto):
        montar_put_item(raw, nome="x")
