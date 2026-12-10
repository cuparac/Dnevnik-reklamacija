"""Alembic okruženje serverske (PostgreSQL) baze. Konekciju prosleđuje ``server_db.migrate``."""

from alembic import context

from reklamacije.infrastructure.database.models import AttachmentBase, Base
from reklamacije.infrastructure.server_db.models import ServerBase

connection = context.config.attributes.get("connection")
if connection is None:
    raise RuntimeError("Serverske migracije se pokreću isključivo kroz server_db.migrate.")

context.configure(connection=connection, target_metadata=[Base.metadata, AttachmentBase.metadata, ServerBase.metadata],
                  compare_type=True, version_table="alembic_version_server")
with context.begin_transaction():
    context.run_migrations()
