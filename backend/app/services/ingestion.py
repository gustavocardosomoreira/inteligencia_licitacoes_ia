import os
import json
import re
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from dateutil.relativedelta import relativedelta
from sqlalchemy.orm import Session

from app.integrations.pncp import (
    PNCPClient,
    build_pncp_edital_url,
    canonicalizar_numero_controle_compra,
)
from app.domain.models import ContratacaoPNCP, AtaRegistroPrecoPNCP, ArquivoPNCP
from app.db.base import as_utc
from app.db.models import CacheContratacao, CacheArquivo

# Diretório base para armazenamento de downloads no filesystem local
STORAGE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "storage", "downloads")


def _first_defined(item: dict, *keys: str, default=None):
    """Return the first present, non-None value without discarding 0/False."""
    for key in keys:
        if key in item and item[key] is not None:
            return item[key]
    return default


def _optional_int(value) -> Optional[int]:
    if value in (None, ""):
        return None
    return int(value)


def _optional_float(value) -> Optional[float]:
    if value in (None, ""):
        return None
    return float(value)


def _optional_bool(value) -> Optional[bool]:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "sim", "s"}:
            return True
        if normalized in {"false", "0", "nao", "não", "n"}:
            return False
    return bool(value)


def _parse_search_item(item: dict) -> ContratacaoPNCP:
    modalidade_id = _first_defined(
        item,
        "modalidade_licitacao_id",
        "modalidade_id",
        "modalidadeId",
        default=0,
    )
    valor = _first_defined(
        item,
        "valor_total_estimado",
        "valorTotalEstimado",
        "valor_global",
    )
    item_url = item.get("item_url", "")
    numero_controle_pncp = item.get("numero_controle_pncp") or item.get("numeroControlePNCP") or ""
    link = item.get("linkSistemaOrigem") or (
        f"https://pncp.gov.br/app{item_url}" if item_url else build_pncp_edital_url(numero_controle_pncp)
    )

    orgao_data = item.get("orgaoEntidade") or {}
    unidade_data = item.get("unidadeOrgao") or {}

    orgao_nome = item.get("orgao_nome") or orgao_data.get("razaoSocial") or ""
    unidade_nome = item.get("unidade_nome") or unidade_data.get("nomeUnidade")
    esfera_nome = item.get("esfera_nome") or orgao_data.get("esferaId")
    uf = item.get("uf") or unidade_data.get("ufSigla")
    municipio = item.get("municipio_nome") or item.get("municipio") or unidade_data.get("municipioNome")
    modalidade_nome = _first_defined(
        item,
        "modalidade_licitacao_nome",
        "modalidade_nome",
        "modalidadeNome",
    )

    title = item.get("title") or item.get("objetoCompra") or item.get("objetoContratacao") or ""
    description = item.get("description") or item.get("informacaoComplementar")

    data_encerramento = (
        item.get("data_encerramento_proposta")
        or item.get("dataEncerramentoProposta")
        or item.get("data_fim_propostas")
    )
    existe_resultado = _optional_bool(
        _first_defined(
            item,
            "tem_resultado",
            "existeResultado",
            "existe_resultado",
        )
    )
    sigiloso = _optional_bool(
        _first_defined(
            item,
            "indicador_orcamento_sigiloso",
            "sigiloso",
            "orcamentoSigiloso",
            "sigilo",
        )
    )
    srp = _optional_bool(_first_defined(item, "srp", "sistemaRegistroPrecos"))
    situacao = item.get("situacaoCompraNome") or item.get("situacao_nome") or item.get("situacao")

    return ContratacaoPNCP(
        numero_controle_pncp=item.get("numero_controle_pncp") or item.get("numeroControlePNCP") or "",
        orgao_nome=orgao_nome,
        unidade_nome=unidade_nome,
        esfera_nome=str(esfera_nome) if esfera_nome else None,
        municipio=municipio,
        uf=uf,
        modalidade_id=int(modalidade_id),
        modalidade_nome=modalidade_nome,
        data_publicacao_pncp=item.get("data_publicacao_pncp") or item.get("dataPublicacaoPncp") or "",
        data_atualizacao_pncp=(
            item.get("data_atualizacao_pncp")
            or item.get("dataAtualizacaoPncp")
            or item.get("dataAtualizacao")
        ),
        srp=srp,
        valorTotalEstimado=_optional_float(valor),
        valorTotalHomologado=_optional_float(
            _first_defined(
                item,
                "valor_total_homologado",
                "valorTotalHomologado",
            )
        ),
        linkSistemaOrigem=link,
        title=title,
        description=description,
        data_encerramento_proposta=data_encerramento,
        existe_resultado=existe_resultado if existe_resultado is not None else False,
        sigiloso=sigiloso if sigiloso is not None else False,
        situacao=situacao,
        itens=item.get("itens"),
    )


