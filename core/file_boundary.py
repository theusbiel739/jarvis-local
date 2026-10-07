"""File Boundary — políticas PURAS de caminho, nome de arquivo, upload e ZIP (M1A.1, DEC-068).

Helpers determinísticos e FAIL-CLOSED, ainda SEM ligação a servidores ou fluxos de produto
(a aplicação acontece na M1A.4):

  - caminho: `realpath` + `commonpath` dentro de uma raiz autorizada; recusa `..` (inclusive
    codificado, ex.: `%2e%2e`), caminho absoluto vindo da API, NUL/controle e symlink que
    escapa da raiz;
  - nome de arquivo, dois modos: estrito (entradas novas da API: separador, NUL/controle e
    nome vazio são RECUSADOS) e legado (paridade exata com o `/upload` atual, que fica com
    o basename — a DEC-068 manda não mudar nomes). Ambos mapeiam para `[A-Za-z0-9._-]`,
    cortam em 120 e recusam em vez do fallback `arquivo`;
  - extensão: allowlist fechada e explícita;
  - upload: limite finito de tamanho;
  - ZIP (DOCX/XLSX): validação ANTES de qualquer parser — entradas, criptografia, nomes
    suspeitos, duplicatas, nada antes do ZIP, sobreposição, compressão só stored/deflate
    (no 3.9.6, bzip2/lzma descomprimem sem teto por leitura) e leitura descomprimida com
    teto REAL (nunca confiando no tamanho declarado) e razão de compressão.

Os limites de ZIP não têm valor padrão aqui: os números exatos não estão congelados na
DEC-068 e ficam para decisão humana (proposta no relatório da M1A.1). Somente biblioteca
padrão; compatível com Python 3.9 (bundle py2app).
"""
from __future__ import annotations

import io
import os
import re
import stat
import struct
import zipfile
import zlib
from dataclasses import dataclass
from typing import Iterable, Optional, Tuple
from urllib.parse import unquote

# Espelham os valores do `/upload` legado (core/dashboard.py: `_EXT_OK`, `MAX_UPLOAD_BYTES`
# e o corte de `_sanitizar_nome`). Um teste fixa a igualdade; a M1A.4 unifica a origem.
EXTENSOES_UPLOAD_LEGADO = frozenset({".pdf", ".docx", ".txt", ".md"})
MAX_UPLOAD_BYTES_LEGADO = 15 * 1024 * 1024
MAX_NOME_LEGADO = 120

# Métodos de compressão aceitos dentro de DOCX/XLSX: armazenado e deflate (o que o Office
# e o openpyxl produzem). bzip2/lzma/outros → recusados.
_COMPRESSOES_ZIP = frozenset({zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED})
_BLOCO_LEITURA = 64 * 1024
_CABECALHO_LOCAL = 30                      # bytes fixos do local file header
_ASSINATURA_LOCAL = b"PK\x03\x04"
_FLAGS_CRIPTOGRAFIA = 0x1 | 0x40           # tradicional/AES e "strong encryption"
_FLAG_DADOS_PATCH = 0x20                   # "compressed patched data": nunca em OOXML
_CONTROLE = re.compile(r"[\x00-\x1f\x7f]")
_UNIDADE = re.compile(r"^[A-Za-z]:")


@dataclass(frozen=True)
class DecisaoArquivo:
    """Resultado de uma política de arquivo. `motivo` é um código estável de recusa ("" se
    ok); `valor` traz o resultado normalizado (caminho real, nome, resumo do ZIP…).
    Verdadeiro só quando `ok` — `if decisao:` nunca aprova uma recusa por engano."""

    ok: bool
    motivo: str = ""
    valor: object = None

    def __bool__(self) -> bool:
        return self.ok


def _ok(valor=None) -> DecisaoArquivo:
    return DecisaoArquivo(True, "", valor)


def _recusa(motivo: str) -> DecisaoArquivo:
    return DecisaoArquivo(False, motivo, None)


