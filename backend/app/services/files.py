import re
from typing import List, Callable, Tuple, Optional
from app.domain.models import DocumentoLicitatorio

# ==============================================================================
# DICIONÁRIOS DE REGEX (Whitelists e Blacklists por Modalidade)
# ==============================================================================

# Modalidades de Compra Direta (Dispensa e Inexigibilidade)
WL_INEXIG = []
BL_INEXIG = []
WL_DISPENSA = []
BL_DISPENSA = []

# Modalidades Comuns (Pregão - Foco em Bens e Serviços)
WL_PREGAO = [
    r"termo\s?refer[êe]ncia", r"especifica[çc][ãa]o", r"memorial", r"ficha\s?t[ée]cnica",
    r"edital", r"principal", r"planilha", r"or[çc]ament", r"cronograma", r"composi[çc][ãa]o",
    r"estudo\s?t[ée]cnico", r"documento\s?demanda"
]
BL_PREGAO = [
    r"ata\s?sess[ãa]o", r"ata\s?reuni[ãa]o", r"homolog", r"adjudic", r"julgamento", r"vencedor", r"lances",
    r"declara[çc][ao]", r"habilita[çc][ao]", r"proposta\s?comercial", r"credenciamento",
    r"impugna", r"esclarecimento", r"recurso", r"resposta", r"pedid_?o", r"contra\s?raz[ãa]o", r"decis[ãa]o"
]

# Modalidades Complexas (Concorrência - Foco em Obras e Projetos)
WL_CONCORRENCIA = [
    r"termo\s?refer[êe]ncia", r"anteprojeto", r"projeto\s?b[áa]sico", r"projeto\s?executivo", r"memorial", r"caderno",
    r"planta?", r"arquitetura", r"estrutur", r"instala[çc][ao]", r"sondagem", r"topograf", r"art",
    r"planilha", r"bdi", r"cronograma", r"orcamentaria", r"sinapi", r"composi[çc]",
    r"edital", r"contrato", r"etp", r"risco"
]
BL_CONCORRENCIA = [
    r"ata\s?sess[ãa]o", r"ata\s?reuni[ãa]o", r"homolog", r"adjudic", r"julgamento", r"vencedor", r"lances",
    r"declara[çc][ao]", r"habilita[çc][ao]", r"proposta\s?comercial", r"credenciamento",
    r"impugna", r"esclarecimento", r"recurso", r"resposta", r"pedid_?o", r"contra\s?raz[ãa]o", r"decis[ãa]o",
    r"balan[çc]o", r"contabil", r"certid[ãa]o", r"atestado", r"crc", r"qualificac[ao]"
]

# IDs Alvo do PNCP
TARGET_IDS = [1, 2, 4, 5, 6, 7, 10, 16]
TECHNICAL_IDS = [4, 5, 6] # TR, Anteprojeto, Projeto Básico


def get_regex_checker(whitelist: List[str], blacklist: List[str]) -> Tuple[Callable, Callable]:
    """Compila os regexes e retorna funções de verificação (Pass/Fail) e Score (Pontuação)"""
    wl_terms = [re.compile(t, re.IGNORECASE) for t in whitelist] if whitelist else []
    bl_re = re.compile("|".join(blacklist), re.IGNORECASE) if blacklist else None

    def check_name(name: str) -> bool:
        if bl_re and bl_re.search(name): return False
        if not wl_terms: return True
        return any(term.search(name) for term in wl_terms)

    def score_name(name: str) -> int:
        if bl_re and bl_re.search(name): return -1
        return sum(1 for term in wl_terms if term.search(name))

    return check_name, score_name

# Instanciamento dos checkers
checkers = {
    9: get_regex_checker(WL_INEXIG, BL_INEXIG),          # Inexigibilidade
    8: get_regex_checker(WL_DISPENSA, BL_DISPENSA),      # Dispensa
    6: get_regex_checker(WL_PREGAO, BL_PREGAO),          # Pregão (Normalmente 6 e 7)
    7: get_regex_checker(WL_PREGAO, BL_PREGAO),
    4: get_regex_checker(WL_CONCORRENCIA, BL_CONCORRENCIA), # Concorrência (Normalmente 4 e 5)
    5: get_regex_checker(WL_CONCORRENCIA, BL_CONCORRENCIA),
}

