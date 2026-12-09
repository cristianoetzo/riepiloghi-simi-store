"""Esempio di utilizzo dell'API REST con JWT Authentication."""

import requests
from datetime import datetime, timedelta


# =============================================================================
# Configurazione
# =============================================================================
BASE_URL = "http://localhost:8000/api"  # Cambia in produzione
USERNAME = "admin"
PASSWORD = "password123"  # Usa una password sicura!

# Token storage
ACCESS_TOKEN = None
REFRESH_TOKEN = None


def print_section(title):
    """Stampa un titolo separato."""
    print("\n" + "=" * 60)
    print(f" {title}")
    print("=" * 60)


def login():
    """Effettua il login e ottiene i token JWT."""
    print_section("LOGIN")
    
    url = f"{BASE_URL}/auth/login"
    data = {
        "username": USERNAME,
        "password": PASSWORD
    }
    
    response = requests.post(url, data=data)
    
    if response.status_code == 200:
        global ACCESS_TOKEN, REFRESH_TOKEN
        result = response.json()
        
        ACCESS_TOKEN = result.get("access_token")
        REFRESH_TOKEN = result.get("refresh_token")
        
        print(f"✅ Login riuscito!")
        print(f"   Username: {result.get('username')}")
        print(f"   User ID: {result.get('user_id')}")
        print(f"   Access Token (truncated): {ACCESS_TOKEN[:50]}...")
        print(f"   Refresh Token (truncated): {REFRESH_TOKEN[:50]}...")
        print(f"   Scadenza access token: {result.get('expires_in')} secondi")
        
        return True
    else:
        print(f"❌ Login fallito: {response.status_code}")
        print(f"   Detail: {response.text}")
        return False


def verify_token():
    """Verifica se un token è valido."""
    print_section("VERIFICA TOKEN")
    
    url = f"{BASE_URL}/auth/verify"
    headers = {"Authorization": f"Bearer {ACCESS_TOKEN}"}
    
    response = requests.get(url, headers=headers)
    
    if response.status_code == 200:
        result = response.json()
        print(f"✅ Token valido!")
        print(f"   User ID: {result.get('user_id')}")
        print(f"   Username: {result.get('username')}")
        print(f"   Scadenza rimanente: {result.get('expires_in')} secondi")
        return True
    else:
        print(f"❌ Token non valido o scaduto: {response.status_code}")
        return False


def refresh_token():
    """Rigenera l'access_token usando il refresh_token."""
    print_section("REFRESH TOKEN")
    
    url = f"{BASE_URL}/auth/refresh"
    headers = {"Authorization": f"Bearer {REFRESH_TOKEN}"}
    
    response = requests.post(url, headers=headers)
    
    if response.status_code == 200:
        result = response.json()
        
        global ACCESS_TOKEN
        ACCESS_TOKEN = result.get("access_token")
        
        print(f"✅ Refresh riuscito!")
        print(f"   Nuovo Access Token (truncated): {ACCESS_TOKEN[:50]}...")
        print(f"   Scadenza: {result.get('expires_in')} secondi")
        return True
    else:
        print(f"❌ Refresh fallito: {response.status_code}")
        print(f"   Detail: {response.text}")
        return False


def logout():
    """Disconnette l'utente."""
    print_section("LOGOUT")
    
    url = f"{BASE_URL}/auth/logout"
    headers = {"Authorization": f"Bearer {ACCESS_TOKEN}"}
    
    response = requests.post(url, headers=headers)
    
    if response.status_code == 200:
        print(f"✅ Logout effettuato!")
        return True
    else:
        print(f"❌ Logout fallito: {response.status_code}")
        return False


def get_user_info():
    """Esempio di chiamata a un endpoint protetto (da implementare)."""
    print_section("ENDPOINT PROTETTO")
    
    # Questo è solo un esempio - l'endpoint reale deve essere implementato
    url = f"{BASE_URL}/api/utente/info"  # Endpoint ipotetico
    
    headers = {
        "Authorization": f"Bearer {ACCESS_TOKEN}",
        "Content-Type": "application/json"
    }
    
    try:
        response = requests.get(url, headers=headers)
        
        if response.status_code == 200:
            result = response.json()
            print(f"✅ Richiesta riuscita!")
            # print(f"   Risposta: {result}")
            return True
        else:
            print(f"❌ Richiesta fallita: {response.status_code}")
            print(f"   Detail: {response.text}")
            return False
    except Exception as e:
        print(f"⚠️  Endpoint non implementato o errore: {e}")
        return True  # Non è un errore se l'endpoint non esiste


def main():
    """Esegue tutti gli esempi di utilizzo."""
    
    print("\n📋 Riepiloghi Web - API Usage Examples")
    print(f"Base URL: {BASE_URL}\n")
    
    # 1. Login
    if not login():
        return
    
    # 2. Verifica token
    verify_token()
    
    # 3. Refresh token (simula scadenza)
    refresh_token()
    
    # 4. Verifica nuovo token
    verify_token()
    
    # 5. Logout
    logout()


if __name__ == "__main__":
    main()
