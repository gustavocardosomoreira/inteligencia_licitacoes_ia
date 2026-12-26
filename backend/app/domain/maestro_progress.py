"""Explicit question lifecycle and versioned progress for the Maestro catalog."""

import hashlib
import json
from uuid import uuid4

from sqlalchemy.exc import SQLAlchemyError

from app.db.price_evidence_models import PriceComparabilityAssessment, PriceObservation
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.domain.evidence_support import semantic_support_error
from app.domain.research_capability import is_price_research
from app.domain.maestro_acervo import (
    _freeze_population, _json, _project_row, falha, load_population,
    active_reference_targets, price_research_targets, reference_item_id, resposta_colecao,
)
from app.investigation import (
    InvestigationCases, InvestigationFinishRequest, InvestigationLifecycleStatus,
    InvestigationOrigin, InvestigationStartRequest,
)
from app.investigation.progress_persistence import (
    WorkspaceProgressReceipt, WorkspaceProgressRevision,
    append_progress_revision, lock_progress_workspace,
)
from app.procurement.document_sources import DocumentSourceError


def _reference(prefix, *parts):
    return prefix + hashlib.sha256(_json(parts).encode("utf-8")).hexdigest()


def _success(data, receipt=None):
    return {"estado": "sucesso", "dados": data, "impedimentos": [], "recibo": receipt}


def _failure(code, message, fields, recovery=None, state="rejeitado"):
    result = falha(code, message, fields, recovery)
    result["estado"] = state
    return result


class ProgressError(ValueError):
    def __init__(self, code, message, fields, recovery=None, state="rejeitado"):
        super().__init__(message)
        self.result = _failure(code, message, fields, recovery, state)


def _conflict():
    return ProgressError(
        "base_alterada", "O progresso mudou desde a consulta.", ["base_progresso"],
        "Consulte novamente e reconcilie sua atualização com a base atual.", "conflito",
    )


def _empty_state():
    return {
        "anotacao": None, "pendencias": [], "achados": [], "coberturas": {},
        "populacao": None, "alvos": [], "encerramento": None,
    }


def progress_scope_key(workspace_id, scope, revision):
    return _reference("scp_", workspace_id, scope, revision)


def read_progress_state(db, workspace_id, key, revision):
    """Read the latest state of an already authorized, revision-bound scope."""
    row = db.query(WorkspaceProgressRevision).filter_by(
        workspace_id=workspace_id, scope_key=key, referential_revision=revision,
    ).order_by(WorkspaceProgressRevision.sequence.desc()).first()
    if row is None:
        return _reference("bas_", key, 0), 0, _empty_state()
    return row.id, row.sequence, json.loads(row.state_json)


