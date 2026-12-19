from collections.abc import Generator
from datetime import UTC, datetime

from sqlalchemy import JSON, Engine, create_engine, event, inspect, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings

# Yerel ve özel ağdaki Postgres TLS zorlamaz. Render'ın dış adresi zorunlu kılar.
_LOCAL_DB_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _requires_tls(host: str) -> bool:
    name = host.lower().strip("[]")
    if (
        not name
        or name in _LOCAL_DB_HOSTS
        or name.startswith("localhost")
        or "." not in name
        or name.endswith(".internal")
    ):
        return False
    parts = name.split(".")
    if len(parts) == 4 and all(part.isdigit() for part in parts):
        octets = [int(part) for part in parts]
        if any(octet > 255 for octet in octets):
            return True
        if octets[0] in {10, 127}:
            return False
        if octets[0] == 192 and octets[1] == 168:
            return False
        if octets[0] == 172 and 16 <= octets[1] <= 31:
            return False
    return True


def normalize_database_url(raw: str) -> str:
    """Render adresini psycopg 3 sürücüsüne çevirir.

    `postgres://` ve `postgresql://` SQLAlchemy'de psycopg2 arar; Python 3.14
    kurulumunda sürücü psycopg 3'tür. Dış adreslere `sslmode=require` eklenir.
    İç ağ (`dpg-…`, noktası yok) ve yerel adreslerde parola yeniden kodlanmaz.
    """
    url = (raw or "").strip()
    if not url:
        raise RuntimeError(
            "DATABASE_URL boş. Yerel için sqlite:///./fiyatradar.db kullanın."
        )
    scheme, sep, rest = url.partition("://")
    if sep:
        folded = scheme.lower()
        if folded == "postgres":
            url = "postgresql+psycopg://" + rest
        elif folded == "postgresql+psycopg2":
            url = "postgresql+psycopg://" + rest
        elif folded == "postgresql":
            url = "postgresql+psycopg://" + rest
    if not url.startswith("postgresql"):
        return url

    parsed = make_url(url)
    if "sslmode" in parsed.query or not _requires_tls(parsed.host or ""):
        return url
    secured = parsed.update_query_dict({"sslmode": "require"})
    return secured.render_as_string(hide_password=False)


_url = make_url(normalize_database_url(settings.DATABASE_URL))
IS_SQLITE = _url.get_backend_name() == "sqlite"

if IS_SQLITE:
    engine = create_engine(_url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
else:
    # Render boştaki bağlantıyı düşürür; pre_ping kopuğu sorgudan önce anlar.
    # Ücretsiz Postgres tavanı dar olduğu için havuz küçük tutulur.
    engine = create_engine(
        _url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=2,
        pool_recycle=280,
        connect_args={"connect_timeout": 10, "application_name": "fiyatradar"},
    )


def assert_runtime_config() -> None:
    """Canlı veritabanında kısa imza anahtarıyla açılmayı engeller."""
    if IS_SQLITE:
        return
    if len(settings.SECRET_KEY) < 32:
        raise RuntimeError(
            "PostgreSQL ile çalışırken SECRET_KEY en az 32 karakter olmalı. "
            "Değeri ortam değişkeninden verin; kaynak koda yazmayın."
        )

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(UTC)


# SQLAlchemy 2.0.36 + Python 3.14: `Mapped[X | None]` / `Optional[X]` çöküyor.
# Boş bırakılabilir sütunlarda `Mapped[X]` + `nullable=True` kullanın.
class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _add_missing_columns(bind: Engine) -> None:
    """Var olan tablolara sonradan eklenen boş bırakılabilir sütunları ekler. Veri silmez."""
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())
    preparer = bind.dialect.identifier_preparer
    with bind.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing_tables:
                continue
            present = {column["name"] for column in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in present or not column.nullable:
                    continue
                conn.execute(
                    text(
                        f"ALTER TABLE {preparer.quote(table.name)} "
                        f"ADD COLUMN {preparer.quote(column.name)} "
                        f"{column.type.compile(dialect=bind.dialect)}"
                    )
                )
    for table in Base.metadata.sorted_tables:
        for index in table.indexes:
            index.create(bind=bind, checkfirst=True)


def init_db(bind: Engine | None = None) -> None:
    import app.models  # noqa: F401

    target = bind or engine
    Base.metadata.create_all(bind=target)
    _add_missing_columns(target)
