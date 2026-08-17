"""
PNCP Quick Discard — Fast rejection of irrelevant PNCP candidates.

Implements T11 from the maestro-logic epic (#75).
Performs lightweight checks to quickly reject candidates that clearly
don't match the workspace criteria before expensive deep analysis.

Refs: #75 [maestro-logic] T11: PNCP Quick Discard
"""
import logging
import json
import threading
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, NamedTuple

from app.llm.router import RouterLLM
from app.schemas.pncp_discard import AvaliacaoItem, AvaliacaoLoteResponse

class WindowKey(NamedTuple):
    workspace_id: str
    start_idx: int


logger = logging.getLogger(__name__)


def reconciliar_resultados_lote(
    requested_ids: List[int],
    returned_results: List[AvaliacaoItem]
) -> List[AvaliacaoItem]:
    """
    Reconcilia o lote de IDs solicitados contra os resultados retornados pelo LLM.
    - Preserva a integridade e ordem de `requested_ids`.
    - Aplica Fail-Open (is_irrelevant=False) para qualquer ID omitido pelo LLM.
    - Ignora IDs alucinados que não faziam parte do lote original.
    """
    requested_set = set(requested_ids)
    returned_map = {r.candidate_id: r for r in returned_results if r.candidate_id in requested_set}

    reconciled = []
    for cid in requested_ids:
        if cid in returned_map:
            reconciled.append(returned_map[cid])
        else:
            reconciled.append(
                AvaliacaoItem(
                    candidate_id=cid,
                    reason="Omitido pelo LLM (Fail-Open de Segurança). Mantido para análise profunda.",
                    is_irrelevant=False
                )
            )
    return reconciled


HARD_EXCEPTION_KEYWORDS = [
    "serviço técnico especializado",
    "servico tecnico especializado",
    "engenharia",
    "reforma",
    "obra",
    "obras",
    "projeto básico",
    "projeto executivo",
    "manutenção predial",
    "manutencao predial",
    "sinapi",
    "emop",
    "manutenção de ar condicionado",
    "troca de portas",
]

GENERIC_NON_DESCRIPT_TERMS = {
    "serviço", "serviços", "servico", "servicos",
    "compra", "compras",
    "aquisição", "aquisicao",
    "material", "materiais",
    "fornecimento", "fornecimentos",
    "contratação", "contratacao",
    "prestação", "prestacao",
    "item", "itens",
}


def aplicar_defesa_em_profundidade(
    candidates: List[Dict[str, Any]],
    evaluations: List[AvaliacaoItem]
) -> List[AvaliacaoItem]:
    """
    Aplica camada de Defesa em Profundidade contra alucinações de descarte rápido do LLM.
    Se o LLM tiver marcado `is_irrelevant=True`, verifica se o candidato cai em:
    1. 'Non-Descript Item' (título/descrição com apenas 1 termo genérico).
    2. 'Engineering Vocabulary Trap' (termos técnicos de engenharia/serviços padronizados).
    Caso positivo, reverte para `is_irrelevant=False` e anexa aviso de auditoria.
    """
    cand_by_id = {c.get("id"): c for c in candidates}
    updated_evaluations = []

    for ev in evaluations:
        if not ev.is_irrelevant:
            updated_evaluations.append(ev)
            continue

        cand = cand_by_id.get(ev.candidate_id, {})
        title = (cand.get("title") or "").strip().lower()
        desc = (cand.get("descricao") or cand.get("description") or "").strip().lower()
        full_text = f"{title} {desc}".strip()

        # Check Non-Descript item (e.g. title is simply 'Serviço' or empty description with single generic word)
        words = [w for w in title.split() if w]
        is_non_descript = False
        if len(words) <= 1 and (not words or words[0] in GENERIC_NON_DESCRIPT_TERMS):
            is_non_descript = True
        elif title in GENERIC_NON_DESCRIPT_TERMS and not desc:
            is_non_descript = True

        # Check Engineering Vocabulary Trap
        is_engineering_trap = any(keyword in full_text for keyword in HARD_EXCEPTION_KEYWORDS)

        if is_non_descript or is_engineering_trap:
            motivo_override = "Non-Descript Item" if is_non_descript else "Vocabulário de Engenharia / Exceção Sensível"
            new_reason = f"[DEFESA EM PROFUNDIDADE: {motivo_override}] {ev.reason}"
            updated_evaluations.append(
                AvaliacaoItem(
                    candidate_id=ev.candidate_id,
                    reason=new_reason,
                    is_irrelevant=False
                )
            )
        else:
            updated_evaluations.append(ev)

    return updated_evaluations

