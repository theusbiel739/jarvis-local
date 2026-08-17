"""SecretProvider — abstração local-first de segredos (Sprint 3).

Fundação para IMPEDIR segredo hardcodado, versionado ou logado. O app é local-first e hoje
KEYLESS (Ollama/DuckDuckGo/n8n sem credencial), então esta é a base que capacidades futuras
terão de usar em vez de embutir chaves. Backend inicial: variáveis de ambiente — ponto ÚNICO
para trocar depois (keychain/config cifrada) sem tocar os chamadores.

Regras: nunca lê segredo do repositório; NUNCA imprime/loga o VALOR de um segredo (o `repr`
e o diagnóstico expõem só NOMES). Componentes injetáveis para teste."""
from __future__ import annotations

import os
from typing import Optional


class SecretError(Exception):
    """Segredo obrigatório ausente (mensagem cita o NOME/variável, nunca um valor)."""


class SecretProvider:
    """`get(nome)`/`exists(nome)` sobre um backend. Padrão: variáveis de ambiente com o
    prefixo `JARVIS_SECRET_` (ex.: segredo 'n8n_token' → env `JARVIS_SECRET_N8N_TOKEN`)."""

    def __init__(self, fonte: Optional[dict] = None, prefixo: str = "JARVIS_SECRET_") -> None:
        # fonte injetável (dict-like com .get) — padrão os.environ (não copiado: reflete o ambiente)
        self._fonte = fonte if fonte is not None else os.environ
        self._prefixo = prefixo

    def _chave(self, nome: str) -> str:
        return self._prefixo + nome.strip().upper()

    def exists(self, nome: str) -> bool:
        return bool(self._fonte.get(self._chave(nome)))

    def get(self, nome: str, obrigatorio: bool = False) -> Optional[str]:
        valor = self._fonte.get(self._chave(nome))
        if valor:
            return valor
        if obrigatorio:
            raise SecretError(f"segredo obrigatório ausente: {nome!r} "
                              f"(defina a variável {self._chave(nome)})")
        return None

    def nomes(self) -> list:
        """NOMES dos segredos disponíveis (sem valores) — seguro para diagnóstico/health."""
        pref = self._prefixo
        try:
            chaves = list(self._fonte.keys())
        except AttributeError:
            chaves = []
        return sorted(k[len(pref):].lower() for k in chaves if k.startswith(pref))

    def __repr__(self) -> str:   # nunca revela valores
        return f"SecretProvider(backend=env, prefixo={self._prefixo!r}, n={len(self.nomes())})"
