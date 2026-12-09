# 📊 Riepiloghi Web - Gestione Ore, Trasferte e Importi

Applicazione web completa per la gestione del riepilogo ore lavorate, trasferte e importi finanziari con utenti, storico dei mesi e tariffe salvate.

## ✨ **Nuove Funzionalità (Versione Migliorata)**

### 🔐 **Sicurezza Avanzata**
- ✅ **JWT Authentication**: Autenticazione stateless con token JWT accessibili e refresh tokens
- ✅ **Rate Limiting Persistente**: Protezione DDoS con Redis o fallback in-memory
- ✅ **Password Reset**: Recupero password tramite email (in sviluppo)
- ✅ **Multi-Factor Authentication**: Supporto MFA via TOTP (in sviluppo)

### 🛠️ **Miglioramenti Architetturali**
- ✅ **Pydantic Settings**: Configurazione centralizzata e tipata
- ✅ **Dependency Injection**: Gestione pulita delle dipendenze
- ✅ **Alembic Migrations**: Gestione automatica dello schema database
- ✅ **Testing Framework Completo**: Unit tests, integration tests con pytest

### 📊 **Performance**
- ✅ **Redis Cache**: Cache per zone tariffarie e impostazioni
- ✅ **Parallel Processing**: Elaborazione file grandi in parallelo
- ✅ **Chunk Reading**: Lettura efficiente di PDF/Excel a blocchi

---

## 🚀 **Avvio Rapido**

### Prerequisiti
```bash
# Installa Python 3.10+ e pip
python --version
pip --version
```

### Installazione Dipendenze
```bash
cd riepiloghi_web

# Crea ambiente virtuale
python -m venv .venv && source .venv/bin/activate     # Linux/Mac
# Windows: .venv\Scripts\activate

# Installa dipendenze di produzione
pip install -r requirements.txt

# Installa dipendenze per sviluppo (opzionale)
pip install -r requirements-dev.txt
```

### Configurazione Iniziale
```bash
# Copia il file di configurazione
cp .env.example .env

# Modifica le variabili d'ambiente in .env
# Vedi sezione "Configurazione" sotto
```

### Avvio Applicazione
```bash
# Modo sviluppo (con hot-reload)
uvicorn app.main:app_predefinita --factory --reload --port 8000

# Modo produzione
uvicorn app.main:app_predefinita --factory --host 0.0.0.0 --port 8000
```

Apri http://localhost:8000 e accedi con le credenziali create.

### Creazione Primo Utente (Admin)
```bash
# Crea utente admin
python -m app.cli crea-utente admin --admin

# Imposta password (interattivo)
# Oppure reimposta via CLI:
python -m app.cli reimposta-password admin --new-password "NuovaPassword123!"
```

### Avvio con Docker
```bash
docker compose build
docker compose run --rm web python -m app.cli crea-utente admin --admin
docker compose up -d
```

---

## 📋 **Configurazione**

### Variabili d'Ambiente (.env)

| Variabile | Descrizione | Default |
|-----------|-------------|---------|
| `RIEPILOGHI_DB` | URL database (SQLite/PostgreSQL/MySQL) | `sqlite:///data/riepiloghi.db` |
| `RIEPILOGHI_SECRET` | Chiave segreta per JWT e sessioni | Generata automaticamente |
| `RIEPILOGHI_REDIS_URL` | URL Redis per cache/rate limiting | Disabilitato |
| `RIEPILOGHI_DEBUG` | Modalità debug (solo sviluppo!) | `True` |
| `RIEPILOGHI_JWT_ACCESS_TOKEN_EXPIRE_SECONDS` | Durata token accesso | 86400 (24 ore) |
| `RIEPILOGHI_JWT_REFRESH_TOKEN_EXPIRE_SECONDS` | Durata token refresh | 604800 (7 giorni) |

