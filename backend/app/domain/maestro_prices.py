"""Maestro's opt-in price contract over the scoped Price Research ledger."""

import hashlib
import json
from typing import Any

from app.domain.maestro_acervo import falha, price_research_targets, reference_item_id, resposta_colecao
from app.procurement.document_sources import DocumentSourceError
from app.services.price_evidence_service import PriceEvidenceService


PRICE_BASE = {"homologado": "homologated", "estimado_publicado": "estimated"}
BASIS_LABEL = {value: key for key, value in PRICE_BASE.items()}
RELATION = {"derivada_global": "derived_from_global", "convertida": "converted_basis"}
RELATION_LABEL = {value: key for key, value in RELATION.items()}
BLOCKERS = {
    "duplicate_source": "Mais de uma observação principal da mesma fonte.",
    "no_target_basis_unit_value": "Falta evidência, unidade compreendida, preço unitário ou transformação admitida na base do alvo.",
    "estimated_before_explicit_supplementation": "Preço estimado publicado sem suplementação autorizada.",
    "primary_population_blocked": "Seleção principal bloqueada por outra observação.",
    "outside_primary_sample": "Uso registrado fora da amostra principal.",
}


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")).hexdigest()


def _block(code, message, fields, recovery=None):
    return {"codigo": code, "mensagem": message, "campos": fields, "recuperacao": recovery}


def _response(data, *, blockers=None, receipt=None, empty=False):
    return {
        "estado": "parcial" if blockers else "vazio" if empty else "sucesso",
        "dados": data, "impedimentos": blockers or [], "recibo": receipt,
    }


def _proof(row):
    try:
        locator = json.loads(row.get("evidence_locator") or "{}")
        if isinstance(locator, dict) and locator.get("source_ref") and locator.get("passage_ids"):
            return locator
    except (ValueError, TypeError):
        pass
    return None


def _observation(row):
    proof = _proof(row)
    if not proof:
        return None
    return {
        "referencia": row["id"], "documento": proof["source_ref"], "trechos": proof["passage_ids"],
        "item_fonte": row["item_key"], "nivel": "lote" if row["observation_level"] == "lot" else "item",
        "descricao": row["description"], "base_preco": BASIS_LABEL[row["price_basis"]],
        "unidade": row["unit"], "quantidade": row["quantity"], "preco_unitario": row["unit_price"],
        "preco_total": row["total_price"], "data_preco": row["observed_at"],
        "observacoes": row["notes"],
    }


def _evaluation(row):
    qualitative = row["qualitative"]
    evaluation = {
        key: value for key, value in qualitative.items()
        if key not in {"substitui", "justificativa_uso", "dimensoes", "diferencas"}
    }
    # Preserve distinct legacy evidence in the single rationale without changing the stored assessment.
    parts = []

    def normalize(text):
        return " ".join(text.casefold().split()).rstrip(".?!")

    def append_distinct(text):
        if not text or not text.strip():
            return
        normalized = normalize(text)
        if any(normalize(part) == normalized or normalize(part).startswith(normalized + " ")
               for part in parts):
            return
        parts.append(text.strip())

    append_distinct(qualitative.get("justificativa"))
    append_distinct(qualitative.get("justificativa_uso"))
    for difference in qualitative.get("diferencas") or []:
        append_distinct(difference)
    for dimension in qualitative.get("dimensoes") or []:
        append_distinct(dimension.get("justificativa"))
    if len(parts) > 1 or not evaluation.get("justificativa"):
        evaluation["justificativa"] = "\n".join(parts)
    return {
        "referencia": row["id"], "revisao": row["referential_revision"],
        "avaliacao": evaluation,
        **({"criterios_analise": row["analysis_criteria"]} if row.get("analysis_criteria") is not None else {}),
    }


