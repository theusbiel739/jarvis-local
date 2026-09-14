"""Jarvis Developer — Fase 3.2 (MUTAÇÃO CONTROLADA, fatia 1: SubstituirTexto).

Executor de UMA operação mutável estruturada e reversível — `SubstituirTexto(arquivo, de, para)`
— aplicada SOMENTE após aprovação humana vinculada à operação e ao estado EXATO do arquivo.

NÃO é terminal mutável genérico. NÃO usa shell nem subprocess. Escrita em Python puro:
    ler → validar precondition (sha256) → preparar conteúdo → escrita atômica (tmp + os.replace)
    → reler → validar → (em falha após alteração) rollback para o conteúdo anterior.

REUSO: `code_policy.PathPolicy` (contenção real de paths: realpath + commonpath, anti-`..`/symlink)
e `audit.AuditTrail`. A disciplina (boundary, fail-closed, auditável) espelha o `SafeCommandExecutor`
da Fase 3.1 — que permanece READ-ONLY e intocado.

Proteção TOCTOU: a precondition `source_sha256` aprovada é RE-CONFERIDA contra o disco imediatamente
antes de escrever; qualquer divergência → STALE e ZERO escrita. O resultado é re-lido e validado
contra o `new_sha256` aprovado; divergência → rollback.

Python 3.9 / stdlib.
"""
from __future__ import annotations

import hashlib
import os
import stat
import tempfile
from dataclasses import dataclass
from typing import Optional

from .audit import AuditTrail, NEGADO, PERMITIDO, redigir
from .code_policy import PathPolicy

# Estados do resultado de execução (subconjunto do lifecycle 3.2 relevante ao executor).
EXECUTED = "EXECUTED"
STALE = "STALE"
DENIED = "DENIED"
FAILED = "FAILED"


