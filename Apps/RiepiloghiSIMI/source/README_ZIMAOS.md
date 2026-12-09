# 🐳 Riepiloghi Web per ZimaOS

**Sistema di gestione ore, trasferte e costi dipendenti - Self-hosted su ZimaOS**

---

## 📋 Panoramica

Riepiloghi Web è una soluzione completa per la gestione del personale, ottimizzata per **ZimaOS**, una distribuzione Linux focalizzata sulla privacy e l'autonomia.

### ✨ Caratteristiche Principali

- ✅ **Export/Import Database completo** - Backup e restore in formato JSON
- ✅ **Gestione utenti e gruppi** - Autenticazione sicura con JWT
- ✅ **Calcolo ore e trasferte** - Automatizzato per ogni mese
- ✅ **Costi dipendenti (PDF)** - Importazione e confronto automatico
- ✅ **Zone geografiche** - Gestione tariffe di trasferta
- ✅ **Reportistica avanzata** - Export Excel/CSV con importi dettagliati

---

## 🚀 Installazione Rapida (ZimaOS)

### Prerequisiti

```bash
# Verifica Docker e Docker Compose
docker --version
docker compose version  # o docker-compose --version
```

### 1. Clona il Progetto

```bash
cd /home/user/software/riepiloghi_webv6/riepiloghi_web
```

### 2. Copia e Configura `.env`

```bash
cp .env.example .env
nano .env  # Modifica le variabili
```

**Variabili da personalizzare:**

```env
DB_PASSWORD=la_tua_password_sicura_123!  # Minimo 12 caratteri
SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(64))")
```

### 3. Avvia i Servizi

```bash
# Build e avvio (primo avvio)
docker compose up -d --build

# Controllo stato
docker compose ps

# Log in tempo reale
docker compose logs -f web
```

### 4. Accesso

Apri il browser e vai su:

- **HTTP:** `http://<IP_DEL_TUO_PC>/mesi`
- **HTTPS (opzionale):** `https://riepiloghi.local/mesi`

**Login predefinito:**
- Username: `admin`
- Password: *(creala al primo accesso)*

---

## 📁 Struttura dei Dati

### Volumi Docker Persistenti

| Volume | Contenuto | Backup Consigliato |
|--------|-----------|-------------------|
| `db_data` | Database PostgreSQL | **Sì** (già incluso in export/import) |
| `static_data` | Upload utente, backup | Sì |

### Backup Manuale

```bash
# Backup completo (export database JSON)
docker compose exec web python app/db_backup.py --export > /backup/riepiloghi_$(date +%Y%m%d).json

# Restore da backup
docker compose exec -T web python app/db_backup.py --import < /backup/riepiloghi_20241207.json
```

---

## 🔧 Configurazione Avanzata

### Reverse Proxy (Opzionale)

Se vuoi usare HTTPS con un dominio interno:

1. **Modifica `n_nginx/nginx.conf`:**
   ```nginx
   server_name riepiloghi.local;  # Il tuo hostname di rete
   ```

2. **Genera certificati SSL:**
   ```bash
   openssl req -x509 -nodes -days 365 \
     -newkey rsa:2048 \
     -keyout n_nginx/ssl/privkey.pem \
     -out n_nginx/ssl/fullchain.pem \
     -subj "/CN=riepiloghi.local"
   ```

3. **Aggiungi `/etc/hosts` sui client:**
   ```bash
   echo "192.168.1.XX riepiloghi.local" | sudo tee -a /etc/hosts
   ```

### Accesso Diretto (senza Nginx)

Disabilita il servizio nginx:

```bash
docker compose stop nginx
# Ora accedi a http://localhost:8000/mesi
```

---

## 🔐 Sicurezza per ZimaOS

### Best Practices

1. **Cambia password predefinite:**
   - `DB_PASSWORD` in `.env`
   - Password utente admin al primo login

2. **Firewall di ZimaOS:**
   ```bash
   # Apri solo le porte necessarie
   sudo ufw allow from 192.168.1.0/24 to any port 80,443
   sudo ufw deny from any to any port 80,443
   ```

3. **Backup regolari:**
   - Cron job giornaliero per export database
   - Backup volumi Docker su storage esterno

### Accesso Amministrativo

L'area amministrativa (`/admin`) richiede:
- Autenticazione utente admin
- JWT token (protezione API)
- CSRF protection

---

## 📊 Monitoraggio e Manutenzione

### Controllo Stato

```bash
# Tutti i container
docker compose ps

# Log di un servizio specifico
docker compose logs web --tail 50

# Reset completo (ATTENZIONE: perde dati!)
docker compose down -v
```

### Aggiornamenti

```bash
# Pull latest image e riavvia
docker compose pull
docker compose up -d
```

---

## 🛠️ Troubleshooting

### Database non accessibile

```bash
# Verifica stato database
docker compose exec db pg_isready -U riepiloghi

# Se necessario, resetta database (perdi tutti i dati!)
docker compose down -v
docker compose up -d
```

### Port 80/443 già in uso

Modifica `docker-compose.yml`:
```yaml
ports:
  - "8080:80"   # Porta alternativa
  - "8443:443"
```

### Nginx non avvia

```bash
# Verifica configurazione nginx
docker compose exec nginx nginx -t

# Rivedi errori di log
docker compose logs nginx --tail 100
```

---

## 📚 Documentazione Completa

- **API Admin:** `/api/admin/` (JWT protected)
- **Export Database:** `app/db_backup.py`
- **Template HTML:** `app/templates/admin/`
- **Configurazione:** `.env.example`, `docker-compose.yml`

---

## 🆘 Supporto e Contributi

Per problemi o suggerimenti:
1. Controlla i log: `docker compose logs -f`
2. Verifica la configurazione: `docker compose config`
3. Apri issue su GitHub (se disponibile)

---

**Versione:** 6.5  
**Ultimo aggiornamento:** Dicembre 2024  
**Licenza:** MIT / Open Source  

---

## 🎯 Checklist Post-Installazione

- [ ] Cambia `DB_PASSWORD` in `.env`
- [ ] Genera nuova `SECRET_KEY`
- [ ] Crea utente admin con password sicura
- [ ] Configura backup automatico (cron)
- [ ] Testa export/import database
- [ ] Verifica accesso da rete locale
- [ ] Disabilita servizi non necessari

---

**Buon lavoro! 🚀**
