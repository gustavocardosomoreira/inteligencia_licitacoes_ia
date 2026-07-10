from langchain_core.output_parsers import PydanticOutputParser
from app.domain.models import CriteriosBusca, ResultadoTriagem

# Parser para Geração de Critérios
# Converte a resposta em texto do LLM em um objeto Pydantic validado do tipo CriteriosBusca
parser_criterios = PydanticOutputParser(pydantic_object=CriteriosBusca)

# Parser para Triagem
# Converte a resposta em texto do LLM em um objeto Pydantic validado do tipo ResultadoTriagem
parser_triagem = PydanticOutputParser(pydantic_object=ResultadoTriagem)

def injetar_instrucoes_de_formato(prompt_template, parser: PydanticOutputParser):
    """
    Função utilitária para injetar as instruções de JSON exigidas pelo Pydantic
    dentro do template do LangChain.
    """
    prompt_template.partial_variables = {
        "format_instructions": parser.get_format_instructions()
    }
    return prompt_template
