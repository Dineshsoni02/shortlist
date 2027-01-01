import os

from alembic import context
from sqlalchemy import create_engine, pool

from app.models import Base

url = context.config.attributes.get("url") or os.environ["DATABASE_URL_OWNER"]
engine = create_engine(url, poolclass=pool.NullPool, hide_parameters=True)
with engine.connect() as connection:
    # Migrations own constraints, indexes and policies. The models describe columns, so that
    # is what `alembic check` compares.
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        include_object=lambda _o, _n, kind, _r, _c: kind in {"table", "column"},
    )
    with context.begin_transaction():
        context.run_migrations()