def _parse_ata_item(item: dict) -> AtaRegistroPrecoPNCP:
    orgao_data = item.get("orgaoEntidade") or {}
    unidade_data = item.get("unidadeOrgao") or {}

    numero_controle_ata = _first_defined(
        item,
        "numero_controle_pncp",
        "numeroControlePNCP",
        "numeroControlePNCPAta",
        default="",
    )
    numero_controle_compra = _first_defined(
        item,
        "numero_controle_pncp_compra",
        "numeroControlePncpCompra",
    ) or canonicalizar_numero_controle_compra(numero_controle_ata)
    permite_adesao = _optional_bool(
        _first_defined(
            item,
            "permite_adesao",
            "permiteAdesao",
            "possibilidadeAdesao",
        )
    )
    cancelado = _optional_bool(_first_defined(item, "cancelado", "cancelada"))

    return AtaRegistroPrecoPNCP(
        numero_controle_pncp_ata=numero_controle_ata,
        numero_controle_pncp_compra=numero_controle_compra,
        sequencial_compra=_optional_int(
            _first_defined(
                item,
                "numero_sequencial_compra_ata",
                "sequencialCompra",
            )
        ),
        sequencial_ata=_optional_int(
            _first_defined(item, "numero_sequencial", "sequencialAta")
        ),
        numero_ata=item.get("numeroAtaRegistroPreco") or item.get("title") or item.get("numero"),
        objeto=(
            item.get("description")
            or item.get("objetoCompra")
            or item.get("objetoContratacao")
            or item.get("objeto")
            or ""
        ),
        valor_estimado=_optional_float(
            _first_defined(item, "valor_total_estimado", "valorTotalEstimado")
        ),
        valor_homologado=_optional_float(
            _first_defined(item, "valor_total_homologado", "valorTotalHomologado")
        ),
        orgao_nome=item.get("orgao_nome") or orgao_data.get("razaoSocial") or "",
        modalidade_nome=_first_defined(
            item,
            "modalidade_licitacao_nome",
            "modalidade_nome",
            "modalidadeNome",
        ),
        cnpj_orgao=item.get("orgao_cnpj") or orgao_data.get("cnpj"),
        uf=item.get("uf") or unidade_data.get("ufSigla"),
        municipio=item.get("municipio_nome") or unidade_data.get("municipioNome"),
        data_assinatura=item.get("data_assinatura") or item.get("dataAssinatura"),
        data_publicacao_pncp_ata=(
            item.get("data_publicacao_pncp") or item.get("dataPublicacaoPncp")
        ),
        data_atualizacao=(
            item.get("data_atualizacao_pncp")
            or item.get("data_atualizacao")
            or item.get("dataAtualizacaoPncp")
            or item.get("dataAtualizacao")
        ),
        vigencia_inicio=(
            item.get("data_inicio_vigencia")
            or item.get("dataVigenciaInicio")
            or item.get("vigenciaInicio")
        ),
        vigencia_fim=(
            item.get("data_fim_vigencia")
            or item.get("dataVigenciaFim")
            or item.get("vigenciaFim")
        ),
        cancelado=cancelado if cancelado is not None else False,
        situacao=item.get("situacao_nome") or item.get("situacaoAtaNome"),
        permite_adesao=permite_adesao
    )



