import base64
import json

from app.ifood.analytics import claims_token


def test_claims_token_le_payload_sem_assinatura():
    corpo = base64.urlsafe_b64encode(json.dumps({"scope": ["analytics"], "jti": "x"}).encode()).decode().rstrip("=")
    c = claims_token(f"aaa.{corpo}.zzz")
    assert c == {"scope": ["analytics"]}
    assert claims_token("lixo") == {"erro": "token em formato desconhecido"}
