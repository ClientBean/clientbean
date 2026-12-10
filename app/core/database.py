from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import declarative_base, sessionmaker

from app.core.config import get_settings

DATABASE_URL = get_settings().database_url
IS_SQLITE = DATABASE_URL.startswith("sqlite")

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    connect_args={"check_same_thread": False, "timeout": 30} if IS_SQLITE else {},
)

if IS_SQLITE:
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _record):
        # WAL lets the dashboard read while hunts write.
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def test_db_connection():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return True


def ensure_schema(bind=None) -> None:
    """Create missing tables and add missing columns, so old databases upgrade in place."""
    import app.models.entities  # noqa: F401
    from sqlalchemy import inspect
    from sqlalchemy.schema import CreateColumn

    bind = bind or engine
    Base.metadata.create_all(bind=bind)
    insp = inspect(bind)
    missing = []
    for table in Base.metadata.sorted_tables:
        have = {c["name"] for c in insp.get_columns(table.name)}
        missing += [(table.name, col) for col in table.columns if col.name not in have]
    if not missing:
        return

    def _apply(conn):
        for table_name, col in missing:
            ddl = str(CreateColumn(col).compile(dialect=conn.dialect))
            if conn.dialect.name == "sqlite":  # SQLite cannot add a column whose default is computed
                ddl = ddl.replace(" DEFAULT CURRENT_TIMESTAMP", "")
            conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {ddl}"))

    if hasattr(bind, "begin") and bind is engine:
        with bind.begin() as conn:
            _apply(conn)
    else:
        _apply(bind)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
