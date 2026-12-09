#!/usr/bin/env python3
"""
Generatore di SECRET_KEY per Riepiloghi Web (ZimaOS)

Esegui: python generate_secret_key.py > .env
Poi aggiungi le altre variabili d'ambiente.
"""

import secrets
import os

def main():
    """Genera una chiave sicura da 64 byte (512 bit)."""
    
    # Genera SECRET_KEY
    secret_key = secrets.token_hex(64)
    
    print("=" * 70)
    print("🔐 Riepiloghi Web - Generatore di Chiavi Sicure")
    print("=" * 70)
    print()
    print("SECRET_KEY (copia e incolla in .env):")
    print("-" * 70)
    print(secret_key)
    print("-" * 70)
    print()
    print("⚠️  IMPORTANTE:")
    print("   - Questa chiave è CRITICA per la sicurezza delle sessioni!")
    print("   - NON condividerla con altri utenti")
    print("   - Cambiala regolarmente (ogni 6-12 mesi)")
    print()
    print("📋 Variabili d'ambiente consigliate:")
    print("-" * 70)
    print("""
# .env file per Riepiloghi Web

DB_USER=riepiloghi
DB_PASSWORD=tua_password_sicura_minimo_12_caratteri!
SECRET_KEY=<copia_la_chiave_generata_qui>
DEBUG=false
LOG_LEVEL=INFO
HTTPS_ONLY=false
""")
    print("=" * 70)
    
    # Salva in file opzionale
    if os.path.exists('.env'):
        print("\n⚠️  Esiste già un file .env. Non sovrascriverlo manualmente.")
    else:
        print("\n💡 Suggerimento: Esegui 'python generate_secret_key.py > .env'")

if __name__ == "__main__":
    main()
