"""Extração DETERMINÍSTICA e GENÉRICA de conceitos de documentos (Sprint 11).

Sem IA, sem hardcode de termos específicos: identifica os conceitos SALIENTES de um texto
(termos próprios/capitalizados recorrentes + itens de uma seção de palavras-chave). Serve para
popular o Knowledge Graph com entidades `conceito` a partir de qualquer fonte ingerida.

Heurística (estável e revisável):
  - candidatos = sequências capitalizadas de 1–3 palavras (`Andragogia`, `Pensamento
    Computacional`), fora do início-de-frase quando possível, mais itens de linhas de
    "palavras-chave/keywords";
  - saldo por RECORRÊNCIA: mantém termos que aparecem ≥ `min_freq` vezes OU que constam da
    seção de palavras-chave (sinal forte de relevância);
  - descarta stopwords, rótulos de seção e termos curtos;
  - ordena por frequência e limita a `limite`.

Python 3.9 / stdlib.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

# Termos que NUNCA são conceito (stopwords PT + rótulos de seção de artigos/currículos).
_STOP = frozenset("""
a o as os um uma uns umas de do da dos das no na nos nas em ao aos e ou que se com sem sob
sobre para por pelo pela entre este esta isto esse essa isso aquele aquela aquilo seu sua seus
suas meu minha nosso nossa como mais menos muito pouco cada todo toda todos todas ja nao sim
ser estar ter haver foi sao era pode deve quando onde porque tambem apenas ainda entao assim
introducao introducao resumo abstract palavras chave keywords referencias referencia conclusao
conclusoes metodologia metodo materiais resultados discussao objetivo objetivos sumario indice
figura tabela grafico secao capitulo pagina autor autores universidade faculdade curso
""".split())

# Candidato: 1–3 palavras iniciando com maiúscula (inclui acentos), ≥4 letras cada.
_CAND_RE = re.compile(r"[A-ZÀ-Ý][A-Za-zÀ-ÿ]{3,}(?:\s+[A-ZÀ-Ý][A-Za-zÀ-ÿ]{3,}){0,2}")
# Linhas de palavras-chave.
_KEYWORDS_RE = re.compile(r"(?im)^\s*(?:palavras[- ]?chave|keywords?)\s*[:\-]\s*(.+)$")


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c)).strip()


def _todas_stop(termo_norm: str) -> bool:
    palavras = termo_norm.split()
    return all(p in _STOP for p in palavras)


def extrair_conceitos(texto: str, min_freq: int = 2, limite: int = 30) -> list:
    """Devolve os conceitos salientes (forma de exibição original), sem inventar nada:
    todos são substrings literais do texto. Determinístico e genérico."""
    texto = texto or ""
    freq = Counter()          # chave normalizada -> contagem
    display = {}              # chave normalizada -> forma de exibição (1ª ocorrência)
    for m in _CAND_RE.finditer(texto):
        termo = m.group(0).strip()
        chave = _norm(termo)
        if len(chave) < 4 or _todas_stop(chave):
            continue
        freq[chave] += 1
        display.setdefault(chave, " ".join(termo.split()))

    # Palavras-chave explícitas: sinal forte (entram mesmo com 1 ocorrência).
    fortes = set()
    for m in _KEYWORDS_RE.finditer(texto):
        for parte in re.split(r"[,;/]", m.group(1)):
            termo = parte.strip(" .;:-")
            chave = _norm(termo)
            if len(chave) >= 4 and not _todas_stop(chave):
                fortes.add(chave)
                display.setdefault(chave, " ".join(termo.split()))
                freq[chave] = max(freq[chave], min_freq)   # garante inclusão

    selecionados = [k for k, c in freq.items() if c >= min_freq or k in fortes]
    # ordena por frequência desc, depois alfabético (determinístico)
    selecionados.sort(key=lambda k: (-freq[k], k))
    return [display[k] for k in selecionados[:limite]]
