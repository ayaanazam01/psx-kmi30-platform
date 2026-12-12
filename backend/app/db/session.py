import os
import shutil
from pathlib import Path
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker, declarative_base
from backend.app.core.config import settings

_ROOT_DIR = Path(__file__).resolve().parents[3]
_db_url = settings.DATABASE_URL

if _db_url.startswith("sqlite:///./"):
    _rel_path = _db_url.replace("sqlite:///./", "", 1)
    _src_db = _ROOT_DIR / _rel_path
    if os.environ.get("VERCEL"):
        _tmp_db = Path("/tmp") / _src_db.name
        if _src_db.exists() and (
            not _tmp_db.exists() or _tmp_db.stat().st_size != _src_db.stat().st_size
        ):
            shutil.copy2(_src_db, _tmp_db)
        _db_url = f"sqlite:///{_tmp_db.as_posix()}"
    else:
        _db_url = f"sqlite:///{_src_db.as_posix()}"

connect_args = {}
if _db_url.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(_db_url, connect_args=connect_args)

if _db_url.startswith("sqlite"):
    @event.listens_for(Engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
        except Exception:
            pass
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA synchronous=NORMAL")
        except Exception:
            pass
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


OFFICIAL_PSX_SECTORS = [
    {"code": "CEMENT", "name": "Cement", "description": "Cement manufacturers and building materials"},
    {"code": "FERTILIZER", "name": "Fertilizer", "description": "Chemical fertilizers and agronomic inputs"},
    {"code": "E_AND_P", "name": "Oil & Gas Exploration Companies", "description": "Upstream hydrocarbon exploration and extraction"},
    {"code": "OMC", "name": "Oil & Gas Marketing Companies", "description": "Downstream petroleum marketing and distribution"},
    {"code": "REFINERY", "name": "Refinery", "description": "Crude oil refining and secondary processing"},
    {"code": "POWER", "name": "Power Generation & Distribution", "description": "Independent power producers and electric utilities"},
    {"code": "COMMERCIAL_BANKS", "name": "Commercial Banks", "description": "Islamic and conventional banking institutions"},
    {"code": "TECH_AND_COMM", "name": "Technology & Communication", "description": "IT services, software export, and telecom"},
    {"code": "PHARMA", "name": "Pharmaceuticals", "description": "Formulations, active pharmaceutical ingredients, and healthcare"},
    {"code": "AUTOMOBILE_ASSEMBLER", "name": "Automobile Assembler", "description": "Passenger car, commercial vehicle, and 3-wheeler assemblers"},
    {"code": "AUTOMOBILE_PARTS", "name": "Automobile Parts & Accessories", "description": "Auto parts and precision engineering components"},
    {"code": "TEXTILE_COMPOSITE", "name": "Textile Composite", "description": "Integrated spinning, weaving, and garment manufacturers"},
    {"code": "FOOD_AND_P_CARE", "name": "Food & Personal Care Products", "description": "FMCG, dairy, confectionery, and personal hygiene"},
    {"code": "ENGINEERING", "name": "Engineering", "description": "Heavy electrical equipment, steel, and appliances"},
    {"code": "MISCELLANEOUS", "name": "Miscellaneous", "description": "Diversified conglomerates and consumer packaging"},
]


def ensure_phase7_schema() -> None:
    """Idempotently add Phase 7 quarterly/point-in-time columns and backfill publication_date."""
    with engine.begin() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(financial_statements)").fetchall()}
        if not cols:
            return
        if "is_cumulative_ytd" not in cols:
            conn.exec_driver_sql(
                "ALTER TABLE financial_statements ADD COLUMN is_cumulative_ytd INTEGER NOT NULL DEFAULT 0"
            )
        if "publication_date" not in cols:
            conn.exec_driver_sql(
                "ALTER TABLE financial_statements ADD COLUMN publication_date DATE"
            )
        conn.exec_driver_sql(
            "UPDATE financial_statements SET publication_date = filing_date WHERE publication_date IS NULL"
        )


def init_db() -> None:
    """Create all tables and seed official PSX sectors."""
    from backend.app.models import Sector
    Base.metadata.create_all(bind=engine)
    ensure_phase7_schema()
    db = SessionLocal()
    try:
        for sec_data in OFFICIAL_PSX_SECTORS:
            if not db.query(Sector).filter_by(code=sec_data["code"]).first():
                db.add(Sector(**sec_data))
        db.commit()
    finally:
        db.close()

