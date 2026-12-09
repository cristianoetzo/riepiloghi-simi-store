"""Test per configurazione Settings."""
import os
from pathlib import Path

import pytest
from pydantic_settings import SettingsConfigDict

from app.settings import Settings, get_settings


class TestSettingsInitialization:
    """Test per inizializzazione Settings."""

    def test_default_values(self):
        """Verifica valori di default."""
        settings = Settings(
            db_url="sqlite:///./test.db",
            secret_key="x" * 40,
        )
        
        assert settings.debug is True
        assert settings.max_rows == 5000
        assert settings.max_pdf_pages == 500
    
    def test_custom_values(self):
        """Verifica valori personalizzati."""
        settings = Settings(
            db_url="postgresql://user:pass@localhost/db",
            secret_key="my-secret-key-12345678901234567890123456789012",
            debug=False,
        )
        
        assert settings.db_url == "postgresql://user:pass@localhost/db"
        assert settings.debug is False


class TestSettingsDataDirectory:
    """Test per directory dati."""

    def test_get_data_path_creates_directory(self):
        """Verifica che la directory dati venga creata se non esiste."""
        import tempfile
        
        with tempfile.TemporaryDirectory() as tmpdir:
            settings = Settings(
                db_url="sqlite://",
                secret_key="x" * 40,
                data_dir=Path(tmpdir) / "data",
            )
            
            # La directory dovrebbe esistere dopo aver chiamato get_data_path
            path = settings.get_data_path()
            assert path.exists()


class TestSettingsJWT:
    """Test per configurazione JWT."""

    def test_jwt_expire_seconds(self):
        """Verifica durata token JWT."""
        settings = Settings(
            db_url="sqlite://",
            secret_key="x" * 40,
            jwt_access_token_expire_seconds=3600,  # 1 ora
        )
        
        expire_delta = settings.get_jwt_access_expire()
        assert expire_delta.total_seconds() == 3600
    
    def test_jwt_refresh_expire_seconds(self):
        """Verifica durata token refresh JWT."""
        settings = Settings(
            db_url="sqlite://",
            secret_key="x" * 40,
            jwt_refresh_token_expire_seconds=172800,  # 2 giorni
        )
        
        expire_delta = settings.get_jwt_refresh_expire()
        assert expire_delta.total_seconds() == 172800


class TestSettingsRedis:
    """Test per configurazione Redis."""

    def test_redis_enabled(self):
        """Verifica abilitazione Redis."""
        settings = Settings(
            db_url="sqlite://",
            secret_key="x" * 40,
            redis_url="redis://localhost:6379/0",
        )
        
        assert settings.is_redis_enabled() is True
    
    def test_redis_disabled(self):
        """Verifica disabilitazione Redis."""
        settings = Settings(
            db_url="sqlite://",
            secret_key="x" * 40,
            redis_url=None,
        )
        
        assert settings.is_redis_enabled() is False


class TestSettingsCORS:
    """Test per configurazione CORS."""

    def test_get_cors_allow_origins(self):
        """Verifica estrazione origini CORS."""
        settings = Settings(
            db_url="sqlite://",
            secret_key="x" * 40,
            cors_origins="http://localhost:3000,http://example.com",
        )
        
        origins = settings.get_cors_allow_origins()
        assert "http://localhost:3000" in origins
        assert "http://example.com" in origins
    
    def test_empty_cors_origins(self):
        """Verifica comportamento con CORS vuoto."""
        settings = Settings(
            db_url="sqlite://",
            secret_key="x" * 40,
            cors_origins="",
        )
        
        origins = settings.get_cors_allow_origins()
        assert "*" in origins


class TestSettingsLogging:
    """Test per configurazione logging."""

    def test_get_log_path_creates_directory(self):
        """Verifica che la directory log venga creata se non esiste."""
        import tempfile
        
        with tempfile.TemporaryDirectory() as tmpdir:
            settings = Settings(
                db_url="sqlite://",
                secret_key="x" * 40,
                log_file=Path(tmpdir) / "logs/riepiloghi.log",
            )
            
            # La directory dovrebbe esistere dopo aver chiamato get_log_path
            path = settings.get_log_path()
            assert path.parent.exists()


class TestSettingsHelperMethods:
    """Test per metodi helper di Settings."""

    def test_get_int(self):
        """Verifica metodo _get_int."""
        # Questo test è complesso da fare direttamente su Settings
        # Per ora è un placeholder per la struttura del test
        
        pass


# =============================================================================
# Integration Tests for Settings with Environment Variables
# =============================================================================
def test_settings_loads_from_env():
    """Test che Settings carichi variabili d'ambiente."""
    os.environ["RIEPILOGHI_DB"] = "postgresql://user:pass@localhost/db"
    os.environ["RIEPILOGHI_SECRET"] = "my-secret-key-12345678901234567890123456789012"
    
    try:
        settings = Settings()
        
        assert settings.db_url == "postgresql://user:pass@localhost/db"
        assert settings.secret_key == "my-secret-key-12345678901234567890123456789012"
    finally:
        del os.environ["RIEPILOGHI_DB"]
        del os.environ["RIEPILOGHI_SECRET"]
