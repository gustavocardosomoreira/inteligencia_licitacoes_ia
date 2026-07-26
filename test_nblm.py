import asyncio
from notebooklm import NotebookLMClient

async def main():
    try:
        context = NotebookLMClient.from_storage(profile="default")
        client = await context.__aenter__()
        notebooks = await client.notebooks.list()
        print(f"Encontrei {len(notebooks)} notebooks")
        
        # Testar criacao e delecao
        nb = await client.notebooks.create(title="Teste JSON NotebookLM")
        print(f"Criou notebook {nb.id}")
        
        resp = await client.chat.ask(
            notebook_id=nb.id,
            query="Retorne exatamente o seguinte JSON estruturado, sem blocos de codigo markdown: {\"status\": \"ok\", \"valor\": 123}"
        )
        print("Resposta do NotebookLM:")
        print(resp.text)
        
        await client.notebooks.delete(nb.id)
        print("Notebook deletado.")
        
        await client.__aexit__(None, None, None)
    except Exception as e:
        print(f"Erro: {e}")

if __name__ == "__main__":
    asyncio.run(main())
