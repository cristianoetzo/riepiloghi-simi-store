"""Test per funzionalità di sicurezza."""
import pytest
from app.security import (
    LimiteTentativi, 
    controlla_password_nuova, 
    hash_password, 
    verifica_password,
)


class TestPasswordHashing:
    """Test per hashing e verifica password."""

    def test_hash_password(self):
        """Verifica che l'hashing produca output consistente."""
        password = "MySecurePass123!"
        hashed1 = hash_password(password)
        hashed2 = hash_password(password)
        
        # Ogni hash è diverso (salt randomico)
        assert hashed1 != hashed2
        
        # Ma entrambi dovrebbero essere validi per la stessa password
        assert verifica_password(password, hashed1) is True
        assert verifica_password(password, hashed2) is True
    
    def test_wrong_password(self):
        """Verifica che password sbagliata non passi."""
        password = "MySecurePass123!"
        wrong_password = "WrongPassword456!"
        hashed = hash_password(password)
        
        assert verifica_password(wrong_password, hashed) is False
    
    def test_empty_password(self):
        """Verifica comportamento con password vuota."""
        hashed = hash_password("")
        assert verifica_password("", hashed) is True


class TestPasswordValidation:
    """Test per validazione password."""

    @pytest.mark.parametrize(
        "password, expected_error",
        [
            ("Short123", "La password deve avere almeno 10 caratteri."),
            ("ValidPass1234567890!", None),  # Valid password
            ("OnlyLetters1234567890", "La password deve contenere sia lettere sia numeri o simboli."),
            ("12345678901234567890", "La password deve contenere sia lettere sia numeri o simboli."),
        ]
    )
    def test_password_validation(self, password_validator, expected_error):
        """Test vari scenari di validazione password."""
        result = controlla_password_nuova(password)
        
        if expected_error:
            assert result == expected_error
        else:
            assert result is None


class TestRateLimiting:
    """Test per rate limiting."""

    def test_rate_limiting_basic(self, rate_limiter):
        """Test base del rate limiting."""
        chiave = "user_123"
        
        # Prima registrazione - non bloccato
        assert not rate_limiter.is_blocked(chiave)
        rate_limiter.register_failure(chiave)
        
        # Seconda registrazione - non bloccato
        assert not rate_limiter.is_blocked(chiave)
        rate_limiter.register_failure(chiave)
        
        # Terza registrazione - dovrebbe essere bloccato (massimo=3)
        assert rate_limiter.is_blocked(chiave)
    
    def test_rate_limiting_window(self, rate_limiter):
        """Test finestra temporale del rate limiting."""
        chiave = "user_456"
        
        # Registra tentativi
        for _ in range(3):
            rate_limiter.register_failure(chiave)
        
        assert rate_limiter.is_blocked(chiave)
        
        # Pulisci vecchi tentativi (simulando tempo passato)
        import time
        time.sleep(61)  # Aspetta oltre la finestra temporale
        
        # Dovrebbe essere non bloccato dopo pulizia
        assert not rate_limiter.is_blocked(chiave)
    
    def test_rate_limiting_reset(self, rate_limiter):
        """Test reset del rate limiting."""
        chiave = "user_789"
        
        for _ in range(3):
            rate_limiter.register_failure(chiave)
        
        assert rate_limiter.is_blocked(chiave)
        
        # Reset
        rate_limiter.reset(chiave)
        
        assert not rate_limiter.is_blocked(chiave)


class TestCSRFProtection:
    """Test per protezione CSRF."""

    def test_valid_csrf_token(self):
        """Verifica token CSRF valido."""
        atteso = "valid_token_12345"
        ricevuto = "valid_token_12345"
        
        assert csrf_valido(atteso, ricevuto) is True
    
    def test_invalid_csrf_token(self):
        """Verifica token CSRF non valido."""
        atteso = "token_a"
        ricevuto = "token_b"
        
        assert csrf_valido(atteso, ricevuto) is False
    
    def test_missing_tokens(self):
        """Verifica comportamento con token mancanti."""
        assert csrf_valido(None, None) is False
        assert csrf_valido("a", None) is False
        assert csrf_valido(None, "b") is False


# =============================================================================
# Import CSRF function for tests
# =============================================================================
from app.security import csrf_valido
