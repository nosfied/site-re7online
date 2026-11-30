# Prova de continuidade do projeto sem memória de conversa

**Status: PROVA DOCUMENTAL / CONTEXTO ISOLADO / SEM EFEITO PRODUTIVO**

## Responsabilidade exclusiva

Este documento registra a prova exigida para verificar que as fontes versionadas
permitem assumir o projeto. Ele não é novo estado canônico, runbook, handoff ou
autoridade operacional. Respostas vigentes continuam em `AGENTS.md`,
`CURRENT_STATE` e `DOCUMENTATION_INDEX`; esta prova apenas mostra de onde foram
derivadas.

## Método

A reconstrução usou somente arquivos da tree
`0c2883be5abf4e80b99278f5901b487430e92902`, código/testes versionados e readbacks
públicos Git/GitHub vinculados à baseline
`c3dbbf6aeca8045f4beee694ef12f3a3abf53e22`. Não utilizou histórico de chat como
fonte, não acessou dados de tenants e não executou efeito produtivo.

## Dez respostas necessárias

| Pergunta | Resposta reconstruída | Fontes canônicas |
| --- | --- | --- |
| Branch canônica | `review/campaign-recovery-20260926`; confirmar a ref remota antes da decisão | `AGENTS.md`; `CURRENT_STATE.json`; governança Git |
| HEAD integrado | baseline desta prova `c3dbbf6a…`; HEAD atual é a ref remota, não um valor presumido | governança Git; API/remote Git |
| Produção real | API/frontend A+B `immutable-5c67aee4…`; worker ED74 preservado | `CURRENT_STATE.md/.json`; registro A+B em `releases/` |
| Componentes protegidos | rollback durável #444, ED74, raiz read-state, banco, tenants, backup P1, privacidade e evidências | `CURRENT_STATE`; registro A+B; persistência durável |
| Princípios vinculantes | multitenancy, audit-first, código/estado verdade, reuso, não repetição, não regressão, autorização e encerramento | `WORKING_PRINCIPLES.md`; `AGENTS.md` |
| Objetivo autorizado | vem da decisão explícita do Owner da frente atual; documento não cria autorização | `AGENTS.md`; princípios; runbook aplicável |
| Provas existentes | CI, records 41D/CB3721D4/ED74/A+B, receipts e enforcement #464 | `DOCUMENTATION_INDEX.md`; registros de release; governança Git |
| Etapas irrepetíveis | builds, transferências, instalações, cutover CB-only, activation, save, closures e saneamentos já terminais | `CURRENT_STATE`; `DEPLOY_RUNBOOK.md`; lifecycle; records de release |
| Pendências legítimas | B3 `PREEXISTING_MITIGATED` permanece backlog; novas frentes dependem de objetivo e estado fresco, não de reabrir A+B | `CURRENT_STATE.md/.json`; registro A+B |
| Menor próxima ação | autenticar objetivo/HEAD/estado aplicável, reutilizar provas e executar somente o delta autorizado | `AGENTS.md`; princípios; índice; runbook da frente |

## Reconstrução por domínio

| Conclusão | Fonte suficiente |
| --- | --- |
| Identidade, superfícies e natureza multitenant | `README.md`, `PRODUCT_MAP_CURRENT_2026-10-19.md`, `AGENTS.md` |
| Modelo Owner–Arquiteto–Codex | `AGENTS.md`, derivado dos princípios de autoridade e execução |
| Baseline integrada versus produtiva | `CURRENT_STATE.md/.json`, registro A+B, governança Git |
| Invariantes permanentes | `WORKING_PRINCIPLES.md`, persistência durável, destino humano |
| Procedimento de implantação | `DEPLOY_RUNBOOK.md`, modelo operacional, lifecycle de artefatos |
| Governança de integração | `GIT_INTEGRATION_GOVERNANCE_2026-11-30.md`, workflow CI |
| Precedentes comprovados | registros 41D, CB3721D4, ED74 e A+B indexados |
| Estado administrativo | saneamento Git, closure das branches e disposições históricas no índice |
| Backlog e limites | `CURRENT_STATE`, índice e documentos em `docs/saas/backlog/` |
| Próxima decisão | protocolo de dez perguntas em `AGENTS.md` |

## Lacunas encontradas e corrigidas

1. inexistia porta única para novo agente: criada em `AGENTS.md`;
2. README apontava diretamente ao estado e descrevia `main` como produção sem
   distinguir o Converta VPS: corrigido por referência à porta canônica;
3. governança Git ainda dizia “proposta não aplicada”: reconciliada com proteção,
   checks e assinatura efetivos;
4. estado estruturado não registrava governança/assinatura e assunção: incluídos
   blocos próprios sem reclassificar produção;
5. índice não apresentava protocolo/prova: referências adicionadas.

Os runbooks e documentos funcionais já cobriam produtores, consumidores,
read-state, PM2, rollback, acceptance, finalize e lifecycle. Eles não foram
reescritos.

## Limites da prova

- documentação não substitui readback físico da VPS;
- a API pública confirmou `protected=true`, enforcement dos quatro checks e a
  assinatura do commit de prova;
- `Require signed commits` foi confirmado administrativamente pelo Owner, mas seu
  campo específico não estava disponível no readback público independente;
- controles humanos Owner/Arquiteto não são apresentados como approvals impostos
  automaticamente pelo GitHub;
- nenhuma operação de produção foi autorizada por esta prova.

## Resultado

Um novo responsável consegue localizar identidade, estado, invariantes, método,
precedentes, pendências e próxima ação sem conversa anterior. A assunção permanece
fail-closed: ausência de estado físico ou autoridade impede inferência, não força
nova auditoria geral.

**`PROJECT_ASSUMPTION_WITHOUT_CHAT_MEMORY_VERIFIED / SOURCES_MAPPED / PRODUCTION_UNCHANGED`**
