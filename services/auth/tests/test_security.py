import uuid

import jwt
import pytest

from app.core import security
from app.core.config import settings

def test_password_hash_roundtrip():
    h = security.hash_password("hunter2hunter2")
    assert security.verify_password(h, "hunter2hunter2")
    assert not security.verify_password(h, "other")
    assert not security.verify_password("not-a-hash", "x")

def test_access_token_roundtrip_and_tamper():
    tok, _ = security.create_access_token(
        user_id=uuid.uuid4(), email="a@b.c", role="admin", session_id=uuid.uuid4()
    )
    claims = security.decode_access_token(tok)
    assert claims["role"] == "admin" and claims["type"] == "access"
    with pytest.raises(jwt.PyJWTError):
        security.decode_access_token(tok[:-2] + "xx")

def test_alg_none_rejected():
    forged = jwt.encode(
        {"sub": "x", "jti": "1", "iat": 1, "exp": 9999999999}, key="", algorithm="none"
    )
    with pytest.raises(jwt.PyJWTError):
        security.decode_access_token(forged)

def test_wrong_secret_rejected():
    forged = jwt.encode(
        {"sub": "x", "jti": "1", "iat": 1, "exp": 9999999999},
        "another-secret-key-32-chars-long!!",
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(jwt.PyJWTError):
        security.decode_access_token(forged)

def test_refresh_token_parse():
    sid = uuid.uuid4()
    secret, h = security.new_refresh_secret()
    tok = security.build_refresh_token(sid, secret)
    assert security.parse_refresh_token(tok) == (sid, secret)
    assert security.refresh_secret_matches(h, secret)
    with pytest.raises(ValueError):
        security.parse_refresh_token("garbage")
