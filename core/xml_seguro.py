"""Parser XML seguro para DOCX/XLSX (M1A.4, DEC-068/DEC-074) — `defusedxml` obrigatório.

O `defusedxml.ElementTree` é importado AQUI, no import do módulo — portanto no start do
processo, na thread principal: o import dele troca entradas de `sys.modules` e não é seguro
entre threads. Sem `defusedxml` (instalado por `requirements-security.txt`) NÃO existe
fallback para `xml.etree`: DOCX e XLSX falham fechado com `ParserXmlInseguro`.

O openpyxl decide sozinho, no próprio import, se usa o defusedxml (`openpyxl.xml.DEFUSEDXML`)
e cai CALADO no parser da stdlib quando não o encontra (ou com `OPENPYXL_DEFUSEDXML` diferente
de "True"); com lxml instalado ele usaria o lxml. Por isso toda leitura exige
`DEFUSEDXML is True` e `LXML is False` antes de abrir a planilha.
"""
from __future__ import annotations

try:   # import ANTECIPADO (thread principal, no start do processo)
    import defusedxml as _defusedxml
    import defusedxml.ElementTree as _DET
    from defusedxml.common import DefusedXmlException as _ErroDefused
except ImportError:   # ambiente sem requirements-security.txt: leitura falha fechado
    _defusedxml = None
    _DET = None
    _ErroDefused = None

VERSAO_DEFUSEDXML = "0.7.1"
# Recusas do defusedxml (entidade, DTD externo…); tupla vazia sem ele (nada a capturar).
ERROS_XML_RECUSADO = (_ErroDefused,) if _ErroDefused is not None else ()


class ParserXmlInseguro(RuntimeError):
    """O parser XML seguro não está ativo: a leitura é recusada (sem fallback)."""


def fromstring(dados: bytes):
    """`defusedxml.ElementTree.fromstring` — entidades e DTD externos recusados."""
    if _DET is None:
        raise ParserXmlInseguro("defusedxml ausente (instale requirements-security.txt)")
    return _DET.fromstring(dados)


def openpyxl_seguro():
    """O módulo `openpyxl`, SÓ se ele estiver no parser seguro. ImportError (openpyxl ausente)
    propaga: indisponível é diferente de inseguro."""
    if _DET is None:
        raise ParserXmlInseguro("defusedxml ausente (instale requirements-security.txt)")
    import openpyxl
    import openpyxl.xml as _ox
    if _ox.DEFUSEDXML is not True or _ox.LXML is not False:
        raise ParserXmlInseguro(f"openpyxl fora do parser seguro (DEFUSEDXML={_ox.DEFUSEDXML!r}, "
                                f"LXML={_ox.LXML!r})")
    return openpyxl


def estado() -> dict:
    """Diagnóstico sem efeito colateral (preflight, testes e bundle)."""
    info = {"defusedxml": getattr(_defusedxml, "__version__", None), "openpyxl": None,
            "openpyxl_defusedxml": None, "openpyxl_lxml": None}
    try:
        import openpyxl
        import openpyxl.xml as _ox
    except ImportError:
        return info
    info.update(openpyxl=openpyxl.__version__, openpyxl_defusedxml=_ox.DEFUSEDXML,
                openpyxl_lxml=_ox.LXML)
    return info


def exigir_parser_seguro(exigir_openpyxl: bool = True) -> dict:
    """Levanta `ParserXmlInseguro` se qualquer peça do contrato não estiver ativa: defusedxml
    na versão fixada e (se pedido) openpyxl com `DEFUSEDXML is True` e `LXML is False`."""
    info = estado()
    if info["defusedxml"] != VERSAO_DEFUSEDXML:
        raise ParserXmlInseguro(f"defusedxml {info['defusedxml']!r} ≠ {VERSAO_DEFUSEDXML}")
    if exigir_openpyxl and (info["openpyxl_defusedxml"] is not True
                            or info["openpyxl_lxml"] is not False):
        raise ParserXmlInseguro(f"openpyxl fora do parser seguro: {info}")
    return info