@dataclass
class QuickDiscardResult:
    """Result of quick discard analysis for a single candidate."""
    candidate_id: int
    title: str
    discarded: bool
    razoes: List[str] = field(default_factory=list)
    score_rapido: float = 0.0  # Optional heuristic score

@dataclass
class QuickDiscardReport:
    """Report from batch quick discard analysis."""
    total_analisados: int
    descartados: int
    mantidos: int
    resultados: List[QuickDiscardResult]
    razoes_comuns: List[str] = field(default_factory=list)

class PNCPQuickDiscard:
    """
    Performs fast rejection of irrelevant PNCP candidates using an LLM in batches of up to 15 items.
    """
    def __init__(self, llm=None):
        self.llm = llm or RouterLLM()

    def avaliar_lote_llm(
        self,
        candidates_batch: List[Dict[str, Any]],
        criterios: Dict[str, Any]
    ) -> List[AvaliacaoItem]:
        """
        Avalia um lote de até 15 candidatos em uma única chamada ao LLM.
        Aplica:
        1. Prompt estruturado com Reason-First CoT e regras de classificação de objeto.
        2. Instrução coercitiva para não omitir nem agrupar candidatos.
        3. Set-Diff Reconciliation para garantir Fail-Open em qualquer omissão.
        4. Defesa em Profundidade contra alucinações em Hard Exceptions.
        """
        if len(candidates_batch) > 15:
            raise ValueError(f"O tamanho do lote ({len(candidates_batch)}) excede o máximo de 15 candidatos.")

        if not candidates_batch:
            return []

        requested_ids = [c.get("id") for c in candidates_batch if c.get("id") is not None]

        # Format candidate batch
        candidates_formatted = []
        for c in candidates_batch:
            cid = c.get("id")
            title = c.get("title", "")
            desc = c.get("descricao") or c.get("description") or ""
            itens = c.get("itens_pncp", [])
            itens_str = json.dumps(itens, ensure_ascii=False) if itens else "Nenhum item PNCP estruturado disponível."
            candidates_formatted.append(
                f"--- Candidato ID {cid} ---\n"
                f"Título: {title}\n"
                f"Descrição: {desc}\n"
                f"Itens PNCP: {itens_str}\n"
            )
        candidates_block = "\n".join(candidates_formatted)

        prompt = (
            "Você é um avaliador rápido de licitações. Sua tarefa é decidir se cada edital (candidato) "
            "deve ser DESCARTADO IMEDIATAMENTE (is_irrelevant=true) porque é claramente irrelevante para os critérios (0% match).\n\n"
            "Exceções importantes (NÃO descarte se):\n"
            "- Itens são descritos de forma genérica ('Non-Descript Items') mas podem ser o que queremos.\n"
            "- Vocabulário de engenharia que pode encobrir os itens procurados.\n\n"
            f"=== Critérios do Usuário ===\n{json.dumps(criterios, ensure_ascii=False)}\n\n"
            f"=== Lote de Candidatos (Total: {len(candidates_batch)}) ===\n{candidates_block}\n\n"
            "ATENÇÃO: Você DEVE avaliar exatamente todos os candidatos fornecidos e retornar um array JSON 'avaliacoes' "
            "com exatamente um objeto por candidate_id. NUNCA pule, omita ou agrupe candidatos.\n"
            "Cada objeto DEVE conter 'candidate_id', 'reason' (justificativa minuciosa antes da decisão) e 'is_irrelevant' (true/false).\n\n"
            "Retorne APENAS um JSON no formato:\n"
            '{"avaliacoes": [{"candidate_id": 1, "reason": "...", "is_irrelevant": true}]}'
        )

        returned_evaluations: List[AvaliacaoItem] = []
        try:
            resposta = self.llm.chat([
                {"role": "system", "content": "Você é um assistente rápido de triagem. Responda apenas em JSON estrito seguindo o schema."},
                {"role": "user", "content": prompt}
            ], response_format={"type": "json_object"})
            texto = resposta.get("content", resposta) if isinstance(resposta, dict) else str(resposta)
            if "```json" in texto:
                texto = texto.split("```json")[1].split("```")[0].strip()
            elif "```" in texto:
                texto = texto.split("```")[1].split("```")[0].strip()

            # Strict order check
            idx_reason = texto.find('"reason"')
            idx_is_irrelevant = texto.find('"is_irrelevant"')
            if idx_reason > -1 and idx_is_irrelevant > -1 and idx_reason > idx_is_irrelevant:
                logger.warning("JSON parser: 'is_irrelevant' apareceu antes de 'reason'. Ignorando para proteger CoT.")
                texto = '{"avaliacoes": []}'

            parsed = json.loads(texto)
            raw_list = parsed.get("avaliacoes", [])
            for item_dict in raw_list:
                try:
                    returned_evaluations.append(AvaliacaoItem(**item_dict))
                except Exception as item_err:
                    logger.warning(f"Erro ao instanciar AvaliacaoItem: {item_err}")
        except Exception as e:
            logger.warning(f"Erro no LLM Quick Discard Batch: {e}")

        # Step 2: Set-Diff Reconciliation
        reconciled = reconciliar_resultados_lote(requested_ids, returned_evaluations)

        # Step 3: Defense in Depth
        final_evaluations = aplicar_defesa_em_profundidade(candidates_batch, reconciled)

        return final_evaluations

    def analisar_rapido(
        self,
        candidates: List[Dict[str, Any]],
        criterios: Dict[str, Any],
        preco_referencia: Optional[float] = None,
    ) -> QuickDiscardReport:
        resultados = []
        razoes_counter = {}

        # Process in batches of 15
        batch_size = 15
        for i in range(0, len(candidates), batch_size):
            batch = candidates[i:i + batch_size]
            # Ensure each candidate has an id
            batch_clean = []
            for idx, c in enumerate(batch):
                if c.get("id") is None:
                    c_copy = dict(c)
                    c_copy["id"] = i + idx + 1
                    batch_clean.append(c_copy)
                else:
                    batch_clean.append(c)

            evaluations = self.avaliar_lote_llm(batch_clean, criterios)

            cands_by_id = {c.get("id"): c for c in batch_clean}
            for ev in evaluations:
                cand_info = cands_by_id.get(ev.candidate_id, {})
                title = cand_info.get("title", f"Candidato {ev.candidate_id}")
                if ev.is_irrelevant:
                    razoes_counter[ev.reason] = razoes_counter.get(ev.reason, 0) + 1

                resultados.append(QuickDiscardResult(
                    candidate_id=ev.candidate_id,
                    title=title,
                    discarded=ev.is_irrelevant,
                    razoes=[ev.reason] if ev.reason else [],
                    score_rapido=0.0
                ))

        discarded_count = sum(1 for r in resultados if r.discarded)
        threshold = max(1, int(discarded_count * 0.3)) if discarded_count > 0 else 1
        razoes_comuns = [r for r, count in razoes_counter.items() if count >= threshold]

        return QuickDiscardReport(
            total_analisados=len(resultados),
            descartados=discarded_count,
            mantidos=len(resultados) - discarded_count,
            resultados=resultados,
            razoes_comuns=razoes_comuns,
        )