# ---------------------------------------------------------------------------
# Raiz e contenção (realpath + commonpath).
# ---------------------------------------------------------------------------
def normalizar_raiz(raiz: str) -> str:
    """Raiz autorizada → realpath. Raiz é configuração (passada pelo RuntimeManager), então
    raiz inválida é erro de programação: ValueError, nunca uma raiz "padrão" implícita."""
    if not isinstance(raiz, str) or not raiz or "\x00" in raiz:
        raise ValueError("raiz inválida")
    if not os.path.isabs(raiz):
        raise ValueError("raiz precisa ser absoluta (nada depende de cwd)")
    real = os.path.realpath(raiz)
    if real == os.path.sep:
        raise ValueError("raiz `/` autorizaria o disco inteiro")
    return real


def _estritamente_dentro(raiz_real: str, alvo_real: str) -> bool:
    """`alvo_real` está DENTRO de `raiz_real` (a própria raiz não conta)."""
    try:
        comum = os.path.commonpath([raiz_real, alvo_real])
    except ValueError:                     # mistura absoluto/relativo
        return False
    return comum == raiz_real and alvo_real != raiz_real


def _segmentos_suspeitos(texto: str) -> bool:
    """`..` como segmento (com `/` ou `\\`), também após 1 ou 2 decodificações de `%`."""
    for variante in (texto, unquote(texto), unquote(unquote(texto))):
        partes = variante.replace("\\", "/").split("/")
        if ".." in partes or "\x00" in variante:
            return True
    return False


def resolver_relativo(raiz: str, relativo: str) -> DecisaoArquivo:
    """Resolve um caminho RELATIVO vindo da API dentro de `raiz`. Recusa: vazio, NUL ou
    caractere de controle, `\\`, absoluto, segmento `.`/`..`/vazio (inclusive `%2e%2e`) e
    qualquer resultado (symlink incluso) fora da raiz. `valor` = caminho real resolvido."""
    raiz_real = normalizar_raiz(raiz)
    if not isinstance(relativo, str) or not relativo:
        return _recusa("caminho_vazio")
    if _CONTROLE.search(relativo):
        return _recusa("caminho_invalido")
    if os.path.isabs(relativo) or relativo.startswith("/") or _UNIDADE.match(relativo):
        return _recusa("caminho_absoluto")
    if "\\" in relativo:
        return _recusa("caminho_invalido")
    if _segmentos_suspeitos(relativo):
        return _recusa("caminho_traversal")
    if any(p in ("", ".") for p in relativo.split("/")):
        return _recusa("caminho_invalido")
    alvo_real = os.path.realpath(os.path.join(raiz_real, relativo))
    if not _estritamente_dentro(raiz_real, alvo_real):
        return _recusa("fora_da_raiz")
    return _ok(alvo_real)


def caminho_em_raizes(caminho: str, raizes: Iterable[str]) -> DecisaoArquivo:
    """Caminho ABSOLUTO digitado pelo usuário (Estudos, Documentos, Carreira, Candidatura)
    só é aceito se o realpath cair DENTRO de uma raiz autorizada. Sem expansão de `~`, sem
    allowlist arbitrária. `valor` = caminho real."""
    reais = [normalizar_raiz(r) for r in raizes]
    if not reais:
        return _recusa("sem_raiz_autorizada")
    if not isinstance(caminho, str) or not caminho:
        return _recusa("caminho_vazio")
    if _CONTROLE.search(caminho):
        return _recusa("caminho_invalido")
    if not os.path.isabs(caminho):
        return _recusa("caminho_nao_absoluto")
    alvo_real = os.path.realpath(caminho)
    if any(_estritamente_dentro(r, alvo_real) for r in reais):
        return _ok(alvo_real)
    return _recusa("fora_da_raiz")


# ---------------------------------------------------------------------------
# Nome de arquivo e extensão.
# ---------------------------------------------------------------------------
def _validar_extensoes(extensoes: Iterable[str]) -> frozenset:
    exts = frozenset(extensoes)
    if not exts:
        raise ValueError("allowlist de extensões vazia")
    for e in exts:
        if (not isinstance(e, str) or not re.fullmatch(r"\.[a-z0-9]+", e)):
            raise ValueError(f"extensão mal formada na allowlist: {e!r}")
    return exts


