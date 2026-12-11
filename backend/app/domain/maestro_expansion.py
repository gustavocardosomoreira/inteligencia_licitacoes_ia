"""PNCP acquisition with turn-scoped reconciliation and explicit effects."""

import hashlib
import json
import logging
from typing import Any, Literal, TypedDict
from uuid import uuid4

from sqlalchemy.orm import Session

from app.db.workspace_models import WorkspaceCandidate, WorkspaceExpansionReceipt
from app.domain.maestro_acervo import (
    _json, _positive_number, _text, falha, reference_item_id,
)
from app.price_research.cases import PriceResearchCases
from app.price_research.search_state import PriceSearchState
from app.procurement.discovery import ProcurementDiscovery
from app.workspace_core import (
    AuthorizationPolicy, ExecutionContext, ReferentialRevisionService,
    WorkspaceBrowserCases, WorkspaceCoreService,
)

logger = logging.getLogger(__name__)


class FiltrosPNCP(TypedDict):
    situacao_contratacao: Literal["todos", "encerradas"] | None
    vigencia_ata: Literal["vigentes", "todas"] | None


def _issue(code, message, fields=None, recovery=None):
    return {
        "codigo": code, "mensagem": message,
        "campos": fields or [], "recuperacao": recovery,
    }


def _project(record, parent_ref, ata_ref):
    if record["source_type"] == "ata":
        source = record["discovery_occurrences"][0]["source_payload"]
        return {
            "referencia": ata_ref, "contratacao": parent_ref,
            "numero": _text(source.get("numero_ata")),
            "orgao": _text(source.get("orgao_nome")),
            "objeto": _text(source.get("objeto")),
        }
    return {
        "referencia": parent_ref,
        "numero_pncp": record["numero_controle_pncp"],
        "objeto": _text(record.get("description")) or _text(record.get("title")),
        "orgao": _text(record.get("orgao_nome")),
        "uf": _text(record.get("uf")),
        "valor_estimado": _positive_number(record.get("valor_estimado")),
        "valor_homologado": _positive_number(record.get("valor_homologado")),
    }