def _sha(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def fingerprint_substituicao(rel: str, source_sha256: str, de: str, para: str,
                             max_ocorrencias: int) -> str:
    """Fingerprint DETERMINÍSTICO da operação, usado como `target` da DeveloperOperation → entra
    na assinatura/prova. Vincula: arquivo + estado atual (source_sha256) + troca exata (de→para)
    + nº de ocorrências. Mudar qualquer um muda a assinatura → invalida a aprovação."""
    return "write:substituir:%s@%s:%s>%s:n=%d" % (
        rel, source_sha256, _sha(de), _sha(para), int(max_ocorrencias))


@dataclass(frozen=True)
class MutationResult:
    estado: str                      # EXECUTED | STALE | DENIED | FAILED
    ok: bool
    caminho_rel: str
    motivo: str = ""
    source_sha256: Optional[str] = None    # hash lido no momento da execução
    new_sha256: Optional[str] = None       # hash final após escrita
    rolled_back: bool = False

    def to_dict(self) -> dict:
        return {"estado": self.estado, "ok": self.ok, "caminho_rel": self.caminho_rel,
                "motivo": self.motivo, "source_sha256": self.source_sha256,
                "new_sha256": self.new_sha256, "rolled_back": self.rolled_back}


class MutationExecutor:
    """Aplica UMA SubstituirTexto dentro do workspace autorizado, com TOCTOU + escrita atômica +
    rollback. Fail-closed. Não decide aprovação — recebe as precondições JÁ aprovadas."""

    def __init__(self, audit: Optional[AuditTrail] = None) -> None:
        self.audit = audit if audit is not None else AuditTrail()
        # hook de teste: chamado APÓS a escrita atômica (antes da revalidação). Permite simular
        # corrupção/falha pós-escrita para exercitar o rollback. Nunca usado em produção.
        self._hook_pos_escrita = None

    def aplicar_substituicao(self, ident, rel: str, de: str, para: str, max_ocorrencias: int,
                             source_sha256_aprovado: str, new_sha256_aprovado: str, *,
                             correlation_id: str = "developer.mutacao") -> MutationResult:
        # 1) boundary de ESCRITA preso à raiz autorizada (realpath + commonpath; ../ e symlink negados)
        pol = PathPolicy(root=ident.caminho, read_globs=("*",), write_globs=("*",))
        alvo = pol.resolver_escrita(rel)
        if alvo is None:
            return self._falha(rel, DENIED, "fora_do_workspace_autorizado", correlation_id)
        if not os.path.isfile(alvo):
            return self._falha(rel, STALE, "arquivo_inexistente", correlation_id)

        # 2) TOCTOU: re-ler e comparar com a precondition aprovada. Divergência → ZERO escrita.
        try:
            with open(alvo, "r", encoding="utf-8") as fh:
                atual = fh.read()
        except OSError as exc:
            return self._falha(rel, FAILED, "leitura_falhou:%s" % exc, correlation_id)
        sha_atual = _sha(atual)
        if sha_atual != source_sha256_aprovado:
            return self._falha(rel, STALE, "hash_atual_difere_do_aprovado", correlation_id,
                               source=sha_atual)
        if de == "" or de not in atual:
            return self._falha(rel, STALE, "texto_alvo_ausente", correlation_id, source=sha_atual)

        # 3) preparar conteúdo (determinístico) e conferir contra o resultado aprovado
        proposto = atual.replace(de, para, max_ocorrencias if max_ocorrencias > 0 else -1)
        sha_prop = _sha(proposto)
        if sha_prop != new_sha256_aprovado:
            return self._falha(rel, STALE, "resultado_difere_do_aprovado", correlation_id,
                               source=sha_atual)

        # preserva o MODO/permissões do arquivo original (o tmp do mkstemp nasce 0600; sem isto
        # o os.replace adotaria 0600). stdlib, sem shell/subprocess.
        try:
            modo_original = stat.S_IMODE(os.stat(alvo).st_mode)
        except OSError:
            modo_original = None
        # 4) escrita ATÔMICA (tmp + os.replace) dentro do diretório do alvo
        pasta = os.path.dirname(alvo) or ident.caminho
        try:
            fd, tmp = tempfile.mkstemp(prefix=".mut-", dir=pasta)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(proposto)
            if modo_original is not None:
                os.chmod(tmp, modo_original)   # mantém as permissões do alvo original
            os.replace(tmp, alvo)            # troca atômica
        except Exception as exc:             # noqa: BLE001 — falha ANTES de trocar → original intacto
            try:
                os.unlink(tmp)
            except OSError:
                pass
            return self._falha(rel, FAILED, "escrita_falhou:%s" % exc, correlation_id,
                               source=sha_atual)

        # hook de teste (simula corrupção pós-escrita) — só afeta testes
        if self._hook_pos_escrita is not None:
            try:
                self._hook_pos_escrita(alvo)
            except Exception:   # noqa: BLE001
                pass

        # 5) reler e validar; em divergência/erro → ROLLBACK para o conteúdo anterior
        try:
            with open(alvo, "r", encoding="utf-8") as fh:
                final = fh.read()
            if _sha(final) != new_sha256_aprovado:
                rb = self._rollback(alvo, atual)
                return self._falha(rel, FAILED, "validacao_pos_escrita_falhou", correlation_id,
                                   source=sha_atual, rolled_back=rb)
        except OSError as exc:
            rb = self._rollback(alvo, atual)
            return self._falha(rel, FAILED, "releitura_falhou:%s" % exc, correlation_id,
                               source=sha_atual, rolled_back=rb)

        self.audit.registrar(correlation_id=correlation_id, task_id=None,
                             actor="developer_mutacao", intent="developer.mutacao.executed",
                             capability="write", risk="alto", decision=PERMITIDO, status="sucesso")
        return MutationResult(EXECUTED, True, rel, source_sha256=sha_atual, new_sha256=sha_prop)

    def _rollback(self, alvo: str, conteudo_anterior: str) -> bool:
        """Restaura o conteúdo anterior (escrita atômica), preservando o modo. Devolve True se ok."""
        try:
            try:
                modo = stat.S_IMODE(os.stat(alvo).st_mode)
            except OSError:
                modo = None
            pasta = os.path.dirname(alvo) or "."
            fd, tmp = tempfile.mkstemp(prefix=".mut-rb-", dir=pasta)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(conteudo_anterior)
            if modo is not None:
                os.chmod(tmp, modo)
            os.replace(tmp, alvo)
            return True
        except Exception:   # noqa: BLE001 — rollback best-effort; a falha é auditada pelo chamador
            return False

    def _falha(self, rel, estado, motivo, correlation_id, *, source=None,
               rolled_back=False) -> MutationResult:
        self.audit.registrar(correlation_id=correlation_id, task_id=None,
                             actor="developer_mutacao", intent="developer.mutacao.%s" % estado.lower(),
                             capability="write", risk="alto", decision=NEGADO, status="erro",
                             error=redigir(motivo))
        return MutationResult(estado, False, rel, motivo=motivo, source_sha256=source,
                              rolled_back=rolled_back)
