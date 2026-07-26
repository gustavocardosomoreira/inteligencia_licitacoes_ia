import os

class BaseDeConhecimento:
    """
    Serviço leve para injeção de contexto dos manuais (RAG simplificado).
    No futuro, pode ser expandido para usar ChromaDB ou FAISS caso
    existam milhares de documentos. Por enquanto, lê os arquivos em disco e injeta o texto.
    """
    def __init__(self, diretorio_base: str = "data/knowledge_base"):
        if os.path.isabs(diretorio_base):
            self.diretorio_base = diretorio_base
        else:
            self.diretorio_base = os.path.abspath(
                os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", diretorio_base)
            )
        
        # Garante que o diretório exista
        if not os.path.exists(self.diretorio_base):
            os.makedirs(self.diretorio_base, exist_ok=True)

    def obter_contexto(self) -> str:
        """
        Lê todos os arquivos .txt e .md da pasta knowledge_base e
        retorna o conteúdo compilado para ser injetado nos prompts do LLM.
        """
        contexto_acumulado = []
        
        if not os.path.exists(self.diretorio_base):
            return "Nenhum manual de referência fornecido."

        for nome_arquivo in os.listdir(self.diretorio_base):
            if nome_arquivo.endswith((".txt", ".md")):
                caminho_completo = os.path.join(self.diretorio_base, nome_arquivo)
                try:
                    with open(caminho_completo, "r", encoding="utf-8") as f:
                        conteudo = f.read()
                        contexto_acumulado.append(f"--- Fim do Manual: {nome_arquivo} ---\n{conteudo}\n")
                except Exception as e:
                    print(f"Erro ao ler arquivo de conhecimento {nome_arquivo}: {e}")
        
        if not contexto_acumulado:
            return "Nenhum manual de referência fornecido pelo especialista (banco de dados de manuais está vazio)."
            
        return "\n".join(contexto_acumulado)

# Instância global singleton para ser injetada nos serviços
rag_conhecimento = BaseDeConhecimento()
