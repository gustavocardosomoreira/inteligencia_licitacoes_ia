from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List, Dict, Any

from app.db.session import get_db
from app.domain.models import CriteriosBusca
from app.llm.factory import obter_llm
from app.services.triage import TriageService
from app.services.ingestion import IngestionService
from app.services.files import FiltragemArquivosService
from app.services.backup import BackupService

router = APIRouter(prefix="/api", tags=["Licitacoes"])

class RequisicaoPesquisa(BaseModel):
    descricao_necessidade: str
    data_inicial: str
    modo: str # "pesquisa_mercado" ou "benchmarking"

@router.post("/pesquisa-inteligente")
def executar_pesquisa_inteligente(requisicao: RequisicaoPesquisa, db: Session = Depends(get_db)):
    """
    Endpoint principal que realiza o fluxo completo:
    1. Geração de critérios via IA.
    2. Busca de licitações vivas no PNCP.
    3. Triagem profunda via IA (Match/Completo/Parcial/Discard).
    """
    try:
        # 1. Inicializa o serviço de IA com o LLM agnóstico
        llm = obter_llm()
        triage_service = TriageService(llm)
        
        # 2. Gera os critérios estruturados
        criterios: CriteriosBusca = triage_service.gerar_criterios_de_busca(requisicao.descricao_necessidade)
        
        # 3. Ingestão de dados PNCP
        ingestion_service = IngestionService(db)
        
        # Faz a busca principal usando o objeto padrão
        candidatos = ingestion_service.buscar_lista_contratacoes(
            termo_busca=criterios.objeto,
            data_inicial=requisicao.data_inicial
        )
        
        # Se não achou nada com o objeto principal, tenta buscar usando os sinônimos
        if not candidatos and criterios.sinonimos_tecnicos:
            for sinonimo in criterios.sinonimos_tecnicos:
                candidatos = ingestion_service.buscar_lista_contratacoes(
                    termo_busca=sinonimo,
                    data_inicial=requisicao.data_inicial
                )
                if candidatos:
                    break

        if not candidatos:
            return {
                "criterios": criterios.model_dump(),
                "resultados": [],
                "mensagem": "Nenhuma contratação encontrada no PNCP para estes critérios."
            }

        # 4. Triagem Inteligente via IA
        resultados_triados = triage_service.avaliar_candidatos(criterios, candidatos)
        
        # 5. Filtragem por Caso de Uso
        # No caso de "pesquisa_mercado", descartamos o que não é MATCH/COMPLETO
        if requisicao.modo == "pesquisa_mercado":
            resultados_filtrados = [
                r for r in resultados_triados 
                if r["triagem_ia"]["resultado"] in ["MATCH", "COMPLETO"]
            ]
        else:
            # No benchmarking/ETP, mantemos também os PARCIAIS
            resultados_filtrados = [
                r for r in resultados_triados 
                if r["triagem_ia"]["resultado"] in ["MATCH", "COMPLETO", "PARCIAL"]
            ]

        return {
            "criterios": criterios.model_dump(),
            "resultados": resultados_filtrados
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro interno no processamento: {str(e)}")


@router.post("/backup")
def disparar_backup(background_tasks: BackgroundTasks):
    """
    Endpoint para disparar manualmente o backup físico para o Google Drive
    como uma tarefa em background (não trava a requisição HTTP).
    """
    backup_service = BackupService()
    background_tasks.add_task(backup_service.executar_backup_completo)
    return {"message": "Rotina de backup iniciada em segundo plano."}
