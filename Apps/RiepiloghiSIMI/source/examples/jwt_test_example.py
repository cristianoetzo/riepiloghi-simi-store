"""
Esempio di utilizzo JWT Authentication per Riepiloghi Web

Questo script dimostra come:
1. Registrare un nuovo utente
2. Effettuare il login e ottenere token JWT
3. Usare i token per accedere agli endpoint admin
4. Refresh del token quando scade
5. Logout
"""

import requests
import json
from datetime import datetime


# =============================================================================
# Configurazione Base URL
# =============================================================================

BASE_URL = "http://localhost:8000"  # Modifica con il tuo URL di produzione


def print_response(response, label=""):
    """Printa risposta API in formato leggibile."""
    if label:
        print(f"\n{label}:")
    
    try:
        data = response.json()
        for key, value in data.items():
            print(f"  {key}: {value}")
    except:
        print(f"  Status Code: {response.status_code}")
        print(f"  Response: {response.text[:500]}")


# =============================================================================
# 1. Registrazione Nuovo Utente
# =============================================================================

def registra_utente():
    """Registra un nuovo utente nel sistema."""
    
    print("\n=== 1. REGISTRAZIONE UTENTE ===")
    
    payload = {
        "username": "admin",
        "email": "admin@riepiloghi.local",
        "password": "Admin123!@#",  # Password con requisiti: min 10 char, maiuscola, minuscola, numero, speciale
        "is_admin": True,
    }
    
    response = requests.post(
        f"{BASE_URL}/api/auth/register",
        json=payload
    )
    
    print_response(response, "Risposta Registrazione")
    
    if response.status_code == 201:
        data = response.json()
        
        # Salva i token per uso successivo
        tokens = data.get("tokens", {})
        access_token = tokens.get("access_token")
        refresh_token = tokens.get("refresh_token")
        
        print("\n✅ Registrazione completata!")
        print(f"   Access Token: {access_token[:50]}... (30 minuti)")
        print(f"   Refresh Token: {refresh_token[:50]}... (7 giorni)")
        
        return access_token, refresh_token
    
    else:
        print("\n❌ Errore nella registrazione")
        raise Exception("Registrazione fallita")


# =============================================================================
# 2. Login e Ottieni JWT Tokens
# =============================================================================

def login(username="admin", password="Admin123!@#"):
    """Effettua il login e ottiene token JWT."""
    
    print("\n=== 2. LOGIN ===")
    
    payload = {
        "username": username,
        "password": password,
    }
    
    response = requests.post(
        f"{BASE_URL}/api/auth/login",
        json=payload
    )
    
    print_response(response, "Risposta Login")
    
    if response.status_code == 200:
        data = response.json()
        
        access_token = data.get("access_token")
        refresh_token = data.get("refresh_token")
        
        print("\n✅ Login completato!")
        print(f"   Access Token valido per: 30 minuti")
        print(f"   Refresh Token valido per: 7 giorni")
        
        return access_token, refresh_token
    
    else:
        print("\n❌ Errore nel login")
        raise Exception("Login fallito")


# =============================================================================
# 3. Usare JWT per Endpoint Admin
# =============================================================================

def test_endpoint_admin(access_token):
    """Testa endpoint amministrativi con token JWT."""
    
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    
    print("\n=== 3. TEST ENDPOINT ADMIN ===")
    
    # Test: Elenco utenti (GET)
    print("\n--- GET /api/admin/utenti ---")
    response = requests.get(
        f"{BASE_URL}/api/admin/utenti",
        headers=headers
    )
    print_response(response, "Risposta Get Utenti")
    
    # Test: Esporta database (GET)
    print("\n--- GET /api/admin/backup/export ---")
    response = requests.get(
        f"{BASE_URL}/api/admin/backup/export",
        headers=headers
    )
    print_response(response, "Risposta Export Database")


# =============================================================================
# 4. Refresh Token (quando scade)
# =============================================================================

def refresh_access_token(refresh_token):
    """Estende la sessione usando refresh token."""
    
    print("\n=== 4. REFRESH TOKEN ===")
    
    payload = {
        "refresh_token": refresh_token,
    }
    
    headers = {
        "Content-Type": "application/json",
    }
    
    response = requests.post(
        f"{BASE_URL}/api/auth/refresh",
        json=payload,
        headers=headers
    )
    
    print_response(response, "Risposta Refresh")
    
    if response.status_code == 200:
        data = response.json()
        
        new_access_token = data.get("access_token")
        new_refresh_token = data.get("refresh_token")
        
        print("\n✅ Token refreshato!")
        print(f"   Nuovo Access Token valido per: 30 minuti")
        
        return new_access_token, new_refresh_token
    
    else:
        print("\n❌ Errore nel refresh token")
        raise Exception("Refresh fallito")


# =============================================================================
# 5. Logout (disconnessione)
# =============================================================================

def logout(access_token):
    """Disconnette l'utente."""
    
    print("\n=== 5. LOGOUT ===")
    
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    
    response = requests.post(
        f"{BASE_URL}/api/auth/logout",
        headers=headers
    )
    
    print_response(response, "Risposta Logout")


