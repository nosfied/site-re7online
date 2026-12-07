# Assunção canônica do projeto Converta

Este arquivo é a porta de entrada obrigatória para qualquer agente, arquiteto,
desenvolvedor ou operador autorizado que passe a atuar neste repositório. Ele não
substitui as autoridades especializadas e não autoriza efeitos. Sua função é levar
o novo responsável às fontes certas, na ordem certa, sem depender de conversas,
memória individual ou reconstrução pelo Owner.

## Identidade e fronteiras

- Produto: **Converta**, SaaS multitenant de atendimento digital, automação,
  campanhas e operação humana sobre canais oficiais, com produção viva.
- Repositório oficial: `nosfied/site-re7online`.
- Branch canônica: consulte `docs/saas/CURRENT_STATE.json` e confirme a referência
  remota antes de usar um HEAD. Na data desta autoridade, ela é
  `review/campaign-recovery-20260926`.
- HEAD integrado não é release produtiva. Git, pacote instalado, seleção PM2,
  banco, storage persistente e processos possuem identidades próprias.
- O estado produtivo documentado está em `docs/saas/CURRENT_STATE.md` e
  `docs/saas/CURRENT_STATE.json`; quando a decisão depender do estado físico,
  readback atual do ambiente continua obrigatório.
- `main`, documentação histórica, checkout local e relato de conversa não provam
  por si sós o que está integrado ou ativo em produção.

Consulta read-only mínima da referência canônica:

```bash
git ls-remote --heads origin refs/heads/review/campaign-recovery-20260926
```

Não transforme essa consulta em fetch, checkout, merge ou mutação sem necessidade e
autoridade correspondentes.

## Hierarquia de autoridades

Use as fontes abaixo em conjunto, respeitando escopo e temporalidade:

1. decisão explícita do Owner para o objetivo e os efeitos em questão;
2. [princípios fundamentais](docs/saas/WORKING_PRINCIPLES.md);
3. código-verdade, estado físico e consumidores reais;
4. [estado canônico legível](docs/saas/CURRENT_STATE.md) e
   [estruturado](docs/saas/CURRENT_STATE.json);
5. runbooks executáveis e contratos versionados;
6. CI, testes, journals, receipts, manifests e evidências autenticadas;
7. histórico e backlog, como contexto e precedentes, não como estado atual.

Divergência entre essas fontes deve ser declarada e reconciliada. Nunca escolha
silenciosamente a fonte mais conveniente. Documentação, plano, teste, receipt ou
precedente não concede automaticamente autorização para mutação.

## Leitura obrigatória de assunção

Leia proporcionalmente ao trabalho, nesta sequência:

1. este `AGENTS.md`;
2. `docs/saas/WORKING_PRINCIPLES.md`;
3. `docs/saas/CURRENT_STATE.md` e `docs/saas/CURRENT_STATE.json`;
4. `docs/saas/DOCUMENTATION_INDEX.md`;
5. documentação especializada da frente solicitada;
6. código, testes, CI e autoridades físicas realmente consumidas pela operação.

Para deploy, o único procedimento executável é
`docs/saas/DEPLOY_RUNBOOK.md`, complementado por
`docs/saas/DEPLOYMENT_OPERATING_MODEL.md` e
`docs/saas/DEPLOY_ARTIFACT_LIFECYCLE.md`. Consulte documentos históricos somente
quando a decisão exigir precedentes, linhagem ou recuperação. Uma tarefa simples
não justifica varrer indiscriminadamente o repositório.

## Modelo Owner–Arquiteto–Codex

### Owner

- define objetivo e prioridades;
- autoriza efeitos relevantes e ampliações reais de escopo;
- emite decisões administrativas e aceite humano real;
- não precisa reconstruir para o executor o histórico já custodiado.

### Arquiteto

- conduz tecnicamente a frente e examina diretamente o repositório;
- delimita escopo, riscos e critérios de aceite;
- revisa código, CI, evidências, produtores e consumidores;
- compara com precedentes de sucesso aplicáveis;
- recomenda aprovação técnica ou fundamenta a negativa;
- não fabrica evidência, estado físico ou decisão do Owner.

### Codex

- executa tecnicamente no código e ambiente reais;
- implementa, testa, documenta e opera somente o escopo autorizado;
- preserva efeitos concluídos, trabalho local e evidências;
- produz provas verificáveis e informa limites de acesso;
- não substitui decisão do Owner nem infere autorização expansiva.

O Owner não deve receber trabalho manual que o executor possa realizar com
segurança e autoridade. Passphrase, biometria, hardware token e outra intervenção
pessoal intransferível permanecem exceções legítimas.

## Princípios permanentes

O texto vinculante está em `docs/saas/WORKING_PRINCIPLES.md`. Toda atuação deve,
no mínimo:

