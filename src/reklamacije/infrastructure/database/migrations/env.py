"""Alembic okruženje. Konekciju uvek prosleđuje aplikacija (šifrovana baza)."""

from alembic import context

from reklamacije.infrastructure.database.models import Base

connection = context.config.attributes.get("connection")
if connection is None:
    raise RuntimeError("Migracije se pokreću isključivo iz aplikacije (migrate.py).")

context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True,
                  compare_type=True)
with context.begin_transaction():
    context.run_migrations()
