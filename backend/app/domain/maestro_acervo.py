"""Contract tools for the local procurement collection."""

import hashlib
import json
import math
from datetime import date
from typing import Any, Literal, TypedDict

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.workspace_models import EntryConfirmationReceipt, WorkspaceToolPopulation
from app.workspace_core import AuthorizationPolicy, ExecutionContext, WorkspaceBrowserCases
from app.workspace_core.referential import ReferentialRevisionService


class Paginacao(TypedDict):
    limite: int
    continuacao: str | None


class FiltrosContratacoes(TypedDict):
    ufs: list[str]
    orgaos: list[str]
    modalidades: list[str]
    publicacao_inicio: str | None
    publicacao_fim: str | None


def falha(codigo: str, mensagem: str, campos: list[str], recuperacao: str | None = None):
    return {
        "estado": "rejeitado", "dados": None, "recibo": None,
        "impedimentos": [{
            "codigo": codigo, "mensagem": mensagem,
            "campos": campos, "recuperacao": recuperacao,
        }],
    }


def resposta_colecao(rows: list, total: int, continuation: str | None):
    return {
        "total": total, "retornados": len(rows), "continuacao": continuation,
        "cobertura": "parcial" if continuation else "completa",
    }


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _text(value: Any) -> str | None:
    return str(value).strip() or None if value is not None else None


def _positive_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _uf(row: dict) -> str | None:
    local = _text(row.get("local"))
    value = local.rsplit("/", 1)[-1].strip().upper() if local else ""
    return value if len(value) == 2 and value.isalpha() else None


def reference_item_id(workspace_id: str, target_key: str) -> str:
    """Give revision-local target keys an unambiguous Workspace scope."""
    return "refitem_" + hashlib.sha256(_json([workspace_id, target_key]).encode("utf-8")).hexdigest()


def price_research_targets(workspace_id: str, targets: list[dict]) -> dict[str, dict]:
    return {
        reference_item_id(workspace_id, target["key"]): target
        for target in targets
        if target["included"]
    }


def active_reference_items(targets: list[dict]):
    for target in targets:
        for item in [target, *target.get("items", [])]:
            if item["included"]:
                yield item


def active_reference_targets(workspace_id: str, targets: list[dict]) -> dict[str, dict]:
    """General active references, including components of an integrated scope.

    Price consumers must keep using price_research_targets.
    """
    return {
        reference_item_id(workspace_id, item["key"]): item
        for item in active_reference_items(targets)
    }


def _contract_reference(row: dict) -> str:
    return f'@candidate-{row["candidate_id"]}'


def _project_row(row: dict) -> dict:
    if row["kind"] == "ata":
        return {
            "referencia": f'@ata-{row["ata_pncp_id"]}',
            "contratacao": _contract_reference(row),
            "numero": _text(row.get("numero_ata")),
            "orgao": _text(row.get("orgao_nome")),
            "objeto": _text(row.get("objeto")),
        }
    return {
        "referencia": _contract_reference(row),
        "numero_pncp": _text(row.get("numero_controle_pncp")),
        "objeto": _text(row.get("objeto")) or _text(row.get("title")),
        "orgao": _text(row.get("orgao_nome")),
        "uf": _uf(row),
        "valor_estimado": _positive_number(row.get("valor_estimado")),
        "valor_homologado": _positive_number(row.get("valor_homologado")),
    }


def _normalized_filters(filters: FiltrosContratacoes | None) -> dict:
    fields = {"ufs", "orgaos", "modalidades", "publicacao_inicio", "publicacao_fim"}
    if filters is not None and (not isinstance(filters, dict) or set(filters) != fields):
        raise ValueError("Informe somente os filtros suportados, com todos os campos.")
    result = {}
    for field in ("ufs", "orgaos", "modalidades"):
        values = filters[field] if filters is not None else []
        if not isinstance(values, list) or any(
            not isinstance(value, str) or not value.strip() for value in values
        ):
            raise ValueError(f"{field} deve ser uma lista de textos não vazios.")
        result[field] = sorted({WorkspaceBrowserCases._searchable(value).strip() for value in values})
    for field in ("publicacao_inicio", "publicacao_fim"):
        value = filters[field] if filters is not None else None
        if value is not None:
            if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
                raise ValueError(f"{field} deve ser uma data YYYY-MM-DD.")
        result[field] = value
    if result["publicacao_inicio"] and result["publicacao_fim"]:
        if result["publicacao_inicio"] > result["publicacao_fim"]:
            raise ValueError("A data inicial não pode ser posterior à final.")
    return result


def _matches_filters(row: dict, filters: dict) -> bool:
    for field, value in (
        ("ufs", _uf(row)), ("orgaos", row.get("orgao_nome")),
        ("modalidades", row.get("modalidade")),
    ):
        if filters[field] and WorkspaceBrowserCases._searchable(value).strip() not in filters[field]:
            return False
    if filters["publicacao_inicio"] or filters["publicacao_fim"]:
        try:
            published = date.fromisoformat(str(row.get("data_publicacao"))[:10]).isoformat()
        except ValueError:
            return False
        if filters["publicacao_inicio"] and published < filters["publicacao_inicio"]:
            return False
        if filters["publicacao_fim"] and published > filters["publicacao_fim"]:
            return False
    return True


