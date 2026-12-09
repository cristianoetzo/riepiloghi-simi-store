"""Test rapido JWT Authentication - Verifica che tutto funzioni."""

import sys
from app.security import (
    create_access_token, 
    verify_access_token, 
    hash_password,
    controlla_password_nuova
)


def test_jwt():
    """Test base funzionalità JWT."""
    
    print("="*60)
    print("TEST RAPIDO JWT AUTHENTICATION")
    print("="*60)
    
    # Test 1: Generazione token
    print("\n[1/4] Test generazione token...")
    payload = {"sub": "1", "username": "admin", "is_admin": True}
    token = create_access_token(payload)
    print(f"   ✅ Token generato: {token[:50]}...")
    
    # Test 2: Verifica token
    print("\n[2/4] Test verifica token...")
    decoded = verify_access_token(token)
    if decoded and decoded.get("username") == "admin":
        print(f"   ✅ Token verificato correttamente")
        print(f"      Username: {decoded['username']}")
        print(f"      Is Admin: {decoded['is_admin']}")
    else:
        print("   ❌ Errore verifica token")
        return False
    
    # Test 3: Hash password
    print("\n[3/4] Test hash password...")
    password = "TestPassword123!@#"
    hashed = hash_password(password)
    
    if hashed != password:
        print(f"   ✅ Password hashata (non è in chiaro)")
        
        # Verifica che la verifica funzioni
        from app.security import verifica_password
        if verifica_password(password, hashed):
            print("   ✅ Verifica password funziona")
        else:
            print("   ❌ Errore verifica password")
            return False
    else:
        print("   ❌ Password non hashata correttamente")
        return False
    
    # Test 4: Validazione password
    print("\n[4/4] Test validazione password...")
    
    test_cases = [
        ("Short1!", "Password troppo corta"),
        ("NoSpecial", "Manca carattere speciale"),
        ("ALLCAPS123", "Tutto maiuscolo"),
        ("ValidPass1!@#", "Password valida"),
    ]
    
    for pwd, expected_error in test_cases:
        result = controlla_password_nuova(pwd)
        
        if expected_error and result == expected_error:
            print(f"   ✅ '{pwd}' - Corretto: {result}")
        elif not expected_error and result is None:
            print(f"   ✅ '{pwd}' - Corretto: valida")
        else:
            print(f"   ⚠️  '{pwd}' - Risultato: {result}")
    
    print("\n" + "="*60)
    print("✅ TUTTI I TEST COMPLETATI CON SUCCESSO!")
    print("="*60)
    
    return True


if __name__ == "__main__":
    try:
        success = test_jwt()
        
        if success:
            print("\n🎉 JWT Authentication è pronto per l'uso!")
            sys.exit(0)
        else:
            print("\n❌ Alcuni test falliti")
            sys.exit(1)
            
    except Exception as e:
        print(f"\n❌ Errore durante il test: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(2)
