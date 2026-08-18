import json
from typing import Dict, Any, Optional
from app.db.workspace_models import WorkspaceCandidate
from app.llm.router import RouterLLM
import logging

logger = logging.getLogger(__name__)

class CrossExaminerSubagent:
    """
    Subagente responsável por cruzar dados de dois candidatos e emitir um relatório
    de similaridade avançada, respeitando os tipos de objeto e estruturas de preço.
    """
    def __init__(self, db_session, workspace_id: Optional[str] = None, llm=None):
        self.db = db_session
        self.workspace_id = workspace_id
        self.llm = llm or RouterLLM()
        
    def comparar_pares(self, candidate_a_id: int, candidate_b_id: int, criterios: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        cand_a = self.db.query(WorkspaceCandidate).filter_by(id=candidate_a_id).first()
        cand_b = self.db.query(WorkspaceCandidate).filter_by(id=candidate_b_id).first()
        
        if not cand_a or not cand_b:
            return {"status": "erro", "erro": "Candidato não encontrado."}
            
        ext_a = cand_a.extracoes_json if cand_a.extracoes_json else "[]"
        ext_b = cand_b.extracoes_json if cand_b.extracoes_json else "[]"
        
        criterios_dict = criterios or {}
        obj = criterios_dict.get("tipo_objeto", "Bem")
        
        # Micro-skill prompt T8
        if obj == "Serviço":
            strategia = "AVALIE ITEM A ITEM rigorosamente (Chain of Thought) focando em escopo e SLAs."
        elif obj == "Contratação Integrada":
            strategia = "AVALIE O CONJUNTO COMO UM TODO (Chain of Thought) para Contratação Integrada, focando no resultado global."
        else:
            strategia = "AVALIE ITEM A ITEM (Chain of Thought) antes de dar o score final."
            
        prompt = (
            "Você é o subagente Cross-Examiner. Sua tarefa é comparar dois candidatos de licitação lado-a-lado (Deep Path).\n"
            f"Estratégia requerida pelo tipo de objeto: {strategia}\n\n"
            "Avalie a similaridade de preços e especificações técnicas, sendo extremamente minucioso e rigoroso. "
            "NÃO homogeneize estruturas de preço automaticamente. Se as unidades ou embalagens diferirem, documente a discrepância.\n\n"
            f"=== Candidato A (ID {candidate_a_id} - {cand_a.title}) ===\n"
            f"{ext_a[:8000]}\n\n"
            f"=== Candidato B (ID {candidate_b_id} - {cand_b.title}) ===\n"
            f"{ext_b[:8000]}\n\n"
            "{\n"
            "  \"candidato_a\": { \"id\": <ID>, \"title\": \"...\", \"especificacoes\": [\"...\"], \"score\": <0 a 100> },\n"
            "  \"candidato_b\": { \"id\": <ID>, \"title\": \"...\", \"especificacoes\": [\"...\"], \"score\": <0 a 100> },\n"
            "  \"comparacao\": {\n"
            "     \"similaridade\": <0 a 100>,\n"
            "     \"diferencas\": \"...\",\n"
            "     \"vantagens_a\": \"...\",\n"
            "     \"vantagens_b\": \"...\"\n"
            "  }\n"
            "}"
        )
        
        try:
            resposta = self.llm.chat([
                {"role": "system", "content": "Você é o subagente Cross-Examiner. Responda apenas com o JSON estruturado solicitado."},
                {"role": "user", "content": prompt}
            ])
            texto = resposta.get("content", resposta) if isinstance(resposta, dict) else str(resposta)
            
            if "```json" in texto:
                texto = texto.split("```json")[1].split("```")[0].strip()
            elif "```" in texto:
                texto = texto.split("```")[1].split("```")[0].strip()
                
            resultado = json.loads(texto)
            resultado["status"] = "sucesso"
            resultado["subagent_id"] = f"cross_examiner_{candidate_a_id}"
            return resultado
        except Exception as e:
            logger.warning(f"Erro na análise LLM de Cross-Examiner: {e}")
            return {"status": "erro", "erro": f"Erro na análise LLM: {e}"}
