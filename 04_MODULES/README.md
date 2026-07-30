# 04_MODULES

Área destinada às especificações e futuras implementações dos módulos do Jarvis.

## Estrutura prevista

Cada módulo poderá possuir:

- objetivo e limites;
- contrato de entrada e saída;
- integrações;
- prompts próprios;
- regras de aprovação;
- implementação;
- testes;
- estado de maturidade.

## Módulos inicialmente previstos

- Core;
- Chat Gateway;
- Study Assistant;
- Research Assistant;
- Job Hunter;
- Career Assistant;
- Document Assistant;
- Personal Organization;
- Memory;
- Infrastructure.

O catálogo oficial e as responsabilidades estão em `00_CONTEXT/MODULES.md`.

## Limites

- Não criar módulos para necessidades isoladas ou hipotéticas.
- Não duplicar serviços comuns em cada especialista.
- Não implementar um módulo sem contrato e critérios de aceitação.
- Não misturar fatos pessoais com configuração ou código.
