#!/usr/bin/env bash
# scripts/bootstrap-build39.sh — recria o ambiente de BUILD do Jarvis.app (macOS, Sprint 1).
#
# Cria/atualiza um venv Python 3.9 DEDICADO ao build (.venv-build39) com py2app + PyObjC +
# rumps FIXADOS, sem depender do Python global da máquina. Reproduzível em qualquer Mac
# compatível. NÃO toca na .venv-app (Python 3.12). As dependências de SEGURANÇA
# (requirements-security.txt: defusedxml) entram numa chamada À PARTE, com --require-hashes.
#
# Uso (na raiz do repo, num Mac):
#     bash scripts/bootstrap-build39.sh
#     .venv-build39/bin/python app/build.py all
#
# Variáveis:
#     PY39=/caminho/para/python3.9   (padrão: CommandLineTools)
set -euo pipefail

PY39="${PY39:-/Library/Developer/CommandLineTools/usr/bin/python3}"
VENV=".venv-build39"
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
cd "$RAIZ"

echo "==> Python base: $PY39"
if [ ! -x "$PY39" ]; then
  echo "ERRO: Python base não encontrado/executável: $PY39"
  echo "      Ajuste com: PY39=/caminho/para/python3.9 bash scripts/bootstrap-build39.sh"
  exit 1
fi
"$PY39" - <<'PYCHK'
import sys
v = sys.version_info
print("   versão base:", ".".join(map(str, v[:3])))
raise SystemExit(0 if v[:2] == (3, 9) else 1)
PYCHK
if [ $? -ne 0 ]; then
  echo "ERRO: o Python base precisa ser 3.9 (baseline 9.6.6). Ajuste PY39=."
  exit 1
fi

# Recriação LIMPA (recomendada se um bootstrap anterior ficou parcial): FRESH=1
if [ "${FRESH:-0}" = "1" ] && [ -d "$VENV" ]; then
  echo "==> FRESH=1: removendo $VENV para recriar do zero"
  rm -rf "$VENV"
fi

if [ ! -d "$VENV" ]; then
  echo "==> criando $VENV"
  "$PY39" -m venv "$VENV"
else
  echo "==> reutilizando $VENV existente (use FRESH=1 para recriar do zero)"
fi

# CONFIRMA 3.9 DENTRO do venv antes de instalar qualquer coisa (protege contra venv errado)
"$VENV/bin/python" - <<'PYCHK'
import sys
raise SystemExit(0 if sys.version_info[:2] == (3, 9) else 1)
PYCHK
if [ $? -ne 0 ]; then
  echo "ERRO: $VENV NÃO é Python 3.9. Apague-o e rode de novo com um PY39 correto."
  exit 1
fi

echo "==> pip atualizado"
"$VENV/bin/python" -m pip install --upgrade pip >/dev/null

echo "==> instalando build (fixado) + runtime do projeto"
"$VENV/bin/python" -m pip install -r requirements-app-build-py39.txt -r requirements.txt

# M1A.4 (DEC-074): o modo --require-hashes do pip é tudo-ou-nada e o requirements.txt não é
# hash-lock — por isso a chamada SEPARADA. Hash divergente → o pip falha e o script para.
echo "==> instalando dependências de segurança (hash conferido)"
"$VENV/bin/python" -m pip install --require-hashes -r requirements-security.txt

echo "==> preflight do ambiente de build"
"$VENV/bin/python" app/build.py preflight

echo
echo "OK — ambiente de build pronto em $VENV."
echo "Rode o pipeline com o Python DESTE venv (não o global):"
echo "    $VENV/bin/python app/build.py all"
