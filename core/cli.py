"""Chat Gateway mínimo (CLI) para a Fase 2.

Não é interface gráfica: é o canal de texto que recebe o pedido e
apresenta a Resposta. A camada de apresentação (mensagem legível) vive
aqui; o Core devolve apenas dados do contrato.

Uso:
    python3 -m core.cli                 # modo interativo (REPL)
    python3 -m core.cli "quero uma vaga de dev"   # pedido único
    python3 -m core.cli --demo          # roda exemplos e imprime JSON
    python3 -m core.cli --json "..."    # imprime a interação em JSON
"""
from __future__ import annotations

import json
import sys

from .jarvis_core import JarvisCore, Interacao


def _mensagem_humana(inter: Interacao) -> str:
    """Renderiza a Resposta do contrato em uma linha legível (papel do Gateway)."""
    r = inter.resposta
    if r.status == "pendente_aprovacao":
        return r.proxima_acao_sugerida.get("pergunta", "Você aprova? (sim/não)")
    if r.status == "parcial" and r.resultado and r.resultado.get("aprovacao") == "aprovada":
        return r.resultado.get("observacao", "Aprovação registrada.")
    if r.status == "erro" and "aprovacao_recusada" in r.lacunas:
        return "Recusado. Fluxo encerrado com segurança; nenhuma ação foi executada."
    # Candidatura assistida (Sprint 5.3): pacote estruturado orientado a fatos.
    if r.resultado and r.resultado.get("tipo") == "candidatura_assistida" and r.status == "sucesso":
        return _render_candidatura(r.resultado)
    # Conteúdo gerado pela IA local: mostra o texto produzido.
    if r.resultado and r.resultado.get("conteudo"):
        return r.resultado["conteudo"]
    # Especialistas e conversa geral trazem uma mensagem legível no resultado.
    if r.resultado and r.resultado.get("mensagem"):
        return r.resultado["mensagem"]
    if r.status == "sucesso" and r.resultado:
        return r.resultado.get("mensagem", "OK")
    if r.status == "erro" and any(l.startswith("especialista_nao_implementado") for l in r.lacunas):
        alvo = inter.solicitacao.modulo
        return (f"O especialista '{alvo}' está conectado ao Core, "
                f"mas sua lógica ainda não foi implementada.")
    if r.status == "erro" and any(l.startswith("especialista_indisponivel") for l in r.lacunas):
        alvo = inter.solicitacao.modulo
        fase = r.proxima_acao_sugerida.get("fase_prevista", "futura")
        return (f"O especialista '{alvo}' ainda não está disponível "
                f"(integração prevista para {fase}).")
    if r.status == "erro" and "intencao_nao_reconhecida" in r.lacunas:
        return r.proxima_acao_sugerida.get("sugestao", "Não entendi o pedido.")
    if r.status == "erro" and "entrada_vazia" in r.lacunas:
        return "Nenhum texto recebido."
    return f"[{r.status}]"


def _render_candidatura(res: dict) -> str:
    """Renderização legível do pacote de candidatura (rascunho para revisão humana)."""
    linhas = ["📋 Rascunho de candidatura (revisão humana obrigatória — nada foi enviado).",
              f"Aderência estimada: {res.get('compatibilidade', '?')}"]
    lac = res.get("lacunas") or []
    if lac:
        linhas.append("Lacunas: " + ", ".join(lac))
    linhas.append("")
    linhas.append(res.get("curriculo_adaptado", ""))
    if res.get("mensagem_apresentacao"):
        linhas.append("\nMensagem de apresentação:\n" + res["mensagem_apresentacao"])
    perguntas = res.get("perguntas_entrevista") or []
    if perguntas:
        linhas.append("\nPerguntas de entrevista:")
        linhas.extend(f"- {p}" for p in perguntas)
    recs = res.get("recomendacoes") or []
    if recs:
        linhas.append("\nRecomendações:")
        linhas.extend(f"- {p}" for p in recs)
    val = res.get("validacao") or {}
    linhas.append(f"\n[validação factual: {'OK' if val.get('ok') else 'FALHOU'} | "
                  f"tempo: {res.get('tempo_geracao_s', '?')}s]")
    return "\n".join(linhas).strip()


def _formatar(inter: Interacao, como_json: bool) -> str:
    if como_json:
        return json.dumps(inter.to_dict(), ensure_ascii=False, indent=2)
    sol = inter.solicitacao
    return (
        f"→ {_mensagem_humana(inter)}\n"
        f"   [rota] modulo={sol.modulo} | intencao={sol.intencao} | "
        f"risco={sol.nivel_risco} | aprovacao={sol.necessidade_aprovacao} | "
        f"status={inter.resposta.status} | confianca={inter.resposta.confianca} | id={sol.id}"
    )


def _demo(core: JarvisCore) -> None:
    exemplos = [
        "oi",
        "quero preparar meu currículo para uma vaga de desenvolvedor",
        "me ajuda a montar um plano de estudos de python",
        "pode enviar minha candidatura para essa vaga?",
        "resumir esse pdf pra mim",
        "organizar minhas tarefas da semana",
        "asdfghjkl zxcvbnm",
    ]
    for texto in exemplos:
        inter = core.processar(texto)
        print(f'\n>>> {texto!r}')
        print(_formatar(inter, como_json=False))


def _demo_aprovacao(core: JarvisCore) -> None:
    """Fluxo completo do Human Approval Gate num único processo (estado preservado)."""
    roteiros = [
        ("Aprovação após resposta ambígua", ["enviar minha candidatura para a vaga", "talvez", "sim"]),
        ("Recusa bloqueia o fluxo", ["publicar meu portfolio no linkedin", "não"]),
    ]
    for titulo, turnos in roteiros:
        print(f"\n=== {titulo} ===")
        for texto in turnos:
            inter = core.processar(texto)
            print(f'você> {texto}')
            print(_formatar(inter, como_json=False))


def _demo_study() -> None:
    """Comportamento do StudySpecialist nos três casos de aceite (chamada direta)."""
    from .specialists import StudySpecialist
    from .contract import Solicitacao
    spec = StudySpecialist()
    exemplos = [
        "Monte um plano de estudos para Python",
        "Explique o que é SQL",
        "Resuma este PDF",
    ]
    for texto in exemplos:
        sol = Solicitacao("apoio a estudos", {}, "study", [], "baixo", False)
        r = spec.atender(sol, texto)
        print(f'\n>>> {texto!r}')
        print(f"tipo={r.resultado.get('tipo')} | depende_ia={r.resultado.get('depende_ia')} "
              f"| status={r.status}")
        print(f"→ {r.resultado.get('mensagem')}")


def main(argv: list) -> int:
    core = JarvisCore()
    args = argv[1:]
    como_json = "--json" in args
    args = [a for a in args if a != "--json"]

    if args and args[0] == "--demo":
        _demo(core)
        return 0

    if args and args[0] == "--demo-aprovacao":
        _demo_aprovacao(core)
        return 0

    if args and args[0] == "--demo-study":
        _demo_study()
        return 0

    if args:  # pedido único na linha de comando
        inter = core.processar(" ".join(args))
        print(_formatar(inter, como_json))
        return 0

    # REPL interativo
    print("Jarvis Core (Fase 2). Digite seu pedido; 'sair' para encerrar.")
    while True:
        try:
            texto = input("você> ")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if texto.strip().lower() in ("sair", "exit", "quit"):
            break
        print(_formatar(core.processar(texto), como_json))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
