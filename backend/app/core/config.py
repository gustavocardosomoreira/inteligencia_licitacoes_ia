import os
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    """
    Configurações globais do sistema carregadas a partir de variáveis de ambiente (.env)
    """
    # Provedor do LLM: "ollama", "openai", "anthropic", etc.
    LLM_PROVIDER: str = "ollama"
    
    # Nome do modelo a ser utilizado (ex: llama3, gpt-4o, claude-3-5-sonnet)
    LLM_MODEL_NAME: str = "llama3"
    
    # URL do Ollama caso seja executado localmente
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    
    # Chaves de API para provedores pagos (opcionais no desenvolvimento local)
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""

    # ID da pasta do backup no Google Drive (opcional)
    GOOGLE_DRIVE_FOLDER_ID: str = ""

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"

settings = Settings()