def _bind_analysis_criteria(evaluation, turn_criteria):
    evaluation = dict(evaluation)
    evaluation.pop("analysis_criteria", None)
    declared = evaluation.pop("criterios_analise", None)
    if declared is None:
        if not turn_criteria:
            return evaluation
        if len(turn_criteria) == 1 and not next(iter(turn_criteria.values())):
            declared = {"version": next(iter(turn_criteria)), "phrases": []}
        else:
            raise ValueError("Informe criterios_analise com a versão usada e as frases efetivamente aplicadas.")
    text = turn_criteria.get(declared["version"])
    if text is None:
        raise ValueError("Use uma versão dos critérios da fotografia ou de um salvamento deste turno.")
    if any(not phrase.strip() or phrase not in text for phrase in declared["phrases"]):
        raise ValueError("Copie literalmente as frases aplicadas da versão de critérios informada.")
    return {**evaluation, "analysis_criteria": declared}


def _transformation(row, observation, assessment):
    return {
        "referencia": row["id"], "observacao": row["observation_id"], "avaliacao": row["assessment_id"],
        "relacao": RELATION_LABEL[row["relation"]], "base_origem": row["source_basis"],
        "base_destino": row["target_basis"], "valor_original": row["source_value"],
        "divisores": [
            {"nome": divisor["name"], "valor": divisor["value"], "suporte": divisor["support"]}
            for divisor in row["divisors"]
        ],
        "formula": row["formula"], "valor_resultante": row["result"],
        "justificativa": row["rationale"],
        "apta_ao_calculo": PriceEvidenceService.statistical_value_from_snapshots(
            observation, assessment, row,
        ) is not None,
    }


def _projection_blockers(projection):
    return [
        _block(row["reason"], BLOCKERS.get(row["reason"], row["reason"]),
               [row["observation_id"], row["assessment_id"]],
               "Revise a evidência, a avaliação ou a transformação e consulte novamente.")
        for row in projection["primary_blockers"]
    ]


def _report(target, reference, projection, assessments):
    stats = projection["primary_statistics"]
    rows = projection["observations"]
    selected = [row for row in rows if row["primary_sample"]]
    intended = projection["intended_primary_observation_ids"]
    exclusions = [
        {"observacao": assessment["observation_id"],
         "motivo": (assessment["qualitative"].get("justificativa_uso")
                    or assessment["qualitative"].get("justificativa")
                    or BLOCKERS["outside_primary_sample"])}
        for assessment in assessments
        if assessment["qualitative"]["uso"] != "principal"
    ]
    if projection["primary_blockers"]:
        by_observation = {row["observation_id"]: row["reason"] for row in projection["primary_blockers"]}
        exclusions.extend({
            "observacao": observation,
            "motivo": BLOCKERS[by_observation.get(observation, "primary_population_blocked")],
        } for observation in intended)
    limitations = [projection["limitation"]] if projection["limitation"] else []
    if projection["primary_blockers"]:
        limitations.append("Seleção principal pretendida: " + ", ".join(intended))
    selected_ids = [row["id"] for row in selected]
    transformation_ids = [row["transformation"]["id"] for row in selected if row["transformation"]]
    return {
        "alvo": reference, "observacoes_incluidas": selected_ids,
        "avaliacoes_utilizadas": [row["assessment"]["id"] for row in selected],
        "exclusoes": exclusions,
        "estatisticas": {
            "quantidade": stats["population_size"], "media": stats["mean"], "mediana": stats["median"],
            "p25": stats["p25"], "p75": stats["p75"], "desvio_padrao": stats["standard_deviation"],
            "coeficiente_variacao": stats["coefficient_of_variation"],
            "preco_referencia": projection["recommended_estimate"], "metodo": stats["method"],
        },
        "limitacoes": limitations, "transformacoes": transformation_ids,
        "quantidade_confirmada": projection["research_quantity"],
        "total_estimado": projection["estimated_total"], "versao_metodo": stats["method_version"],
        "populacao_calculo": "pricepop_" + _digest([
            reference, intended, projection["intended_primary_assessment_ids"], selected_ids,
            transformation_ids, projection["primary_blockers"], stats["method_version"],
        ]),
        "bases": [
            {"base_preco": label, "quantidade": sum(row["price_basis"] == basis for row in selected)}
            for label, basis in PRICE_BASE.items()
        ],
    }