class ProgressCases:
    """Workspace-owned snapshots; conversations do not own question history."""

    def __init__(self, db, workspace_id, context, policy, browser, referentials,
                 referential_revision, document_store, turn_ref):
        self.db = db
        self.workspace_id = workspace_id
        self.context = context
        self.policy = policy
        self.browser = browser
        self.referentials = referentials
        self.referential_revision = referential_revision
        self.document_store = document_store
        self.turn_ref = turn_ref or uuid4().hex
        self.investigations = InvestigationCases(policy)

    def _authorize(self, action, kind=None, resource_id=None):
        self.policy.authorize(
            self.context, action=action, workspace_id=self.workspace_id,
            resource_kind=kind, resource_id=resource_id,
        )

    def _workspace(self, *, lock=False):
        row = (lock_progress_workspace(self.db, self.workspace_id) if lock else
               self.db.query(Workspace).filter_by(id=self.workspace_id).one_or_none())
        if row is None:
            raise ProgressError("workspace_indisponivel", "Espaço de trabalho indisponível.", [])
        return row

    def _active_revision(self):
        active = self.referentials.active_revision_id(self.db, self.workspace_id)
        if self.referential_revision is not None and self.referential_revision != active:
            raise ProgressError("referencial_desatualizado", "Consulte a revisão ativa.", ["escopo"])
        return active

    def _question(self, ref):
        question = self.investigations.get(self.db, self.context, self.workspace_id, ref)
        if question is None:
            raise ProgressError("pergunta_invalida", "Pergunta indisponível neste espaço de trabalho.", ["pergunta"])
        return question

    def _scope(self, scope):
        self._authorize("workspace.read")
        if scope["tipo"] == "pergunta":
            question = self._question(scope["pergunta"])
            revision = question.referential_revision
            capability = question.primary_capability
        else:
            question = None
            revision = self._active_revision()
            capability = "pesquisa_precos"
        key = progress_scope_key(self.workspace_id, scope, revision)
        return key, revision, capability, question

    def _read_state(self, key, revision):
        return read_progress_state(self.db, self.workspace_id, key, revision)

    def _save_state(self, key, revision, sequence, state):
        return append_progress_revision(
            self.db, self.workspace_id, key, revision, sequence, state,
            actor=self.context.audit_actor(),
        )

    def _candidate_refs(self, references, allowed=None, field="contratacoes"):
        if allowed is not None and not set(references).issubset(allowed):
            raise ProgressError("contratacao_fora_escopo", "Contratação fora do escopo da pergunta.", [field])
        ids = []
        for ref in dict.fromkeys(references):
            if not ref.startswith("@candidate-") or not ref[11:].isdigit():
                raise ProgressError("contratacao_invalida", "Referência de contratação inválida.", [field])
            candidate_id = int(ref[11:])
            if ref != f"@candidate-{candidate_id}":
                raise ProgressError("contratacao_invalida", "Referência de contratação inválida.", [field])
            self._authorize("workspace.candidate.read", "candidate", str(candidate_id))
            if self.db.query(WorkspaceCandidate).filter_by(
                id=candidate_id, workspace_id=self.workspace_id, merged_into_candidate_id=None,
            ).one_or_none() is None:
                raise ProgressError("contratacao_invalida", "Contratação indisponível neste espaço de trabalho.", [field])
            ids.append(candidate_id)
        return tuple(ids)

    def _target_refs(self, references, revision, allowed=None, *, price_only=False):
        if not references:
            return
        if not revision:
            raise ProgressError("alvo_invalido", "Necessidade sem revisão confirmada.", ["alvos"])
        targets = self.referentials.targets(self.db, self.workspace_id, revision)
        projection = price_research_targets if price_only else active_reference_targets
        known = projection(self.workspace_id, targets)
        if not set(references).issubset(known) or (allowed and not set(references).issubset(allowed)):
            raise ProgressError("alvo_invalido", "Alvo fora do escopo ou da revisão confirmada.", ["alvos"])

    @staticmethod
    def _allowed(question):
        if question is None or not question.candidate_ids:
            return None
        return {f"@candidate-{candidate_id}" for candidate_id in question.candidate_ids}

    def _population_members(self, population, question):
        try:
            rows = load_population(self.db, self.workspace_id, population)
        except ValueError:
            raise ProgressError("populacao_invalida", "População indisponível neste espaço de trabalho.", ["populacao"]) from None
        members = [row.get("referencia") for row in rows]
        if any(not isinstance(ref, str) or not ref.startswith("@candidate-") for ref in members):
            raise ProgressError("populacao_invalida", "Use uma população de contratações.", ["populacao"])
        allowed = self._allowed(question)
        if allowed is not None and not set(members).issubset(allowed):
            raise ProgressError("populacao_fora_escopo", "População contém contratações fora da pergunta.", ["populacao"])
        # Keep historical population membership even after a candidate becomes an alias.
        for ref in members:
            self._authorize("workspace.candidate.read", "candidate", ref[11:])
        return list(dict.fromkeys(members))

    def _population(self, key, question, state, contracts, population):
        if contracts is not None and population is not None:
            raise ProgressError("selecao_ambigua", "Informe seleção ou população.", ["contratacoes", "populacao"])
        if population is None and contracts is None:
            population = state["populacao"]
        if population is not None:
            self._population_members(population, question)
            return population
        allowed = self._allowed(question)
        if contracts is not None:
            self._candidate_refs(contracts, allowed)
            allowed = set(contracts)
        rows = [
            _project_row(row)
            for row in self.browser.population(self.db, self.context, self.workspace_id, view="editais", q=None)
        ]
        if allowed is not None:
            rows = [row for row in rows if row["referencia"] in allowed]
        return _freeze_population(self.db, self.workspace_id, _json({"progresso": key}), rows)

    def _page(self, rows, token_key, page, *, use_cursor):
        offset = 0
        cursor = page["continuacao"] if use_cursor else None
        if cursor:
            try:
                key, position = cursor.rsplit(".", 1)
                offset = int(position)
                if key != token_key or not 0 < offset < len(rows):
                    raise ValueError
            except ValueError:
                raise ProgressError(
                    "continuacao_incompativel", "Continuação indisponível para esta base de progresso.",
                    ["pagina.continuacao"], "Refaça a consulta com continuação nula.",
                ) from None
        selected = rows[offset:offset + page["limite"]]
        next_offset = offset + len(selected)
        continuation = f"{token_key}.{next_offset}" if next_offset < len(rows) else None
        return selected, resposta_colecao(selected, len(rows), continuation)

    def _projection(self, scope, base, state, population, question, page, view):
        coverage = None
        coverage_population = population if population in state["coberturas"] else state["populacao"]
        if view == "cobertura" and population is not None:
            coverage_population = population
        if coverage_population is not None:
            members = self._population_members(coverage_population, question)
            recorded = state["coberturas"].get(coverage_population, {})
            results = [
                recorded.get(ref, {"contratacao": ref, "estado": "pendente", "observacao": None})
                for ref in members
            ]
            pending = sum(result["estado"] == "pendente" for result in results)
            rows, collection = self._page(
                results, _reference("pg_", base, coverage_population, "cobertura"), page,
                use_cursor=view == "cobertura",
            )
            coverage = {
                "populacao": coverage_population, "quantidade": len(members),
                "avaliadas": len(recorded), "pendentes": pending, "incompleta": pending > 0,
                "contradicoes": any(result["estado"] == "contraditoria" for result in results),
                "resultados": rows, "colecao_resultados": collection,
            }
        findings, collection = self._page(
            state["achados"], _reference("pg_", base, "achados"), page,
            use_cursor=view == "achados",
        )
        if page["continuacao"] and (view == "resumo" or (view == "cobertura" and coverage is None)):
            raise ProgressError("continuacao_incompativel", "Escolha a visão da continuação.", ["pagina.continuacao"])
        return {
            "escopo": scope, "base_progresso": base, "populacao_disponivel": population,
            "anotacao": state["anotacao"], "pendencias": state["pendencias"],
            "cobertura": coverage, "achados": findings, "colecao_achados": collection,
        }

    def _receipt(self, operation, *, created=(), updated=(), existing=(), failures=()):
        return {
            "operacao": operation, "criados": list(created), "atualizados": list(updated),
            "ja_existentes": list(existing), "falhas": list(failures),
        }

    def _previous(self, operation):
        row = self.db.query(WorkspaceProgressReceipt).filter_by(
            workspace_id=self.workspace_id, id=operation,
        ).one_or_none()
        return json.loads(row.result_json) if row is not None else None

    def _write(self, name, payload, effect):
        request = _json([name, payload])
        operation = _reference("opr_", self.workspace_id, self.context.audit_actor(), self.turn_ref, request)
        try:
            self._workspace(lock=True)
            previous = self._previous(operation)
            if previous is not None:
                return previous
            try:
                result = effect(operation)
            except ProgressError as exc:
                self.db.rollback()
                if exc.result["estado"] != "conflito":
                    return exc.result
                self._workspace(lock=True)
                previous = self._previous(operation)
                if previous is not None:
                    return previous
                result = exc.result
                result["recibo"] = self._receipt(operation, failures=result["impedimentos"])
            self.db.add(WorkspaceProgressReceipt(
                id=operation, workspace_id=self.workspace_id,
                request_json=request, result_json=_json(result),
            ))
            self.db.commit()
            return result
        except SQLAlchemyError:
            # Reconcile a concurrent write or a lost commit response before retry.
            self.db.rollback()
            try:
                previous = self._previous(operation)
                if previous is not None:
                    return previous
                if name == "progresso_registrar":
                    key, revision, _, _ = self._scope(payload["escopo"])
                    if self._read_state(key, revision)[0] != payload["base_progresso"]:
                        return _conflict().result
            except SQLAlchemyError:
                self.db.rollback()
            return _failure(
                "efeito_desconhecido", "Não foi possível confirmar o resultado da operação.", [],
                "Repita a mesma operação para reconciliar o recibo antes de alterar os argumentos.",
                "resultado_desconhecido",
            )
        except ProgressError as exc:
            self.db.rollback()
            return exc.result
        except ValueError:
            self.db.rollback()
            return _failure("entrada_invalida", "Confira os recursos e o escopo informados.", [])

    def iniciar(self, pergunta, finalidade, contratacoes, alvos):
        self._authorize("investigation.create")
        payload = dict(pergunta=pergunta, finalidade=finalidade, contratacoes=contratacoes, alvos=alvos)

        def effect(operation):
            revision = self._active_revision()
            ids = self._candidate_refs(contratacoes)
            self._target_refs(alvos, revision, price_only=is_price_research(finalidade))
            if not pergunta.strip():
                raise ProgressError("pergunta_invalida", "Informe a pergunta principal.", ["pergunta"])
            question = self.investigations.start(
                self.db, self.context,
                InvestigationStartRequest(
                    workspace_id=self.workspace_id, mission=pergunta,
                    origin=InvestigationOrigin.MAESTRO_AUTONOMOUS,
                    primary_capability=finalidade, summary_line=pergunta,
                    candidate_ids=ids, idempotency_key=operation,
                ),
                commit=False,
            )
            scope = {"tipo": "pergunta", "pergunta": question.id}
            key, revision, _, _ = self._scope(scope)
            _, sequence, state = self._read_state(key, revision)
            state["alvos"] = list(dict.fromkeys(alvos))
            base = self._save_state(key, revision, sequence, state)
            return _success(
                {"pergunta": question.id, "estado_pergunta": "aberta", "base_progresso": base},
                self._receipt(operation, created=[question.id, base]),
            )

        return self._write("pergunta_iniciar", payload, effect)

    def consultar(self, escopo, contratacoes, pagina, populacao, visao):
        try:
            key, revision, _, question = self._scope(escopo)
            base, _, state = self._read_state(key, revision)
            population = self._population(key, question, state, contratacoes, populacao)
            return _success(self._projection(escopo, base, state, population, question, pagina, visao))
        except ProgressError as exc:
            return exc.result

    def _validate_finding(self, finding, revision, capability, question, state):
        if not is_price_research(capability):
            raise ProgressError(
                "capacidade_indisponivel",
                "A admissão de achados de Benchmarking ainda não está implementada.",
                ["achados"], "Registre a interpretação provisória em anotacao.",
            )
        allowed = self._allowed(question)
        ids = self._candidate_refs(finding["contratacoes"], allowed, "achados.contratacoes")
        self._target_refs(finding["alvos"], revision, state["alvos"], price_only=True)
        evidence_candidates = set()
        quotes = []
        for support in finding["suporte"]:
            try:
                metadata = self.document_store.describe(support["documento"], workspace_id=self.workspace_id)
                if metadata["candidate_id"] is not None:
                    self._candidate_refs([f"@candidate-{metadata['candidate_id']}"], allowed, "achados.suporte")
                source = self.document_store.resolve(
                    support["documento"], workspace_id=self.workspace_id, passage_ids=support["trechos"],
                )
            except DocumentSourceError as exc:
                raise ProgressError("suporte_invalido", str(exc), ["achados.suporte"]) from None
            if source["candidate_id"] is not None:
                evidence_candidates.add(source["candidate_id"])
            quotes.append(source["evidence_quote"])
        observation_refs = set(finding["observacoes_preco"])
        observations = self.db.query(PriceObservation).filter(
            PriceObservation.workspace_id == self.workspace_id,
            PriceObservation.id.in_(observation_refs),
        ).all()
        if {row.id for row in observations} != observation_refs or any(
            row.verification_state != "verified" for row in observations
        ):
            raise ProgressError("observacao_invalida", "Use observações de preço verificadas deste espaço.", ["achados.observacoes_preco"])
        for row in observations:
            self._authorize("price_research.observation.read", "price_observation", row.id)
            evidence_candidates.add(row.candidate_id)
            quotes.append(row.evidence_quote)
        assessments = self.db.query(PriceComparabilityAssessment).filter(
            PriceComparabilityAssessment.workspace_id == self.workspace_id,
            PriceComparabilityAssessment.id.in_(finding["avaliacoes_preco"]),
        ).all()
        if {row.id for row in assessments} != set(finding["avaliacoes_preco"]) or any(
            row.referential_revision != revision or row.observation_id not in observation_refs
            or not row.evidence_satisfied
            for row in assessments
        ):
            raise ProgressError("avaliacao_invalida", "Use avaliações da revisão e das observações citadas.", ["achados.avaliacoes_preco"])
        for row in assessments:
            self._authorize("price_research.assessment.list", "price_observation", row.observation_id)
        if any(
            finding["alvos"] and reference_item_id(self.workspace_id, row.reference_target_key) not in finding["alvos"]
            for row in assessments
        ):
            raise ProgressError("avaliacao_fora_escopo", "A avaliação pertence a outro alvo.", ["achados.avaliacoes_preco"])
        if ids and not evidence_candidates.issubset(set(ids)):
            raise ProgressError("suporte_fora_escopo", "O suporte pertence a outra contratação.", ["achados.suporte"])
        self._candidate_refs([f"@candidate-{item}" for item in evidence_candidates], allowed, "achados.suporte")
        if finding["natureza"] in {"comparativa", "estatistica"} and not assessments:
            raise ProgressError("avaliacao_necessaria", "Informe as avaliações que sustentam a conclusão.", ["achados.avaliacoes_preco"])
        error = semantic_support_error(finding["texto"], quotes, candidate_id=ids[0] if len(ids) == 1 else None)
        if error:
            raise ProgressError("suporte_insuficiente", error, ["achados.suporte"])

    def registrar(self, escopo, base_progresso, anotacao, pendencias, cobertura, achados):
        try:
            _, _, _, authorized_question = self._scope(escopo)
            self._authorize("investigation.checkpoint.create" if authorized_question else "price_research.finding.admit",
                            "investigation" if authorized_question else None,
                            authorized_question.id if authorized_question else None)
        except ProgressError as exc:
            return exc.result
        payload = dict(escopo=escopo, base_progresso=base_progresso, anotacao=anotacao,
                       pendencias=pendencias, cobertura=cobertura, achados=achados)

        def effect(operation):
            key, revision, capability, question = self._scope(escopo)
            self._authorize("investigation.checkpoint.create" if question else "price_research.finding.admit",
                            "investigation" if question else None, question.id if question else None)
            base, sequence, state = self._read_state(key, revision)
            if base != base_progresso:
                raise _conflict()
            if question and question.status != InvestigationLifecycleStatus.OPEN:
                raise ProgressError("pergunta_encerrada", "A pergunta já foi encerrada.", ["escopo"])
            if anotacao is None and pendencias is None and cobertura is None and not achados:
                raise ProgressError("atualizacao_vazia", "Informe pelo menos uma alteração.", [])
            if anotacao is not None:
                state["anotacao"] = anotacao
            if pendencias is not None:
                if any(not item.strip() for item in pendencias):
                    raise ProgressError("pendencia_invalida", "Informe pendências não vazias.", ["pendencias"])
                state["pendencias"] = list(dict.fromkeys(pendencias))
            if cobertura is not None:
                population = cobertura["populacao"]
                members = self._population_members(population, question)
                refs = [row["contratacao"] for row in cobertura["resultados"]]
                if len(refs) != len(set(refs)) or not set(refs).issubset(members):
                    raise ProgressError("cobertura_invalida", "Cada resultado deve identificar um membro único da população.", ["cobertura.resultados"])
                results = state["coberturas"].setdefault(population, {})
                results.update({row["contratacao"]: row for row in cobertura["resultados"]})
                state["populacao"] = population
            created = []
            existing = []
            for finding in achados:
                self._validate_finding(finding, revision, capability, question, state)
                ref = _reference("ach_", key, finding)
                by_ref = {row["referencia"]: row for row in state["achados"]}
                if ref in by_ref:
                    existing.append(ref)
                    continue
                predecessor = finding["substitui"]
                if predecessor is not None and (
                    predecessor not in by_ref or any(row["substitui"] == predecessor for row in state["achados"])
                ):
                    raise ProgressError("achado_invalido", "Informe um achado vigente deste escopo.", ["achados.substitui"])
                state["achados"].append({"referencia": ref, **finding})
                created.append(ref)
            new_base = self._save_state(key, revision, sequence, state)
            data = self._projection(escopo, new_base, state, state["populacao"], question,
                                    {"limite": 50, "continuacao": None}, "resumo")
            return _success(data, self._receipt(operation, created=created, updated=[new_base], existing=existing))

        return self._write("progresso_registrar", payload, effect)

    def concluir(self, pergunta, resultado, justificativa, achados):
        self._authorize("investigation.finish", "investigation", pergunta)
        payload = dict(pergunta=pergunta, resultado=resultado, justificativa=justificativa, achados=achados)

        def effect(operation):
            scope = {"tipo": "pergunta", "pergunta": pergunta}
            key, revision, _, question = self._scope(scope)
            _, sequence, state = self._read_state(key, revision)
            if question.status != InvestigationLifecycleStatus.OPEN:
                raise ProgressError("pergunta_encerrada", "A pergunta já foi encerrada.", ["pergunta"])
            if not set(achados).issubset(row["referencia"] for row in state["achados"]):
                raise ProgressError("achado_invalido", "Use achados existentes desta pergunta.", ["achados"])
            if not justificativa.strip():
                raise ProgressError("justificativa_invalida", "Justifique o encerramento.", ["justificativa"])
            status = InvestigationLifecycleStatus.CANCELLED if resultado == "cancelada" else InvestigationLifecycleStatus.COMPLETED
            self.investigations.finish(
                self.db, self.context,
                InvestigationFinishRequest(self.workspace_id, pergunta, status, justificativa),
                commit=False,
            )
            state["encerramento"] = dict(resultado=resultado, justificativa=justificativa, achados=achados)
            base = self._save_state(key, revision, sequence, state)
            return _success({"pergunta": pergunta, "estado_pergunta": resultado, "achados": achados},
                            self._receipt(operation, updated=[pergunta, base]))

        return self._write("pergunta_concluir", payload, effect)


