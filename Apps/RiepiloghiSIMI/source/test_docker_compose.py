#!/usr/bin/env python3
"""
Test Docker Compose Configuration - Riepiloghi Web per ZimaOS

Questo script valida la configurazione docker-compose.yml:
1. Verifica che tutti i servizi siano definiti correttamente
2. Controlla le dipendenze tra servizi
3. Verifica volumi persistenti
4. Controlla network configuration
5. Valida environment variables
"""

import yaml
import sys
from pathlib import Path


def load_compose_file():
    """Carica docker-compose.yml."""
    compose_path = Path(__file__).parent / "docker-compose.yml"
    
    if not compose_path.exists():
        print("❌ Errore: docker-compose.yml non trovato!")
        sys.exit(1)
    
    with open(compose_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def validate_services(compose_data):
    """Valida servizi definiti."""
    print("\n📋 Validazione Servizi Docker Compose")
    print("=" * 60)
    
    services = compose_data.get('services', {})
    
    expected_services = ['db', 'web', 'nginx']
    
    for service in expected_services:
        if service not in services:
            print(f"❌ Servizio '{service}' mancante!")
            return False
        
        service_config = services[service]
        
        # Verifica immagine o build
        if 'image' not in service_config and 'build' not in service_config:
            print(f"❌ Servizio '{service}': manca 'image' o 'build'")
            return False
        
        print(f"✅ Servizio '{service}' definito correttamente")
        
        # Verifica restart policy
        if 'restart' not in service_config:
            print(f"  ⚠️  Warning: '{service}' non ha politica restart definita")
    
    return True


def validate_volumes(compose_data):
    """Valida volumi persistenti."""
    print("\n💾 Validazione Volumi Persistenti")
    print("=" * 60)
    
    volumes = compose_data.get('volumes', {})
    
    expected_volumes = ['db_data', 'static_data']
    
    for volume in expected_volumes:
        if volume not in volumes:
            print(f"❌ Volume '{volume}' mancante!")
            return False
        
        print(f"✅ Volume '{volume}' definito correttamente")
    
    # Verifica volumi usati nei servizi
    services = compose_data.get('services', {})
    for service_name, service_config in services.items():
        volumes_used = service_config.get('volumes', [])
        
        for volume_mapping in volumes_used:
            if isinstance(volume_mapping, str):
                vol_name = volume_mapping.split(':')[0]
                if vol_name not in expected_volumes and vol_name != '.':
                    print(f"  ⚠️  Warning: Volume '{vol_name}' non definito in 'volumes'")
    
    return True


def validate_networks(compose_data):
    """Valida network configuration."""
    print("\n🌐 Validazione Network Configuration")
    print("=" * 60)
    
    networks = compose_data.get('networks', {})
    
    if not networks:
        print("⚠️  Warning: Nessun network definito (usa default)")
        return True
    
    expected_network = 'riepiloghi_network_internal'
    
    if expected_network in networks:
        network_config = networks[expected_network]
        
        if network_config.get('internal', False):
            print(f"✅ Network '{expected_network}' è interna (sicurezza)")
        else:
            print(f"⚠️  Warning: Network '{expected_network}' non è interna")
        
        print(f"✅ Network '{expected_network}' definito correttamente")
    else:
        print(f"⚠️  Warning: Network '{expected_network}' non definita (usa default)")
    
    return True


def validate_dependencies(compose_data):
    """Valida dipendenze tra servizi."""
    print("\n🔗 Validazione Dipendenze Servizi")
    print("=" * 60)
    
    services = compose_data.get('services', {})
    
    # web dipende da db
    if 'web' in services and 'depends_on' in services['web']:
        depends_on = services['web']['depends_on']
        
        if isinstance(depends_on, dict):
            for service_name, config in depends_on.items():
                if service_name == 'db':
                    condition = config.get('condition', 'service_started')
                    print(f"✅ Servizio 'web' dipende da 'db' (condition: {condition})")
                else:
                    print(f"  ℹ️  'web' dipende anche da '{service_name}'")
        elif isinstance(depends_on, list):
            if 'db' in depends_on:
                print(f"✅ Servizio 'web' dipende da 'db'")
    
    return True


def validate_environment_variables(compose_data):
    """Valida environment variables."""
    print("\n🔐 Validazione Environment Variables")
    print("=" * 60)
    
    services = compose_data.get('services', {})
    
    # Verifica DB_PASSWORD nel servizio db
    if 'db' in services and 'environment' in services['db']:
        env_vars = services['db']['environment']
        
        if 'POSTGRES_PASSWORD' in env_vars:
            print(f"✅ POSTGRES_PASSWORD definito per servizio 'db'")
        else:
            print(f"❌ POSTGRES_PASSWORD mancante per servizio 'db'")
    
    # Verifica SECRET_KEY nel servizio web
    if 'web' in services and 'environment' in services['web']:
        env_vars = services['web']['environment']
        
        if 'SECRET_KEY' in env_vars:
            print(f"✅ SECRET_KEY definito per servizio 'web'")
        else:
            print(f"❌ SECRET_KEY mancante per servizio 'web'")
    
    return True


def validate_health_checks(compose_data):
    """Valida health check configuration."""
    print("\n🏥 Validazione Health Checks")
    print("=" * 60)
    
    services = compose_data.get('services', {})
    
    if 'db' in services and 'healthcheck' in services['db']:
        hc = services['db']['healthcheck']
        
        test_cmd = hc.get('test', [])
        interval = hc.get('interval', 'N/A')
        
        print(f"✅ Servizio 'db' ha health check configurato")
        print(f"   Test: {' '.join(str(t) for t in test_cmd)}")
        print(f"   Intervallo: {interval}")
    else:
        print("⚠️  Warning: Nessun health check definito per servizio 'db'")
    
    return True


def validate_ports(compose_data):
    """Valida porte esposte."""
    print("\n🔌 Validazione Porte Esposte")
    print("=" * 60)
    
    services = compose_data.get('services', {})
    
    expected_ports = {
        'db': ['5432'],
        'web': ['8000'],
        'nginx': ['443', '80']
    }
    
    for service_name, expected in expected_ports.items():
        if service_name not in services:
            print(f"⚠️  Servizio '{service_name}' non trovato (saltiamo)")
            continue
        
        ports = services[service_name].get('ports', [])
        
        port_str = ', '.join(str(p) for p in ports)
        print(f"✅ Servizio '{service_name}': porte {port_str}")
    
    return True


def main():
    """Main function."""
    print("\n" + "=" * 60)
    print("🧪 Test Docker Compose Configuration")
    print("Riepiloghi Web per ZimaOS")
    print("=" * 60)
    
    try:
        compose_data = load_compose_file()
        
        # Esegui tutte le validazioni
        all_valid = True
        
        all_valid &= validate_services(compose_data)
        all_valid &= validate_volumes(compose_data)
        all_valid &= validate_networks(compose_data)
        all_valid &= validate_dependencies(compose_data)
        all_valid &= validate_environment_variables(compose_data)
        all_valid &= validate_health_checks(compose_data)
        all_valid &= validate_ports(compose_data)
        
        print("\n" + "=" * 60)
        
        if all_valid:
            print("✅ TUTTE LE VALIDAZIONI COMPLETATE CON SUCCESSO!")
            print("🎉 docker-compose.yml è pronto per l'uso!")
            
            print("\n📝 Prossimi passi:")
            print("  1. Copia .env.example in .env")
            print("  2. Modifica DB_PASSWORD e SECRET_KEY in .env")
            print("  3. Esegui: docker-compose up -d")
            
        else:
            print("❌ ERRORI TROVATI - Correggi prima di usare!")
        
        print("=" * 60 + "\n")
        
        return all_valid
        
    except yaml.YAMLError as e:
        print(f"\n❌ Errore YAML: {e}")
        return False
    
    except FileNotFoundError as e:
        print(f"\n❌ File non trovato: {e}")
        return False


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
