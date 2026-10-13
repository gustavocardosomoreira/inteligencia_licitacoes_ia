import os
import json
import re
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from dateutil.relativedelta import relativedelta
from sqlalchemy.orm import Session

from app.integrations.pncp import PNCPClient, build_pncp_edital_url
from app.domain.models import ContratacaoPNCP, AtaRegistroPrecoPNCP, ArquivoPNCP
from app.db.base import as_utc
from app.db.models import CacheContratacao, CacheArquivo

# Diretório base para armazenamento de downloads no filesystem local
STORAGE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "storage", "downloads")


def _parse_search_item(item: dict) -> ContratacaoPNCP:
    modalidade_id = (
        item.get("modalidade_licitacao_id")
        or item.get("modalidade_id")
        or item.get("modalidadeId")
        or 0
    )
    valor = item.get("valorTotalEstimado") or item.get("valor_global")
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

    title = item.get("title") or item.get("objetoCompra") or item.get("objetoContratacao") or ""
    description = item.get("description") or item.get("informacaoComplementar")

    data_encerramento = (
        item.get("data_encerramento_proposta")
        or item.get("dataEncerramentoProposta")
        or item.get("data_fim_propostas")
    )
    existe_resultado = bool(item.get("existeResultado") or item.get("existe_resultado"))
    sigiloso = bool(item.get("sigiloso") or item.get("orcamentoSigiloso") or item.get("sigilo"))
    situacao = item.get("situacaoCompraNome") or item.get("situacao_nome") or item.get("situacao")

    return ContratacaoPNCP(
        numero_controle_pncp=item.get("numero_controle_pncp") or item.get("numeroControlePNCP") or "",
        orgao_nome=orgao_nome,
        unidade_nome=unidade_nome,
        esfera_nome=str(esfera_nome) if esfera_nome else None,
        uf=uf,
        modalidade_id=int(modalidade_id),
        data_publicacao_pncp=item.get("data_publicacao_pncp") or item.get("dataPublicacaoPncp") or "",
        valorTotalEstimado=float(valor) if valor is not None else None,
        valorTotalHomologado=float(item.get("valorTotalHomologado")) if item.get("valorTotalHomologado") is not None else None,
        linkSistemaOrigem=link,
        title=title,
        description=description,
        data_encerramento_proposta=data_encerramento,
        existe_resultado=existe_resultado,
        sigiloso=sigiloso,
        situacao=situacao,
        itens=item.get("itens"),
    )


def _parse_ata_item(item: dict) -> AtaRegistroPrecoPNCP:
    orgao_data = item.get("orgaoEntidade") or {}
    unidade_data = item.get("unidadeOrgao") or {}

    permite_adesao_raw = item.get("permite_adesao") or item.get("permiteAdesao")
    permite_adesao = bool(permite_adesao_raw) if permite_adesao_raw is not None else None

    return AtaRegistroPrecoPNCP(
        numero_controle_pncp_ata=item.get("numero_controle_pncp") or item.get("numeroControlePNCPAta") or "",
        numero_ata=item.get("numeroAtaRegistroPreco") or item.get("title") or item.get("numero"),
        objeto=item.get("description") or item.get("objetoContratacao") or item.get("objeto") or "",
        valor_estimado=float(item.get("valorTotalEstimado")) if item.get("valorTotalEstimado") is not None else None,
        valor_homologado=float(item.get("valorTotalHomologado")) if item.get("valorTotalHomologado") is not None else None,
        orgao_nome=item.get("orgao_nome") or orgao_data.get("razaoSocial") or "",
        cnpj_orgao=item.get("orgao_cnpj") or orgao_data.get("cnpj"),
        uf=item.get("uf") or unidade_data.get("ufSigla"),
        municipio=item.get("municipio_nome") or unidade_data.get("municipioNome"),
        data_assinatura=item.get("data_assinatura") or item.get("dataAssinatura"),
        vigencia_inicio=item.get("data_inicio_vigencia") or item.get("vigenciaInicio"),
        vigencia_fim=item.get("data_fim_vigencia") or item.get("vigenciaFim"),
        cancelado=bool(item.get("cancelado") or item.get("cancelada")),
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

        while len(contratacoes) < target_limit:
            fetch_size = min(50, target_limit - len(contratacoes))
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
        *,
        pagina: int,
        tamanho_pagina: int,
        status: str = "todos",
    ) -> tuple[List[ContratacaoPNCP], int]:
        """Fetch exactly one raw PNCP page and preserve its pre-parse cardinality."""
        resultados = self.pncp_client.buscar_contratacoes_por_texto(
            query=termo_busca,
            data_inicial=None,
            data_final=None,
            pagina=pagina,
            tamanho_pagina=tamanho_pagina,
            status=status,
        )
        if resultados.get("error") == "pncp_request_failed":
            raise RuntimeError("Falha de transporte PNCP na descoberta inicial.")
        items = resultados.get("items") or resultados.get("data", [])
        contratacoes: List[ContratacaoPNCP] = []
        for item in items:
            try:
                contratacoes.append(_parse_search_item(item))
            except Exception as exc:
                print(f"Erro de validação Pydantic no item da busca por texto: {exc}")
        return contratacoes, len(items)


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
        *,
        palavra_chave: str,
        pagina: int,
        tamanho_pagina: int,
        somente_vigentes: bool,
    ) -> tuple[List[AtaRegistroPrecoPNCP], int, int]:
        """Fetch exactly one raw ata page and preserve its pre-parse cardinality."""
        resultado = self.pncp_client.search_atas_rp(
            data_inicial=None,
            data_final=None,
            cnpj_orgao=None,
            somente_vigentes=somente_vigentes,
            palavra_chave=palavra_chave,
            pagina=pagina,
            tamanho_pagina=tamanho_pagina,
            permite_adesao=None,
            uf=None,
        )
        if resultado.get("error") == "pncp_request_failed":
            raise RuntimeError("Falha de transporte PNCP na descoberta inicial.")
        items = resultado.get("items", [])
        raw_count = int(resultado.get("raw_count", len(items)))
        atas: List[AtaRegistroPrecoPNCP] = []
        for item in items:
            try:
                atas.append(_parse_ata_item(item))
            except Exception as exc:
                print(f"Erro ao parsear Ata de Registro de Preço: {exc}")
        return atas, raw_count, len(items)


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
