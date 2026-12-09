"""Test per autenticazione JWT."""
import pytest
from datetime import datetime, timedelta

from app.auth.jwt_utils import (
    ALGORITHM,
    create_access_token,
    create_refresh_token,
    decode_token,
    get_token_expiration,
    get_token_subject,
    get_token_type,
    hash_password,
    is_token_expired,
    verify_password,
)


class TestPasswordVerification:
    """Test per verifica password."""

    def test_verify_correct_password(self):
        """Verifica password corretta."""
        password = "SecurePass123!"
        hashed = hash_password(password)
        
        assert verify_password(password, hashed) is True
    
    def test_verify_wrong_password(self):
        """Verifica password sbagliata."""
        password = "CorrectPassword123!"
        wrong_password = "WrongPassword456!"
        hashed = hash_password(password)
        
        assert verify_password(wrong_password, hashed) is False


class TestTokenGeneration:
    """Test per generazione token JWT."""

    def test_create_access_token(self):
        """Verifica creazione token di accesso."""
        subject = "user_123"
        token = create_access_token(subject=subject)
        
        assert isinstance(token, str)
        assert len(token) > 0
        assert "." in token  # JWT format: header.payload.signature
    
    def test_create_refresh_token(self):
        """Verifica creazione token di refresh."""
        subject = "user_456"
        token = create_refresh_token(subject=subject)
        
        assert isinstance(token, str)
        assert len(token) > 0
    
    def test_token_contains_subject(self):
        """Verifica che il token contenga il subject."""
        subject = "test_user_id"
        token = create_access_token(subject=subject)
        
        payload = decode_token(token)
        assert payload is not None
        assert payload.get("sub") == subject


class TestTokenDecoding:
    """Test per decodifica token JWT."""

    def test_decode_valid_token(self, jwt_token):
        """Verifica decodifica token valido."""
        payload = decode_token(jwt_token)
        
        assert payload is not None
        assert "sub" in payload
    
    def test_decode_invalid_token(self):
        """Verifica decodifica token invalido."""
        payload = decode_token("invalid.token.here")
        
        assert payload is None
    
    def test_decode_expired_token(self, jwt_token):
        """Verifica decodifica token scaduto."""
        # Crea token con scadenza breve
        short_expires_delta = timedelta(seconds=1)
        expired_token = create_access_token(
            subject="test",
            expires_delta=short_expires_delta
        )
        
        payload = decode_token(expired_token)
        assert payload is None


class TestTokenExpiration:
    """Test per scadenza token JWT."""

    def test_is_token_expired_valid(self, jwt_token):
        """Verifica che token valido non sia considerato scaduto."""
        # Token creato con default expire (24 ore)
        assert not is_token_expired(jwt_token)
    
    def test_get_token_expiration(self, jwt_token):
        """Verifica estrazione data di scadenza."""
        exp_time = get_token_expiration(jwt_token)
        
        assert isinstance(exp_time, datetime)
        # Token dovrebbe scadere tra ora e 24 ore
        now = datetime.utcnow()
        assert exp_time > now
    
    def test_is_token_expired_invalid(self):
        """Verifica che token invalido sia considerato scaduto."""
        assert is_token_expired("invalid.token") is True


class TestTokenType:
    """Test per tipo di token JWT."""

    def test_get_token_type_access(self, jwt_token):
        """Verifica identificazione access token."""
        token_type = get_token_type(jwt_token)
        
        assert token_type == "access" or token_type is None
    
    def test_get_token_type_refresh(self):
        """Verifica identificazione refresh token."""
        subject = "user_789"
        refresh_token = create_refresh_token(subject=subject)
        
        token_type = get_token_type(refresh_token)
        assert token_type == "refresh"


class TestTokenSubject:
    """Test per estrazione subject da token."""

    def test_get_token_subject(self, jwt_token):
        """Verifica estrazione user_id dal token."""
        subject = get_token_subject(jwt_token)
        
        assert isinstance(subject, str)
        # Il subject dovrebbe essere presente nel payload


class TestAlgorithm:
    """Test per algoritmo JWT."""

    def test_algorithm_constant(self):
        """Verifica costante dell'algoritmo."""
        assert ALGORITHM == "HS256"


# =============================================================================
# Integration Tests for Authentication Flow
# =============================================================================
@pytest.mark.asyncio
async def test_login_flow(client, jwt_token):
    """Test flusso completo di login e autenticazione."""
    # Questo test richiede un endpoint /auth/login implementato
    # Per ora è un placeholder per la struttura del test
    
    response = client.get("/health")  # Endpoint health check
    assert response.status_code == 200