def extensao_permitida(nome: str, extensoes: Iterable[str]) -> bool:
    """Extensão final (minúscula) dentro da allowlist FECHADA. `a.pdf.exe` → `.exe`."""
    exts = _validar_extensoes(extensoes)
    if not isinstance(nome, str):
        return False
    return os.path.splitext(nome)[1].lower() in exts


def sanitizar_nome_arquivo(nome: str, extensoes: Iterable[str],
                           max_len: int = MAX_NOME_LEGADO) -> DecisaoArquivo:
    """Nome seguro para gravar dentro de uma raiz. Mesmo mapeamento do `/upload` legado
    (caracteres fora de `[A-Za-z0-9._-]` → `_`, sem `.`/`_` nas pontas, corte em `max_len`,
    extensão conferida DEPOIS do corte) para não mudar nomes válidos. Diferenças: nome
    vazio/inválido é recusado (sem fallback `arquivo`); `/`, `\\`, NUL e controle são
    recusados (sem basename silencioso). Não decodifica `%`: isso é do transporte."""
    exts = _validar_extensoes(extensoes)
    if not isinstance(max_len, int) or isinstance(max_len, bool) or max_len < 1:
        raise ValueError("max_len inválido")
    if not isinstance(nome, str):
        return _recusa("nome_invalido")
    if _CONTROLE.search(nome):             # antes do strip: str.strip() remove \x1c-\x1f
        return _recusa("nome_invalido")
    nome = nome.strip()
    if not nome:
        return _recusa("nome_vazio")
    if "/" in nome or "\\" in nome:
        return _recusa("nome_com_separador")
    seguro = re.sub(r"[^A-Za-z0-9._-]+", "_", nome).strip("._")[:max_len]
    if not seguro:
        return _recusa("nome_vazio")
    raiz_nome, ext = os.path.splitext(seguro)
    if not raiz_nome or ext.lower() not in exts:
        return _recusa("extensao_nao_permitida")
    return _ok(seguro)


def sanitizar_nome_legado(nome_cabecalho: str, extensoes: Iterable[str],
                          max_len: int = MAX_NOME_LEGADO) -> DecisaoArquivo:
    """Paridade EXATA com o `/upload` legado (`_sanitizar_nome` + checagem de `_EXT_OK`),
    para a M1A.4 endurecer o upload sem mudar nomes (DEC-068): decodifica `%` do
    `X-Filename`, troca `\\` por `/`, fica com o basename, mapeia, corta e confere a
    extensão. Onde o legado cairia no fallback `arquivo` (→ 400), aqui é recusa explícita.
    Para entradas NOVAS da API, use `sanitizar_nome_arquivo` (recusa separador)."""
    exts = _validar_extensoes(extensoes)
    if not isinstance(max_len, int) or isinstance(max_len, bool) or max_len < 1:
        raise ValueError("max_len inválido")
    bruto = nome_cabecalho if isinstance(nome_cabecalho, str) else ""
    base = os.path.basename(unquote(bruto).replace("\\", "/")).strip()
    seguro = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")[:max_len]
    if not seguro:
        return _recusa("nome_vazio")
    if os.path.splitext(seguro)[1].lower() not in exts:
        return _recusa("extensao_nao_permitida")
    return _ok(seguro)


# ---------------------------------------------------------------------------
# Limites finitos.
# ---------------------------------------------------------------------------
def _inteiro_positivo(nome: str, valor) -> None:
    if not isinstance(valor, int) or isinstance(valor, bool) or valor < 1:
        raise ValueError(f"{nome} precisa ser inteiro positivo finito (recebido {valor!r})")


@dataclass(frozen=True)
class LimitesUpload:
    """Teto do corpo de upload, em bytes (o legado usa `MAX_UPLOAD_BYTES_LEGADO`)."""

    max_bytes: int

    def __post_init__(self) -> None:
        _inteiro_positivo("max_bytes", self.max_bytes)