# =============================================================================
# 6. Cambia Password (endpoint protetto)
# =============================================================================

def cambia_password(access_token, current_password="Admin123!@#", new_password="NuovaPass456!@#"):
    """Cambia password dell'utente corrente."""
    
    print("\n=== 6. CAMBIA PASSWORD ===")
    
    payload = {
        "current_password": current_password,
        "new_password": new_password,
    }
    
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    
    response = requests.post(
        f"{BASE_URL}/api/auth/change-password",
        json=payload,
        headers=headers
    )
    
    print_response(response, "Risposta Cambio Password")


# =============================================================================
# 7. Creare Nuovo Utente (endpoint admin)
# =============================================================================

def crea_utente(access_token, new_username="utente_test", new_password="Utente123!@#"):
    """Crea un nuovo utente tramite endpoint admin."""
    
    print("\n=== 7. CREA NUOVO UTENTE ===")
    
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "multipart/form-data",
    }
    
    data = {
        "username": new_username,
        "password": new_password,
        "is_admin": False,
        "attivo": True,
    }
    
    response = requests.post(
        f"{BASE_URL}/api/admin/utenti",
        files=data,
        headers=headers
    )
    
    print_response(response, "Risposta Creazione Utente")


# =============================================================================
# Eseguire Test Completo
# =============================================================================

def test_jwt_flow():
    """Esegue il flusso completo di autenticazione JWT."""
    
    try:
        # 1. Registra utente (se non esiste già)
        access_token, refresh_token = registra_utente()
        
        # 2. Login per ottenere token freschi
        access_token, refresh_token = login("admin", "Admin123!@#")
        
        # 3. Test endpoint admin con token valido
        test_endpoint_admin(access_token)
        
        # 4. Simula scadenza token e refresh (opzionale - commentare se non necessario)
        # access_token, refresh_token = refresh_access_token(refresh_token)
        
        # 5. Logout
        logout(access_token)
        
        print("\n" + "="*60)
        print("✅ TEST COMPLETATO CON SUCCESSO!")
        print("="*60)
        
    except Exception as e:
        print(f"\n❌ Errore durante il test: {e}")


# =============================================================================
# Esempio di utilizzo in produzione (frontend)
# =============================================================================

def esempio_utilizzo_frontend():
    """
    Esempio di come usare JWT nel frontend (JavaScript/React/Vue).
    
    Questo è un esempio concettuale da implementare nell'applicazione web.
    """
    
    # 1. Login utente
    async function login(username, password) {
        const response = await fetch(`${BASE_URL}/api/auth/login`, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({username, password})
        });
        
        if (!response.ok) throw new Error('Login fallito');
        
        const data = await response.json();
        
        // Salva token in localStorage o sessionStorage
        localStorage.setItem('access_token', data.access_token);
        localStorage.setItem('refresh_token', data.refresh_token);
        
        return data.user;
    }
    
    // 2. Richiesta protetta con JWT
    async function fetchAdminData(endpoint) {
        const accessToken = localStorage.getItem('access_token');
        
        if (!accessToken) {
            throw new Error('Nessun token JWT trovato');
        }
        
        const response = await fetch(`${BASE_URL}${endpoint}`, {
            headers: {
                'Authorization': `Bearer ${accessToken}`,
                'Content-Type': 'application/json'
            }
        });
        
        if (response.status === 401) {
            // Token scaduto, refresh
            const refreshToken = localStorage.getItem('refresh_token');
            
            const refreshResponse = await fetch(`${BASE_URL}/api/auth/refresh`, {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({refresh_token: refreshToken})
            });
            
            if (refreshResponse.ok) {
                const data = await refreshResponse.json();
                
                // Aggiorna token
                localStorage.setItem('access_token', data.access_token);
                
                // Riprova la richiesta originale
                return fetchAdminData(endpoint);
            } else {
                throw new Error('Sessione scaduta. Effettua login di nuovo.');
            }
        }
        
        return response.json();
    }
    
    // 3. Logout
    async function logout() {
        const accessToken = localStorage.getItem('access_token');
        
        await fetch(`${BASE_URL}/api/auth/logout`, {
            method: 'POST',
            headers: {'Authorization': `Bearer ${accessToken}`}
        });
        
        // Cancella token
        localStorage.removeItem('access_token');
        localStorage.removeItem('refresh_token');
    }


# =============================================================================
# Note Importanti per Sicurezza
# =============================================================================

if __name__ == "__main__":
    print("="*60)
    print("JWT AUTHENTICATION TEST - RIEPILOGHI WEB")
    print("="*60)
    
    print("\n⚠️  PRIMA DI ESEGUIRE:")
    print("   1. Assicurati che l'applicazione sia in esecuzione su http://localhost:8000")
    print("   2. Modifica BASE_URL se necessario")
    print("   3. Controlla che python requests sia installato: pip install requests")
    
    print("\n📝 OUTPUT:")
    print("   Questo script eseguirà il flusso completo di autenticazione JWT")
    print("   e testerà gli endpoint amministrativi.")
    
    input("\nPremi INVIO per iniziare i test...")
    test_jwt_flow()