class FiltragemArquivosService:
    @staticmethod
    def filtrar_arquivos_licitacao(modalidade_id: int, documentos: List[DocumentoLicitatorio]) -> List[DocumentoLicitatorio]:
        """
        Recebe a lista completa de documentos de uma licitação e devolve apenas os 
        relevantes, aplicando a lógica de descarte de ruído burocrático e resgate de editais.
        """
        if modalidade_id not in checkers:
            return documentos # Se modalidade não mapeada, devolve tudo
        
        check_func, score_func = checkers[modalidade_id]
        
        # Inventário da Licitação
        ids_presentes = {doc.id for doc in documentos}
        has_technical = any(tid in ids_presentes for tid in TECHNICAL_IDS)
        has_edital = 2 in ids_presentes
        editais_candidatos = [doc for doc in documentos if doc.id == 2]

        documentos_aprovados = []

        for doc in documentos:
            if doc.id not in TARGET_IDS:
                continue

            keep = False
            
            # REGRA 1: Tratamento de Editais (ID 2)
            if doc.id == 2:
                if len(editais_candidatos) == 1:
                    keep = True
                else:
                    # Lógica de Resgate (Rescue): Pega os 2 com melhor score e nome mais curto
                    editais_candidatos.sort(key=lambda x: (score_func(x.nome_arquivo), -len(x.nome_arquivo)), reverse=True)
                    top_2 = editais_candidatos[:2]
                    if doc in top_2:
                        keep = True
            
            # REGRA 2: Outros (ID 16 - Documentos não categorizados no PNCP)
            elif doc.id == 16:
                if has_technical:
                    keep = False # Descarta pois já achou os documentos técnicos oficiais
                elif has_edital:
                    keep = check_func(doc.nome_arquivo) # Aplica filtro regex
                else:
                    # Modo Pânico: Nenhum documento bom. Pega os melhores ID 16.
                    matches_whitelist = check_func(doc.nome_arquivo)
                    if matches_whitelist:
                        keep = True
                    else:
                        id_16_candidatos = [d for d in documentos if d.id == 16]
                        id_16_candidatos.sort(key=lambda x: (score_func(x.nome_arquivo), -len(x.nome_arquivo)), reverse=True)
                        if doc in id_16_candidatos[:2]:
                            keep = True

            # REGRA 3: Documentos técnicos prioritários (1, 4, 5, 6, 7, 10)
            else:
                keep = True

            if keep:
                doc.score_relevancia = score_func(doc.nome_arquivo)
                documentos_aprovados.append(doc)

        return documentos_aprovados

    @staticmethod
    def classificar_prioridade_documento(nome_arquivo: str, doc_id: Optional[int] = None) -> str:
        """
        Classifica a prioridade de leitura do PDF para o agente Maestro:
        - [PDF_CURTO_PRIORITARIO]: Atas de Registro de Preço, Contratos e Termos Aditivos (5 a 10 páginas, leitura ultra-rápida)
        - [RECOMENDADO_LEITURA]: Termo de Referência, Projeto Básico, Edital Principal
        - [RUIDO_BUROCRATICO]: Atas de reunião, certidões, declarações, recursos
        """
        nome = (nome_arquivo or "").lower()
        
        # Atas e Contratos são PDFs curtos (5-10 pgs) e altamente focados em especificações/preços
        if re.search(r"ata\s?reg|registro\s?pre[çc]o|contrato|termo\s?aditivo|empenho", nome) or doc_id in (5, 6, 7, 10):
            return "[PDF_CURTO_PRIORITARIO]"
        
        # Documentos técnicos principais (Edital / TR)
        if re.search(r"termo\s?refer[êe]ncia|especifica[çc][ãa]o|memorial|projeto\s?b[áa]sico|edital", nome) or doc_id in (1, 2, 4):
            return "[RECOMENDADO_LEITURA]"
            
        # Ruído burocrático
        if re.search(r"ata\s?sess[ãa]o|homolog|adjudic|habilitac|declarac|credenc|impugn|recurso", nome):
            return "[RUIDO_BUROCRATICO]"
            
        return "[RECOMENDADO_LEITURA]"

