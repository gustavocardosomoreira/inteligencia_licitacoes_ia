"""Maestro tools over the Workspace's analysis criteria use cases."""

from dataclasses import asdict

from app.domain.maestro_acervo import falha
from app.workspace_core.errors import AnalysisCriteriaConflict, AnalysisCriteriaNotFound
from app.workspace_core.execution import AuthorizationDenied


def create_analysis_criteria_tools(db, workspace_id, context, cases, referential_revision, *, turn_criteria=None):
    def criterios_analise_consultar(versao: int) -> dict:
        """Recupere sob demanda a fotografia de uma versão conhecida no Workspace."""
        try:
            criteria = cases.get(db, context, workspace_id, version=versao)
        except AuthorizationDenied:
            return falha("acesso_negado", "Sem autorização para consultar os critérios.", [])
        except AnalysisCriteriaNotFound as exc:
            return falha("versao_criterios_nao_encontrada", str(exc), ["versao"])
        return {"estado": "sucesso", "dados": asdict(criteria), "recibo": None, "impedimentos": []}

    def criterios_analise_salvar(texto: str, versao_esperada: int) -> dict:
        """Substitua o registro curto de critérios mediante instrução durável e clara do usuário."""
        if referential_revision is None:
            return falha("referencial_ausente", "O turno precisa de um referencial confirmado.", [])
        try:
            saved, changed = cases.save(
                db, context, workspace_id, text=texto, expected_version=versao_esperada,
                turn_referential_revision=referential_revision,
            )
        except AuthorizationDenied:
            return falha("acesso_negado", "Sem autorização para salvar os critérios.", [])
        except AnalysisCriteriaConflict as exc:
            result = falha(
                exc.code, "A base para salvar os critérios mudou durante o turno.", ["versao_esperada"],
                "Informe o conflito e preserve o critério deste turno. Reavalie a edição em um novo turno.",
            )
            return {**result, "dados": asdict(exc.current)}
        except ValueError as exc:
            return falha("criterios_nao_salvos", str(exc), ["texto"])
        if changed and turn_criteria is not None:
            turn_criteria[saved.version] = saved.text
        return {
            "estado": "sucesso", "dados": asdict(saved), "recibo": {"alterado": changed}, "impedimentos": [],
        }

    return [criterios_analise_consultar, criterios_analise_salvar]
