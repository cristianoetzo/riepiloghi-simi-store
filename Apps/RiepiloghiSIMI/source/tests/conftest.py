"""Configurazione e fixtures per pytest."""
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.settings import Settings


# =============================================================================
# Configurazione Database per Testing
# =============================================================================
@pytest.fixture(scope="session")
def test_db_url():
    """Restituisce l'URL del database per i test."""
    return "sqlite:///./test_riepiloghi.db"


@pytest.fixture(scope="function")
def test_engine(test_db_url):
    """Crea un engine di database per i test."""
    # Disabilita foreign keys check per performance nei test
    event.listen(
        create_engine(test_db_url), "connect", 
        lambda db, conn: conn.execute(conn.text().execute("PRAGMA foreign_keys = OFF;"))
    )
    
    engine = create_engine(
        test_db_url,
        connect_args={"check_same_thread": False},  # SQLite specific
        echo=False,
    )
    
    yield engine
    
    # Cleanup dopo ogni test
    Path(test_db_url.replace("sqlite:///", "")).unlink(missing_ok=True)


@pytest.fixture(scope="function")
def test_session_local(test_engine):
    """Crea una sessione SQLAlchemy per i test."""
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    
    with SessionLocal() as session:
        yield session
    
    # Cleanup dopo ogni test
    session.close()


# =============================================================================
# Fixtures per Testing JWT Authentication
# =============================================================================
@pytest.fixture
def jwt_token(test_session_local):
    """Genera un token JWT valido per i test."""
    from app.auth.jwt_utils import create_access_token, hash_password
    
    # Crea un utente di test se non esiste
    from app.models import Utente
    from sqlalchemy import insert
    
    try:
        user = test_session_local.query(Utente).filter_by(username="test_user").first()
        if not user:
            hashed_pw = hash_password("TestPassword123!")
            new_user = Utente(
                username="test_user",
                password_hash=hashed_pw,
                is_admin=False,
                attivo=True
            )
            test_session_local.add(new_user)
            test_session_local.commit()
    except Exception:
        pass  # Ignora errori
    
    # Crea token JWT
    return create_access_token(subject="test_user")


@pytest.fixture
def client(test_app):
    """Restituisce un TestClient per l'applicazione."""
    def get_test_client():
        from app.main import create_app
        
        settings = Settings(
            db_url=test_db_url,
            secret_key="x" * 40,
            debug=True,
        )
        
        app = create_app(settings=settings)
        return TestClient(app, follow_redirects=False)
    
    yield get_test_client


# =============================================================================
# Fixtures per Testing Security Features
# =============================================================================
@pytest.fixture
def rate_limiter():
    """Restituisce un LimiteTentativi per i test."""
    from app.security import LimiteTentativi
    
    limiter = LimiteTentativi(massimo=3, finestra=60)  # 3 tentativi in 60 secondi
    yield limiter


@pytest.fixture
def password_validator():
    """Restituisce funzioni di validazione password."""
    from app.security import controlla_password_nuova
    
    return {
        "valid": controlla_password_nuova("SecurePass123"),
        "invalid_short": controlla_password_nuova("Short1"),
        "invalid_only_letters": controlla_password_nuova("OnlyLetters"),
        "invalid_only_numbers": controlla_password_nuova("1234567890"),
    }


# =============================================================================
# Helper Functions
# =============================================================================
def create_test_app(db_url=None, secret="x" * 40):
    """Crea un'applicazione di test."""
    from app.main import create_app
    from app.settings import Settings
    
    settings = Settings(
        db_url=db_url or "sqlite:///./test.db",
        secret_key=secret,
        debug=True,
    )
    
    return create_app(settings=settings)
