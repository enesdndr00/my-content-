"""Faz 15: PostgreSQL adres düzeni, şema derlemesi ve Render blueprint."""

from pathlib import Path

import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateTable

from app.core import database
from app.core.config import settings
from app.core.database import assert_runtime_config, normalize_database_url
from app.main import FRONTEND_DIR
from app.models.competitor import ReviewBatch
from app.models.product import Product
from app.models.user import User

ROOT = Path(__file__).resolve().parents[2]
RENDER_YAML = (ROOT / "render.yaml").read_text(encoding="utf-8")


def test_postgres_scheme_becomes_psycopg3_without_touching_internal_host():
    raw = "postgres://fiyatradar:gizli%40sifre@dpg-abc123-a:5432/fiyatradar"
    normalized = normalize_database_url(raw)
    parsed = make_url(normalized)
    assert parsed.drivername == "postgresql+psycopg"
    assert parsed.host == "dpg-abc123-a"
    assert parsed.port == 5432
    assert parsed.database == "fiyatradar"
    assert parsed.password == "gizli@sifre"
    assert "sslmode" not in parsed.query
    assert normalize_database_url(normalized) == normalized


def test_external_render_host_requires_tls_and_keeps_password():
    raw = "postgresql://fiyatradar:p%2Fss@dpg-abc.frankfurt-postgres.render.com/fiyatradar"
    normalized = normalize_database_url(raw)
    parsed = make_url(normalized)
    assert parsed.drivername == "postgresql+psycopg"
    assert parsed.password == "p/ss"
    assert parsed.query["sslmode"] == "require"
    assert normalize_database_url(normalized) == normalized


def test_explicit_sslmode_is_left_alone():
    raw = "postgresql://kullanici:sifre@db.ornek.com/fiyatradar?sslmode=disable"
    normalized = normalize_database_url(raw)
    assert normalized.startswith("postgresql+psycopg://")
    assert "sslmode=disable" in normalized
    assert make_url(normalized).query["sslmode"] == "disable"


@pytest.mark.parametrize(
    "raw",
    [
        "sqlite:///./fiyatradar.db",
        "postgresql://k:s@127.0.0.1:5432/fiyatradar",
        "postgresql://k:s@localhost/fiyatradar",
        "postgresql://k:s@10.0.0.8/fiyatradar",
        "postgresql://k:s@192.168.1.9/fiyatradar",
        "postgresql://k:s@172.17.0.2/fiyatradar",
        "postgresql://k:s@dpg-abc-a.frankfurt-postgres.render.internal/fiyatradar",
    ],
)
def test_local_and_private_hosts_do_not_force_tls(raw: str):
    parsed = make_url(normalize_database_url(raw))
    assert "sslmode" not in parsed.query


def test_blank_database_url_is_rejected():
    with pytest.raises(RuntimeError, match="DATABASE_URL boş"):
        normalize_database_url("  ")


def test_scheme_case_is_normalized():
    internal = make_url(normalize_database_url("Postgres://k:s@dpg-abc-a/fiyatradar"))
    external = make_url(normalize_database_url("PostgreSQL://k:s@db.ornek.com/fiyatradar"))
    assert internal.drivername == "postgresql+psycopg"
    assert "sslmode" not in internal.query
    assert external.drivername == "postgresql+psycopg"
    assert external.query["sslmode"] == "require"


def test_psycopg2_scheme_is_rewritten():
    parsed = make_url(normalize_database_url("postgresql+psycopg2://k:s@dpg-abc-a/fiyatradar"))
    assert parsed.drivername == "postgresql+psycopg"


def test_tests_stay_on_sqlite():
    assert database.IS_SQLITE is True
    assert database.engine.dialect.name == "sqlite"


def test_postgres_refuses_short_secret(monkeypatch):
    monkeypatch.setattr(database, "IS_SQLITE", False)
    monkeypatch.setattr(settings, "SECRET_KEY", "kisa-anahtar")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        assert_runtime_config()


def test_postgres_accepts_long_secret(monkeypatch):
    monkeypatch.setattr(database, "IS_SQLITE", False)
    monkeypatch.setattr(settings, "SECRET_KEY", "k" * 32)
    assert_runtime_config()


def test_sqlite_allows_empty_secret_at_startup(monkeypatch):
    monkeypatch.setattr(database, "IS_SQLITE", True)
    monkeypatch.setattr(settings, "SECRET_KEY", "")
    assert_runtime_config()


def test_postgres_ddl_uses_jsonb_and_tenant_cascade():
    from sqlalchemy.dialects.postgresql.psycopg import PGDialect_psycopg

    dialect = PGDialect_psycopg()
    reviews = str(CreateTable(ReviewBatch.__table__).compile(dialect=dialect))
    products = str(CreateTable(Product.__table__).compile(dialect=dialect))
    users = str(CreateTable(User.__table__).compile(dialect=dialect))
    assert "JSONB" in reviews
    assert "ON DELETE CASCADE" in products
    assert "freemium" in users
    assert "pro" in users


def test_render_blueprint_pins_runtime_database_and_secrets_outside_the_repo():
    assert "runtime: python" in RENDER_YAML
    assert 'value: "3.14.10"' in RENDER_YAML
    assert 'postgresMajorVersion: "16"' in RENDER_YAML
    assert "GEMINI_API_KEY" in RENDER_YAML
    assert "SECRET_KEY" in RENDER_YAML
    assert "generateValue: true" in RENDER_YAML
    assert "property: connectionString" in RENDER_YAML
    assert "healthCheckPath: /api/health" in RENDER_YAML
    assert "region: frankfurt" in RENDER_YAML
    assert "ipAllowList: []" in RENDER_YAML
    assert "--port $PORT" in RENDER_YAML
    assert "rootDir:" not in RENDER_YAML
    assert "AIza" not in RENDER_YAML
    lowered = RENDER_YAML.lower()
    assert "sk-" not in lowered
    assert "password:" not in lowered


def test_frontend_stays_beside_backend_for_the_single_service():
    assert FRONTEND_DIR.name == "frontend"
    assert (FRONTEND_DIR / "index.html").is_file()
    assert (FRONTEND_DIR / "login.html").is_file()
    assert (FRONTEND_DIR / "css" / "app.css").stat().st_size > 1000