def _parse_arquivo_item(item: dict) -> ArquivoPNCP:
    id_doc = item.get("sequencialDocumento") or item.get("id") or 0
    titulo = item.get("titulo") or item.get("nomeArquivo") or item.get("tipoDocumentoNome") or f"Documento_{id_doc}"
    return ArquivoPNCP(
        id=int(id_doc),
        titulo=titulo,
        url=item.get("url") or item.get("uri"),
        tipo_documento_id=item.get("tipoDocumentoId"),
        tipo_documento_nome=item.get("tipoDocumentoNome"),
        sequencial_documento=int(id_doc)
    )


class IngestionService:
    """
    Serviço de Ingestão e Orquestração do PNCP com suporte aos 5 módulos core:
    1. search_licitacoes (Busca por Relevância)
    2. search_atas_rp (Busca por Atas em Vigor)
    3. buscar_metadados_com_cache (Busca Detalhada com SQLite Cache)
    4. listar_arquivos (Listagem de anexos)
    5. download_e_armazenar_arquivo (Download binário e armazenamento no filesystem local)
    """

    def __init__(self, db_session: Optional[Session] = None, pncp_client: Optional[PNCPClient] = None):
        self.pncp_client = pncp_client or PNCPClient()
        self.db = db_session
        self.CACHE_TTL_MESES = 3


    def buscar_lista_contratacoes(
        self,
        termo_busca: str,
        data_inicial: Optional[str] = None,
        data_final: Optional[str] = None,
        pagina: int = 1,
        tamanho_pagina: int = 20,
        status: str = "todos",
        max_resultados: Optional[int] = None
    ) -> List[ContratacaoPNCP]:
        """
        1. Busca por Relevância via /api/search/ do PNCP.
        Suporta max_resultados para buscar múltiplas páginas se necessário.
        """
        target_limit = max_resultados if max_resultados else tamanho_pagina

        contratacoes: List[ContratacaoPNCP] = []
        current_page = pagina
        fetch_size = min(50, target_limit)

        while len(contratacoes) < target_limit:
            if fetch_size < 1:
                break

            resultados = self.pncp_client.buscar_contratacoes_por_texto(
                query=termo_busca,
                data_inicial=data_inicial,
                data_final=data_final,
                pagina=current_page,
                tamanho_pagina=fetch_size,
                status=status
            )

            items = resultados.get("items") or resultados.get("data", [])
            if not items:
                break

            initial_count = len(contratacoes)
            for item in items:
                try:
                    c = _parse_search_item(item)
                    contratacoes.append(c)
                    if len(contratacoes) >= target_limit:
                        break
                except Exception as e:
                    print(f"Erro de validação Pydantic no item da busca por texto: {e}")

            if len(contratacoes) == initial_count:
                break

            current_page += 1
            if max_resultados is None:
                break

        return contratacoes

    def buscar_pagina_contratacoes(
        self,
        termo_busca: str,
        data_inicial: Optional[str] = None,
        data_final: Optional[str] = None,
        pagina: int = 1,
        tamanho_pagina: int = 20,
        status: str = "todos",
    ) -> Dict[str, Any]:
        """Return one parsed search page plus provider pagination metadata."""
        page_size = max(1, min(int(tamanho_pagina), 50))
        resultados = self.pncp_client.buscar_contratacoes_por_texto(
            query=termo_busca,
            data_inicial=data_inicial,
            data_final=data_final,
            pagina=pagina,
            tamanho_pagina=page_size,
            status=status,
        )
        if resultados.get("error") == "pncp_request_failed":
            raise RuntimeError("Falha de transporte PNCP na descoberta inicial.")
        raw_items = resultados.get("items") or resultados.get("data", [])
        parsed_items: List[ContratacaoPNCP] = []
        item_positions: List[int] = []
        for raw_position, item in enumerate(raw_items, start=1):
            try:
                parsed_items.append(_parse_search_item(item))
                item_positions.append(raw_position)
            except Exception as e:
                print(f"Erro de validação Pydantic no item da busca por texto: {e}")

        total = _optional_int(resultados.get("total"))
        raw_count = len(raw_items)
        has_more = (
            pagina * page_size < total
            if total is not None
            else raw_count >= page_size
        )
        return {
            "items": parsed_items,
            "item_positions": item_positions,
            "page": pagina,
            "page_size": page_size,
            "raw_count": raw_count,
            "total": total,
            "has_more": has_more,
        }


    def buscar_atas_rp(
        self,
        data_inicial: Optional[str] = None,
        data_final: Optional[str] = None,
        cnpj_orgao: Optional[str] = None,
        somente_vigentes: bool = True,
        palavra_chave: Optional[str] = None,
        pagina: int = 1,
        tamanho_pagina: int = 20,
        permite_adesao: Optional[bool] = None,
        uf: Optional[str] = None
    ) -> List[AtaRegistroPrecoPNCP]:
        """
        2. Busca de Atas de Registro de Preço por relevância via /api/search/?tipos_documento=ata.
        """
        resultado = self.pncp_client.search_atas_rp(
            data_inicial=data_inicial,
            data_final=data_final,
            cnpj_orgao=cnpj_orgao,
            somente_vigentes=somente_vigentes,
            palavra_chave=palavra_chave,
            pagina=pagina,
            tamanho_pagina=tamanho_pagina,
            permite_adesao=permite_adesao,
            uf=uf
        )

        atas = []
        items = resultado.get("items", [])
        for item in items:
            try:
                ata = _parse_ata_item(item)
                atas.append(ata)
            except Exception as e:
                print(f"Erro ao parsear Ata de Registro de Preço: {e}")

        return atas

    def buscar_pagina_atas_rp(
        self,
        data_inicial: Optional[str] = None,
        data_final: Optional[str] = None,
        cnpj_orgao: Optional[str] = None,
        somente_vigentes: bool = True,
        palavra_chave: Optional[str] = None,
        pagina: int = 1,
        tamanho_pagina: int = 20,
        permite_adesao: Optional[bool] = None,
        uf: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Return one parsed ata page while preserving raw provider pagination."""
        page_size = max(1, min(int(tamanho_pagina), 50))
        resultado = self.pncp_client.search_atas_rp(
            data_inicial=data_inicial,
            data_final=data_final,
            cnpj_orgao=cnpj_orgao,
            somente_vigentes=somente_vigentes,
            palavra_chave=palavra_chave,
            pagina=pagina,
            tamanho_pagina=page_size,
            permite_adesao=permite_adesao,
            uf=uf,
        )
        if resultado.get("error") == "pncp_request_failed":
            raise RuntimeError("Falha de transporte PNCP na descoberta inicial.")

        source_items = resultado.get("items", [])
        filtered_count = len(source_items)
        source_positions = resultado.get("item_positions")
        if not isinstance(source_positions, list) or len(source_positions) != len(source_items):
            source_positions = list(range(1, len(source_items) + 1))
        parsed_items: List[AtaRegistroPrecoPNCP] = []
        item_positions: List[int] = []
        for raw_position, item in zip(source_positions, source_items):
            try:
                parsed_items.append(_parse_ata_item(item))
                item_positions.append(int(raw_position))
            except Exception as e:
                print(f"Erro ao parsear Ata de Registro de Preço: {e}")

        total = _optional_int(resultado.get("total"))
        raw_count = int(resultado.get("raw_count", len(resultado.get("items", []))))
        provider_page_size = int(resultado.get("page_size", page_size))
        has_more = (
            pagina * provider_page_size < total
            if total is not None
            else raw_count >= provider_page_size
        )
        return {
            "items": parsed_items,
            "item_positions": item_positions,
            "page": pagina,
            "page_size": provider_page_size,
            "raw_count": raw_count,
            "filtered_count": filtered_count,
            "total": total,
            "has_more": has_more,
        }


    def buscar_metadados_com_cache(self, numero_controle_pncp: str) -> Optional[ContratacaoPNCP]:
        """
        3. Busca Metadados de uma contratação com Cache SQLite (TTL de 3 meses).
        """
        hoje = datetime.now(timezone.utc)
        limite_validade_cache = hoje - relativedelta(months=self.CACHE_TTL_MESES)

        # 1. Verifica no SQLite
        cache_entry = self.db.query(CacheContratacao).filter(
            CacheContratacao.numero_controle_pncp == numero_controle_pncp,
            CacheContratacao.source_type == "metadata",
        ).first()

        if (
            cache_entry
            and cache_entry.updated_at
            and as_utc(cache_entry.updated_at) >= limite_validade_cache
        ):
            try:
                dados_dict = json.loads(cache_entry.dados_json)
                return _parse_search_item(dados_dict)
            except Exception as e:
                print(f"Aviso ao ler cache para {numero_controle_pncp}: {e}")

        # 2. Busca na API
        dados_novos = self.pncp_client.buscar_metadados_contratacao(numero_controle_pncp)
        if not dados_novos:
            return None

        # Enriquece com a lista de itens da API do PNCP se ausente ou se for um link HATEOAS
        if isinstance(dados_novos, dict):
            itens_atual = dados_novos.get("itens")
            if not itens_atual or isinstance(itens_atual, str):
                try:
                    itens_list = self.pncp_client.list_licitacao_itens(numero_controle_pncp)
                    if itens_list:
                        dados_novos["itens"] = itens_list
                    else:
                        dados_novos["itens"] = None
                except Exception as e_itens:
                    print(f"Aviso ao buscar itens para {numero_controle_pncp}: {e_itens}")
                    dados_novos["itens"] = None

        # 3. Atualiza SQLite
        if not cache_entry:
            cache_entry = CacheContratacao(
                numero_controle_pncp=numero_controle_pncp,
                dados_json=json.dumps(dados_novos)
            )
            self.db.add(cache_entry)
        else:
            cache_entry.dados_json = json.dumps(dados_novos)
            cache_entry.updated_at = hoje

        self.db.commit()

        return _parse_search_item(dados_novos)

    def listar_arquivos(self, numero_controle_pncp: str) -> List[ArquivoPNCP]:
        """
        4. Lista todos os anexos/documentos disponíveis para uma contratação.
        """
        raw_arquivos = self.pncp_client.list_licitacao_arquivos(numero_controle_pncp)
        arquivos = []
        for item in raw_arquivos:
            try:
                arq = _parse_arquivo_item(item)
                arquivos.append(arq)
            except Exception as e:
                print(f"Erro ao parsear metadados do arquivo: {e}")
        return arquivos

    def _fetch_with_cache(
        self,
        numero_controle_pncp: str,
        source_type: str,
        api_fetcher,
        normalize_fn=None,
    ) -> List[dict]:
        """
        Generic cache-first fetch for any source_type.

        Args:
            numero_controle_pncp: The PNCP key to look up.
            source_type: One of "arquivos", "atas", "contratos".
            api_fetcher: Callable that hits the PNCP API and returns raw data.
            normalize_fn: Optional callable to transform raw data into a list of dicts.
        """
        hoje = datetime.now(timezone.utc)
        limite_validade = hoje - relativedelta(months=self.CACHE_TTL_MESES)

        cache_entry = self.db.query(CacheContratacao).filter(
            CacheContratacao.numero_controle_pncp == numero_controle_pncp,
            CacheContratacao.source_type == source_type,
        ).first()

        if (
            cache_entry
            and cache_entry.updated_at
            and as_utc(cache_entry.updated_at) >= limite_validade
        ):
            return json.loads(cache_entry.dados_json)

        raw = api_fetcher()
        dados = normalize_fn(raw) if normalize_fn else (raw if isinstance(raw, list) else [])

        if not cache_entry:
            cache_entry = CacheContratacao(
                numero_controle_pncp=numero_controle_pncp,
                source_type=source_type,
                dados_json=json.dumps(dados),
            )
            self.db.add(cache_entry)
        else:
            cache_entry.dados_json = json.dumps(dados)
            cache_entry.updated_at = hoje

        self.db.commit()
        return dados

    def buscar_arquivos_com_cache(self, numero_controle_pncp: str) -> List[dict]:
        """
        Busca lista de arquivos (metadados) com cache SQLite.
        source_type="arquivos".
        """
        return self._fetch_with_cache(
            numero_controle_pncp=numero_controle_pncp,
            source_type="arquivos",
            api_fetcher=lambda: self.pncp_client.listar_arquivos(numero_controle_pncp, source_type="contratacao"),
        )

    def buscar_atas_com_cache(self, cnpj_orgao: str, ano_compra: int, sequencial_compra: int) -> List[dict]:
        """
        Busca atas de registro de preço por compra com cache SQLite.
        source_type="atas".
        """
        ncp_key = f"{cnpj_orgao}-{ano_compra}-{sequencial_compra}"
        return self._fetch_with_cache(
            numero_controle_pncp=ncp_key,
            source_type="atas",
            api_fetcher=lambda: self.pncp_client.buscar_atas_por_compra(cnpj_orgao, ano_compra, sequencial_compra),
        )

    def buscar_contratos_com_cache(self, cnpj_orgao: str, ano_compra: int, sequencial_compra: int) -> List[dict]:
        """
        Busca contratos por compra com cache SQLite.
        source_type="contratos".
        """
        ncp_key = f"{cnpj_orgao}-{ano_compra}-{sequencial_compra}"
        return self._fetch_with_cache(
            numero_controle_pncp=ncp_key,
            source_type="contratos",
            api_fetcher=lambda: self.pncp_client.buscar_contratos_por_compra(cnpj_orgao, ano_compra, sequencial_compra),
        )

    def download_e_armazenar_arquivo(
        self,
        numero_controle_pncp: str,
        id_documento: int,
        nome_arquivo: Optional[str] = None,
        url_direta: Optional[str] = None,
        source_type: str = "contratacao"
    ) -> Optional[str]:
        """
        5. Faz o download do binário do arquivo, armazena no filesystem local
        (storage/downloads/{numero_controle_sanitized}/...) e salva entrada no CacheArquivo SQLite.
        """
        # 1. Verifica se já está no CacheArquivo e se o arquivo existe no disco
        cache_entry = self.db.query(CacheArquivo).filter(
            CacheArquivo.numero_controle_pncp == numero_controle_pncp,
            CacheArquivo.id_documento == id_documento
        ).first()

        if cache_entry and cache_entry.caminho_disco and os.path.exists(cache_entry.caminho_disco):
            return cache_entry.caminho_disco

        # 2. Baixa o binário da API
        conteudo_binario = self.pncp_client.baixar_arquivo(
            numero_controle_pncp, id_documento,
            source_type=source_type, url_direta=url_direta
        )
        if not conteudo_binario:
            print(f"Falha ao obter binário do documento {id_documento} para {numero_controle_pncp}")
            return None


        # 3. Prepara diretório no filesystem local
        safe_pncp = re.sub(r'[^a-zA-Z0-9_-]', '_', numero_controle_pncp)
        folder_path = os.path.join(STORAGE_DIR, safe_pncp)
        os.makedirs(folder_path, exist_ok=True)

        # Detect true extension
        try:
            from app.services.pdf_extraction import detectar_formato_by_bytes
            formato = detectar_formato_by_bytes(conteudo_binario)
            ext = f".{formato}" if formato != 'desconhecido' else ".pdf"
        except ImportError:
            ext = ".pdf"

        safe_nome_base = re.sub(r'[^a-zA-Z0-9_.-]', '_', nome_arquivo) if nome_arquivo else f"doc_{id_documento}"
        if not safe_nome_base.lower().endswith(ext):
            safe_nome = f"{safe_nome_base}{ext}"
        else:
            safe_nome = safe_nome_base

        file_path = os.path.join(folder_path, f"{id_documento}_{safe_nome}")

        # 4. Escreve arquivo no disco
        try:
            with open(file_path, "wb") as f:
                f.write(conteudo_binario)
        except Exception as e:
            print(f"Erro ao salvar arquivo no disco ({file_path}): {e}")
            return None

        # 5. Registra no SQLite CacheArquivo
        if not cache_entry:
            cache_entry = CacheArquivo(
                numero_controle_pncp=numero_controle_pncp,
                id_documento=id_documento,
                nome_arquivo=safe_nome,
                caminho_disco=file_path,
                download_date=datetime.utcnow()
            )
            self.db.add(cache_entry)
        else:
            cache_entry.caminho_disco = file_path
            cache_entry.download_date = datetime.utcnow()

        self.db.commit()
        return file_path
