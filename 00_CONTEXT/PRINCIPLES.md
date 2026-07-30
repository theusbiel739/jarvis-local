# Jarvis Local — Princípios Oficiais

Status: Normativo
Aplicação: arquitetura, módulos, prompts, workflows e decisões futuras

## 1. IA decide; n8n executa

A IA interpreta contexto e propõe decisões. O n8n executa processos definidos e auditáveis. Essa separação deve permanecer explícita.

## 2. A MKB é a verdade

Todo fato pessoal persistente deve vir da MKB. Ausência de evidência não autoriza invenção, extrapolação ou preenchimento automático.

## 3. O usuário mantém o controle

Recomendações automáticas não substituem aprovação humana. Ações sensíveis, externas ou difíceis de reverter exigem confirmação.

## 4. Local primeiro

Processamento, modelos e armazenamento devem permanecer locais sempre que isso for suficiente. Serviços externos são exceções conscientes, não requisitos ocultos.

## 5. Modularidade

Cada módulo deve possuir objetivo, entradas, saídas e limites claros. Um módulo pode ser substituído sem exigir a reconstrução do sistema inteiro.

## 6. Simplicidade antes de escala

A solução mais simples que entrega valor verificável deve ser preferida. Complexidade só é adicionada quando resolve um problema demonstrado.

## 7. Reutilização antes de criação

Componentes, contratos e workflows existentes devem ser avaliados antes da criação de equivalentes. Duplicação aumenta custo e inconsistência.

## 8. Evolução incremental

O Jarvis deve crescer por fases pequenas, testáveis e reversíveis. Uma visão ampla não autoriza implementação simultânea de todos os módulos.

## 9. Dependências justificadas

Nenhuma ferramenta, serviço pago ou integração externa deve ser incorporada sem benefício claro, alternativa avaliada e impacto conhecido.

## 10. Contexto mínimo necessário

Cada módulo recebe somente os dados necessários para sua tarefa. O acesso à MKB não deve significar exposição indiscriminada de toda a base.

## 11. Transparência e rastreabilidade

O sistema deve distinguir fatos, inferências, recomendações, decisões humanas e ações executadas. Resultados operacionais devem incluir status e evidências.

## 12. Falhar com segurança

Na dúvida, o sistema deve interromper a ação, preservar dados e pedir orientação. Uma falha de análise nunca deve se transformar automaticamente em ação externa.

## 13. Privacidade por padrão

Dados pessoais não devem sair do ambiente local sem necessidade, autorização e compreensão do destino.

## 14. Contratos antes de integrações

Módulos devem conversar por estruturas claras e versionadas. Dependências implícitas entre prompts, arquivos ou workflows devem ser evitadas.

## 15. Ferramentas de desenvolvimento ficam fora do produto

Claude Code, Codex e ferramentas equivalentes podem construir e manter o projeto, mas não são componentes operacionais do Jarvis Local.

## 16. Qualidade antes de autonomia

O sistema só deve receber maior autonomia depois de demonstrar precisão, previsibilidade, observabilidade e mecanismos de recuperação.
