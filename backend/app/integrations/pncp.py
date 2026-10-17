import requests
import time
import re
import threading
from typing import Iterator, List, Dict, Any, Literal, Optional, Tuple, Union
import urllib.parse

PNCP_STATUS_VALUES = frozenset({"todos", "encerradas", "propostas_encerradas", "recebendo_proposta"})

SEARCH_BASE_URL = "https://pncp.gov.br/api/search/"
CONSULTA_BASE_URL = "https://pncp.gov.br/api/consulta/v1"
PNCP_BASE_URL = "https://pncp.gov.br/api/pncp/v1"

from app.integrations.pncp_enums import PNCPFileSource
from app.integrations.pncp_observability import (
    PNCPEvent,
    PNCPEventSink,
    emit_pncp_event,
    get_default_pncp_event_sink,
    get_pncp_observation_context,
)

SourceType = Literal["contratacao", "ata", "contrato"]
"""Discriminador de roteamento para endpoints de arquivo PNCP.

Values match PNCPFileSource enum values (not names).
- ``PNCPFileSource.compra.value`` == ``"contratacao"``
- ``PNCPFileSource.ata.value`` == ``"ata"``
- ``PNCPFileSource.contrato.value`` == ``"contrato"``
"""

MIN_PAGE_SIZE = 10
MAX_PAGE_SIZE = 50


def clamp_page_size(n: Optional[int], min_val: int = MIN_PAGE_SIZE, max_val: int = MAX_PAGE_SIZE) -> int:
    if n is None:
        return 20
    return max(min_val, min(n, max_val))


def parse_numero_controle_pncp(numero_controle_pncp: str) -> Tuple[Optional[str], Optional[int], Optional[int]]:
    """
    Extrai (orgao_cnpj, ano, sequencial) a partir do numero_controle_pncp.
    Exemplo: '80881915000192-1-000044/2026' -> ('80881915000192', 2026, 44)
    """
    if not numero_controle_pncp:
        return None, None, None
    
    match = re.search(
        r"^(\d{14})-\d+-0*(\d+)/(\d{4})(?:-0*\d+)?$",
        numero_controle_pncp.strip(),
    )
    if match:
        cnpj = match.group(1)
        sequencial = int(match.group(2))
        ano = int(match.group(3))
        return cnpj, ano, sequencial
    
    # Fallback genérico se houver variação
    parts = numero_controle_pncp.strip().split('/')
    if len(parts) == 2 and parts[1].isdigit():
        ano = int(parts[1])
        prefix_parts = parts[0].split('-')
        if len(prefix_parts) >= 3 and prefix_parts[0].isdigit() and len(prefix_parts[0]) == 14:
            cnpj = prefix_parts[0]
            try:
                sequencial = int(prefix_parts[-1])
                return cnpj, ano, sequencial
            except ValueError:
                pass
    return None, None, None


def parse_numero_controle_ata_pncp(
    numero_controle_pncp_ata: str,
) -> Tuple[Optional[str], Optional[int], Optional[int], Optional[int]]:
    """Extract the purchase and ata coordinates encoded in an ata PNCP id.

    Example: ``00394411000109-1-000042/2026-000017`` maps to
    ``(00394411000109, 2026, 42, 17)``.  The first sequential is the parent
    purchase; the suffix after the year is the ata sequential.
    """
    if not numero_controle_pncp_ata:
        return None, None, None, None

    match = re.search(
        r"^(\d{14})-\d+-0*(\d+)/(\d{4})-0*(\d+)$",
        numero_controle_pncp_ata.strip(),
    )
    if not match:
        return None, None, None, None
    return (
        match.group(1),
        int(match.group(3)),
        int(match.group(2)),
        int(match.group(4)),
    )


def canonicalizar_numero_controle_compra(numero_controle_pncp: str) -> Optional[str]:
    """Return the canonical parent-purchase identity for a purchase or ata id."""
    cnpj, ano, sequencial = parse_numero_controle_pncp(numero_controle_pncp)
    if not (cnpj and ano and sequencial is not None):
        return None
    return f"{cnpj}-1-{sequencial:06d}/{ano}"


def build_pncp_edital_url(numero_controle_pncp: str) -> Optional[str]:
    """
    Gera a URL oficial do edital no portal PNCP a partir do numero_controle_pncp.
    Exemplo: '91553966000101-1-000052/2026' -> 'https://pncp.gov.br/app/editais/91553966000101/2026/52'
    """
    if not numero_controle_pncp:
        return None
    cnpj, ano, sequencial = parse_numero_controle_pncp(numero_controle_pncp)
    if cnpj and ano and sequencial is not None:
        return f"https://pncp.gov.br/app/editais/{cnpj}/{ano}/{sequencial}"
    return f"https://pncp.gov.br/app/editais/{numero_controle_pncp.strip()}"


def build_pncp_ata_url(numero_controle_pncp: str) -> Optional[str]:
    """Return the current PNCP portal route for one ATA identity."""
    if not numero_controle_pncp:
        return None
    cnpj, ano, compra_sequencial, ata_sequencial = parse_numero_controle_ata_pncp(
        numero_controle_pncp
    )
    if not (cnpj and ano and compra_sequencial is not None and ata_sequencial is not None):
        return None
    return (
        f"https://pncp.gov.br/atas/{cnpj}/{ano}/{compra_sequencial}/{ata_sequencial}"
    )