def tamanho_upload_permitido(tamanho: int, limites: LimitesUpload) -> DecisaoArquivo:
    """Tamanho REAL (bytes efetivamente recebidos/gravados) dentro do teto e não vazio."""
    if not isinstance(tamanho, int) or isinstance(tamanho, bool) or tamanho < 0:
        return _recusa("tamanho_invalido")
    if tamanho == 0:
        return _recusa("arquivo_vazio")
    if tamanho > limites.max_bytes:
        return _recusa("arquivo_muito_grande")
    return _ok(tamanho)


@dataclass(frozen=True)
class LimitesZip:
    """Limites FINITOS para DOCX/XLSX antes do parser. Sem valores padrão de propósito: os
    números são decisão humana (DEC-068 só fixa que existam).

    - `max_bytes_arquivo`: tamanho do arquivo compactado;
    - `max_entradas`: quantidade de entradas no diretório central;
    - `max_bytes_entrada` / `max_bytes_total`: bytes descomprimidos CONTADOS na leitura,
      por entrada e no total (o tamanho declarado nunca é confiável);
    - `max_razao`: razão descomprimido/compactado por entrada, avaliada só depois de
      `min_bytes_razao` bytes descomprimidos (entradas pequenas comprimem muito sem risco);
    - `max_comprimento_nome` (caracteres) e `max_profundidade` (segmentos) do nome interno.
    """

    max_bytes_arquivo: int
    max_entradas: int
    max_bytes_entrada: int
    max_bytes_total: int
    max_razao: int
    min_bytes_razao: int
    max_comprimento_nome: int
    max_profundidade: int

    def __post_init__(self) -> None:
        for campo in ("max_bytes_arquivo", "max_entradas", "max_bytes_entrada",
                      "max_bytes_total", "max_razao", "min_bytes_razao",
                      "max_comprimento_nome", "max_profundidade"):
            _inteiro_positivo(campo, getattr(self, campo))
        if self.max_bytes_entrada > self.max_bytes_total:
            raise ValueError("max_bytes_entrada não pode exceder max_bytes_total")


@dataclass(frozen=True)
class ResumoZip:
    """O que a validação comprovou: entradas (nomes) e bytes descomprimidos reais."""

    entradas: Tuple[str, ...]
    bytes_descomprimidos: int


# Limites EXATOS da DEC-074 (M1A.4), passados explicitamente a `validar_zip*`; `LimitesZip`
# continua sem valores padrão. Razão avaliada depois de 1 MiB descompactado na entrada.
_MIB = 1024 * 1024
LIMITES_DOCX = LimitesZip(max_bytes_arquivo=15 * _MIB, max_entradas=1000,
                          max_bytes_entrada=32 * _MIB, max_bytes_total=64 * _MIB,
                          max_razao=500, min_bytes_razao=1 * _MIB,
                          max_comprimento_nome=255, max_profundidade=10)
LIMITES_XLSX = LimitesZip(max_bytes_arquivo=15 * _MIB, max_entradas=1000,
                          max_bytes_entrada=128 * _MIB, max_bytes_total=256 * _MIB,
                          max_razao=500, min_bytes_razao=1 * _MIB,
                          max_comprimento_nome=255, max_profundidade=10)


def _nome_zip_suspeito(info: zipfile.ZipInfo) -> bool:
    """Nome interno vazio, absoluto, com unidade, `\\`, NUL (o zipfile corta o nome no NUL;
    `orig_filename` guarda o original), caractere de controle ou segmento vazio, `.` ou `..`
    (a gramática de nomes de parte OPC também os proíbe)."""
    bruto = info.orig_filename
    nome = info.filename
    if not nome or bruto != nome or _CONTROLE.search(bruto) or "\\" in bruto:
        return True
    if nome.startswith("/") or _UNIDADE.match(nome):
        return True
    partes = (nome[:-1] if nome.endswith("/") else nome).split("/")   # diretório: `x/`
    return any(p in ("", ".", "..") for p in partes)


