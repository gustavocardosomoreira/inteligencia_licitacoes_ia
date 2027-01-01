from __future__ import annotations

from math import isfinite
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from app.entry_preparation.item_table import ITEM_PATTERN, table_warnings, without_catalog_reference


ExceptionConfirmationKey = tuple[str, str, str, str]


def _review_text(value: object) -> str:
    return " ".join(str(value or "").split()).casefold()


def search_basis(proposal: dict) -> tuple:
    return (
        _review_text(proposal.get("objeto")),
        tuple(sorted(_review_text(item.get("descricao"))
                     for item in proposal.get("itens", []) if item.get("incluir_na_pesquisa", True))),
    )


def search_terms(proposal: dict) -> tuple:
    # Compare content for review only; keep the published order for discovery.
    return tuple(sorted({_review_text(term) for term in proposal.get("termos_busca", [])} - {""}))


class EntryProposalValidationError(ValueError):
    def __init__(self, message: str, *, field_errors: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.field_errors = field_errors or []


class OfficialBasis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sistema: str = Field(description=(
        "Sistema oficial de custos ou preços de referência, como SINAPI, SICRO ou EMOP. "
        "CATMAT/CATSER são catálogos de classificação e não pertencem a base_oficial."
    ))
    codigo: str
    source_ref: str

    @field_validator("sistema", "codigo", "source_ref")
    @classmethod
    def non_empty(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("campo obrigatório")
        return normalized

    @field_validator("sistema")
    @classmethod
    def cost_system_not_catalog(cls, value: str) -> str:
        if re.search(r"\b(?:CATMAT|CATSER)\b", value, re.IGNORECASE):
            raise ValueError(
                "CATMAT/CATSER são catálogos de classificação, não sistemas oficiais "
                "de custos. Use base_oficial=null, mantenha o item na pesquisa e "
                "não inclua o código na descrição."
            )
        return value


class EntryProposalItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_key: str
    numero: str = Field(description="Numeração original do item, simples ou hierárquica, como 1 ou 1.2.")
    descricao: str = Field(description="Identidade e descrição técnica completa e autossuficiente do bem ou serviço, incluindo condições específicas relevantes, fiel à entrada.")
    unidade: str | None = Field(default=None, description="Unidade de fornecimento sustentada pela entrada ou correção humana; null se ausente, sem inferência por contagem.")
    quantidade: float | None = Field(default=None, description="Quantidade contratual informada na entrada ou correção humana; null se ausente. Não confundir com dimensionamento do serviço.")
    source_refs: list[str] = Field(default_factory=list)
    base_oficial: OfficialBasis | None = None
    incluir_na_pesquisa: bool = True
    confirmacao_excepcional: bool = False

    @field_validator("item_key", "descricao")
    @classmethod
    def required_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("campo obrigatório")
        return normalized

    @field_validator("numero", mode="before")
    @classmethod
    def ordinal(cls, value: Any) -> str:
        if isinstance(value, int) and not isinstance(value, bool):
            value = str(value)
        if not isinstance(value, str) or not ITEM_PATTERN.fullmatch(value.strip()):
            raise ValueError("use numeração como 1 ou 1.2")
        return value.strip()

    @field_validator("descricao", mode="before")
    @classmethod
    def remove_catalog_code(cls, value: Any) -> Any:
        return without_catalog_reference(value) if isinstance(value, str) else value

    @field_validator("unidade")
    @classmethod
    def optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @field_validator("quantidade")
    @classmethod
    def valid_quantity(cls, value: float | None) -> float | None:
        if value is None:
            return None
        if not isfinite(value) or value <= 0:
            raise ValueError("quantidade deve ser finita e maior que zero")
        return value

    @field_validator("source_refs")
    @classmethod
    def unique_source_refs(cls, value: list[str]) -> list[str]:
        normalized = [item.strip() for item in value if item.strip()]
        if len(set(normalized)) != len(normalized):
            raise ValueError("source_refs não podem se repetir")
        return normalized

class EntryProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    modo_operacao: Literal["pesquisa_precos", "benchmarking"]
    titulo_workspace: str
    objeto: str = Field(description=(
        "Redação original do objeto formal expressamente declarado e aplicável, inclusive "
        "em texto livre. Corrija apenas artefatos inequívocos de extração e espaços. "
        "Não resuma nem acrescente itens, quantidades, justificativas ou condições. "
        "Títulos editoriais não são objeto formal por si sós; na ausência de definição expressa, formule o objeto substantivo."
    ))
    fontes: list[str] = Field(default_factory=list)
    itens: list[EntryProposalItem] = Field(default_factory=list)
    intencao_inicial: str | None = None
    termos_busca: list[str]
    lacunas: list[str] = Field(default_factory=list)

    @field_validator("titulo_workspace", "objeto")
    @classmethod
    def required_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("campo obrigatório")
        return normalized

    @field_validator("intencao_inicial")
    @classmethod
    def optional_intent(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    @field_validator("fontes")
    @classmethod
    def unique_sources(cls, value: list[str]) -> list[str]:
        normalized = [item.strip() for item in value if item.strip()]
        if len(set(normalized)) != len(normalized):
            raise ValueError("fontes não podem se repetir")
        return normalized

    @field_validator("termos_busca")
    @classmethod
    def valid_search_terms(cls, value: list[str]) -> list[str]:
        normalized = [item.strip() for item in value if item.strip()]
        if not 1 <= len(normalized) <= 4:
            raise ValueError("termos_busca deve conter entre 1 e 4 termos")
        folded = [item.casefold() for item in normalized]
        if len(set(folded)) != len(folded):
            raise ValueError("termos_busca deve conter termos distintos")
        return normalized

    @field_validator("lacunas")
    @classmethod
    def normalized_gaps(cls, value: list[str]) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        for item in value:
            normalized = item.strip()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            result.append(normalized)
        return result


def _validation_error(exc: ValidationError) -> EntryProposalValidationError:
    field_errors = [
        {
            "field": ".".join(str(part) for part in error["loc"]),
            "message": error["msg"],
        }
        for error in exc.errors()
    ]
    return EntryProposalValidationError(
        "A proposta publicada não atende ao schema da preparação.",
        field_errors=field_errors,
    )


def exception_confirmation_keys(
    payload: dict[str, Any] | None,
) -> frozenset[ExceptionConfirmationKey]:
    if payload is None:
        return frozenset()

    keys: set[ExceptionConfirmationKey] = set()
    for raw_item in payload.get("itens", []):
        if not isinstance(raw_item, dict) or raw_item.get("confirmacao_excepcional") is not True:
            continue
        raw_basis = raw_item.get("base_oficial")
        if not isinstance(raw_basis, dict):
            continue
        values = (
            raw_item.get("item_key"),
            raw_basis.get("sistema"),
            raw_basis.get("codigo"),
            raw_basis.get("source_ref"),
        )
        if not all(isinstance(value, str) and value.strip() for value in values):
            continue
        keys.add(tuple(value.strip() for value in values))
    return frozenset(keys)


def validate_entry_proposal(
    preparation: Any,
    payload: dict[str, Any],
    *,
    allow_exception_confirmation: bool = False,
    preserved_exception_confirmations: frozenset[ExceptionConfirmationKey] = frozenset(),
    allow_empty_price_items: bool = False,
) -> dict[str, Any]:
    try:
        proposal = EntryProposal.model_validate(payload)
    except ValidationError as exc:
        raise _validation_error(exc) from exc

    seen_item_keys: set[str] = set()
    duplicate_item_errors: list[dict[str, Any]] = []
    for index, item in enumerate(proposal.itens):
        if item.item_key in seen_item_keys:
            duplicate_item_errors.append(
                {
                    "field": f"itens.{index}.item_key",
                    "message": "item_key não pode se repetir",
                }
            )
        seen_item_keys.add(item.item_key)
    if duplicate_item_errors:
        raise EntryProposalValidationError(
            "A proposta publicada contém identidades de item duplicadas.",
            field_errors=duplicate_item_errors,
        )

    if proposal.modo_operacao != preparation.mode:
        raise EntryProposalValidationError(
            "modo_operacao da proposta não corresponde à preparação.",
            field_errors=[
                {
                    "field": "modo_operacao",
                    "message": "modo incompatível com a preparação",
                }
            ],
        )

    known_sources = {source.source_id: source for source in preparation.sources}
    references = [
        (f"fontes.{index}", source_id)
        for index, source_id in enumerate(proposal.fontes)
    ]
    for index, item in enumerate(proposal.itens):
        references.extend(
            (f"itens.{index}.source_refs.{ref_index}", source_id)
            for ref_index, source_id in enumerate(item.source_refs)
        )
        if item.base_oficial is not None:
            references.append(
                (f"itens.{index}.base_oficial.source_ref", item.base_oficial.source_ref)
            )
    valid_ids = ", ".join(known_sources) or "nenhum"
    source_errors = [
        {
            "field": field,
            "message": f"source_ref desconhecido: {source_id}; source_ids válidos: {valid_ids}",
        }
        for field, source_id in references
        if source_id not in known_sources
    ]
    if source_errors:
        raise EntryProposalValidationError(
            "A proposta referencia fonte fora desta preparação.",
            field_errors=source_errors,
        )

    if proposal.modo_operacao == "pesquisa_precos" and not proposal.itens and not allow_empty_price_items:
        raise EntryProposalValidationError(
            "Pesquisa de Preços precisa propor ao menos um item para revisão humana.",
            field_errors=[
                {
                    "field": "itens",
                    "message": (
                        "extraia ao menos um item real da entrada; se a unidade não "
                        "estiver informada, use unidade=null e registre a lacuna"
                    ),
                }
            ],
        )

    item_errors: list[dict[str, Any]] = []
    # A known official basis cannot disappear through successive model turns.
    # A change to another traceable official basis still invalidates old consent.
    prior_official_items = {key[0] for key in preserved_exception_confirmations}
    prior = getattr(preparation, "proposal", None) or {}
    prior_official_items.update(
        item["item_key"] for item in prior.get("itens", []) if item.get("base_oficial") is not None
    )
    if not allow_exception_confirmation:
        missing = prior_official_items - seen_item_keys
        if missing:
            item_errors.append({
                "field": "itens",
                "message": "preserve as identidades dos itens com base oficial para revisão humana: " + ", ".join(sorted(missing)),
            })
    if proposal.itens:
        for index, item in enumerate(proposal.itens):
            confirmation_key = None
            if item.base_oficial is not None:
                confirmation_key = (
                    item.item_key,
                    item.base_oficial.sistema,
                    item.base_oficial.codigo,
                    item.base_oficial.source_ref,
                )
            if (
                item.confirmacao_excepcional
                and not allow_exception_confirmation
                and confirmation_key not in preserved_exception_confirmations
            ):
                item_errors.append(
                    {
                        "field": f"itens.{index}.confirmacao_excepcional",
                        "message": (
                            "o agente preparatório não pode confirmar exceção "
                            "em nome do usuário"
                        ),
                    }
                )
            if (
                not allow_exception_confirmation
                and confirmation_key in preserved_exception_confirmations
                and not (item.confirmacao_excepcional and item.incluir_na_pesquisa)
            ):
                item_errors.append(
                    {
                        "field": f"itens.{index}.confirmacao_excepcional",
                        "message": (
                            "preserve a autorização excepcional e a inclusão confirmadas "
                            "pelo usuário para este item e esta base oficial"
                        ),
                    }
                )
            if (
                not allow_exception_confirmation
                and item.item_key in prior_official_items
                and item.base_oficial is None
            ):
                item_errors.append({
                    "field": f"itens.{index}.base_oficial",
                    "message": (
                        "preserve a base oficial e a identidade do item; "
                        "registre a possível retirada da classificação em lacunas para revisão humana"
                    ),
                })
            if (
                item.base_oficial is not None
                and item.incluir_na_pesquisa
                and not item.confirmacao_excepcional
            ):
                item_errors.append(
                    {
                        "field": f"itens.{index}.base_oficial",
                        "message": (
                            "item com base oficial não pode ser incluído "
                            "automaticamente"
                        ),
                    }
                )
            if item.confirmacao_excepcional and item.base_oficial is None:
                item_errors.append(
                    {
                        "field": f"itens.{index}.confirmacao_excepcional",
                        "message": "confirmação excepcional exige base oficial rastreável",
                    }
                )
    if item_errors:
        raise EntryProposalValidationError(
            "A proposta publicada viola regras dos itens de Pesquisa de Preços.",
            field_errors=item_errors,
        )

    gaps = list(proposal.lacunas)
    table = getattr(preparation, "item_table", None)
    if table is not None:
        # These alerts follow the human-edited draft, rather than the original import.
        gaps = [gap for gap in gaps if not gap.startswith("Tabela, posição ")]
        gaps.extend(table_warnings([item.model_dump() for item in proposal.itens]))
    for source in preparation.sources:
        if source.warning:
            warning = f"Fonte {source.name}: {source.warning}"
            if warning not in gaps:
                gaps.append(warning)
        if source.state == "failed" and source.error:
            failure = f"Fonte {source.name}: {source.error}"
            if failure not in gaps:
                gaps.append(failure)
    proposal.lacunas = gaps
    return proposal.model_dump(mode="json")
