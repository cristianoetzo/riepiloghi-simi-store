#!/bin/bash
# =============================================================================
# Setup Rapido Riepiloghi Web per ZimaOS
# Esegui: bash setup_zimaos.sh
# =============================================================================

set -e  # Exit su errore

echo "========================================================================"
echo "🚀 Setup Rapido Riepiloghi Web per ZimaOS"
echo "========================================================================"
echo ""

# Colori per output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Funzione per stampare messaggi
print_info() {
    echo -e "${BLUE}➜${NC} $1"
}

print_success() {
    echo -e "${GREEN}✓${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}⚠️  $1"
}

# 1. Verifica prerequisiti
echo "📋 Controllo prerequisiti..."
echo ""

check_docker() {
    if ! command -v docker &> /dev/null; then
        print_warning "Docker non trovato! Installa Docker Desktop o Docker Engine."
        return 1
    fi
    
    if ! command -v docker-compose &> /dev/null && ! docker compose version &> /dev/null; then
        print_warning "Docker Compose non trovato!"
        return 1
    fi
    
    print_success "Prerequisiti Docker verificati ✓"
}

check_docker()
{
    if ! command -v docker &> /dev/null; then
        print_warning "Docker non trovato! Installa Docker Desktop o Docker Engine."
        return 1
    fi
    
    if ! command -v docker-compose &> /dev/null && ! docker compose version &> /dev/null; then
        print_warning "Docker Compose non trovato!"
        return 1
    fi
    
    print_success "Prerequisiti Docker verificati ✓"
}

check_docker

# 2. Genera SECRET_KEY
echo ""
print_info "Generazione SECRET_KEY sicura..."
python generate_secret_key.py > .env.new
mv .env.new .env
print_success "SECRET_KEY generata e salvata in .env ✓"

# 3. Verifica configurazione .env
echo ""
print_info "Verifica file .env..."

if [ ! -f ".env" ]; then
    print_warning "File .env non trovato!"
else
    # Controlla se DB_PASSWORD è stata modificata
    if grep -q "DB_PASSWORD=riepiloghi_secure_2024!" .env; then
        print_warning "⚠️  Password di default trovata! Cambiala in .env"
    else
        print_success "Password database configurata ✓"
    fi
    
    # Controlla se SECRET_KEY è stata generata
    if grep -q "SECRET_KEY=" .env; then
        print_success "SECRET_KEY presente ✓"
    else
        print_warning "⚠️  SECRET_KEY mancante in .env!"
        exit 1
    fi
fi

# 4. Crea directory necessarie
echo ""
print_info "Creazione directory..."

mkdir -p n_nginx/ssl
chmod 755 n_nginx/ssl
print_success "Directory create ✓"

# 5. Build immagine Docker
echo ""
print_info "Build immagine Docker (primo avvio)..."
docker compose build --no-cache
print_success "Immagine costruita ✓"

# 6. Avvia servizi
echo ""
print_info "Avvio servizi Docker..."
docker compose up -d
sleep 5

if docker compose ps | grep -q "Up"; then
    print_success "Tutti i servizi avviati ✓"
else
    print_warning "Alcuni servizi non sono in esecuzione!"
fi

# 7. Verifica stato
echo ""
print_info "Stato dei container:"
docker compose ps

# 8. Test connessione database
echo ""
print_info "Test connessione database..."
if docker compose exec db pg_isready -U riepiloghi &> /dev/null; then
    print_success "Database accessibile ✓"
else
    print_warning "⚠️  Database non risponde (inizializzazione in corso)..."
fi

# 9. Istruzioni finali
echo ""
echo "========================================================================"
echo "🎉 Setup completato con successo!"
echo "========================================================================"
echo ""
print_info "Accesso all'applicazione:"
echo "   URL: http://localhost/mesi"
echo "   Username: admin"
echo "   Password: (creala al primo accesso)"
echo ""
print_info "Comandi utili:"
echo "   docker compose logs -f web      # Log in tempo reale"
echo "   docker compose ps               # Stato servizi"
echo "   docker compose down             # Arresta tutto"
echo "   bash setup_zimaos.sh            # Ripeti lo setup"
echo ""
print_warning "⚠️  IMPORTANTE:"
echo "   1. Cambia immediatamente la password dell'utente 'admin'"
echo "   2. Configura backup regolari del database"
echo "   3. Verifica che .env non sia in git (aggiungi a .gitignore)"
echo ""
print_success "Buon lavoro! 🚀"
echo "========================================================================"
