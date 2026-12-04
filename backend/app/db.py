import os
from sqlalchemy import URL, create_engine
from .release import validate_release
from sqlalchemy.orm import DeclarativeBase, sessionmaker

PRODUCTION = os.getenv('CINEATLAS_RUNTIME') == 'production'
if PRODUCTION:
    password = os.getenv('DB_PASSWORD', '')
    validate_release(os.getenv('CINEATLAS_WEB_ORIGINS', ''), os.getenv('CINEATLAS_COOKIE_SECURE', ''),
                     password, os.getenv('FORWARDED_ALLOW_IPS', '127.0.0.1'))
    database_url = URL.create('postgresql+psycopg', username='cineatlas', password=password,
                              host=os.getenv('CINEATLAS_DB_HOST', 'db'), port=int(os.getenv('CINEATLAS_DB_PORT', '5432')), database='cineatlas')
    options = {'connect_timeout': 5}
else:
    database_url = os.environ.get('DATABASE_URL', 'sqlite:///./cineatlas.db')
    options = {'check_same_thread': False} if database_url.startswith('sqlite') else {}
engine = create_engine(database_url, connect_args=options, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
class Base(DeclarativeBase):
    pass

def get_db():
    with SessionLocal() as db:
        yield db
