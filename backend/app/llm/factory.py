from langchain_core.language_models.chat_models import BaseChatModel
from app.core.config import settings

def obter_llm() -> BaseChatModel:
    """
    Factory que inicializa o LLM de forma agnóstica baseada nas configurações
    do arquivo .env (Ollama, OpenAI, Anthropic, etc.).
    """
    provider = settings.LLM_PROVIDER.lower()
    model_name = settings.LLM_MODEL_NAME

    if provider == "ollama":
        # Importações locais para evitar carregar dependências desnecessárias
        from langchain_community.chat_models import ChatOllama
        return ChatOllama(
            model=model_name,
            base_url=settings.OLLAMA_BASE_URL,
            temperature=0.0 # Temperatura baixa para manter a triagem rigorosa e determinística
        )
        
    elif provider == "openai":
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(
            model=model_name,
            api_key=settings.OPENAI_API_KEY,
            temperature=0.0
        )
        
    elif provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(
            model_name=model_name,
            api_key=settings.ANTHROPIC_API_KEY,
            temperature=0.0
        )
        
    else:
        raise ValueError(f"Provedor de LLM não suportado: {provider}")