def _layout_invalido(fh, infos, inicio_diretorio: int) -> Optional[str]:
    """Confere o layout lendo cada local header de verdade: o primeiro começa no byte 0
    (nada antes do ZIP — polyglot/dados prefixados); cada entrada tem a assinatura local;
    os dados de uma entrada não invadem a próxima nem o diretório central (zip bomb por
    sobreposição: o zipfile do Python 3.9.6 não detecta, CVE-2024-0450)."""
    ordenadas = sorted(infos, key=lambda i: i.header_offset)
    if ordenadas[0].header_offset != 0:
        return "zip_prefixo_suspeito"
    for atual, proxima in zip(ordenadas, ordenadas[1:] + [None]):
        if atual.header_offset + _CABECALHO_LOCAL > inicio_diretorio:
            return "zip_invalido"              # local header além do diretório central
        fh.seek(atual.header_offset)
        cabecalho = fh.read(_CABECALHO_LOCAL)
        if len(cabecalho) != _CABECALHO_LOCAL or cabecalho[:4] != _ASSINATURA_LOCAL:
            return "zip_invalido"
        n_nome, n_extra = struct.unpack("<HH", cabecalho[26:30])
        fim = (atual.header_offset + _CABECALHO_LOCAL + n_nome + n_extra
               + atual.compress_size)
        limite = proxima.header_offset if proxima is not None else inicio_diretorio
        if fim > limite:
            return "zip_entradas_sobrepostas"
    return None


