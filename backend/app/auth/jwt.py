import httpx
from jose import jwt, JWTError
from fastapi import HTTPException, Security, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models import User
import logging
import time

logger = logging.getLogger("auth")
security_scheme = HTTPBearer(auto_error=False)

# In-memory cache for Supabase JWKS public keys
_jwks_cache = None
_jwks_cached_at = 0.0

async def fetch_jwks(supabase_url: str):
    global _jwks_cache, _jwks_cached_at
    if _jwks_cache and time.time() - _jwks_cached_at < 3600:
        return _jwks_cache
    
    base_url = supabase_url.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            for jwks_url in (
                f"{base_url}/auth/v1/.well-known/jwks.json",
                f"{base_url}/auth/v1/jwks",
            ):
                response = await client.get(jwks_url)
                if response.status_code == 200:
                    _jwks_cache = response.json()
                    _jwks_cached_at = time.time()
                    logger.info("Successfully fetched JWKS from Supabase.")
                    return _jwks_cache
                if response.status_code != 404:
                    logger.error("Failed to fetch JWKS: HTTP %s", response.status_code)
                    return None
    except Exception as e:
        logger.error(f"Exception fetching JWKS: {str(e)}")
    return None

async def verify_supabase_jwt(token: str) -> dict:
    """
    Decodes and validates a Supabase JWT.
    Supports:
    1. HS256 signature verification (if SUPABASE_JWT_SECRET is set).
    2. RS256/ES256 signature verification via JWKS (if SUPABASE_URL is set).
    3. A fixed development-only mock token (if DEBUG and ALLOW_MOCK_AUTH are enabled).
    """
    if settings.DEBUG and settings.ALLOW_MOCK_AUTH and token == "mock-jwt-token-debug":
        return {
            "sub": "00000000-0000-0000-0000-000000000000",
            "email": "mock_user@example.com",
            "user_metadata": {"full_name": "Mock Developer"}
        }

    expected_issuer = settings.SUPABASE_JWT_ISSUER or (
        f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1" if settings.SUPABASE_URL else None
    )

    # 1. HS256 validation if JWT Secret is configured
    if settings.SUPABASE_JWT_SECRET:
        if not expected_issuer:
            raise HTTPException(status_code=503, detail="Supabase JWT issuer is not configured.")
        try:
            payload = jwt.decode(
                token, 
                settings.SUPABASE_JWT_SECRET, 
                algorithms=["HS256"], 
                audience=settings.SUPABASE_JWT_AUDIENCE,
                issuer=expected_issuer
            )
            return payload
        except JWTError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired authentication token."
            )

    # 2. RS256 validation using Supabase public keys (JWKS)
    if settings.SUPABASE_URL and "your-supabase-project" not in settings.SUPABASE_URL:
        jwks = await fetch_jwks(settings.SUPABASE_URL)
        if jwks:
            try:
                # We need to find the correct key ID (kid) in the JWT header
                headers = jwt.get_unverified_header(token)
                kid = headers.get("kid")
                algorithm = headers.get("alg")
                if algorithm not in {"RS256", "ES256"}:
                    raise HTTPException(status_code=401, detail="Unsupported Supabase signing algorithm.")
                
                # Check headers to see which key matches
                key = None
                for k in jwks.get("keys", []):
                    if k.get("kid") == kid:
                        key = k
                        break
                
                expected_kty = "RSA" if algorithm == "RS256" else "EC"
                if key and key.get("kty") == expected_kty and (not key.get("alg") or key["alg"] == algorithm):
                    if algorithm == "ES256" and key.get("crv") != "P-256":
                        raise HTTPException(status_code=401, detail="Unsupported Supabase elliptic-curve key.")
                    payload = jwt.decode(
                        token, 
                        key, 
                        algorithms=[algorithm],
                        audience=settings.SUPABASE_JWT_AUDIENCE,
                        issuer=expected_issuer
                    )
                    return payload
                else:
                    raise HTTPException(status_code=401, detail="No compatible Supabase signing key.")
            except JWTError:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid or expired authentication token."
                )

    # 3. Fallback for Local Debugging / Unconfigured State
    if settings.DEBUG and settings.ALLOW_MOCK_AUTH:
        if token == "mock-jwt-token-debug":
            return {
                "sub": "00000000-0000-0000-0000-000000000000",
                "email": "mock_user@example.com",
                "user_metadata": {"full_name": "Mock Developer"}
            }
        raise HTTPException(status_code=401, detail="Development auth accepts only the fixed mock token.")

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Supabase keys are not configured and API is not running in DEBUG mode."
    )

async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Security(security_scheme),
    db: Session = Security(get_db, use_cache=True)
) -> User:
    """
    Dependency that extracts the JWT from the Authorization header,
    validates it, and resolves/creates a local profile row.
    """
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization header."
        )

    token = credentials.credentials
    payload = await verify_supabase_jwt(token)
    
    user_id = payload.get("sub")
    email = payload.get("email")
    
    if not user_id or not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid JWT claims: sub and email are required."
        )
        
    # Resolve local shadow user
    db_user = db.query(User).filter(User.id == user_id).first()
    if not db_user:
        # Get full name if present in user_metadata
        metadata = payload.get("user_metadata", {})
        full_name = metadata.get("full_name") or metadata.get("name") or email.split("@")[0].capitalize()
        
        db_user = User(id=user_id, email=email, full_name=full_name)
        db.add(db_user)
        try:
            db.commit()
            db.refresh(db_user)
        except Exception as e:
            db.rollback()
            # If another thread inserted it concurrently, fetch it
            db_user = db.query(User).filter(User.id == user_id).first()
            if not db_user:
                logger.exception("Could not synchronize authenticated user profile")
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Could not synchronize the user profile. Please try again."
                )
                
    return db_user