- preservar isolamento multitenant, RBAC e limites de tenant;
- auditar proporcionalmente antes de alterar;
- confrontar código-verdade e estado-verdade;
- reutilizar artefatos, provas e homologações válidas;
- impedir retrabalho e repetição de efeitos únicos;
- proteger produção viva e comportamentos já funcionais;
- executar a menor mudança suficiente;
- manter autorização limitada por escopo e efeito;
- proteger dados, PII, billing, CSAT, opt-out e privacidade;
- negar alteração de schema sem autorização específica;
- tratar documentação versionada como memória institucional;
- terminar cada frente com readback, evidência, preservações e próxima ação.

## Invariante permanente do Inbox

Nenhuma atualização, ainda que alheia ao Inbox, pode restaurar estado histórico de
conversas ou perder evolução operacional legítima. Preserve leitura/não leitura,
dot visual, `lastReadAt`, `manuallyUnread`, `shared`/`assigned`, responsáveis,
departamentos, estados operacionais, atribuição e destino humanos, autoridades de
anonimização, RBAC e isolamento entre tenants.

O primeiro cutover A+B utilizou reconciliação CB-only excepcional. Ela é histórica,
terminal e **não** deve ser repetida como rotina. Releases futuras compatíveis usam
a raiz viva e os mecanismos integrados pelo PR #464: fase nominal de rollback,
regressão real do dot e acceptance rastreável dos 14 requisitos. Consulte
`docs/saas/DURABLE_RUNTIME_PERSISTENCE_2026-11-21.md` e
`docs/saas/HUMAN_ASSIGNMENT_DESTINATION_INVARIANT_2026-11-21.md`.

Distinga sempre mecanismo integrado no repositório de mecanismo fisicamente usado
pela release produtiva atual.

## Precedentes comprovados

Precedentes orientam a solução; não são comandos para repetição:

- 41D: primeiro build externo e lifecycle produtivo durável;
- CB3721D4: sucessão, privacidade 34/34 e builder V2;
- ED74: worker preservado e fechamento 3/3;
- A+B `5c67aee4`: build-once, rollback #444, read-state durável, activation,
  acceptance, finalize/save único, rollback/recovery e closures;
- `7f8870f4`: pacote integral 3/3 com promoção parcial `api,worker`, frontend A+B
  preservado, retornos imediatos A+B/ED74, Gate V2 recorrente, acceptance 14/14,
  driver consumido original, wrapper sucessor autenticado, save único, marker,
  liberação do lock e retirement zero-action; o journal produtivo histórico
  permanece `DEPLOYED_RETENTION_INCOMPLETE`, mas a closure administrativa
  complementar do builder, dos dois control planes e dos resíduos Git terminou em
  `SANITIZED/CLOSURE_RECORDED`, sem reescrever esse journal;
- PR #464: enforcement permanente do Inbox para futuras implantações.
- `fa10f4f5`: precedente nominal de negativa pré-save
  `runtime_cache_reconciliation_binding` e continuação autenticada do cache; ele
  prova que a classe de falha antecede 95FD, mas não substitui a prova atual da
  composição integral 3/3 com `consumedControlPlaneExecution`.
- PR #481 / merge `f78f5bc4`: fecha as três composições físicas — normal sem
  cache, V2 3/3 com cache e V3 excepcional após negativa autenticada. Na 95FD, a
  autoridade V3 `14f6a249…3a4d` e o request ordinal 02 `1e887178…0fd` foram
  consumidos uma única vez: journal `303822bf…228b`, save único, marker, retirement
  zero-action e lock ausente. O journal histórico
  `DEPLOYED_RETENTION_INCOMPLETE` permanece byte-exato, mas a closure
  administrativa complementar encerrou builder e control planes em
  `SANITIZED/CLOSURE_RECORDED`; V3 continua recuperação excepcional, nunca etapa
  esperada da primeira execução.
- PR #480 / closure builder V2: a negativa 95FD
  `DURABLE_DISPOSABLE_CONTRACT` ocorreu antes de intent/disposition porque o
  helper V3 instalado aceitava somente V1, embora o lifecycle já admitisse V2.
  O sucessor qualificado preserva V1, autentica V2/admission física, sucede
  nominalmente V3 sem alterar sudoers e vincula o executor sucessor antes de
  selar a intent. O PR foi integrado; V4 foi instalado e autenticado; sucessão,
  intent e autorização foram consumidas uma única vez; o builder terminou no
  lifecycle `660d6190…1687`, com raiz e registro Git ausentes e custódia
  exportada preservada. Não repetir instalação, prepare ou execute.
- `9b1b0fa7`: primeira conclusão produtiva da rota normal V2 com control plane
  consumido, sucessor 84FD autenticado separadamente, request derivado
  `667edba5…18a3`, cache V2 recapturado `f42f656a…d10b`, save único, marker,
  retirement zero-action e lock ausente. O journal produtivo histórico conserva
  `DEPLOYED_RETENTION_INCOMPLETE`; builder e control plane terminaram depois em
  `SANITIZED/CLOSURE_RECORDED`, sem reescrita. V3 não é rota nominal.