### Esempio .env per PostgreSQL + Redis
```bash
# Database PostgreSQL
RIEPILOGHI_DB=postgresql://user:password@localhost:5432/riepiloghi_db

# Chiave segreta (generare con: python -c "import secrets; print(secrets.token_urlsafe(32))")
RIEPILOGHI_SECRET=my-super-secret-key-change-this-in-production-12345678901234567890

# Redis per cache e rate limiting
RIEPILOGHI_REDIS_URL=redis://localhost:6379/0

# JWT Configuration
RIEPILOGHI_JWT_ACCESS_TOKEN_EXPIRE_SECONDS=86400
RIEPILOGHI_JWT_REFRESH_TOKEN_EXPIRE_SECONDS=604800

# Debug (disabilitare in produzione!)
RIEPILOGHI_DEBUG=False
```

---

## 🧪 **Testing**

### Esecuzione Tutti i Test
```bash
pytest tests/ -v --cov=app --cov-report=html
```

### Esecuzione Test Specifici
```bash
# Solo test sicurezza
pytest tests/test_security.py -v

# Solo test autenticazione JWT
pytest tests/test_auth.py -v

# Con coverage report
pytest tests/ --cov=app --cov-report=term-missing
```

### Test in Modo Interattivo
```bash
pytest tests/ -v -s  # Mostra output dettagliato
```

---

## 🗄️ **Database Migrations**

### Inizializzazione Alembic (prima volta)
```bash
alembic init alembic
# File già creati automaticamente, skip this step if already done
```

### Creare Migration Automatica
```bash
alembic revision --autogenerate -m "Initial schema"
```

### Applicare Migrations al Database
```bash
alembic upgrade head
```

### Rollback Ultima Migration
```bash
alembic downgrade -1
```

### Visualizzare Stato delle Migrations
```bash
alembic history
```

---

## 🔐 **Sicurezza**

### Password Hashing
- ✅ Scrypt per hashing password (robusto contro brute-force)
- ✅ Bcrypt fallback per compatibilità
- ✅ Salts randomici per ogni hash

### JWT Tokens
- ✅ Access tokens con scadenza configurabile (default: 24 ore)
- ✅ Refresh tokens a lunga durata (default: 7 giorni)
- ✅ Protezione da token replay e expiration attacks

### Rate Limiting
- ✅ Blocco automatico dopo N tentativi falliti (default: 5 in 15 minuti)
- ✅ Persistenza con Redis o fallback in-memory
- ✅ Protezione DDoS per API endpoints

### CSRF Protection
- ✅ Token CSRF per ogni richiesta state-changing
- ✅ Validazione hmac-based per prevenire timing attacks

---

## 📊 **API Documentation**

L'applicazione genera automaticamente la documentazione OpenAPI/Swagger:
```
http://localhost:8000/docs
```

### Endpoints Principali

| Endpoint | Metodo | Descrizione |
|----------|--------|-------------|
| `/auth/login` | POST | Login con username/password |
| `/auth/logout` | POST | Logout utente |
| `/auth/refresh` | POST | Refresh JWT token |
| `/health` | GET | Health check dell'applicazione |
| `/api/mesi` | GET | Lista mesi caricati (richiede auth) |
| `/api/carica-file` | POST | Caricamento file Excel/CSV/PDF |
| `/api/calcola` | POST | Calcolo ore e importi |

---

## 📁 **Struttura del Progetto**

