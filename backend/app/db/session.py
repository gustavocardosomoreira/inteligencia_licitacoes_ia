from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
import os

from app.db.models import Base

# Caminho para o banco de dados SQLite local
# Salvará o arquivo em inteligencia-licitacoes-ia/data/db/sqlite.db
DB_DIR = os.path.abspath(os.path.join(os.getcwd(), '..', 'data', 'db'))
DB_PATH = os.path.join(DB_DIR, 'sqlite.db')

# Garante que a pasta data/db/ exista fisicamente
os.makedirs(DB_DIR, exist_ok=True)

# URL de conexão com o SQLite
DATABASE_URL = f"sqlite:///{DB_PATH}"

# Cria o engine. O argumento check_same_thread=False é exigido pelo SQLite
# para permitir que múltiplas requisições do FastAPI usem a mesma conexão
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})

# Cria a fábrica de sessões do banco de dados
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def inicializar_banco():
    """Cria as tabelas no banco de dados se elas não existirem"""
    Base.metadata.create_all(bind=engine)

def get_db():
    """
    Função geradora (dependência) para obter uma sessão de banco de dados
    a cada requisição da API FastAPI e fechar após o uso.
    """
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()