class PNCPClient:
    """
    Cliente de integração de alta resiliência com o PNCP.
    Aplica:
    - Retries com backoff exponencial para falhas de rede / instabilidades 5xx / 429
    - Headers de navegador real para evitar bloqueios WAF no endpoint /api/search/
    - Clamping seguro de paginação
    - Suporte aos 5 módulos core: search_licitacoes, search_atas_rp, buscar_metadados_contratacao, list_licitacao_arquivos, baixar_arquivo.
    """

    # Provider cooldown is process-wide. Foreground, tools and scheduler may
    # use distinct client/session instances, but none may bypass a 429 gate.
    _cooldown_lock = threading.Lock()
    _cooldown_until = 0.0

    def __init__(
        self,
        timeout: int = 27,
        max_attempts: int = 3,
        *,
        clock=None,
        sleeper=None,
        event_sink: Optional[PNCPEventSink] = None,
    ):
        self.timeout = timeout
        self.max_attempts = max_attempts
        self._clock = clock or time.monotonic
        self._sleep = sleeper or time.sleep
        self._event_sink = event_sink or get_default_pncp_event_sink()

        # Sessão 1: Evasão WAF / Cloudflare no /api/search/ (Navegador Real)
        self.search_session = requests.Session()
        self.search_session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
            "Referer": "https://pncp.gov.br/app/editais"
        })

        # Sessão 2: Consultas REST para /api/consulta/v1 e /api/pncp/v1
        self.pncp_session = requests.Session()
        self.pncp_session.headers.update({
            "User-Agent": "licinexus-mcp/0.2.1 (+https://github.com/Licinexus/licinexus-mcp)",
            "Accept": "application/json"
        })

    def _request_with_retry(
        self,
        session: requests.Session,
        method: str,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        stream: bool = False
    ) -> requests.Response:
        """
        Executa requisição HTTP com tentativas e backoff exponencial em erros retentáveis.
        """
        last_error = None
        recovered_retry = False
        operation = self._request_operation(url, params=params, stream=stream)
        for attempt in range(self.max_attempts):
            attempt_number = attempt + 1
            cooldown_wait = self._wait_for_cooldown()
            if cooldown_wait > 0:
                self._emit_remote_event(
                    event="pncp.remote.cooldown",
                    operation=operation,
                    attempt=attempt_number,
                    outcome="waited",
                    cooldown_wait_ms=self._milliseconds(cooldown_wait),
                )
            started = self._clock()
            try:
                response = session.request(
                    method=method,
                    url=url,
                    params=params,
                    timeout=self.timeout,
                    stream=stream
                )
                
                # Se for erro 4xx definitivo (exceto 408 e 429), não retenta
                if 400 <= response.status_code < 500 and response.status_code not in (408, 429):
                    self._emit_remote_event(
                        event="pncp.remote.attempt",
                        operation=operation,
                        attempt=attempt_number,
                        outcome="non_retryable_response",
                        status_code=response.status_code,
                        retryable=False,
                        latency_ms=self._elapsed_ms(started),
                        cooldown_wait_ms=self._milliseconds(cooldown_wait),
                    )
                    return response

                response.raise_for_status()
                self._emit_remote_event(
                    event="pncp.remote.attempt",
                    operation=operation,
                    attempt=attempt_number,
                    outcome="success",
                    recovered_retry=recovered_retry,
                    status_code=response.status_code,
                    retryable=False,
                    latency_ms=self._elapsed_ms(started),
                    cooldown_wait_ms=self._milliseconds(cooldown_wait),
                )
                return response
            except (requests.exceptions.Timeout, requests.exceptions.ConnectionError, requests.exceptions.HTTPError) as e:
                last_error = e
                # Verifica se é um status HTTP que justifica retry
                if isinstance(e, requests.exceptions.HTTPError) and e.response is not None:
                    status = e.response.status_code
                    if 400 <= status < 500 and status not in (408, 429):
                        self._emit_remote_event(
                            event="pncp.remote.attempt",
                            operation=operation,
                            attempt=attempt_number,
                            outcome="terminal_failure",
                            status_code=status,
                            error_category="http",
                            retryable=False,
                            latency_ms=self._elapsed_ms(started),
                            cooldown_wait_ms=self._milliseconds(cooldown_wait),
                        )
                        raise e

                is_429 = (
                    isinstance(e, requests.exceptions.HTTPError)
                    and e.response is not None
                    and e.response.status_code == 429
                )
                sleep_sec = 0.5 * (2 ** attempt)
                retry_after_used = False
                if is_429:
                    retry_after = e.response.headers.get("Retry-After")
                    try:
                        if retry_after is not None:
                            retry_after_used = True
                            sleep_sec = max(sleep_sec, float(retry_after))
                    except (TypeError, ValueError):
                        pass
                    # Persist provider cooldown even when this was the terminal
                    # retry so the next foreground/background caller honors it.
                    self._extend_cooldown(sleep_sec)
                    self._emit_remote_event(
                        event="pncp.remote.cooldown",
                        operation=operation,
                        attempt=attempt_number,
                        outcome="scheduled",
                        status_code=429,
                        cooldown_wait_ms=self._milliseconds(sleep_sec),
                        retry_after_used=retry_after_used,
                    )

                will_retry = attempt < self.max_attempts - 1
                self._emit_remote_event(
                    event="pncp.remote.attempt",
                    operation=operation,
                    attempt=attempt_number,
                    outcome="retry" if will_retry else "terminal_failure",
                    status_code=self._status_from_error(e),
                    error_category=self._error_category(e),
                    retryable=True,
                    latency_ms=self._elapsed_ms(started),
                    cooldown_wait_ms=self._milliseconds(cooldown_wait),
                    retry_after_used=retry_after_used,
                )

                if will_retry:
                    recovered_retry = True
                    if is_429:
                        retry_wait = self._wait_for_cooldown()
                        if retry_wait > 0:
                            self._emit_remote_event(
                                event="pncp.remote.cooldown",
                                operation=operation,
                                attempt=attempt_number + 1,
                                outcome="waited",
                                cooldown_wait_ms=self._milliseconds(retry_wait),
                            )
                    else:
                        self._sleep(sleep_sec)

        if last_error:
            raise last_error
        raise RuntimeError("Falha na requisição PNCP")

    def _emit_remote_event(
        self,
        *,
        event: str,
        operation: str,
        attempt: int,
        outcome: str,
        status_code: Optional[int] = None,
        error_category: Optional[str] = None,
        retryable: Optional[bool] = None,
        latency_ms: Optional[int] = None,
        cooldown_wait_ms: Optional[int] = None,
        retry_after_used: Optional[bool] = None,
        recovered_retry: Optional[bool] = None,
    ) -> None:
        context = get_pncp_observation_context()
        emit_pncp_event(
            self._event_sink,
            PNCPEvent(
                event=event,
                operation=operation,
                resource_kind=context.resource_kind,
                execution_class=context.execution_class,
                attempt=attempt,
                max_attempts=self.max_attempts,
                outcome=outcome,
                status_code=status_code,
                error_category=error_category,
                retryable=retryable,
                latency_ms=latency_ms,
                cooldown_wait_ms=cooldown_wait_ms,
                retry_after_used=retry_after_used,
                recovered_retry=recovered_retry,
                correlation_id=context.correlation_id,
            ),
        )

    def _request_operation(
        self,
        url: str,
        *,
        params: Optional[Dict[str, Any]],
        stream: bool,
    ) -> str:
        context = get_pncp_observation_context()
        if context.operation:
            return context.operation

        path = urllib.parse.urlparse(url).path.lower()
        if path.startswith("/api/search"):
            document_type = (params or {}).get("tipos_documento")
            if document_type == "ata":
                return "search_atas"
            if document_type == "contrato":
                return "search_contracts"
            return "search_procurements"
        if "/resultados" in path:
            return "item_results"
        if path.endswith("/itens"):
            return "items"
        if "/atas/" in path and "/arquivos" in path:
            return "ata_files"
        if path.endswith("/partesenvolvidas"):
            return "ata_parties"
        if "/atas/" in path and path.endswith("/contratos"):
            return "ata_contracts"
        if path.endswith("/atas"):
            return "ata_entities"
        if "/contratos/" in path and "/arquivos" in path:
            return "contrato_files"
        if path.endswith("/contratos"):
            return "contrato_entities"
        if "/arquivos" in path:
            return "contratacao_files"
        if "/documentos/" in path or stream:
            return "document_download"
        if "/compras/" in path or "/contratacoes/" in path:
            return "metadata"
        return "pncp_request"

    def _elapsed_ms(self, started: float) -> int:
        return self._milliseconds(max(0.0, self._clock() - started))

    @staticmethod
    def _milliseconds(seconds: float) -> int:
        return max(0, int(round(seconds * 1000)))

    @staticmethod
    def _status_from_error(exc: Exception) -> Optional[int]:
        if isinstance(exc, requests.exceptions.HTTPError) and exc.response is not None:
            return exc.response.status_code
        return None

    @staticmethod
    def _error_category(exc: Exception) -> str:
        if isinstance(exc, requests.exceptions.Timeout):
            return "timeout"
        if isinstance(exc, requests.exceptions.ConnectionError):
            return "connection"
        if isinstance(exc, requests.exceptions.HTTPError):
            return "http"
        return "transport"

    @staticmethod
    def _safe_exception_detail(exc: Exception) -> str:
        if isinstance(exc, requests.exceptions.RequestException):
            return f"transport:{PNCPClient._error_category(exc)}"
        return str(exc)

    def _extend_cooldown(self, seconds: float) -> None:
        with PNCPClient._cooldown_lock:
            PNCPClient._cooldown_until = max(
                PNCPClient._cooldown_until,
                self._clock() + max(0.0, seconds),
            )

    def _wait_for_cooldown(self) -> float:
        waited = 0.0
        while True:
            with PNCPClient._cooldown_lock:
                remaining = PNCPClient._cooldown_until - self._clock()
                if remaining <= 0:
                    PNCPClient._cooldown_until = 0.0
                    return waited
            self._sleep(remaining)
            waited += max(0.0, remaining)

    def buscar_contratacoes_por_texto(
        self,
        query: str,
        data_inicial: Optional[str] = None,
        data_final: Optional[str] = None,
        pagina: int = 1,
        tamanho_pagina: int = 20,
        status: str = "todos",
        uf: Optional[str] = None,
        modalidade_id: Optional[int] = None,
        esfera_id: Optional[str] = None,
        poder_id: Optional[str] = None,
        codigo_municipio_ibge: Optional[str] = None,
        exigencia_conteudo_nacional: Optional[bool] = None,
        possui_emenda_parlamentar: Optional[bool] = None,
        ordenacao: str = "relevancia",
    ) -> Dict[str, Any]:
        """
        1. search_licitacoes (Busca por Relevância/Scoring via Elasticsearch do /api/search/)
        Suporta sintaxe rica do Elasticsearch: aspas "" para termo exato, AND, OR, NOT.
        Por padrão, ordena por 'relevancia' para valorizar pontuação de scoring do Elasticsearch.
        """
        if status not in PNCP_STATUS_VALUES:
            status = "todos"

        tam_pag_seguro = clamp_page_size(tamanho_pagina, min_val=1, max_val=50)

        params = {
            "q": query,
            "tipos_documento": "edital",
            "ordenacao": ordenacao,
            "status": status,
            "pagina": max(pagina, 1),
            "tam_pagina": tam_pag_seguro,
        }
        if uf:
            params["uf"] = uf
        if modalidade_id:
            params["modalidade_licitacao_id"] = modalidade_id
        if esfera_id:
            params["esfera_id"] = esfera_id
        if poder_id:
            params["poder_id"] = poder_id
        if codigo_municipio_ibge:
            params["municipio_id"] = codigo_municipio_ibge
        if exigencia_conteudo_nacional is not None:
            params["exigencia_conteudo_nacional"] = "true" if exigencia_conteudo_nacional else "false"
        if possui_emenda_parlamentar is not None:
            params["possui_emenda_parlamentar"] = "true" if possui_emenda_parlamentar else "false"

        try:
            resp = self._request_with_retry(self.search_session, "GET", SEARCH_BASE_URL, params=params)
            resp.raise_for_status()
            return resp.json()
        except Exception:
            return {"items": [], "total": 0, "error": "pncp_request_failed"}

    def search_atas_rp(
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
        esfera_id: Optional[str] = None,
        poder_id: Optional[str] = None,
        modalidade_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        2. search_atas_rp (Busca por Relevância de Atas de Registro de Preço via /api/search/?tipos_documento=ata)
        Suporta sintaxe rica do Elasticsearch: aspas "" para termo exato, AND, OR, NOT, além de filtros de permite_adesao, uf, esfera, etc.
        """
        tam_pag_seguro = clamp_page_size(tamanho_pagina, min_val=1, max_val=50)

        status_param = "vigentes" if somente_vigentes else "todos"

        params = {
            "q": palavra_chave if palavra_chave else "",
            "tipos_documento": "ata",
            "status": status_param,
            "pagina": max(pagina, 1),
            "tam_pagina": tam_pag_seguro,
        }
        if permite_adesao is not None:
            params["permite_adesao"] = "true" if permite_adesao else "false"
        if uf:
            params["uf"] = uf
        if cnpj_orgao:
            params["orgao_cnpj"] = cnpj_orgao
        if esfera_id:
            params["esfera_id"] = esfera_id
        if poder_id:
            params["poder_id"] = poder_id
        if modalidade_id:
            params["modalidade_licitacao_id"] = modalidade_id

        try:
            resp = self._request_with_retry(self.search_session, "GET", SEARCH_BASE_URL, params=params)
            resp.raise_for_status()
            data = resp.json()

            items = data.get("items", [])
            raw_count = len(items)
            item_positions = list(range(1, raw_count + 1))
            
            # Filtro adicional de vigência se solicitado
            if somente_vigentes:
                filtered_items = []
                filtered_positions = []
                today_str = time.strftime("%Y-%m-%d")
                for raw_position, ata in zip(item_positions, items):
                    cancelado = bool(ata.get("cancelado"))
                    fim_vigencia = ata.get("data_fim_vigencia") or ata.get("vigenciaFim")
                    if cancelado:
                        continue
                    if fim_vigencia and str(fim_vigencia)[:10] < today_str:
                        continue
                    filtered_items.append(ata)
                    filtered_positions.append(raw_position)
                items = filtered_items
                item_positions = filtered_positions

            return {
                "items": items,
                "item_positions": item_positions,
                "raw_count": raw_count,
                "total": data.get("total", len(items)),
                "pagina": pagina,
                "total_paginas": (data.get("total", len(items)) // tam_pag_seguro) + 1,
                "page_size": tam_pag_seguro,
            }
        except Exception:
            return {"items": [], "total": 0, "error": "pncp_request_failed"}


    def buscar_metadados_contratacao(self, numero_controle_pncp: str) -> Optional[Dict[str, Any]]:
        """
        3. buscar_metadados_contratacao (Detalhes completos)
        Tenta via /api/consulta/v1/orgaos/{cnpj}/compras/{ano}/{sequencial} e fallback para /api/pncp/v1/contratacoes/...
        """
        cnpj, ano, sequencial = parse_numero_controle_pncp(numero_controle_pncp)
        
        if cnpj and ano and sequencial:
            url_consulta = f"{CONSULTA_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial}"
            try:
                resp = self._request_with_retry(self.pncp_session, "GET", url_consulta)
                if resp.status_code == 200:
                    return resp.json()
            except Exception:
                pass

        # Fallback para rota v1
        url_v1 = f"{PNCP_BASE_URL}/contratacoes/{numero_controle_pncp}"
        try:
            resp = self._request_with_retry(self.pncp_session, "GET", url_v1)
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        return None

    def buscar_metadados_contratacao_strict(self, numero_controle_pncp: str) -> Optional[Dict[str, Any]]:
        """Remote-only metadata fetch that preserves transport failures for callers."""
        cnpj, ano, sequencial = parse_numero_controle_pncp(numero_controle_pncp)
        last_error = None
        if cnpj and ano and sequencial:
            url_consulta = f"{CONSULTA_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial}"
            try:
                resp = self._request_with_retry(self.pncp_session, "GET", url_consulta)
                if resp.status_code == 200:
                    data = resp.json()
                    if not isinstance(data, dict) or not data:
                        raise RuntimeError(
                            "PNCP metadata retornou HTTP 200 com objeto ausente ou inválido"
                        )
                    return data
                if resp.status_code != 404:
                    raise RuntimeError(f"PNCP metadata retornou HTTP {resp.status_code}")
            except Exception as exc:
                last_error = exc

        url_v1 = f"{PNCP_BASE_URL}/contratacoes/{numero_controle_pncp}"
        try:
            resp = self._request_with_retry(self.pncp_session, "GET", url_v1)
            if resp.status_code == 200:
                data = resp.json()
                if not isinstance(data, dict) or not data:
                    raise RuntimeError(
                        "PNCP metadata retornou HTTP 200 com objeto ausente ou inválido"
                    )
                return data
            if resp.status_code == 404:
                return None
            raise RuntimeError(f"PNCP metadata retornou HTTP {resp.status_code}")
        except Exception as exc:
            if last_error is not None:
                raise RuntimeError(
                    "Falha ao buscar metadados PNCP por ambas as rotas: "
                    f"{self._safe_exception_detail(last_error)}; "
                    f"{self._safe_exception_detail(exc)}"
                ) from exc
            raise

    def list_licitacao_itens(self, numero_controle_pncp: str, pagina: int = 1, tamanho_pagina: int = 50) -> List[Dict[str, Any]]:
        """
        Busca a lista estruturada de itens de uma licitação no PNCP.
        GET /api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens
        Fallback: GET /api/consulta/v1/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens
        """
        cnpj, ano, sequencial = parse_numero_controle_pncp(numero_controle_pncp)
        if not (cnpj and ano and sequencial):
            return []

        # Tentativa 1: API /api/pncp/v1
        url_v1 = f"{PNCP_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens"
        try:
            resp = self._request_with_retry(self.pncp_session, "GET", url_v1, params={"pagina": pagina, "tamanhoPagina": tamanho_pagina})
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list):
                    return data
                elif isinstance(data, dict) and "data" in data and isinstance(data["data"], list):
                    return data["data"]
        except Exception:
            pass

        # Tentativa 2: API /api/consulta/v1
        url_consulta = f"{CONSULTA_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens"
        try:
            resp = self._request_with_retry(self.pncp_session, "GET", url_consulta, params={"pagina": pagina})
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list):
                    return data
                elif isinstance(data, dict) and "data" in data and isinstance(data["data"], list):
                    return data["data"]
        except Exception:
            pass

        return []

    def list_licitacao_itens_strict(
        self,
        numero_controle_pncp: str,
        pagina: int = 1,
        tamanho_pagina: int = 50,
    ) -> List[Dict[str, Any]]:
        """Remote-only item fetch that distinguishes successful empty results from failures."""
        cnpj, ano, sequencial = parse_numero_controle_pncp(numero_controle_pncp)
        if not (cnpj and ano and sequencial):
            raise ValueError("Número de controle PNCP inválido")

        last_error = None
        url_v1 = f"{PNCP_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens"
        try:
            resp = self._request_with_retry(
                self.pncp_session,
                "GET",
                url_v1,
                params={"pagina": pagina, "tamanhoPagina": tamanho_pagina},
            )
            if resp.status_code == 200:
                return self._parse_collection_response_strict(resp.json(), "itens")
            if resp.status_code != 404:
                raise RuntimeError(f"PNCP itens retornou HTTP {resp.status_code}")
        except Exception as exc:
            last_error = exc

        url_consulta = f"{CONSULTA_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens"
        try:
            resp = self._request_with_retry(
                self.pncp_session,
                "GET",
                url_consulta,
                params={"pagina": pagina},
            )
            if resp.status_code == 200:
                return self._parse_collection_response_strict(resp.json(), "itens")
            if resp.status_code == 404:
                return []
            raise RuntimeError(f"PNCP itens retornou HTTP {resp.status_code}")
        except Exception as exc:
            if last_error is not None:
                raise RuntimeError(
                    "Falha ao buscar itens PNCP por ambas as rotas: "
                    f"{self._safe_exception_detail(last_error)}; "
                    f"{self._safe_exception_detail(exc)}"
                ) from exc
            raise

    def list_licitacao_resultados(self, numero_controle_pncp: str, numero_item: int) -> List[Dict[str, Any]]:
        """
        Listagem dos resultados (fornecedor vencedor, valor homologado, etc.) para um item específico de uma licitação.
        GET /api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens/{numero_item}/resultados
        """
        cnpj, ano, sequencial = parse_numero_controle_pncp(numero_controle_pncp)
        if not (cnpj and ano and sequencial):
            return []

        url = f"{PNCP_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens/{numero_item}/resultados"
        try:
            resp = self._request_with_retry(self.pncp_session, "GET", url)
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        return []

    def _build_file_url(
        self,
        cnpj: str,
        ano: int,
        sequencial: int,
        source_type: SourceType,
        id_documento: Optional[Union[str, int]] = None,
        entity_sequencial: Optional[int] = None,
    ) -> str:
        """
        Monta a URL de arquivo para o source_type indicado.
        Método privado que centraliza o roteamento de endpoints.
        """
        if source_type == "ata":
            if entity_sequencial is None:
                raise ValueError("Sequencial da ata é obrigatório para arquivos de ata")
            base = (
                f"{PNCP_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial}"
                f"/atas/{entity_sequencial}/arquivos"
            )
        elif source_type == "contrato":
            base = f"{PNCP_BASE_URL}/orgaos/{cnpj}/contratos/{ano}/{sequencial}/arquivos"
        else:
            base = f"{PNCP_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial}/arquivos"

        if id_documento is not None:
            return f"{base}/{id_documento}"
        return base

    @staticmethod
    def _parse_file_coordinates(
        numero_controle_pncp: str,
        source_type: SourceType,
    ) -> Tuple[Optional[str], Optional[int], Optional[int], Optional[int]]:
        if source_type == "ata":
            return parse_numero_controle_ata_pncp(numero_controle_pncp)
        cnpj, ano, sequencial = parse_numero_controle_pncp(numero_controle_pncp)
        return cnpj, ano, sequencial, None

    def _parse_arquivos_response(self, data: Any) -> List[Dict[str, Any]]:
        """
        Extrai lista de arquivos de qualquer formato de resposta da API PNCP.
        Aceita: list direta, {"data": [...]}, ou {"items": [...]}.
        """
        if isinstance(data, list):
            return data
        elif isinstance(data, dict) and "data" in data and isinstance(data["data"], list):
            return data["data"]
        elif isinstance(data, dict) and "items" in data and isinstance(data["items"], list):
            return data["items"]
        return []

    @staticmethod
    def _parse_collection_response_strict(data: Any, label: str) -> List[Dict[str, Any]]:
        """Parse a successful PNCP collection response without inventing emptiness."""
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and isinstance(data.get("data"), list):
            return data["data"]
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            return data["items"]
        raise ValueError(f"Resposta PNCP 200 inválida para {label}: coleção ausente")

    def listar_arquivos(self, numero_controle_pncp: str, source_type: SourceType = "contratacao") -> List[Dict[str, Any]]:
        """
        Listagem de arquivos associados a uma contratação, ata ou contrato.
        source_type: "contratacao" (default), "ata", "contrato"
        """
        cnpj, ano, sequencial, entity_sequencial = self._parse_file_coordinates(
            numero_controle_pncp,
            source_type,
        )
        if not (cnpj and ano and sequencial):
            return []

        url = self._build_file_url(
            cnpj,
            ano,
            sequencial,
            source_type,
            entity_sequencial=entity_sequencial,
        )

        try:
            resp = self._request_with_retry(self.pncp_session, "GET", url)
            if resp.status_code == 200:
                return self._parse_arquivos_response(resp.json())
            return []
        except Exception:
            return []

    def listar_arquivos_strict(
        self,
        numero_controle_pncp: str,
        source_type: SourceType = "contratacao",
    ) -> List[Dict[str, Any]]:
        """Remote-only file-list fetch that raises on transport/provider failure."""
        cnpj, ano, sequencial, entity_sequencial = self._parse_file_coordinates(
            numero_controle_pncp,
            source_type,
        )
        if not (cnpj and ano and sequencial):
            label = "da ata" if source_type == "ata" else "PNCP"
            raise ValueError(f"Número de controle {label} inválido")
        url = self._build_file_url(
            cnpj,
            ano,
            sequencial,
            source_type,
            entity_sequencial=entity_sequencial,
        )
        resp = self._request_with_retry(self.pncp_session, "GET", url)
        if resp.status_code == 200:
            return self._parse_collection_response_strict(resp.json(), f"arquivos/{source_type}")
        if resp.status_code == 404:
            return []
        raise RuntimeError(f"PNCP arquivos ({source_type}) retornou HTTP {resp.status_code}")

    def list_licitacao_arquivos(self, numero_controle_pncp: str) -> List[Dict[str, Any]]:
        """
        Wrapper de compatibilidade para listagem de arquivos de licitação/contratação.
        """
        return self.listar_arquivos(numero_controle_pncp, source_type="contratacao")

    def baixar_arquivo(
        self,
        numero_controle_pncp: str,
        id_documento: Union[str, int],
        source_type: SourceType = "contratacao",
        url_direta: Optional[str] = None
    ) -> Optional[bytes]:
        """
        Download de binários (PDFs) para contratações, atas ou contratos.
        source_type: "contratacao" (default), "ata", "contrato"
        """
        if url_direta:
            try:
                resp = self._request_with_retry(self.pncp_session, "GET", url_direta, stream=True)
                if resp.status_code == 200:
                    return resp.content
            except Exception:
                pass

        cnpj, ano, sequencial, entity_sequencial = self._parse_file_coordinates(
            numero_controle_pncp,
            source_type,
        )
        if cnpj and ano and sequencial:
            url = self._build_file_url(
                cnpj,
                ano,
                sequencial,
                source_type,
                id_documento,
                entity_sequencial,
            )

            try:
                resp = self._request_with_retry(self.pncp_session, "GET", url, stream=True)
                if resp.status_code == 200:
                    return resp.content
            except Exception:
                pass

        if source_type == "contratacao":
            url_v1 = f"{PNCP_BASE_URL}/contratacoes/{numero_controle_pncp}/documentos/{id_documento}/download"
            try:
                resp = self._request_with_retry(self.pncp_session, "GET", url_v1, stream=True)
                if resp.status_code == 200:
                    return resp.content
            except Exception:
                pass

        return None

    def iterar_arquivo(
        self,
        numero_controle_pncp: str,
        id_documento: Union[str, int],
        source_type: SourceType = "contratacao",
        url_direta: Optional[str] = None,
        chunk_size: int = 64 * 1024,
    ) -> Iterator[bytes]:
        """Stream a document response without buffering the full body in memory."""
        if chunk_size < 1:
            raise ValueError("chunk_size must be positive")

        targets: List[str] = []
        if url_direta:
            targets.append(url_direta)

        cnpj, ano, sequencial, entity_sequencial = self._parse_file_coordinates(
            numero_controle_pncp,
            source_type,
        )
        if cnpj and ano and sequencial:
            targets.append(
                self._build_file_url(
                    cnpj,
                    ano,
                    sequencial,
                    source_type,
                    id_documento,
                    entity_sequencial,
                )
            )

        if source_type == "contratacao":
            targets.append(
                f"{PNCP_BASE_URL}/contratacoes/{numero_controle_pncp}/documentos/"
                f"{id_documento}/download"
            )

        seen = set()
        for url in targets:
            if url in seen:
                continue
            seen.add(url)
            try:
                resp = self._request_with_retry(
                    self.pncp_session, "GET", url, stream=True
                )
            except Exception:
                continue
            if resp.status_code != 200:
                resp.close()
                continue
            try:
                for chunk in resp.iter_content(chunk_size=chunk_size):
                    if chunk:
                        yield chunk
            finally:
                resp.close()
            return

    def buscar_atas_por_compra(self, cnpj: str, ano: int, sequencial: int) -> List[Dict[str, Any]]:
        """
        Busca a lista de Atas de Registro de Preço vinculadas a uma compra.
        GET /api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{sequencial}/atas
        """
        if not (cnpj and ano and sequencial):
            return []

        url = f"{PNCP_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial}/atas"
        try:
            resp = self._request_with_retry(self.pncp_session, "GET", url)
            if resp.status_code == 200:
                return self._parse_arquivos_response(resp.json())
            return []
        except Exception:
            return []

    def buscar_atas_por_compra_strict(self, cnpj: str, ano: int, sequencial: int) -> List[Dict[str, Any]]:
        """Remote-only ata entity fetch with explicit failure semantics."""
        if not (cnpj and ano and sequencial):
            raise ValueError("CNPJ/ano/sequencial inválidos para atas")
        url = f"{PNCP_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial}/atas"
        resp = self._request_with_retry(self.pncp_session, "GET", url)
        if resp.status_code == 200:
            return self._parse_collection_response_strict(resp.json(), "atas")
        if resp.status_code in (204, 404):
            return []
        raise RuntimeError(f"PNCP atas retornou HTTP {resp.status_code}")

    def buscar_contratos_por_ata(
        self,
        numero_controle_pncp_ata: str,
    ) -> List[Dict[str, Any]]:
        """Fetch contracts linked to one ata, preserving the ata relationship."""
        try:
            return self.buscar_contratos_por_ata_strict(numero_controle_pncp_ata)
        except Exception:
            return []

    def buscar_partes_por_ata(
        self,
        numero_controle_pncp_ata: str,
    ) -> List[Dict[str, Any]]:
        try:
            return self.buscar_partes_por_ata_strict(numero_controle_pncp_ata)
        except Exception:
            return []

    def buscar_partes_por_ata_strict(
        self,
        numero_controle_pncp_ata: str,
    ) -> List[Dict[str, Any]]:
        cnpj, ano, sequencial_compra, sequencial_ata = parse_numero_controle_ata_pncp(
            numero_controle_pncp_ata
        )
        if not (cnpj and ano and sequencial_compra and sequencial_ata):
            raise ValueError("Número de controle da ata inválido")
        url = (
            f"{PNCP_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial_compra}"
            f"/atas/{sequencial_ata}/partesenvolvidas"
        )
        resp = self._request_with_retry(self.pncp_session, "GET", url)
        if resp.status_code == 200:
            return self._parse_collection_response_strict(resp.json(), "partes/ata")
        if resp.status_code == 404:
            return []
        raise RuntimeError(f"PNCP partes da ata retornou HTTP {resp.status_code}")

    def buscar_contratos_por_ata_strict(
        self,
        numero_controle_pncp_ata: str,
    ) -> List[Dict[str, Any]]:
        cnpj, ano, sequencial_compra, sequencial_ata = parse_numero_controle_ata_pncp(
            numero_controle_pncp_ata
        )
        if not (cnpj and ano and sequencial_compra and sequencial_ata):
            raise ValueError("Número de controle da ata inválido")
        url = (
            f"{PNCP_BASE_URL}/orgaos/{cnpj}/compras/{ano}/{sequencial_compra}"
            f"/atas/{sequencial_ata}/contratos"
        )
        resp = self._request_with_retry(self.pncp_session, "GET", url)
        if resp.status_code == 200:
            return self._parse_collection_response_strict(resp.json(), "contratos/ata")
        if resp.status_code == 404:
            return []
        raise RuntimeError(f"PNCP contratos da ata retornou HTTP {resp.status_code}")

    def buscar_contratos_por_compra(self, cnpj: str, ano: int, sequencial: int) -> List[Dict[str, Any]]:
        """Fetch all contracts linked to a purchase through the official route."""
        try:
            return self.buscar_contratos_por_compra_strict(cnpj, ano, sequencial)
        except Exception:
            return []

    def buscar_contratos_por_compra_strict(self, cnpj: str, ano: int, sequencial: int) -> List[Dict[str, Any]]:
        """Remote-only, paginated contrato entity fetch with explicit failures."""
        if not (cnpj and ano and sequencial):
            raise ValueError("CNPJ/ano/sequencial inválidos para contratos")
        url = (
            f"{PNCP_BASE_URL}/orgaos/{cnpj}/contratos/contratacao/{ano}/{sequencial}"
        )
        page = 1
        collected: List[Dict[str, Any]] = []
        while True:
            resp = self._request_with_retry(
                self.pncp_session,
                "GET",
                url,
                params={"pagina": page, "tamanhoPagina": 50},
            )
            if resp.status_code == 404:
                return collected
            if resp.status_code != 200:
                raise RuntimeError(f"PNCP contratos retornou HTTP {resp.status_code}")
            payload = resp.json()
            items = self._parse_collection_response_strict(payload, "contratos")
            collected.extend(items)
            total_pages = (
                int(payload.get("totalPaginas") or 0)
                if isinstance(payload, dict)
                else 0
            )
            has_remaining = isinstance(payload, dict) and "paginasRestantes" in payload
            remaining_pages = int(payload.get("paginasRestantes") or 0) if has_remaining else None
            if (total_pages and page >= total_pages) or (
                remaining_pages is not None and remaining_pages <= 0
            ):
                break
            if not total_pages and len(items) < 50:
                break
            page += 1
        return collected



def analisar_posicao_match(item: Dict[str, Any], termo: str) -> str:
    """
    Categoriza em qual campo do item retornado pelo PNCP o termo foi encontrado.
    Retorna:
    - 'BOTH_TITLE_DESC': se o termo aparece no título e na descrição
    - 'TITLE': se o termo aparece apenas no título
    - 'DESCRIPTION': se o termo aparece apenas na descrição
    - 'ANNEX_ONLY': se o termo NÃO aparece no título nem na descrição (match via arquivo anexo)
    - 'NO_MATCH': se o item/termo for inválido ou vazio
    """
    if not item or not termo:
        return "NO_MATCH"

    termo_lower = termo.lower().strip()
    if not termo_lower:
        return "NO_MATCH"

    title = str(item.get("title") or "").lower()
    desc = str(item.get("description") or "").lower()

    in_title = termo_lower in title
    in_desc = termo_lower in desc

    if in_title and in_desc:
        return "BOTH_TITLE_DESC"
    elif in_title:
        return "TITLE"
    elif in_desc:
        return "DESCRIPTION"
    else:
        return "ANNEX_ONLY"


def avaliar_relevancia_campos_resultado(items: List[Dict[str, Any]], termo: str) -> Dict[str, Any]:
    """
    Calcula estatísticas de peso de relevância dos campos para uma lista de resultados do PNCP.
    """
    total = len(items)
    if total == 0:
        return {
            "total": 0,
            "title_matches": 0,
            "description_matches": 0,
            "both_title_desc_matches": 0,
            "annex_only_matches": 0,
            "pct_title_or_desc": 0.0,
            "pct_annex_only": 0.0,
            "avg_rank_title_desc": 0.0,
            "avg_rank_annex_only": 0.0,
        }

    counts = {
        "BOTH_TITLE_DESC": 0,
        "TITLE": 0,
        "DESCRIPTION": 0,
        "ANNEX_ONLY": 0,
        "NO_MATCH": 0,
    }

    ranks_title_desc = []
    ranks_annex = []

    for idx, item in enumerate(items, start=1):
        pos = analisar_posicao_match(item, termo)
        counts[pos] += 1
        if pos in ("BOTH_TITLE_DESC", "TITLE", "DESCRIPTION"):
            ranks_title_desc.append(idx)
        elif pos == "ANNEX_ONLY":
            ranks_annex.append(idx)

    title_desc_total = counts["BOTH_TITLE_DESC"] + counts["TITLE"] + counts["DESCRIPTION"]
    annex_total = counts["ANNEX_ONLY"]

    return {
        "total": total,
        "title_matches": counts["TITLE"],
        "description_matches": counts["DESCRIPTION"],
        "both_title_desc_matches": counts["BOTH_TITLE_DESC"],
        "annex_only_matches": counts["ANNEX_ONLY"],
        "pct_title_or_desc": round((title_desc_total / total) * 100, 2),
        "pct_annex_only": round((annex_total / total) * 100, 2),
        "avg_rank_title_desc": round(sum(ranks_title_desc) / len(ranks_title_desc), 2) if ranks_title_desc else 0.0,
        "avg_rank_annex_only": round(sum(ranks_annex) / len(ranks_annex), 2) if ranks_annex else 0.0,
    }

