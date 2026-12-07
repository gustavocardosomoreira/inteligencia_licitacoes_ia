import os
from typing import List, Dict, Any, Optional
from pydantic import model_validator
from pydantic_settings import BaseSettings

DEFAULT_DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS = 7 * 24 * 60 * 60


class Settings(BaseSettings):
    """
    Configurações globais do sistema carregadas a partir de variáveis de ambiente (.env)
    """
    # PostgreSQL connection URL in Railway production (SQLite is test-only).
    DATABASE_URL: Optional[str] = None

    # Persistent root for AGY conversation trajectories. Railway should point
    # this at its mounted volume; the application derives one directory per
    # workspace and persists that exact path alongside the conversation ID.
    AGY_STORAGE_DIR: Optional[str] = None

    # Collective Workspace document exports run in a separate worker service.
    # The backend talks to its private HTTP endpoint only when the artifact is
    # ready; the worker owns this filesystem and never publishes its paths to
    # the shared Procurement cache.
    DOWNLOAD_WORKER_URL: Optional[str] = None
    DOWNLOAD_WORKER_TOKEN: str = ""
    DOWNLOAD_EXPORT_STORAGE_DIR: Optional[str] = None
    DOWNLOAD_EXPORT_WORKERS: int = 2
    DOWNLOAD_EXPORT_MAX_CANDIDATES: int = 50
    DOWNLOAD_EXPORT_MAX_DOCUMENT_BYTES: int = 25 * 1024 * 1024
    DOWNLOAD_EXPORT_MAX_PACKAGE_BYTES: int = 250 * 1024 * 1024
    DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS: int = DEFAULT_DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS
    DOWNLOAD_EXPORT_LEASE_SECONDS: int = 3 * 60
    DOWNLOAD_EXPORT_CLEANUP_INTERVAL_SECONDS: int = 60

    # Operational feature gate for adaptive Investigation/deep-analysis child
    # trajectories. The #94 architecture is implemented; environments may keep
    # the capability disabled until their runtime/cutover acceptance is complete.
    DEEP_ANALYSIS_ENABLED: bool = False
    
    # Origens de CORS permitidas (separadas por vírgula)
    ALLOWED_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    # Provedor do LLM: "ollama", "openai", "anthropic", etc.
    LLM_PROVIDER: str = "ollama"
    
    # Nome do modelo a ser utilizado (ex: llama3, gpt-4o, claude-3-5-sonnet)
    LLM_MODEL_NAME: str = "llama3"
    
    # URL do Ollama caso seja executado localmente
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    
    # Chaves de API para provedores pagos (opcionais no desenvolvimento local)
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    XIAOMI_MIMO_API_KEY: str = ""

    # ID da pasta do backup no Google Drive (opcional)
    GOOGLE_DRIVE_FOLDER_ID: str = ""

    # Configurações do Roteador de LLM
    LLM_ROUTER_MODELS: Optional[list[dict[str, Any]]] = None
    LLM_ROUTER_TIMEOUT: int = 30
    LLM_ROUTER_MAX_RETRIES: int = 1

    # Limites de Rate Limit por modelo (RPM = Requests Per Minute, RPD = Requests Per Day).
    # A chave "default" é usada como fallback quando o modelo não corresponde a nenhuma entrada.
    # Chaves do dicionário são substrings do nome do modelo (case-insensitive).
    LLM_RATE_LIMITS: Dict[str, Dict[str, int]] = {
        "ollama": {"RPM": 60, "RPD": 10000, "MAX_CONCURRENCY": 1},
        "xiaomi_mimo": {"RPM": 60, "RPD": 10000},
        "mimo": {"RPM": 60, "RPD": 10000},
        "openrouter/qwen/qwen-2.5-72b-instruct:free": {"RPM": 20, "RPD": 50},
        "openrouter/meta-llama/llama-3.1-8b-instruct:free": {"RPM": 20, "RPD": 50},
        "openrouter/google/gemma-3-9b-it:free": {"RPM": 20, "RPD": 50},
        "gemini/gemini-1.5-flash": {"RPM": 15, "RPD": 1500},
        "gemini/gemini-1.5-pro": {"RPM": 2, "RPD": 50},
        "gemini/gemini-2.0-flash": {"RPM": 15, "RPD": 1500},
        "default": {"RPM": 60, "RPD": 10000},
    }

    @model_validator(mode="after")
    def validate_download_export_policy(self):
        positive_fields = (
            "DOWNLOAD_EXPORT_WORKERS",
            "DOWNLOAD_EXPORT_MAX_CANDIDATES",
            "DOWNLOAD_EXPORT_MAX_DOCUMENT_BYTES",
            "DOWNLOAD_EXPORT_MAX_PACKAGE_BYTES",
            "DOWNLOAD_EXPORT_ARTIFACT_TTL_SECONDS",
            "DOWNLOAD_EXPORT_LEASE_SECONDS",
            "DOWNLOAD_EXPORT_CLEANUP_INTERVAL_SECONDS",
        )
        for field_name in positive_fields:
            if int(getattr(self, field_name)) <= 0:
                raise ValueError(f"{field_name} must be positive")
        if self.DOWNLOAD_EXPORT_MAX_PACKAGE_BYTES < self.DOWNLOAD_EXPORT_MAX_DOCUMENT_BYTES:
            raise ValueError(
                "DOWNLOAD_EXPORT_MAX_PACKAGE_BYTES must be greater than or equal to "
                "DOWNLOAD_EXPORT_MAX_DOCUMENT_BYTES"
            )
        return self


    @property
    def router_models_list(self) -> list[dict[str, Any]]:
        """
        Retorna a lista de modelos configurados para o roteador.
        Se LLM_ROUTER_MODELS não estiver definido, faz fallback para a configuração legado.
        """
        if self.LLM_ROUTER_MODELS is not None:
            return self.LLM_ROUTER_MODELS
            
        legacy_provider = self.LLM_PROVIDER.lower()
        model_config = {}
        
        if legacy_provider == "ollama":
            model_config = {
                "model": f"ollama/{self.LLM_MODEL_NAME}",
                "api_base": self.OLLAMA_BASE_URL,
                "temperature": 0.0
            }
        elif legacy_provider == "openai":
            model_config = {
                "model": f"openai/{self.LLM_MODEL_NAME}",
                "api_key": self.OPENAI_API_KEY,
                "temperature": 0.0
            }
        elif legacy_provider == "anthropic":
            model_config = {
                "model": f"anthropic/{self.LLM_MODEL_NAME}",
                "api_key": self.ANTHROPIC_API_KEY,
                "temperature": 0.0
            }
        else:
            model_config = {
                "model": "ollama/llama3",
                "api_base": self.OLLAMA_BASE_URL,
                "temperature": 0.0
            }
            
        return [model_config]

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
