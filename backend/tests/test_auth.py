import pytest
import time
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization
from jose.utils import base64url_encode
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from backend.app.database import Base
from backend.app.models import User
from backend.app.auth.jwt import get_current_user
from backend.app.auth.jwt import verify_supabase_jwt
from jose import jwt
from fastapi.security import HTTPAuthorizationCredentials

@pytest.mark.asyncio
async def test_mock_auth_requires_explicit_development_configuration(monkeypatch):
    # Setup test DB
    engine = create_engine("sqlite:///:memory:")
    Session = sessionmaker(bind=engine)
    session = Session()
    Base.metadata.create_all(bind=engine)
    
    from backend.app.config import settings
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "ALLOW_MOCK_AUTH", True)
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        await get_current_user(credentials=None, db=session)
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="mock-jwt-token-debug")
    user = await get_current_user(credentials=credentials, db=session)
    assert user.email == "mock_user@example.com"
    assert user.id == "00000000-0000-0000-0000-000000000000"
    
    # Assert user is created in database
    db_user = session.query(User).filter(User.id == "00000000-0000-0000-0000-000000000000").first()
    assert db_user is not None
    assert db_user.email == "mock_user@example.com"
    
    session.close()


@pytest.mark.asyncio
async def test_supabase_jwt_validates_configured_audience_and_issuer(monkeypatch):
    from backend.app.config import settings
    from fastapi import HTTPException
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", "test-secret")
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_JWT_ISSUER", "")
    monkeypatch.setattr(settings, "SUPABASE_JWT_AUDIENCE", "authenticated")
    monkeypatch.setattr(settings, "DEBUG", False)
    monkeypatch.setattr(settings, "ALLOW_MOCK_AUTH", False)
    base_claims = {
        "sub": "user-123", "email": "person@example.com",
        "iss": "https://example.supabase.co/auth/v1", "aud": "authenticated",
        "iat": int(time.time()), "exp": int(time.time()) + 3600,
    }
    good_token = jwt.encode(base_claims, "test-secret", algorithm="HS256")
    assert (await verify_supabase_jwt(good_token))["sub"] == "user-123"

    wrong_audience = jwt.encode({**base_claims, "aud": "anon"}, "test-secret", algorithm="HS256")
    with pytest.raises(HTTPException) as audience_error:
        await verify_supabase_jwt(wrong_audience)
    assert audience_error.value.status_code == 401

    wrong_issuer = jwt.encode({**base_claims, "iss": "https://attacker.example/auth/v1"}, "test-secret", algorithm="HS256")
    with pytest.raises(HTTPException) as issuer_error:
        await verify_supabase_jwt(wrong_issuer)
    assert issuer_error.value.status_code == 401

    monkeypatch.setattr(settings, "SUPABASE_URL", "")
    with pytest.raises(HTTPException) as configuration_error:
        await verify_supabase_jwt(good_token)
    assert configuration_error.value.status_code == 503


@pytest.mark.asyncio
async def test_supabase_es256_jwks_token_is_verified_with_algorithm_and_key_type_checks(monkeypatch):
    from backend.app.config import settings
    import backend.app.auth.jwt as auth_jwt
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_numbers = private_key.public_key().public_numbers()
    jwk = {
        "kid": "test-es256-key", "kty": "EC", "crv": "P-256", "use": "sig", "alg": "ES256",
        "x": base64url_encode(public_numbers.x.to_bytes(32, "big")).decode(),
        "y": base64url_encode(public_numbers.y.to_bytes(32, "big")).decode(),
    }
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    now = int(time.time())
    token = jwt.encode({
        "sub": "user-es256", "email": "person@example.com",
        "iss": "https://example.supabase.co/auth/v1", "aud": "authenticated",
        "iat": now, "exp": now + 3600,
    }, private_pem, algorithm="ES256", headers={"kid": jwk["kid"]})
    async def fake_fetch_jwks(_url):
        return {"keys": [jwk]}
    monkeypatch.setattr(auth_jwt, "fetch_jwks", fake_fetch_jwks)
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", "")
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_JWT_ISSUER", "")
    monkeypatch.setattr(settings, "SUPABASE_JWT_AUDIENCE", "authenticated")
    assert (await verify_supabase_jwt(token))["sub"] == "user-es256"
