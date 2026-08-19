"""Skills de REFERÊNCIA empacotadas com o Jarvis (Sprint 7 — Incremento interno 5).

Provam o framework de ponta a ponta com duas skills reais, mínimas e READ-ONLY:
  - `graph_neighbors` (capability `graph.read`);
  - `hybrid_query` (capability `search.hybrid`).

Bundled ≠ confiável-com-todas-as-permissões: continuam exigindo install + grant explícito +
enable no registry, e só enxergam as capabilities efetivamente concedidas. Cada skill vive em
`refs/<slug>/` com `skill.json` (manifesto) e `main.py` (classe `Skill`). São descobertas pelo
SkillManager via `roots_padrao()` (este diretório) sem qualquer mecanismo concorrente.
"""
