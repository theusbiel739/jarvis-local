"""Import que FALHA se o parser XML seguro não estiver ativo (M1A.4, DEC-074).

Entra no smoke do bundle (`app/validar_bundle.MODULOS_SMOKE`): um Jarvis.app sem defusedxml
0.7.1, ou com o openpyxl fora do parser seguro, é REPROVADO no `validate` em vez de ser
instalado em silêncio. O Runtime e o Dashboard não importam este módulo.
"""
from .xml_seguro import ParserXmlInseguro, exigir_parser_seguro

try:
    ESTADO = exigir_parser_seguro(exigir_openpyxl=True)
except ParserXmlInseguro as erro:
    raise ImportError(f"parser XML inseguro: {erro}") from erro
