import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_raw_url = os.environ.get(
    "DATABASE_URL", "postgresql://user:pass@db:5432/predictor"
)

# psycopg v3 requires the +psycopg dialect
DATABASE_URL = _raw_url.replace("postgresql://", "postgresql+psycopg://", 1)

_engine = None
_session_factory = None


def get_engine():
    global _engine
    if _engine is None:
        _engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    return _engine


def get_session_factory():
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            autocommit=False, autoflush=False, bind=get_engine()
        )
    return _session_factory


def SessionLocal():
    return get_session_factory()()