def create_progress_tools(db, workspace_id, context, policy, browser, referentials,
                          referential_revision, document_store, turn_ref):
    cases = ProgressCases(db, workspace_id, context, policy, browser, referentials,
                          referential_revision, document_store, turn_ref)

    def pergunta_iniciar(pergunta, finalidade, contratacoes, alvos):
        """Abre explicitamente uma pergunta durável. Informe finalidade e referências pertinentes."""
        return cases.iniciar(pergunta, finalidade, contratacoes, alvos)

    def progresso_consultar(escopo, contratacoes, pagina, populacao, visao):
        """Lê progresso de uma pergunta ou da pesquisa de preços. Pode fixar uma população para cobertura, sem abrir pergunta nem mudar progresso."""
        return cases.consultar(escopo, contratacoes, pagina, populacao, visao)

    def progresso_registrar(escopo, base_progresso, anotacao, pendencias, cobertura, achados):
        """Atualiza explicitamente o progresso versionado. Null preserva anotação/pendências/cobertura, texto vazio limpa a anotação, lista vazia limpa pendências. Achados de Benchmarking aguardam implementação."""
        return cases.registrar(escopo, base_progresso, anotacao, pendencias, cobertura, achados)

    def pergunta_concluir(pergunta, resultado, justificativa, achados):
        """Encerra ou cancela explicitamente uma pergunta, com justificativa e referências a achados existentes."""
        return cases.concluir(pergunta, resultado, justificativa, achados)

    return [pergunta_iniciar, progresso_consultar, progresso_registrar, pergunta_concluir]
