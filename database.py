import os
from sqlmodel import SQLModel, Session, create_engine
from sqlalchemy import text

database_url = os.environ.get("DATABASE_URL")
if database_url:
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    sqlite_uri = database_url
else:
    sqlite_uri = "sqlite:///gophigo.db"

engine = create_engine(sqlite_uri)


def get_session():
    with Session(engine) as session:
        yield session


def run_safe_schema_migrations() -> None:
    """Create missing tables and safely add any new columns without dropping data."""
    SQLModel.metadata.create_all(engine)

    alter_statements = [
        "ALTER TABLE author ADD COLUMN slug VARCHAR;",
        "ALTER TABLE author ADD COLUMN is_hidden BOOLEAN DEFAULT FALSE;",
        "ALTER TABLE author ADD COLUMN book_id VARCHAR;",
        "ALTER TABLE author ADD COLUMN author_reg_no VARCHAR;",
        "ALTER TABLE author ADD COLUMN nida_number VARCHAR;",
        "ALTER TABLE author ADD COLUMN nida_doc_url VARCHAR;",
        "ALTER TABLE author ADD COLUMN tin_number VARCHAR;",
        "ALTER TABLE author ADD COLUMN tin_doc_url VARCHAR;",
        "ALTER TABLE author ADD COLUMN kyc_status VARCHAR DEFAULT 'Pending Verification';",
        "ALTER TABLE product ADD COLUMN religion VARCHAR;",
        "ALTER TABLE product ADD COLUMN sub_category VARCHAR;",
        "ALTER TABLE product ADD COLUMN year_of_study VARCHAR;",
        "ALTER TABLE product ADD COLUMN language VARCHAR;",
        "ALTER TABLE product ADD COLUMN media_type VARCHAR;",
        "ALTER TABLE product ADD COLUMN trailer_url VARCHAR;",
        "ALTER TABLE product ADD COLUMN duration VARCHAR;",
        "ALTER TABLE product ADD COLUMN cast_or_artist VARCHAR;",
        "ALTER TABLE product ADD COLUMN region VARCHAR;",
        "ALTER TABLE product ADD COLUMN district VARCHAR;",
        "ALTER TABLE product ADD COLUMN venue_type VARCHAR;",
        "ALTER TABLE product ADD COLUMN address VARCHAR;",
        "ALTER TABLE purchase ADD COLUMN created_at TIMESTAMP;",
        "ALTER TABLE purchase ADD COLUMN snippe_ref VARCHAR;",
        "ALTER TABLE purchase ADD COLUMN amount_paid FLOAT;",
        "ALTER TABLE purchase ADD COLUMN supporter_tier VARCHAR DEFAULT 'Standard';",
        "ALTER TABLE purchase ADD COLUMN referrer_id INTEGER;",
        "ALTER TABLE purchase ADD COLUMN referral_commission FLOAT DEFAULT 0.0;",
        "ALTER TABLE purchase ADD COLUMN room_id INTEGER;",
        "ALTER TABLE purchase ADD COLUMN check_in_date VARCHAR;",
        "ALTER TABLE purchase ADD COLUMN nights INTEGER DEFAULT 1;",
        "ALTER TABLE customer ADD COLUMN avatar_url VARCHAR;",
        "ALTER TABLE purchase ADD COLUMN rooms_booked INTEGER DEFAULT 1;",
    ]

    with engine.connect() as conn:
        for stmt in alter_statements:
            try:
                conn.execute(text(stmt))
                conn.commit()
            except Exception:
                conn.rollback()