- `2cb1436a`: PR #486 integrado, ainda não implantado. A qualificação frontend-only
  reutiliza pacote integral `api,frontend` com promoção apenas do frontend; mantém a
  release anterior ativa para API/worker e retorno imediato, classifica somente
  `tests/browser/**` como `no_runtime` adicional e publica preflight antes da
  seleção. `activate` consome o SHA exato dessa autoridade e recaptura os
  predicados temporais. A rota externa mantém o contrato do builder byte-exato:
  cache Next ausente no `prepare` pode surgir legitimamente depois de `activate`,
  mas somente `NEXT_IMAGE_CACHE_V1` o projeta no readback instalado, sem
  rebaselinar métricas. Esse readback adicional é fechado ao perfil externo
  `api,frontend`; ele não cruza para a rota normal V2 integral 3/3, cuja
  persistência durável e cache vivo conservam seus consumidores já homologados.
  O finalize exige acceptance permanente 14/14 rastreada a
  relatórios reais, grava seu SHA e `ACEITE TÉCNICO PASS` no marker antes do save,
  executa retirement zero-action real e só então remove o lock. Não confundir os
  simuladores isolados de PM2/readiness com prova de build, deploy ou aceite humano.

Os registros estão indexados em `docs/saas/DOCUMENTATION_INDEX.md`. Ao reutilizar
um precedente, compare target, produtor, consumidor, schema, modos, paths, ambiente,
temporalidade e estado terminal. Preserve as lições já incorporadas: identidade de
artefatos, autoridades PM2, preflight real, ativação única, rollback durável,
lifecycle/retention, retomada por journal, CAS Git, detecção de concorrência,
timeouts finitos e evolução legítima de arquivos vivos.

Não crie script paralelo para mecanismo existente e não acrescente gate burocrático
sem redução demonstrável de risco.

Antes de alterar código ou operar uma release, percorra primeiro os precedentes e
prove a composição completa nos consumidores reais: build, instalação, control
plane consumido, preflight, activate, acceptance, produtor do finalize, wrapper,
driver efetivamente executado, save, marker, retirement e closure. Compare
produtor/wrapper/driver por identidade física; acompanhe também o estado funcional
das sessões, não apenas health de processo. Recapture também overlays e caches
vivos na fronteira em que serão consumidos: ausência antes de `activate` ou
`acceptance` não prova ausência no `finalize`, e uma fixture sem essa evolução
temporal não comprova a composição produtiva. Em incidente, confronte primeiro as
intervenções internas registradas antes de atribuir causalidade externa. Consolide
autorizações quando os hashes já existirem e nunca repita efeito irreversível.
O percurso é obrigatório e ordenado: precedente equivalente → negativas históricas
nominais → perfil atual → consumidores reais → lacuna comprovada → prova composta.
Uma negativa histórica conhecida não pode ser reapresentada como descoberta, e
`FAILED` nunca é etapa normal necessária quando uma rota preventiva V2 existe.

Distinga sempre `integrado`, `instalado`, `selecionado/ativo`, `aceito` e
`validado funcionalmente`. Fechamento operacional e quitação de retenção são
autoridades independentes: produção pode estar terminal e saudável enquanto uma
dívida administrativa de builder permanece aberta. Quando a closure complementar
existir, consulte seus receipts e lifecycles terminais; não reabra a dívida apenas
porque o journal produtivo histórico conserva o estado anterior.

## Protocolo universal antes de propor mudança

Responda com fontes verificáveis:

1. Qual é a branch canônica vigente?
2. Qual é o HEAD integrado observado?
3. Qual release está realmente instalada e selecionada em produção?
4. Quais componentes, dados e retornos estão protegidos?
5. Quais princípios e invariantes são vinculantes?
6. Qual objetivo e quais efeitos o Owner autorizou?
7. Quais provas, homologações e artefatos continuam válidos?
8. Quais etapas estão concluídas e não podem ser repetidas?
9. Quais pendências permanecem reais e dentro do escopo?
10. Qual é a menor próxima ação suficiente?

Se o estado físico necessário não estiver acessível, declare a limitação e peça ao
executor somente o readback indispensável. Não peça ao Owner uma nova narrativa do
histórico e não reinicie auditoria geral por troca de sessão.

## Continuidade e encerramento

Ao terminar uma frente, atualize as autoridades existentes — principalmente
`CURRENT_STATE` e `DOCUMENTATION_INDEX` — com objetivo, estado terminal,
identidades Git/release, autorizações consumidas ou pendentes, evidências/hashes,
preservações e menor próxima ação. Não crie um handoff completo novo se uma fonte
canônica existente comportar o delta.

Integrações seguem `docs/saas/GIT_INTEGRATION_GOVERNANCE_2026-11-30.md`: PR,
quatro checks obrigatórios, revisão arquitetural independente, decisão do Owner,
merge commit e assinatura verificável. Nunca desabilite proteção ou assinatura
para contornar agente bloqueado; desbloqueie a chave pelo mecanismo seguro.

A prova de que este protocolo permite assunção sem memória de conversa está em
`docs/saas/PROJECT_ASSUMPTION_CONTINUITY_2026-11-30.md`.
