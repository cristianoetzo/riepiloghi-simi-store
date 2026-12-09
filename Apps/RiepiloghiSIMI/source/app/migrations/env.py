"""Ambiente Alembic: usa la connessione passata dal programma (nessun file .ini)."""
from alembic import context

from app.models import Base

config = context.config
connection = config.attributes["connection"]

context.configure(
    connection=connection,
    target_metadata=Base.metadata,
    render_as_batch=True,       # SQLite: le modifiche alle tabelle passano da «batch»
    compare_type=True,
)
with context.begin_transaction():
    context.run_migrations()