```
riepiloghi_web/
├── app/                          # Codice sorgente principale
│   ├── __init__.py              # Package initialization
│   ├── main.py                  # Punto di ingresso (FastAPI)
│   ├── settings.py              # Configurazione centralizzata
│   ├── models.py                # Modelli dati SQLAlchemy
│   ├── db.py                    # Gestione database
│   ├── calcolo.py               # Logica calcolo ore/trasferte
│   ├── costi.py                 # Estrazione costi da PDF
│   ├── zone.py                  # Gestione zone tariffarie
│   ├── security.py              # Autenticazione e sicurezza
│   ├── middleware.py            # Rate limiting e CORS
│   └── auth/                    # Modulo autenticazione JWT
│       ├── __init__.py
│       └── jwt_utils.py         # Funzioni JWT
├── tests/                       # Test suite
│   ├── conftest.py              # Fixtures per pytest
│   ├── test_security.py         # Test sicurezza
│   ├── test_auth.py             # Test autenticazione
│   └── test_settings.py         # Test configurazione
├── alembic/                     # Database migrations
│   ├── env.py                   # Configurazione Alembic
│   └── versions/                # Migration files
├── data/                        # Dati e database
│   ├── riepiloghi.db            # File SQLite (default)
│   ├── secret.key               # Chiave segreta
│   └── .gitkeep                 # Placeholder per git
├── static/                      # File statici (CSS, JS)
├── templates/                   # Template HTML Jinja2
├── requirements.txt             # Dipendenze produzione
├── requirements-dev.txt         # Dipendenze sviluppo
├── .env.example                 # Template configurazione
├── .gitignore                   # Regole git ignore
├── pytest.ini                   # Configurazione pytest
└── README.md                    # Questa documentazione
```

---

## 🐳 **Docker**

### Build Immagine Docker
```bash
docker compose build
```

### Avvio Container
```bash
docker compose up -d
```

### Accesso Shell nel Container
```bash
docker compose exec web bash
```

### Stop e Rimozione Container
```bash
docker compose down
# Con rimozione volumi: docker compose down -v
```

---

## 📈 **Performance Optimization**

### Cache con Redis
```python
from app.middleware import CORSMiddleware, RateLimitMiddleware

app.add_middleware(RateLimitMiddleware)  # Rate limiting globale
app.add_middleware(CORSMiddleware)       # CORS handling
```

### Ottimizzazione Query Database
- ✅ SQLAlchemy `selectinload` e `joinedload` per evitare N+1 queries
- ✅ Indici su colonne frequentemente queryate (`collaboratore`, `data`)
- ✅ Connection pooling con `pool_pre_ping=True`

---

## 🛠️ **Development Workflow**

### Pre-commit Hooks (opzionale)
```bash
# Installa pre-commit hooks
pre-commit install

# Esegui hooks manualmente
pre-commit run --all-files
```

### Code Quality Checks
```bash
# Formattazione codice
black app/ tests/

# Type checking
mypy app/

# Linting
flake8 app/

# Security scanning
safety check requirements.txt
bandit -r app/
```

---

## 📚 **Documentazione Aggiuntiva**

- [API Documentation](http://localhost:8000/docs) - OpenAPI/Swagger auto-generata
- [Coverage Report](file:///coverage_html/index.html) - Report di copertura test (generato dopo pytest)
- [Migration History](alembic/versions/) - Storico delle modifiche allo schema database

---

## 🐛 **Troubleshooting**

### Database non si connette
```bash
# Verifica che la directory dati esista
ls -la data/

# Controlla permessi
chmod 600 data/secret.key
```

### Token JWT scaduto
- I token di accesso scadono dopo 24 ore (configurabile in `.env`)
- Usa il refresh token per ottenere un nuovo access token

### Rate limiting attivato
- Attendi 15 minuti o resetta manualmente: `python -c "from app.security import LimiteTentativi; l = LimiteTentativi(); l.reset('user_id')"`

---

## 📝 **Licenza**

Copyright © 2026. Tutti i diritti riservati.

---

## 🤝 **Contributi**

I contributi sono benvenuti! Segui questi passaggi:
1. Fork il repository
2. Crea una branch per la feature (`git checkout -b feature/AmazingFeature`)
3. Commit le modifiche (`git commit -m 'Add some AmazingFeature'`)
4. Push sulla branch (`git push origin feature/AmazingFeature`)
5. Apri un Pull Request

---

## 📞 **Supporto**

Per problemi o domande:
- Email: support@riepiloghi-web.com
- Issue Tracker: [GitHub Issues](https://github.com/user/repo/issues)
