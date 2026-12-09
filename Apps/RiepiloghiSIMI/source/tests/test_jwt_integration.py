"""Test di integrazione per JWT Authentication."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.main import create_app
from app.db import Base


# =============================================================================
# Configurazione Database per Testing
# =============================================================================
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_riepiloghi.db"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


# =============================================================================
# Fixtures
# =============================================================================
@pytest.fixture(scope="module")
def db_session():
    """Crea una sessione di database per testing."""
    # Crea le tabelle
    Base.metadata.create_all(bind=engine)
    
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module")
def app(db_session):
    """Crea l'applicazione FastAPI per testing."""
    app = create_app(
        db_url=SQLALCHEMY_DATABASE_URL,
        secret="test-secret-key-for-jwt-testing-only",
        https=False
    )
    
    # Inietta la sessione di database
    @app.middleware("http")
    async def inject_db(request, call_next):
        response = await call_next(request)
        return response
    
    yield app


@pytest.fixture(scope="module")
def client(app):
    """Crea un TestClient per l'applicazione."""
    with TestClient(app) as c:
        yield c


# =============================================================================
# Setup Database con Utente di Test
# =============================================================================
@pytest.fixture(scope="module")
def setup_test_user(client):
    """Setup utente di test nel database."""
    # Inserisce un utente di test nel database
    with client.session() as db:
        from app.models import Utente
        
        # Verifica se l'utente esiste già
        existing = db.query(Utente).filter_by(username="testuser").first()
        
        if not existing:
            # Crea nuovo utente
            new_user = Utente(
                username="testuser",
                password_hash="$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhZ8S.4GhTGt/5C9YBdz6i",  # hash di "password123"
                password_salt="test-salt",
                attivo=True,
                is_admin=False
            )
            db.add(new_user)
            db.commit()
        
        yield


# =============================================================================
# Test JWT Authentication
# =============================================================================
def test_login_success(client):
    """Test login con credenziali corrette."""
    response = client.post(
        "/api/auth/login",
        data={
            "username": "testuser",
            "password": "password123"
        }
    )
    
    assert response.status_code == 200
    data = response.json()
    
    # Verifica che i token siano presenti
    assert "access_token" in data
    assert "refresh_token" in data
    assert "token_type" in data
    assert data["token_type"] == "bearer"
    assert "username" in data
    assert "user_id" in data
    
    # Verifica che i token non siano vuoti
    assert len(data["access_token"]) > 0
    assert len(data["refresh_token"]) > 0


def test_login_wrong_password(client):
    """Test login con password errata."""
    response = client.post(
        "/api/auth/login",
        data={
            "username": "testuser",
            "password": "wrongpassword"
        }
    )
    
    assert response.status_code == 401
    assert "detail" in response.json()


def test_login_wrong_username(client):
    """Test login con username inesistente."""
    response = client.post(
        "/api/auth/login",
        data={
            "username": "nonexistent_user",
            "password": "password123"
        }
    )
    
    assert response.status_code == 401


def test_verify_token(client, setup_test_user):
    """Test verifica token JWT."""
    # Prima ottieni il token con login
    login_response = client.post(
        "/api/auth/login",
        data={
            "username": "testuser",
            "password": "password123"
        }
    )
    
    access_token = login_response.json()["access_token"]
    
    # Verifica il token
    verify_response = client.get(
        "/api/auth/verify",
        headers={"Authorization": f"Bearer {access_token}"}
    )
    
    assert verify_response.status_code == 200
    data = verify_response.json()
    
    assert "valid" in data
    assert data["valid"] is True
    assert "user_id" in data


def test_refresh_token(client, setup_test_user):
    """Test refresh token."""
    # Ottieni i token con login
    login_response = client.post(
        "/api/auth/login",
        data={
            "username": "testuser",
            "password": "password123"
        }
    )
    
    access_token = login_response.json()["access_token"]
    refresh_token = login_response.json()["refresh_token"]
    
    # Refresh il token
    refresh_response = client.post(
        "/api/auth/refresh",
        headers={"Authorization": f"Bearer {refresh_token}"}
    )
    
    assert refresh_response.status_code == 200
    data = refresh_response.json()
    
    assert "access_token" in data
    assert len(data["access_token"]) > 0


def test_invalid_refresh_token(client):
    """Test refresh con token invalido."""
    response = client.post(
        "/api/auth/refresh",
        headers={"Authorization": "Bearer invalid.token.here"}
    )
    
    assert response.status_code == 401


def test_protected_endpoint_without_token(client):
    """Test endpoint protetto senza token (da implementare)."""
    # Questo test richiede un endpoint protetto reale
    # Per ora, verifichiamo che il client funzioni correttamente
    
    # Endpoint che non esiste - dovrebbe restituire 404
    response = client.get("/api/nonexistent")
    
    assert response.status_code == 404


# =============================================================================
# Test Rate Limiting
# =============================================================================
def test_rate_limiting(client):
    """Test rate limiting su endpoint di login."""
    # Esegui molti tentativi di login falliti
    for i in range(10):
        response = client.post(
            "/api/auth/login",
            data={
                "username": "testuser",
                "password": "wrong_password"
            }
        )
    
    # Dopo alcuni tentativi, dovrebbe essere rate limited
    # (dipende dalla configurazione di max_login_attempts)


# =============================================================================
# Cleanup
# =============================================================================
def teardown_module(module):
    """Pulizia dopo i test."""
    import os
    test_db_path = "test_riepiloghi.db"
    if os.path.exists(test_db_path):
        os.remove(test_db_path)
