# Control plane worker-only — qualificação de 30/11/2026

> **Estado histórico:** esta qualificação foi integrada e serviu de base ao perfil
> recorrente. A promoção produtiva final de 01/12 selecionou `api,worker`, não
> worker-only: API+worker `7f8870f4`, frontend A+B, retornos A+B/ED74 e #444
> durável. O texto abaixo preserva a decisão e as regressões do perfil worker-only.

## Decisão

A promoção exclusiva do WhatsApp Web Session reutiliza o pacote imutável integral
`api,frontend,worker` e seleciona somente `worker` no fixed-current. O formato do
pacote, o instalador e os schemas de artefato não mudam. API/frontend A+B são
reabertos e autenticados como dependências preservadas; não são selecionados,
reiniciados nem têm seus symlinks alterados.

O retorno do worker continua sendo ED74. O rollback durável #444 continua protegido
para API/frontend e não é reclassificado como retorno do worker. O runtime manifest
separa a seleção vigente em `predecessorReleases` dos papéis em
`durableRollbackReleases`.

## Alternativas qualificadas

1. Pacote worker-only: reduziria bytes transferidos, mas exigiria ampliar produtor,
   instalador, handoff, lifecycle e consumidores. Foi rejeitado por custo e risco.
2. Pacote 3/3 com promoção worker-only: reutiliza build, verify, export, instalação,
   bindings PM2 e retirement comprovados; somente o escopo transacional é ampliado.
   Esta é a solução adotada.
3. Promoção 3/3: tecnicamente existente, mas reiniciaria API/frontend A+B sem impacto
   funcional que o justificasse. Foi rejeitada.

## Cadeia autenticada

`build/verify 3/3 → pacote 3/3 → instalação inerte → Gate V2 recorrente → runtime
manifest → binding PM2 candidata/ED74 → validate-pair → preflight worker → activate
worker → acceptance 14/14 → finalize/save único → release graph → retirement/closure`.

O primeiro-cutover Gate V3 não é reutilizado. Atualizações posteriores consomem o
gate recorrente V2, preservam a raiz externa do Inbox e não repetem CB-only. O
acceptance continua exigindo as 14 autoridades do perfil permanente do Inbox.

O ramo histórico de rollback durável do driver amplia a restauração aos componentes
do payload somente quando o Gate V3 autentica a fronteira pós-aggregate ou
pós-commit do primeiro cutover. Essa ampliação preserva a finalidade legítima de
retornar todos os leitores/escritores envolvidos para o rollback durável depois da
fronteira irreversível. O Gate V2 recorrente não produz `rollbackAuthority`, e o
driver nega Gate V3 quando API não está selecionada. Consequentemente, no perfil
worker-only, mesmo com pacote 3/3, `durable_recovery` é inalcançável: o journal usa
o papel `predecessor` e restaura exclusivamente o worker para ED74; #444 e os
processos/symlinks de API/frontend permanecem intocados.

As regressões atravessam os consumidores reais e demonstram: pacote integral com
seleção worker-only; nenhuma mutação PM2 ou symlink de API/frontend; rollback somente
do worker; retomada idempotente depois de interrupção; save único; marker e grafo com
escopo worker; e preservação dos fluxos históricos API-only, API+frontend e 3/3.

## Estado na data da qualificação

Esta qualificação é versionada e não constitui build, instalação ou deployment. A
produção permanece A+B em API/frontend e ED74 no worker até autorização operacional
posterior.

## Extensão parcial API + worker

O mesmo control plane admite o escopo ordenado `api,worker` quando uma geração
integral 3/3 altera conjuntamente a API e o worker. O frontend continua selecionado
na release A+B e é autenticado como componente preservado, sem troca de symlink,
runtime, definição PM2, PID, start ticks ou restart count. O retorno imediato da API
é A+B e o do worker é ED74; #444 não é reclassificado e permanece rollback durável
de API/frontend. Activation, rollback, acceptance, finalize, release graph e
retirement consomem a mesma lista fechada de componentes, com Gate V2 recorrente.