def _abrir_regular(caminho):
    """Abre para leitura SEM bloquear (um FIFO não trava a validação) e só aceita arquivo
    regular. Tamanho, layout e conteúdo saem todos deste mesmo descritor: o arquivo não
    pode ser trocado entre as checagens da validação. None se ilegível ou não regular."""
    try:
        fd = os.open(caminho, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    except (OSError, TypeError, ValueError):
        return None
    try:
        if stat.S_ISREG(os.fstat(fd).st_mode):        # antes do fdopen: diretório abre no
            return os.fdopen(fd, "rb")                 # os.open, mas falharia no fdopen
    except OSError:
        pass
    os.close(fd)
    return None


def ler_arquivo_regular(caminho_real: str, max_bytes: int) -> DecisaoArquivo:
    """Lê um arquivo já CONFINADO (`caminho_real` saiu de `caminho_em_raizes` ou
    `resolver_relativo`) de uma vez só, resistente a troca: `O_NOFOLLOW` (o último componente
    não pode ter virado symlink), `fstat` de arquivo regular (FIFO/diretório/dispositivo
    recusados sem bloquear), teto de tamanho e, depois da leitura, a mesma identidade
    (`st_dev`/`st_ino`) que o caminho tem agora. `valor` = bytes lidos; validação e parser
    trabalham sobre ESTA cópia em memória, sem reabrir o caminho (sem TOCTOU entre eles)."""
    _inteiro_positivo("max_bytes", max_bytes)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(caminho_real, flags)
    except FileNotFoundError:
        return _recusa("arquivo_inexistente")
    except (OSError, TypeError, ValueError):
        return _recusa("arquivo_ilegivel")          # inclui ELOOP: virou symlink
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            return _recusa("nao_e_arquivo_regular")
        if info.st_size > max_bytes:
            return _recusa("arquivo_muito_grande")
        partes, lidos = [], 0
        while True:
            bloco = os.read(fd, 1024 * 1024)
            if not bloco:
                break
            lidos += len(bloco)
            if lidos > max_bytes:                      # cresceu depois do fstat
                return _recusa("arquivo_muito_grande")
            partes.append(bloco)
        try:
            agora = os.stat(caminho_real, follow_symlinks=False)
        except OSError:
            return _recusa("arquivo_trocado")
        if (agora.st_dev, agora.st_ino) != (info.st_dev, info.st_ino):
            return _recusa("arquivo_trocado")
        return _ok(b"".join(partes))
    except OSError:
        return _recusa("arquivo_ilegivel")
    finally:
        os.close(fd)


def validar_zip_bytes(dados: bytes, limites: LimitesZip) -> DecisaoArquivo:
    """Mesmas checagens de `validar_zip`, sobre bytes já lidos por `ler_arquivo_regular`
    (a cópia em memória que o parser vai usar). `valor` = ResumoZip."""
    if not isinstance(limites, LimitesZip):
        raise ValueError("limites precisa ser LimitesZip")
    if not isinstance(dados, (bytes, bytearray)):
        return _recusa("zip_ilegivel")
    if len(dados) > limites.max_bytes_arquivo:
        return _recusa("zip_muito_grande")
    try:
        return _validar_zip_aberto(io.BytesIO(bytes(dados)), limites)
    except (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, EOFError,
            NotImplementedError, RuntimeError, ValueError, struct.error, OSError):
        return _recusa("zip_invalido")


def validar_zip(caminho, limites: LimitesZip) -> DecisaoArquivo:
    """Valida um DOCX/XLSX (ZIP) ANTES de qualquer parser XML. Lê cada entrada em blocos,
    contando os bytes descomprimidos de verdade, e para no primeiro teto excedido.
    `valor` = ResumoZip. Nunca extrai para disco."""
    if not isinstance(limites, LimitesZip):
        raise ValueError("limites precisa ser LimitesZip")
    fh = _abrir_regular(caminho)
    if fh is None:
        return _recusa("zip_ilegivel")
    with fh:
        if os.fstat(fh.fileno()).st_size > limites.max_bytes_arquivo:
            return _recusa("zip_muito_grande")        # antes de ler o diretório central
        try:
            return _validar_zip_aberto(fh, limites)
        except (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, EOFError,
                NotImplementedError, RuntimeError, ValueError, struct.error, OSError):
            return _recusa("zip_invalido")


def _validar_zip_aberto(fh, limites: LimitesZip) -> DecisaoArquivo:
    with zipfile.ZipFile(fh) as zf:
        infos = zf.infolist()
        if not infos:
            return _recusa("zip_vazio")
        if len(infos) > limites.max_entradas:
            return _recusa("zip_entradas_demais")
        vistos = set()
        for info in infos:
            if _nome_zip_suspeito(info):
                return _recusa("zip_nome_suspeito")
            if len(info.orig_filename) > limites.max_comprimento_nome:
                return _recusa("zip_nome_longo")
            if len(info.filename.rstrip("/").split("/")) > limites.max_profundidade:
                return _recusa("zip_nome_profundo")
            chave = info.filename.casefold()          # partes OPC: nome sem distinção de caixa
            if chave in vistos:
                return _recusa("zip_nome_duplicado")
            vistos.add(chave)
            if info.flag_bits & _FLAGS_CRIPTOGRAFIA:
                return _recusa("zip_criptografado")
            if info.flag_bits & _FLAG_DADOS_PATCH:
                return _recusa("zip_flag_nao_suportada")
            if info.compress_type not in _COMPRESSOES_ZIP:
                return _recusa("zip_compressao_nao_suportada")
            if info.file_size > limites.max_bytes_entrada:
                return _recusa("zip_entrada_grande_demais")       # declarado já excede
        problema = _layout_invalido(fh, infos, zf.start_dir)
        if problema:
            return _recusa(problema)
        total = 0
        for info in infos:
            lidos = 0
            with zf.open(info) as entrada:
                while True:
                    bloco = entrada.read(_BLOCO_LEITURA)
                    if not bloco:
                        break
                    lidos += len(bloco)
                    total += len(bloco)
                    if lidos > limites.max_bytes_entrada:
                        return _recusa("zip_entrada_grande_demais")
                    if total > limites.max_bytes_total:
                        return _recusa("zip_descompactado_grande_demais")
                    if (lidos > limites.min_bytes_razao
                            and lidos > limites.max_razao * max(info.compress_size, 1)):
                        return _recusa("zip_razao_suspeita")
            if lidos != info.file_size:          # o zipfile 3.9 só confere o CRC: declarado
                return _recusa("zip_invalido")   # maior que o real passaria em silêncio
        return _ok(ResumoZip(tuple(i.filename for i in infos), total))