def create_price_contract_tools(
    db, workspace_id, context, cases, referentials, requested_revision, *,
    price_collection_goals=None, turn_criteria=None,
):
    goals = dict(price_collection_goals or {})
    def revision_and_targets(*, for_write=True, read_revision=None):
        cases.authorize_scope(context, workspace_id, action="price_research.revision.read")
        active = referentials.active_revision_id(db, workspace_id)
        revision = read_revision or requested_revision or active
        if not revision or (for_write and revision != active):
            raise ValueError("A pesquisa exige uma revisão confirmada e vigente.")
        if referentials.get_revision(db, workspace_id, revision) is None:
            raise ValueError("Revisão confirmada não encontrada no Workspace.")
        targets = price_research_targets(workspace_id, referentials.targets(db, workspace_id, revision))
        return revision, targets

    def projection(revision, target):
        return cases.report_projection(
            db, context, workspace_id, referential_revision=revision,
            reference_target_key=target["key"], qualitative=True,
            requested_goal=goals.get(reference_item_id(workspace_id, target["key"])),
        )

    def precos_salvar(registro: dict) -> dict:
        """Registra, avalia ou corrige um preço e suas avaliações em uma chamada.
        registro.operacao=registrar: informe observacao com o fato completo e,
        opcionalmente, avaliacoes fundamentadas por alvo. O backend vincula o preço.
        registro.operacao=avaliar: informe referencia do preço existente e avaliacoes
        completas dos alvos pertinentes. Use substitui na avaliação existente.
        Alvos omitidos permanecem intactos; não reenvie o fato.
        registro.operacao=corrigir: informe referencia, observacao completa e
        avaliacoes de todos os alvos já avaliados na revisão vigente. O backend
        mantém as referências do preço e avaliações; fundamente novamente as conversões.
        Em observacao.documento, use a referência exata de documento_lido retornada
        por documento_ler, nunca a referência docp da listagem. Use os trechos da leitura.
        item_fonte identifica o item ou lote no documento, não o alvo da pesquisa.
        Registre unidade, quantidade, preco_unitario e preco_total originais do mesmo
        item ou lote da fonte e da base de preço informada. Não substitua esses fatos
        pelos dados do referencial nem por valores convertidos ou normalizados para o alvo.
        Trate a relação com o referencial e eventuais conversões em avaliacoes.
        Campos factuais desconhecidos ficam nulos; registre ressalvas em observacoes.
        Consulte precos_consultar para escala_ativa, referências e situação da coleta.
        Use a escala e categoria vigentes. Em justificativa, fundamente o grau e o
        uso na amostra, considerando semelhanças, diferenças relevantes e relação
        de base. Informe conversao com operandos comprovados, ou null
        quando não se aplicar ou faltarem provas. Avaliações são independentes por alvo.
        Quando houver critérios no turno, informe criterios_analise com version e phrases
        em cada avaliação. Copie apenas as frases aplicadas ao julgamento e use []
        quando nenhuma se aplicar. A versão vem da fotografia ou de um salvamento
        que alterou os critérios neste turno.
        """
        operation = registro["operacao"]
        fact = registro.get("observacao")
        reference = registro.get("referencia")
        evaluations = registro.get("avaliacoes") or []
        if fact and fact["item_fonte"].startswith("refitem_"):
            return falha("item_fonte_invalido", "Informe o item ou lote do documento, não o alvo da pesquisa.",
                         ["registro.observacao.item_fonte"], "Use a numeração do documento ou a descrição identificadora do item.")
        try:
            revision, targets = (revision_and_targets()
                                 if evaluations or operation == "avaliar"
                                 else (requested_revision, {}))
            entries = []
            if evaluations:
                admitted_criteria = dict(turn_criteria or {})
                scale = referentials.comparability_scale(db, workspace_id, revision)
                labels = [row["rotulo"] for row in scale["categorias"]]
                seen = set()
                for evaluation in evaluations:
                    target = targets.get(evaluation["alvo"])
                    if target is None or target["key"] in seen:
                        raise ValueError("Informe uma avaliação por alvo vigente, sem duplicação.")
                    seen.add(target["key"])
                    if evaluation["escala"] != scale["referencia"] or evaluation["grau"] not in labels:
                        return falha("escala_invalida",
                                     f"Escala ativa: {scale['referencia']}. Categorias válidas: {', '.join(labels)}.",
                                     ["registro.avaliacoes.escala", "registro.avaliacoes.grau"],
                                     "Use a referência exata e a categoria adequada ou consulte precos_consultar com visao=resumo.")
                    entries.append((target["key"], _bind_analysis_criteria(evaluation, admitted_criteria)))
            if operation == "avaliar":
                if not _proof(cases.get_observation(db, context, workspace_id, reference)):
                    raise ValueError("A referência não identifica uma observação de fonte documental.")
                result = cases.assess_price_observation(
                    db, context, workspace_id, reference, revision=revision, evaluations=entries,
                )
            else:
                result = cases.admit_source_observation(
                    db, context, workspace_id, source_ref=fact["documento"],
                    referential_revision=revision, contract_fact=True,
                    observed_at=fact["data_preco"], notes=fact.get("observacoes"),
                    replace_id=reference, replacement_evaluations=entries,
                    proposal={
                        "item_key": fact["item_fonte"],
                        "observation_level": "lot" if fact["nivel"] == "lote" else "item",
                        "description": fact["descricao"], "price_basis": PRICE_BASE[fact["base_preco"]],
                        "passage_ids": fact["trechos"], "unit": fact["unidade"],
                        "quantity": fact["quantidade"], "unit_price": fact["preco_unitario"],
                        "total_price": fact["preco_total"],
                    },
                )
                if result["status"] not in {"recorded", "already_recorded", "replaced"}:
                    return falha(result.get("code", result["status"]),
                                 result.get("error", "Confira o documento e os trechos."), ["registro.observacao"],
                                 "Leia o documento e use documento_lido e as referências dos trechos devolvidos.")
            row = _observation(result["observation"])
            pending = [field for field in ("unidade", "quantidade", "data_preco") if row[field] is None]
            if row["preco_unitario"] is None and row["preco_total"] is None:
                pending.extend(["preco_unitario", "preco_total"])
            blockers = [_block("campos_pendentes", "Há dados da fonte a esclarecer.", pending,
                               "Leia outros trechos e registre o fato completo.")] if pending else []
            receipt = {"operacao": "precos_salvar", "criados": [], "atualizados": [],
                       "ja_existentes": [], "falhas": []}
            fact_status = {"recorded": "criados", "replaced": "atualizados",
                           "already_recorded": "ja_existentes"}
            receipt[fact_status.get(result.get("status"), "ja_existentes")].append(row["referencia"])
            saved = []
            for item in result["assessments"]:
                assessment = item["assessment"]
                evaluation = assessment["qualitative"]
                proj = projection(revision, targets[evaluation["alvo"]])
                calculation_blockers = _projection_blockers(proj) if evaluation["uso"] == "principal" else []
                blockers.extend(calculation_blockers)
                projected = next(value for value in proj["observations"]
                                 if value["assessment"]["id"] == assessment["id"])
                conversion = projected["transformation"]
                transformed = _transformation(conversion, projected, assessment) if conversion and all(
                    divisor.get("support") for divisor in conversion["divisors"]
                ) else None
                saved.append({
                    "avaliacao": assessment["id"], "detalhes": _evaluation(assessment),
                    "uso_solicitado": evaluation["uso"], "apta_ao_calculo": projected["primary_sample"],
                    "impedimentos_calculo": calculation_blockers, "transformacao": transformed,
                })
                receipt[{"created": "criados", "updated": "atualizados",
                         "existing": "ja_existentes"}[item["status"]]].append(assessment["id"])
            if not saved and operation == "registrar":
                active = referentials.active_revision_id(db, workspace_id)
                if not active or not cases.list_assessments(
                    db, context, workspace_id, row["referencia"], referential_revision=active,
                ):
                    blockers.append(_block("avaliacao_pendente", "Preço registrado sem avaliação por alvo.",
                                           [row["referencia"]], "Avalie os alvos pertinentes quando houver fundamento."))
            return _response({
                "observacao": row, "admissao": "pendente" if pending else "admitida",
                "campos_pendentes": pending, "avaliacoes": saved,
            }, blockers=blockers, receipt=receipt)
        except DocumentSourceError as exc:
            db.rollback()
            return falha(exc.code, str(exc), ["registro"])
        except ValueError as exc:
            db.rollback()
            return falha("avaliacao_invalida" if operation == "avaliar" else "observacao_invalida",
                         str(exc), ["registro"],
                         "Consulte precos_consultar com visao=observacoes para recuperar as referências e avaliações vigentes.")

    def precos_observacao_excluir_registro_indevido(observacao: str, justificativa: str) -> dict:
        """Exclui uma única observação errada ou duplicada, com referência exata e justificativa.
        Evidências válidas incomparáveis ou incompletas permanecem registradas.
        """
        try:
            cases.delete_observation(db, context, workspace_id, observacao, rationale=justificativa)
            return _response({"observacao_excluida": observacao, "justificativa": justificativa})
        except ValueError as exc:
            db.rollback()
            return falha("exclusao_invalida", str(exc), ["observacao", "justificativa"])

    def precos_consultar(
        visao: str, alvos: list[str] | None, contratacao: str | None,
        observacao: str | None, pagina: dict, transformacao: str | None,
        incluir_historico: bool, revisao: str | None = None,
    ) -> dict:
        """Consulta escala, observações, avaliações, amostra e relatório por alvo.
        Use visao=resumo para escala e situação da coleta, visao=observacoes para
        recuperar os fatos e suas referências, e visao=relatorio para obter as
        estatísticas calculadas e limitações da amostra antes de apresentar valores.
        Alvos restringem avaliações e relatórios; fatos de fonte são independentes.
        A estatística usa toda a seleção principal registrada. A paginação e filtros
        documentais limitam a leitura de evidências, sem mudar a população de cálculo.
        O histórico, quando solicitado sem revisao, inclui avaliações qualitativas de outras revisões.
        Informe revisao para consultar os alvos e avaliações dessa versão confirmada,
        sem mudar a base do turno nem autorizar gravação nela.
        A consulta usa a revisão vinculada ao turno, mesmo se uma sucessora for
        confirmada durante a conversa. Não apresente esse cálculo como vigente.
        """
        try:
            revision, targets = revision_and_targets(for_write=False, read_revision=revisao)
            if alvos is not None:
                if not set(alvos).issubset(targets):
                    raise ValueError("Alvo não pertence à revisão vinculada ao turno.")
                targets = {key: value for key, value in targets.items() if key in alvos}
            candidate_id = None
            if contratacao is not None:
                if not contratacao.startswith("@candidate-"):
                    raise ValueError("Referência de contratação inválida.")
                candidate_id = int(contratacao.removeprefix("@candidate-"))
            source_rows = cases.list_observations(db, context, workspace_id, candidate_id=candidate_id)
            if observacao is not None:
                cases.get_observation(db, context, workspace_id, observacao)
                source_rows = [row for row in source_rows if row["id"] == observacao]
            all_assessments = cases.list_assessments(db, context, workspace_id)
            current = {}
            for row in reversed(all_assessments):
                if row.get("qualitative") and row["referential_revision"] == revision:
                    current.setdefault((row["observation_id"], row["reference_target_key"]), row)
            target_keys = {target["key"] for target in targets.values()}
            if transformacao:
                transformations = cases.list_price_basis_transformations(db, context, workspace_id)
                transform_row = next((row for row in transformations if row["id"] == transformacao), None)
                if transform_row is None:
                    raise ValueError("Transformação não encontrada no workspace.")
                source_rows = [row for row in source_rows if row["id"] == transform_row["observation_id"]]
            observations = [row for row in source_rows if _proof(row)]
            query_key = _digest([workspace_id, revision, visao, alvos, contratacao,
                                 observacao, transformacao, incluir_historico, revisao,
                                 [row["id"] for row in observations]])
            offset = 0
            if pagina["continuacao"]:
                key, position = pagina["continuacao"].rsplit(".", 1)
                offset = int(position)
                if key != query_key or not 0 < offset < len(observations):
                    raise ValueError("Continuação não corresponde à consulta. Recomece pela primeira página.")
            # JSON Schema aceita números integrais representados como float.
            end = offset + int(pagina["limite"])
            page = observations[offset:end]
            page_ids = {row["id"] for row in page}
            continuation = f"{query_key}.{end}" if end < len(observations) else None
            assessment_rows = [
                row for row in all_assessments
                if row.get("qualitative") and row["observation_id"] in page_ids
                and (incluir_historico or row in current.values())
                and (revisao is None or row["referential_revision"] == revision)
                and (alvos is None or row["reference_target_key"] in target_keys)
            ]
            assessment_by_id = {row["id"]: row for row in assessment_rows}
            obs_by_id = {row["id"]: row for row in page}
            transforms = []
            for row in cases.list_price_basis_transformations(db, context, workspace_id):
                if (row["assessment_id"] in assessment_by_id and row["observation_id"] in obs_by_id
                    and all(divisor.get("support") for divisor in row["divisors"])
                    and (transformacao is None or row["id"] == transformacao)):
                    transforms.append(_transformation(
                        row, obs_by_id[row["observation_id"]], assessment_by_id[row["assessment_id"]],
                    ))
            states, reports, blockers = [], [], []
            for reference, target in targets.items():
                proj = projection(revision, target)
                collection = proj["collection"]
                target_blockers = _projection_blockers(proj)
                blockers.extend(target_blockers)
                states.append({
                    "alvo": reference, "validas": collection["direct_observations"],
                    "fontes_distintas": collection["distinct_sources"],
                    "meta": collection["target_direct_observations"],
                    "minimo": collection["minimum_direct_observations"],
                    "estado": "bloqueado" if target_blockers else "satisfeito" if collection["target_met"] else "pendente",
                    "limitacoes": [proj["limitation"]] if proj["limitation"] else [],
                })
                if visao in {"amostra", "relatorio"}:
                    reports.append(_report(target, reference, proj, [
                        row for row in current.values() if row["reference_target_key"] == target["key"]
                    ]))
            active = referentials.active_revision_id(db, workspace_id)
            warnings = ([f"Consulta vinculada à revisão {revision}; revisão vigente: {active}. Não é um cálculo vigente."]
                        if revision != active else [])
            return _response({
                "revisao": revision, "alvos": states, "observacoes": [_observation(row) for row in page if _proof(row)],
                "avaliacoes": [_evaluation(row) for row in assessment_rows],
                "relatorios": reports, "colecao": resposta_colecao(page, len(observations), continuation),
                "avisos": warnings, "transformacoes": transforms,
                "escala_ativa": referentials.comparability_scale(db, workspace_id, revision),
            }, blockers=blockers, empty=not page and not states)
        except ValueError as exc:
            return falha("consulta_invalida", str(exc), ["alvos", "contratacao", "observacao", "pagina", "transformacao"])

    return [precos_consultar, precos_salvar, precos_observacao_excluir_registro_indevido]
