"""Maestro's opt-in price contract over the scoped Price Research ledger."""

import hashlib
import json
from typing import Any

from app.domain.maestro_acervo import falha, reference_item_id, resposta_colecao
from app.procurement.document_sources import DocumentSourceError
from app.services.price_evidence_service import PriceEvidenceService


PRICE_BASE = {"homologado": "homologated", "estimado_publicado": "estimated"}
BASIS_LABEL = {value: key for key, value in PRICE_BASE.items()}
RELATION = {"derivada_global": "derived_from_global", "convertida": "converted_basis"}
RELATION_LABEL = {value: key for key, value in RELATION.items()}
BLOCKERS = {
    "acceptance_pending": "Conversão comercial aguarda aceite explícito.",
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


def _receipt(operation, reference, *, existing=False):
    return {
        "operacao": operation, "criados": [] if existing else [reference],
        "atualizados": [], "ja_existentes": [reference] if existing else [], "falhas": [],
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
    }


def _evaluation(row):
    return {
        "referencia": row["id"],
        "avaliacao": {key: value for key, value in row["qualitative"].items() if key != "substitui"},
    }


def _transformation(row, observation, assessment):
    admission = {"automatic": "dispensado", "pending": "pendente", "accepted": "aceito"}
    return {
        "referencia": row["id"], "observacao": row["observation_id"], "avaliacao": row["assessment_id"],
        "relacao": RELATION_LABEL[row["relation"]], "base_origem": row["source_basis"],
        "base_destino": row["target_basis"], "valor_original": row["source_value"],
        "divisores": [
            {"nome": divisor["name"], "valor": divisor["value"], "suporte": divisor["support"]}
            for divisor in row["divisors"]
        ],
        "formula": row["formula"], "valor_resultante": row["result"],
        "justificativa": row["rationale"], "aceite": admission[row["statistical_admission_state"]],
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
         "motivo": assessment["qualitative"]["justificativa_uso"] or BLOCKERS["outside_primary_sample"]}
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


def create_price_contract_tools(db, workspace_id, context, cases, referentials, requested_revision):
    def revision_and_targets():
        cases.authorize_scope(context, workspace_id, action="price_research.revision.read")
        revision = referentials.active_revision_id(db, workspace_id)
        if not revision or (requested_revision and requested_revision != revision):
            raise ValueError("A pesquisa exige uma revisão confirmada e vigente.")
        targets = {
            reference_item_id(workspace_id, row["key"]): row
            for row in referentials.targets(db, workspace_id, revision) if row["included"]
        }
        return revision, targets

    def projection(revision, target):
        return cases.report_projection(
            db, context, workspace_id, referential_revision=revision,
            reference_target_key=target["key"], qualitative=True,
        )

    def precos_observacao_registrar(observacao: dict) -> dict:
        """Registra o fato de fonte a partir de documento_lido e trechos comprovados.
        Use em documento e trechos os identificadores retornados por documento_ler,
        sem copiar o texto dos trechos. Guarde dados.observacao.referencia para avaliar o fato.
        Campos desconhecidos permanecem nulos; nova leitura pode completar a evidência.
        A observação é independente do alvo e não estabelece comparabilidade.
        item_fonte identifica o item ou lote no documento examinado (número ou
        descrição identificadora se não numerado), nunca a referência do alvo.
        """
        if observacao["item_fonte"].startswith("refitem_"):
            return falha("item_fonte_invalido", "Informe o item ou lote do documento, não o alvo da pesquisa.",
                         ["observacao.item_fonte"], "Use a numeração do documento ou a descrição identificadora do item.")
        try:
            result = cases.admit_source_observation(
                db, context, workspace_id, source_ref=observacao["documento"],
                referential_revision=requested_revision, contract_fact=True,
                observed_at=observacao["data_preco"],
                proposal={
                    "item_key": observacao["item_fonte"],
                    "observation_level": "lot" if observacao["nivel"] == "lote" else "item",
                    "description": observacao["descricao"], "price_basis": PRICE_BASE[observacao["base_preco"]],
                    "passage_ids": observacao["trechos"], "unit": observacao["unidade"],
                    "quantity": observacao["quantidade"], "unit_price": observacao["preco_unitario"],
                    "total_price": observacao["preco_total"],
                },
            )
            if result["status"] not in {"recorded", "already_recorded"}:
                return falha(result.get("code", result["status"]),
                             result.get("error", "Confira o documento e os trechos."), ["observacao"],
                             "Leia o documento e use documento_lido e as referências dos trechos devolvidos.")
            row = _observation(result["observation"])
            pending = [field for field in ("unidade", "quantidade", "data_preco") if row[field] is None]
            if row["preco_unitario"] is None and row["preco_total"] is None:
                pending.extend(["preco_unitario", "preco_total"])
            blockers = [_block("campos_pendentes", "Há dados da fonte a esclarecer.", pending,
                               "Leia outros trechos e registre o fato completo.")] if pending else []
            return _response({
                "observacao": row, "admissao": "pendente" if pending else "admitida",
                "campos_pendentes": pending,
            }, blockers=blockers, receipt=_receipt(
                "precos_observacao_registrar", row["referencia"],
                existing=result["status"] == "already_recorded",
            ))
        except DocumentSourceError as exc:
            return falha(exc.code, str(exc), ["observacao.documento", "observacao.trechos"])
        except ValueError as exc:
            return falha("observacao_invalida", str(exc), ["observacao"])

    def precos_comparabilidade_registrar(avaliacao: dict, substitui: str | None = None) -> dict:
        """Registra avaliação qualitativa revisionada e uso explícito por alvo.
        Em avaliacao.observacao, use dados.observacao.referencia do registro do fato
        ou a referencia em dados.observacoes de precos_consultar. Em alvo, use a
        referência de itens_referencia_listar ou de dados.alvos em precos_consultar.
        Obtenha a escala com precos_consultar (visao=resumo). Use exatamente
        escala_ativa.referencia em escala e um rótulo de escala_ativa.categorias
        em grau. Não invente identificadores nem atribua percentuais à escala.
        Para corrigir uma avaliação, informe sua referência em substitui.
        """
        try:
            revision, targets = revision_and_targets()
            target = targets.get(avaliacao["alvo"])
            if not target:
                raise ValueError("O alvo não pertence à revisão ativa da pesquisa.")
            scale = referentials.comparability_scale(db, workspace_id, revision)
            labels = [row["rotulo"] for row in scale["categorias"]]
            if avaliacao["escala"] != scale["referencia"] or avaliacao["grau"] not in labels:
                return falha("escala_invalida",
                             f"Escala ativa: {scale['referencia']}. Categorias válidas: {', '.join(labels)}.",
                             ["avaliacao.escala", "avaliacao.grau"],
                             "Use a referência exata e a categoria adequada ou consulte precos_consultar com visao=resumo.")
            prior = cases.list_assessments(db, context, workspace_id, avaliacao["observacao"])
            row = cases.assess_qualitative(
                db, context, workspace_id, revision=revision, target_key=target["key"],
                evaluation=avaliacao, supersedes=substitui,
            )
            proj = projection(revision, target)
            blockers = _projection_blockers(proj) if avaliacao["uso"] == "principal" else []
            apt = any(item["assessment"]["id"] == row["id"] and item["primary_sample"]
                      for item in proj["observations"])
            return _response({
                "avaliacao": row["id"], "uso_solicitado": avaliacao["uso"],
                "apta_ao_calculo": apt, "impedimentos_calculo": blockers,
            }, blockers=blockers, receipt=_receipt(
                "precos_comparabilidade_registrar", row["id"],
                existing=any(item["id"] == row["id"] for item in prior),
            ))
        except ValueError as exc:
            return falha("avaliacao_invalida", str(exc), ["avaliacao", "substitui"],
                         "Consulte precos_consultar com visao=observacoes para recuperar as referências e avaliações vigentes.")

    def precos_base_transformar(
        observacao: str, avaliacao: str, relacao: str, base_origem: str,
        base_destino: str, campo_valor: str, divisores: list[dict], justificativa: str,
    ) -> dict:
        """Executa divisões apoiadas em trechos comprovados, preservando o original.
        Derivação global usa o documento observado. Conversão comercial exige aceite
        explícito do usuário na operação própria do produto antes da estatística.
        """
        try:
            revision, targets = revision_and_targets()
            rows = cases.list_assessments(db, context, workspace_id, observacao, referential_revision=revision)
            row = next((item for item in rows if item["id"] == avaliacao and item.get("qualitative")), None)
            if not row:
                raise ValueError("Avaliação qualitativa vigente não encontrada.")
            target = targets.get(row["qualitative"]["alvo"])
            latest = next((item for item in reversed(rows) if item.get("qualitative")
                           and item["reference_target_key"] == row["reference_target_key"]), None)
            if not target or not latest or latest["id"] != avaliacao:
                raise ValueError("Use a avaliação qualitativa corrente do alvo.")
            prior = cases.list_price_basis_transformations(
                db, context, workspace_id, assessment_id=avaliacao,
            )
            result = cases.create_price_basis_transformation(
                db, context, workspace_id, observacao, avaliacao,
                relation=RELATION[relacao], source_basis=base_origem, target_basis=base_destino,
                source_value_field={"unitario": "unit_price", "total": "total_price"}[campo_valor],
                divisors=[{"name": item["nome"], "value": item["valor"], "support": item["suporte"]}
                          for item in divisores],
                rationale=justificativa, provenance="maestro_contract",
            )
            observation = cases.get_observation(db, context, workspace_id, observacao)
            transformed = _transformation(result, observation, row)
            blockers = []
            if transformed["aceite"] == "pendente":
                blockers.append(_block("aceite_pendente", "Conversão comercial aguarda aceite explícito.",
                                       ["transformacao"], "Solicite o aceite pelo produto."))
            return _response({
                "transformacao": transformed["referencia"], "valor_original": transformed["valor_original"],
                "valor_resultante": transformed["valor_resultante"], "formula": transformed["formula"],
                "aceite": transformed["aceite"], "apta_ao_calculo": transformed["apta_ao_calculo"],
            }, blockers=blockers, receipt=_receipt(
                "precos_base_transformar", result["id"],
                existing=any(item["id"] == result["id"] for item in prior),
            ))
        except DocumentSourceError as exc:
            return falha(exc.code, str(exc), ["divisores"])
        except ValueError as exc:
            return falha("transformacao_invalida", str(exc), ["observacao", "avaliacao", "divisores"])

    def precos_consultar(
        visao: str, alvos: list[str] | None, contratacao: str | None,
        observacao: str | None, pagina: dict, transformacao: str | None,
        incluir_historico: bool,
    ) -> dict:
        """Consulta escala, observações, avaliações, amostra e relatório por alvo.
        Use visao=resumo para escala e situação da coleta, visao=observacoes para
        recuperar os fatos e suas referências, e visao=relatorio para obter as
        estatísticas calculadas e limitações da amostra antes de apresentar valores.
        Alvos restringem avaliações e relatórios; fatos de fonte são independentes.
        A estatística usa toda a seleção principal registrada. A paginação e filtros
        documentais limitam a leitura de evidências, sem mudar a população de cálculo.
        Histórico numérico anterior é retornado quando solicitado.
        """
        try:
            revision, targets = revision_and_targets()
            if alvos is not None:
                if not set(alvos).issubset(targets):
                    raise ValueError("Alvo não pertence à revisão ativa.")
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
            legacy_ids = {
                row["observation_id"] for row in all_assessments
                if incluir_historico and row["score"] is not None
                and (alvos is None or row["reference_target_key"] in target_keys)
            }
            observations = [row for row in source_rows if _proof(row) or row["id"] in legacy_ids]
            query_key = _digest([workspace_id, revision, visao, alvos, contratacao,
                                 observacao, transformacao, incluir_historico,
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
                and (alvos is None or row["reference_target_key"] in target_keys)
            ]
            legacy = [
                {"referencia": row["id"], "observacao": row["observation_id"],
                 "alvo": reference_item_id(workspace_id, row["reference_target_key"] or "historico_sem_alvo"),
                 "metodo": "percentual", "percentual": row["score"],
                 "justificativa": row["rationale"],
                 "base_atual": row["referential_revision"] == revision}
                for row in all_assessments
                if incluir_historico and row["score"] is not None
                and row["observation_id"] in page_ids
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
            return _response({
                "alvos": states, "observacoes": [_observation(row) for row in page if _proof(row)],
                "avaliacoes": [_evaluation(row) for row in assessment_rows],
                "relatorios": reports, "colecao": resposta_colecao(page, len(observations), continuation),
                "avisos": [], "transformacoes": transforms,
                "escala_ativa": referentials.comparability_scale(db, workspace_id, revision),
                "avaliacoes_historicas": legacy,
            }, blockers=blockers, empty=not page and not states and not legacy)
        except ValueError as exc:
            return falha("consulta_invalida", str(exc), ["alvos", "contratacao", "observacao", "pagina", "transformacao"])

    return [precos_consultar, precos_observacao_registrar, precos_comparabilidade_registrar, precos_base_transformar]