def _freeze_population(db: Session, workspace_id: str, query: str, rows: list[dict]):
    rows_json = _json(rows)
    population_id = "pop_" + hashlib.sha256(
        _json([workspace_id, query, rows_json]).encode("utf-8")
    ).hexdigest()
    if db.get(WorkspaceToolPopulation, population_id) is None:
        try:
            with db.begin_nested():
                db.add(WorkspaceToolPopulation(
                    id=population_id, workspace_id=workspace_id,
                    query_json=query, rows_json=rows_json,
                ))
                db.flush()
        except IntegrityError:
            if db.get(WorkspaceToolPopulation, population_id) is None:
                raise
        db.commit()
    return population_id


def load_population(db: Session, workspace_id: str, population_id: str) -> list[dict]:
    """Resolve a frozen population only within its owning workspace."""
    record = db.query(WorkspaceToolPopulation).filter_by(
        id=population_id, workspace_id=workspace_id,
    ).one_or_none()
    if record is None:
        raise ValueError("População indisponível neste espaço de trabalho.")
    return json.loads(record.rows_json)


def create_acervo_tools(
    db: Session,
    workspace_id: str,
    context: ExecutionContext,
    policy: AuthorizationPolicy,
    browser: WorkspaceBrowserCases,
    referentials: ReferentialRevisionService,
    referential_revision: str | None = None,
):
    def contratacoes_listar(
        visao: Literal["contratacoes", "atas"],
        busca: str | None,
        filtros: FiltrosContratacoes | None,
        pagina: Paginacao,
    ) -> dict[str, Any]:
        """Consulta o acervo local, com populações distintas de contratações e atas.

        Para listar ou contar todo o acervo, omita busca e filtros ou use busca
        vazia. Informe busca somente para filtrar pelo texto desejado. Informe visão e página
        com limite de 1 a 50 e continuação null JSON na primeira chamada. Use a continuação com os
        mesmos filtros. A consulta materializa uma população para cobertura, sem
        abrir pergunta nem alterar pesquisa, metas ou progresso.
        """
        if context.workspace_id not in (None, workspace_id):
            raise ValueError("ExecutionContext não corresponde ao workspace solicitado")
        policy.authorize(context, action="workspace.browser.read", workspace_id=workspace_id)
        try:
            if visao not in {"contratacoes", "atas"}:
                raise ValueError("Visão inválida.")
            if busca is not None and (not isinstance(busca, str) or not busca.strip()):
                raise ValueError("Busca deve ser texto não vazio ou nulo.")
            if not isinstance(pagina, dict) or set(pagina) != {"limite", "continuacao"}:
                raise ValueError("Informe limite e continuação da página.")
            limit, cursor = pagina["limite"], pagina["continuacao"]
            if type(limit) is not int or not 1 <= limit <= 50:
                raise ValueError("Limite deve estar entre 1 e 50.")
            if cursor is not None and (not isinstance(cursor, str) or not cursor):
                raise ValueError("Continuação inválida.")
            filters = _normalized_filters(filtros)
        except (ValueError, TypeError) as exc:
            return falha("entrada_invalida", str(exc), ["visao", "busca", "filtros", "pagina"])

        query = _json({
            "visao": visao,
            "busca": WorkspaceBrowserCases._searchable(busca).strip(),
            "filtros": filters,
        })
        if cursor:
            try:
                population_id, position = cursor.rsplit(".", 1)
                offset = int(position)
                record = db.query(WorkspaceToolPopulation).filter_by(
                    id=population_id, workspace_id=workspace_id,
                ).one_or_none()
                if record is None or record.query_json != query:
                    raise ValueError
                rows = json.loads(record.rows_json)
                if not 0 < offset < len(rows):
                    raise ValueError
            except (ValueError, TypeError):
                return falha(
                    "continuacao_incompativel", "Continuação indisponível para esta consulta.",
                    ["pagina.continuacao"], "Refaça a consulta com continuação nula.",
                )
        else:
            offset = 0
            view = "editais" if visao == "contratacoes" else "atas"
            rows = [
                _project_row(row) for row in browser.population(db, context, workspace_id, view=view, q=busca)
                if _matches_filters(row, filters)
            ]
            population_id = _freeze_population(db, workspace_id, query, rows)

        page = rows[offset:offset + limit]
        next_offset = offset + len(page)
        continuation = f"{population_id}.{next_offset}" if next_offset < len(rows) else None
        return {
            "estado": "sucesso" if page else "vazio",
            "dados": {
                "itens": page, "colecao": resposta_colecao(page, len(rows), continuation),
                "populacao": population_id,
            },
            "impedimentos": [], "recibo": None,
        }

    def itens_referencia_listar(
        busca: str | None,
        referencias: list[str] | None,
        pagina: Paginacao,
        incluir_orientacoes: bool = True,
        revisao: str | None = None,
    ) -> dict[str, Any]:
        """Consulta os itens ativos na revisão confirmada da necessidade.

        Disponível nos dois modos. Omita busca e referências para listar todos os
        itens ativos. Informe busca textual ou referências somente para limitar a consulta,
        página com limite de 1 a 50 e continuação da mesma consulta.
        As orientações confirmadas são incluídas quando solicitadas. Informe revisao
        para consultar uma versão confirmada anterior do mesmo Workspace, sem alterar
        a revisão vinculada ao turno. O cursor pertence à revisão consultada.
        """
        policy.authorize(context, action="workspace.referential.read", workspace_id=workspace_id)
        try:
            if busca is not None and (not isinstance(busca, str) or not busca.strip()):
                raise ValueError("Busca deve ser texto não vazio ou nulo.")
            if referencias is not None and (
                not isinstance(referencias, list)
                or any(not isinstance(ref, str) or not ref.strip() for ref in referencias)
            ):
                raise ValueError("Referências devem ser uma lista de textos ou nulo.")
            if type(incluir_orientacoes) is not bool:
                raise ValueError("incluir_orientacoes deve ser booleano.")
            if not isinstance(pagina, dict) or set(pagina) != {"limite", "continuacao"}:
                raise ValueError("Informe limite e continuação da página.")
            limit, cursor = pagina["limite"], pagina["continuacao"]
            if type(limit) is not int or not 1 <= limit <= 50:
                raise ValueError("Limite deve estar entre 1 e 50.")
            if cursor is not None and (not isinstance(cursor, str) or not cursor):
                raise ValueError("Continuação inválida.")
        except ValueError as exc:
            return falha("entrada_invalida", str(exc), ["busca", "referencias", "pagina"])

        revision_id = revisao or referential_revision or referentials.active_revision_id(db, workspace_id)
        revision = referentials.get_revision(db, workspace_id, revision_id) if revision_id else None
        if revision is None:
            return falha("referencial_indisponivel", "Revisão confirmada não encontrada no Workspace.", ["revisao"])
        criteria = json.loads(revision.criterios_json)
        reference = criteria.get("entry_reference") or {}
        targets = referentials.targets(db, workspace_id, revision_id)
        rows = []
        edit_keys = {f"{revision_id}:item:{index}": row.get("item_key")
                     for index, row in enumerate(reference.get("itens") or [], 1)}
        for item in active_reference_items(targets):
            stable_key = edit_keys.get(item["key"])
            rows.append({
                **({"item_key": stable_key} if isinstance(stable_key, str) and stable_key.strip() else {}),
                "referencia": reference_item_id(workspace_id, item["key"]),
                "identificador_original": _text(item.get("numero")),
                "descricao": item["description"] or revision.descricao_necessidade,
                "unidade": _text(item.get("unit")),
                "quantidade": _positive_number(item.get("quantity")),
                "incluido_na_pesquisa": item["included"],
                "natureza": "conjunto_integrado" if item["kind"] == "integrated_scope" else "item",
            })
        if referencias is not None:
            if not set(referencias).issubset({row["referencia"] for row in rows}):
                return falha("referencia_invalida", "Item não pertence à revisão confirmada.", ["referencias"])
            rows = [row for row in rows if row["referencia"] in referencias]
        needle = WorkspaceBrowserCases._searchable(busca).strip()
        if needle:
            rows = [
                row for row in rows if needle in WorkspaceBrowserCases._searchable(
                    f'{row["identificador_original"] or ""} {row["descricao"]}'
                )
            ]
        query_key = hashlib.sha256(_json([
            workspace_id, revision_id, needle, sorted(set(referencias)) if referencias is not None else None,
            incluir_orientacoes,
        ]).encode("utf-8")).hexdigest()
        offset = 0
        if cursor:
            try:
                key, position = cursor.rsplit(".", 1)
                offset = int(position)
                if key != f"refitems_{query_key}" or not 0 < offset < len(rows):
                    raise ValueError
            except ValueError:
                return falha("continuacao_incompativel", "Continuação indisponível para esta consulta.",
                             ["pagina.continuacao"], "Refaça a consulta com continuação nula.")
        page = rows[offset:offset + limit]
        next_offset = offset + len(page)
        continuation = f"refitems_{query_key}.{next_offset}" if next_offset < len(rows) else None
        orientations = None
        if incluir_orientacoes:
            receipt = db.query(EntryConfirmationReceipt).filter_by(
                workspace_id=workspace_id, referential_revision=revision_id,
            ).one_or_none()
            plan = json.loads(receipt.discovery_plan_json) if receipt else {}
            orientations = {
                "objeto": revision.descricao_necessidade,
                "objetivo_inicial": _text(reference.get("intencao_inicial")),
                "termos_busca": plan.get("termos_busca") or criteria.get("sinonimos_tecnicos") or [],
                "pontos_para_conferir": criteria.get("lacunas") or [],
            }
        return {
            "estado": "sucesso" if page else "vazio",
            "dados": {"revisao": revision_id, "itens": page, "colecao": resposta_colecao(page, len(rows), continuation),
                      "orientacoes": orientations},
            "impedimentos": [], "recibo": None,
        }

    return [contratacoes_listar, itens_referencia_listar]