class PNCPQuickDiscardWindowDispatcher:
    """
    Gerencia a avaliação de janelas (batches de 15) de candidatos com prefetching preguiçoso (Lazy Windowing).
    Garante idempotência de chamadas concorrentes através de travas de estado in-memory.
    """
    def __init__(self, quick_discard: Optional[PNCPQuickDiscard] = None):
        self.quick_discard = quick_discard or PNCPQuickDiscard()
        self._window_states: Dict[WindowKey, str] = {}  # WindowKey -> "PENDING" | "FETCHING" | "COMPLETED"

    def _get_window_key(self, workspace_id: str, start_idx: int) -> WindowKey:
        return WindowKey(workspace_id=workspace_id, start_idx=start_idx)

    def is_window_fetching(self, workspace_id: str, start_idx: int) -> bool:
        return self._window_states.get(self._get_window_key(workspace_id, start_idx)) == "FETCHING"

    def is_window_completed(self, workspace_id: str, start_idx: int) -> bool:
        return self._window_states.get(self._get_window_key(workspace_id, start_idx)) == "COMPLETED"

    def _fetch_window_candidates(self, db: Any, workspace_id: str, batch_start: int, batch_size: int):
        from app.db.workspace_models import WorkspaceCandidate
        cands_query = db.query(WorkspaceCandidate).filter_by(workspace_id=workspace_id)
        if hasattr(WorkspaceCandidate, "blended_rank"):
            cands_query = cands_query.order_by(WorkspaceCandidate.blended_rank.asc(), WorkspaceCandidate.id.asc())
        else:
            cands_query = cands_query.order_by(WorkspaceCandidate.id.asc())
        return cands_query.offset(batch_start).limit(batch_size).all()

    def obter_ou_avaliar_janela(
        self,
        workspace_id: str,
        db: Any,
        start_idx: int = 0,
        batch_size: int = 15,
        trigger_prefetch: bool = True,
        db_session_factory: Any = None
    ) -> Dict[str, Any]:
        """
        Obtém candidatos na fatia [start_idx, start_idx + batch_size).
        Se houver candidatos sem triagem_resultado:
        - Aplica trava FETCHING para idempotência.
        - Executa avaliar_lote_llm.
        - Persiste os resultados no banco de dados.
        Se trigger_prefetch=True e o índice estiver no limiar de gatilho (>= batch_size - 2),
        dispara a avaliação da próxima janela [start_idx + batch_size, ...).
        """
        from app.db.workspace_models import Workspace, WorkspaceCandidate
        from app.db.session import SessionLocal

        if db_session_factory is None:
            db_session_factory = SessionLocal

        # Normaliza início do batch para múltiplos de batch_size
        batch_start = (start_idx // batch_size) * batch_size
        window_key = self._get_window_key(workspace_id, batch_start)

        if self._window_states.get(window_key) == "FETCHING":
            return {"status": "FETCHING", "candidatos": [], "workspace_id": workspace_id, "start_idx": batch_start}

        # 1. Buscar workspace e critérios
        ws = db.query(Workspace).filter_by(id=workspace_id).first()
        criterios = {}
        if ws and getattr(ws, "criterios_json", None):
            try:
                criterios = json.loads(ws.criterios_json) if isinstance(ws.criterios_json, str) else ws.criterios_json
            except Exception:
                criterios = {}

        # 2. Consultar candidatos da janela
        cands = self._fetch_window_candidates(db, workspace_id, batch_start, batch_size)

        if not cands:
            return {"status": "COMPLETED", "candidatos": [], "workspace_id": workspace_id, "start_idx": batch_start}

        # 3. Verificar quais candidatos precisam de avaliação
        cands_pendentes = [c for c in cands if getattr(c, "triagem_resultado", None) is None]

        if cands_pendentes:
            self._window_states[window_key] = "FETCHING"
            try:
                # Prepara dicionários para o LLM
                batch_dicts = []
                for c in cands_pendentes:
                    itens = []
                    if getattr(c, "itens_pncp_json", None):
                        try:
                            itens = json.loads(c.itens_pncp_json)
                        except Exception:
                            itens = []
                    batch_dicts.append({
                        "id": c.id,
                        "title": c.title,
                        "descricao": getattr(c, "description", None) or getattr(c, "descricao", ""),
                        "itens_pncp": itens
                    })

                evaluations = self.quick_discard.avaliar_lote_llm(batch_dicts, criterios)
                eval_by_id = {ev.candidate_id: ev for ev in evaluations}

                for c in cands_pendentes:
                    ev = eval_by_id.get(c.id)
                    if ev:
                        c.triagem_resultado = "DISCARD" if ev.is_irrelevant else "KEEP"
                        c.triagem_justificativa = ev.reason
                        c.triagem_confianca = "low"

                db.commit()
                self._window_states[window_key] = "COMPLETED"
            except Exception as e:
                logger.error(f"Erro ao avaliar janela {window_key}: {e}")
                self._window_states[window_key] = "PENDING"
        else:
            self._window_states[window_key] = "COMPLETED"

        # 4. Trigger Prefetch para a próxima janela se estivermos no limiar (ex: item 13 ou 14)
        if trigger_prefetch:
            index_in_batch = start_idx - batch_start
            if index_in_batch >= (batch_size - 2) or start_idx >= (batch_start + batch_size - 2):
                next_batch_start = batch_start + batch_size
                next_key = self._get_window_key(workspace_id, next_batch_start)
                if self._window_states.get(next_key) not in ("FETCHING", "COMPLETED"):
                    # Dispara avaliação antecipada da próxima janela em background com nova sessão DB
                    def prefetch_worker(wid: str, start: int, size: int):
                        worker_db = db_session_factory()
                        try:
                            self.obter_ou_avaliar_janela(
                                workspace_id=wid,
                                db=worker_db,
                                start_idx=start,
                                batch_size=size,
                                trigger_prefetch=False,
                                db_session_factory=db_session_factory
                            )
                        finally:
                            if hasattr(worker_db, "close"):
                                worker_db.close()

                    threading.Thread(
                        target=prefetch_worker,
                        args=(workspace_id, next_batch_start, batch_size),
                        daemon=True
                    ).start()

        descartados = sum(1 for c in cands if getattr(c, "triagem_resultado", None) == "DISCARD")
        mantidos = len(cands) - descartados

        return {
            "status": "COMPLETED",
            "workspace_id": workspace_id,
            "start_idx": batch_start,
            "candidatos": cands,
            "descartados": descartados,
            "mantidos": mantidos
        }