def create_expansion_tool(
    db: Session, workspace_id: str, context: ExecutionContext,
    policy: AuthorizationPolicy, browser: WorkspaceBrowserCases,
    workspace_core: WorkspaceCoreService, discovery: ProcurementDiscovery,
    referentials: ReferentialRevisionService,
    referential_revision: str | None, turn_ref: str | None,
):
    invocation_scope = turn_ref or uuid4().hex

    def pncp_expandir(
        consulta: str,
        origem: Literal["contratacoes", "atas", "ambas"],
        valor_informado: Literal["homologado", "estimado", "sem_restricao"],
        pagina: int,
        tamanho_pagina: int,
        alvo: str | None,
        filtros: FiltrosPNCP | None,
        incorporar: bool = True,
    ) -> dict[str, Any]:
        """Recupera registros PNCP e normalmente incorpora ao acervo com deduplicação.

        Execute uma expansão material somente quando o usuário pedir a execução
        da expansão ou aceitar a proposta via ask_question. Pedir para avaliar o
        acervo, decidir se precisa ampliar ou propor uma ampliação não autoriza
        executá-la; obtenha a decisão antes desta chamada. Use incorporar=false para
        consultar sem incorporar. Informe página, tamanho de 1 a 50 e filtros
        suportados ou nulo. O alvo opcional vincula a finalidade da pesquisa a um
        item confirmado. Valores são campos informados pelo PNCP, sem julgamento
        de comparabilidade. Leia os itens e documentos dos resultados depois.
        """
        def authorize():
            policy.authorize(
                context, action="workspace.candidates.discover" if incorporar
                else "workspace.browser.read", workspace_id=workspace_id,
            )
            if workspace_core.get_workspace(db, workspace_id) is None:
                raise ValueError("Espaço de trabalho indisponível.")

        if context.workspace_id not in (None, workspace_id):
            raise ValueError("ExecutionContext não corresponde ao workspace solicitado")
        try:
            if not isinstance(consulta, str) or not consulta.strip():
                raise ValueError("Consulta deve ser texto não vazio.")
            if origem not in {"contratacoes", "atas", "ambas"}:
                raise ValueError("Origem inválida.")
            if valor_informado not in {"homologado", "estimado", "sem_restricao"}:
                raise ValueError("Base de valor inválida.")
            if type(pagina) is not int or pagina < 1:
                raise ValueError("Página deve ser inteiro positivo.")
            if type(tamanho_pagina) is not int or not 1 <= tamanho_pagina <= 50:
                raise ValueError("Tamanho da página deve estar entre 1 e 50.")
            if type(incorporar) is not bool:
                raise ValueError("Incorporar deve ser booleano.")
            if alvo is not None and (not isinstance(alvo, str) or not alvo):
                raise ValueError("Alvo inválido.")
            if filtros is not None and (
                not isinstance(filtros, dict)
                or set(filtros) != {"situacao_contratacao", "vigencia_ata"}
            ):
                raise ValueError("Informe somente os filtros suportados, ou nulo.")
            filters = filtros or {"situacao_contratacao": None, "vigencia_ata": None}
            if filters["situacao_contratacao"] not in {None, "todos", "encerradas"}:
                raise ValueError("Situação de contratação inválida.")
            if filters["vigencia_ata"] not in {None, "vigentes", "todas"}:
                raise ValueError("Vigência de ata inválida.")
        except (ValueError, TypeError) as exc:
            return falha("entrada_invalida", str(exc), ["consulta", "filtros", "pagina"])

        authorize()
        active = referentials.active_revision_id(db, workspace_id)
        revision = referential_revision or active
        target_key = None
        basis = {"homologado": "homologated", "estimado": "estimated"}.get(valor_informado)
        if alvo is not None:
            if not revision or revision != active:
                return falha("referencial_desatualizado", "Consulte a revisão ativa.", ["alvo"])
            targets = referentials.targets(db, workspace_id, revision)
            target_key = next((
                target["key"] for target in targets
                if reference_item_id(workspace_id, target["key"]) == alvo
                and target["included"]
            ), None)
            if target_key is None:
                return falha("alvo_invalido", "Alvo indisponível na revisão ativa.", ["alvo"])
            if basis == "estimated" and not PriceSearchState.has_homologated_search(
                db, workspace_id, revision, target_key,
            ):
                return falha(
                    "busca_homologada_necessaria", "Execute primeiro a busca homologada do alvo.",
                    ["valor_informado"], "Use valor_informado=homologado.",
                )

        query = consulta.strip()
        status = filters["situacao_contratacao"] or (
            "encerradas" if basis == "homologated" else "todos"
        )
        only_current = filters["vigencia_ata"] == "vigentes" or (
            filters["vigencia_ata"] is None and basis is None
        )
        request = _json({
            "consulta": query, "origem": origem, "valor_informado": valor_informado,
            "pagina": pagina, "tamanho_pagina": tamanho_pagina, "incorporar": incorporar,
            "alvo": alvo, "revisao": revision if alvo else None,
            "situacao_contratacao": status, "somente_vigentes": only_current,
        })
        operation = "exp_" + hashlib.sha256(
            _json([workspace_id, context.audit_actor(), invocation_scope, request]).encode("utf-8")
        ).hexdigest()

        def previous_result():
            row = db.get(WorkspaceExpansionReceipt, operation)
            return json.loads(row.result_json) if row is not None and row.workspace_id == workspace_id else None

        previous = previous_result()
        if previous is not None:
            return previous
        db.rollback()

        sources = []
        records = []
        source_names = ["contratacoes", "atas"] if origem == "ambas" else [origem]
        for name in source_names:
            source = {
                "origem": name, "estado": "vazio", "consulta": query,
                "valor_informado": valor_informado, "consultados": 0,
                "incorporados": 0, "ja_existentes": 0, "continuacao": None,
                "impedimentos": [],
            }
            sources.append(source)
            try:
                if name == "contratacoes":
                    page = discovery.contracts_page(
                        term=query, page=pagina, page_size=tamanho_pagina, status=status,
                    )
                else:
                    page = discovery.atas_page(
                        term=query, page=pagina, page_size=tamanho_pagina,
                        only_current=only_current,
                    )
            except Exception:
                logger.exception("PNCP acquisition failed for %s", name)
                source["estado"] = "erro"
                source["impedimentos"].append(_issue(
                    "pncp_indisponivel", "Não foi possível consultar esta origem.",
                    recovery="Repita a consulta desta origem em novo turno.",
                ))
                continue
            source["consultados"] = page.raw_count
            if page.has_more is not False:
                source["continuacao"] = str(pagina + 1)
            if page.filtered_count > len(page.records):
                source["impedimentos"].append(_issue(
                    "registros_nao_interpretados", "Parte dos registros retornados não pôde ser interpretada.",
                ))
            if name == "atas" and basis is not None and page.records:
                source["impedimentos"].append(_issue(
                    "base_ata_indisponivel", "A listagem de atas não informa a base de valor solicitada.",
                    recovery="Consulte atas sem restrição de valor e examine os documentos.",
                ))
            seen = set()
            for record in page.records:
                identity = record.get("numero_controle_pncp")
                source_id = record.get("source_entity_id")
                if not identity or not source_id:
                    source["impedimentos"].append(_issue(
                        "identidade_ausente", "Registro PNCP sem identidade verificável.",
                    ))
                    continue
                if source_id in seen:
                    continue
                seen.add(source_id)
                if basis is not None and PriceResearchCases._source_basis(record) != basis:
                    continue
                records.append((source, record))
            if source["impedimentos"]:
                source["estado"] = "parcial"
            elif any(item[0] is source for item in records):
                source["estado"] = "sucesso"

        # Cache reads use their own sessions. Finish them before the candidate
        # write transaction, particularly for single-connection SQLite.
        _, cached_atas = browser._local_rows(db, context, workspace_id)
        cached_ata_ids = {row["ata_pncp_id"] for row in cached_atas}
        db.rollback()

        def reconcile():
            authorize()
            if alvo and referentials.active_revision_id(db, workspace_id) != revision:
                raise ValueError("O referencial mudou durante a consulta.")
            return previous_result()

        def finalize(persisted):
            candidates = db.query(WorkspaceCandidate).filter_by(
                workspace_id=workspace_id, merged_into_candidate_id=None,
            ).all()
            parents = {row.numero_controle_pncp: row.id for row in candidates}
            ata_ids = cached_ata_ids | {
                occurrence.source_entity_id for row in candidates
                for occurrence in row.discovery_occurrences
                if occurrence.source_type == "ata"
            }
            results, created, updated, existing = [], [], [], []
            references = []
            for index, (source, record) in enumerate(records):
                candidate_id = parents.get(record["numero_controle_pncp"])
                parent_ref = f"@candidate-{candidate_id}" if candidate_id is not None else None
                is_ata = record["source_type"] == "ata"
                ata_id = record["source_entity_id"]
                ata_ref = f"@ata-{ata_id}" if is_ata and ata_id in ata_ids else None
                ref = ata_ref if is_ata else parent_ref
                results.append(_project(record, parent_ref, ata_ref))
                if ref is not None and ref not in references:
                    references.append(ref)
                if incorporar:
                    item = persisted[index]
                    if item["new_source"] and not (is_ata and ata_id in cached_ata_ids):
                        source["incorporados"] += 1
                        created.append(ref)
                    else:
                        source["ja_existentes"] += 1
                        (updated if item["changed"] else existing).append(ref)
                    if is_ata and item["new_candidate"] and parent_ref not in created:
                        created.append(parent_ref)
                elif ref is not None:
                    source["ja_existentes"] += 1
                    existing.append(ref)

            failures = [issue for source in sources for issue in source["impedimentos"]]
            state = (
                "erro" if all(s["estado"] == "erro" for s in sources)
                else "parcial" if failures
                else "sucesso" if results else "vazio"
            )
            result = {
                "estado": state,
                "dados": {
                    "consultados": sum(s["consultados"] for s in sources),
                    "incorporados": sum(s["incorporados"] for s in sources),
                    "ja_existentes": sum(s["ja_existentes"] for s in sources),
                    "referencias": references, "resultados": results,
                    "proxima_pagina": pagina + 1 if any(s["continuacao"] for s in sources) else None,
                    "workspace_alterado": bool(created or updated),
                    "consulta_registrada": operation, "fontes": sources,
                },
                "impedimentos": failures,
                "recibo": {
                    "operacao": operation,
                    "criados": list(dict.fromkeys(filter(None, created))),
                    "atualizados": list(dict.fromkeys(filter(None, updated))),
                    "ja_existentes": list(dict.fromkeys(filter(None, existing))),
                    "falhas": failures,
                },
            }
            if target_key and basis and any(
                source["origem"] == "contratacoes" and source["estado"] in {"sucesso", "vazio"}
                for source in sources
            ):
                PriceSearchState.record(
                    db, workspace_id, revision, target_key, query=query,
                    result={"status": state, "searches": [{"basis": basis}]},
                    actor=context.audit_actor(), commit=False,
                )
            db.add(WorkspaceExpansionReceipt(
                id=operation, workspace_id=workspace_id, request_json=request,
                result_json=_json(result),
            ))
            return result

        try:
            return workspace_core.upsert_candidate_discoveries(
                db, workspace_id, [record for _, record in records] if incorporar else [],
                reconcile=reconcile, finalize=finalize,
            )
        except ValueError as exc:
            db.rollback()
            return falha("escopo_alterado", str(exc), ["alvo"])

    return pncp_expandir
