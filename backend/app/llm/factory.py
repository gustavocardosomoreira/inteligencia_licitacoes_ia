from typing import Optional
from langchain_core.language_models.chat_models import BaseChatModel
from app.core.config import settings
from app.llm.router import RouterLLM

def obter_llm(thread_id: Optional[str] = None) -> BaseChatModel:
    """
    Factory que inicializa o LLM de forma agnóstica baseada nas configurações
    do arquivo .env, retornando uma instância do RouterLLM com suporte a fallbacks.
    """
    return RouterLLM(models_config=settings.router_models_list, thread_id=thread_id)

