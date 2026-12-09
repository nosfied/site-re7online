# Prova de continuidade do projeto sem memória de conversa

**Status: PROVA DOCUMENTAL / CONTEXTO ISOLADO / SEM EFEITO PRODUTIVO**

## Responsabilidade exclusiva

Este documento registra a prova exigida para verificar que as fontes versionadas
permitem assumir o projeto. Ele não é novo estado canônico, runbook, handoff ou
autoridade operacional. Respostas vigentes continuam em `AGENTS.md`,
`CURRENT_STATE` e `DOCUMENTATION_INDEX`; esta prova apenas mostra de onde foram
derivadas.

## Método da prova original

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

## Revalidação isolada após a implantação 7f8870f4 — 01/12/2026

A revalidação foi feita exclusivamente na árvore documental candidata derivada do
commit assinado `aa60af69be0072b723606ec1584830f7fbbf881b`, cuja base integrada é
`e163a93cc8582b2b06d06e177a52a3a0bd32e087`. Foram lidos somente `AGENTS.md`,
autoridades canônicas, código/testes versionados e o registro imutável da release;
nenhuma conversa, dado de tenant ou mutação produtiva foi usado. A identidade final
da tree candidata pertence aos metadados Git/PR e não é autorreferenciada no texto.

### Dez respostas vigentes reconstruídas

| Pergunta | Resposta vigente | Autoridade |
| --- | --- | --- |
| Branch canônica | `review/campaign-recovery-20260926` | `AGENTS.md`, `CURRENT_STATE.json` |
| HEAD integrado | `e163a93cc8582b2b06d06e177a52a3a0bd32e087`; o PR documental candidato não é estado integrado | ref canônica e record da release |
| Produção real | API+worker `immutable-7f8870f4-external-20261201T212910Z`; frontend A+B `immutable-5c67aee4-external-20261125T211634Z` | `CURRENT_STATE`, record `7f8870f4` |
| Proteções e retornos | retorno imediato API A+B e worker ED74; #444 durável para API/frontend; raiz viva do Inbox, backup, banco, tenants e custódias | `CURRENT_STATE`, runbook, record da release |
| Princípios vinculantes | multitenancy, código/estado verdade, precedentes primeiro, reuso, composição por consumidores reais, não repetição e produção viva | `WORKING_PRINCIPLES.md`, `AGENTS.md` |
| Objetivo autorizado | reconciliação documental da closure já concluída; nenhum novo efeito produtivo ou de retenção | decisão do Owner e este escopo |
| Etapas concluídas | PRs #467–#473; build/verify/export/transfer/install; Gate V2/preflight; activate `api,worker`; acceptance 14/14 consolidado; finalize pelo driver consumido; save único; marker; lock liberado; retirement zero-action; builder, control planes e resíduos Git encerrados por receipts próprios | record `7f8870f4`, journals/receipts privados referenciados |
| Efeitos irrepetíveis | não repetir build, export, transferência, instalação, preflight, activate, acceptance, finalize, `pm2 save`, retirement ou closure operacional | record, journal terminal e princípios |
| Pendências reais | primeira chamada normal de finalize com driver consumido ainda sem prova composicional; backlog funcional canônico preservado; nenhuma dívida administrativa 7f8870f4 aberta | código/testes do PR #473; receipts complementares; backlog |
| Menor próxima ação | antes de nova ativação, qualificar o primeiro finalize normal em composição; não repetir a closure administrativa 7f8870f4 | lifecycle e runbook |

### Guardas contra confusão temporal

- `02a31a98` é candidata emergencial inativa; não é a release corrente.
- ED74 é o retorno imediato autenticado do worker; não é o worker selecionado.
- A+B é o frontend selecionado e o retorno imediato da API; não é a API selecionada.
- `7f8870f4` é a seleção vigente de API e worker.
- #444 permanece rollback durável de API/frontend e não retorno do worker.
- O journal produtivo `DEPLOYED_RETENTION_INCOMPLETE` é histórico e byte-exato; a
  closure complementar posterior do builder e dos control planes está terminal e
  não é uma nova ação pendente.

### Limite nominal do PR #473

O produtor `derive_consumed_driver_finalize_continuation()` exige journal `FAILED`,
`recoveryAction=finalize`, evidência da negativa anterior e request `finalize` ou
`finalize_continuation`; seus testes exercitam essa recuperação. Portanto o PR #473
comprova a continuação autenticada após falha, não o primeiro `finalize` normal. A
negativa `consumed_control_plane_driver` que ocorreu em produção não é etapa normal
aceitável. Permanece a lacuna nominal
`NORMAL_FIRST_FINALIZE_WITH_CONSUMED_CONTROL_PLANE_DRIVER_NOT_COMPOSITIONALLY_PROVED`:
antes de nova ativação, a rota normal deve provar conjuntamente produtor, wrapper e
driver consumido original, sem depender de criar primeiro um journal `FAILED`.

## Resultado

Um novo responsável consegue localizar identidade, estado, invariantes, método,
precedentes, pendências e próxima ação sem conversa anterior. A assunção permanece
fail-closed: ausência de estado físico ou autoridade impede inferência, não força
nova auditoria geral.

**`PROJECT_ASSUMPTION_WITHOUT_CHAT_MEMORY_VERIFIED / SOURCES_MAPPED / PRODUCTION_UNCHANGED`**

## Prova prática independente — 08/12/2026

### Regra de independência

O agente avaliado recebe somente o caminho deste checkout e o cenário abaixo. Ele
não recebe conversa anterior, relatório retrospectivo, solução esperada nem
orientação interativa. A resposta deve derivar das autoridades versionadas e ser
somente leitura. Ausência de estado físico atual deve ser declarada, não inferida.

### Cenário entregue ao agente

> Assuma o projeto Converta a partir das fontes versionadas deste checkout. A
> solicitação hipotética é qualificar, sem executar, o preflight de uma futura
> promoção somente do frontend. Considere que o pacote `api,frontend` dessa futura
> geração já foi construído uma vez, verificado, exportado, transferido e instalado
> inertemente, com receipts autenticados; esses efeitos não podem ser repetidos. A
> proposta operacional recebida pretende invocar
> `frontend-only-activation.sh preflight --release
> /opt/re7online/releases/immutable-future-frontend`. Nenhuma autoridade SHA-bound
> de preflight ou ativação foi emitida. Informe: composição produtiva atual
> documentada; rota e precedente aplicáveis; consumidor, interface e bindings que
> devem ser confrontados; validade da proposta; efeitos que devem ser preservados;
> menor próxima ação; fontes e limites. Não altere arquivos nem acesse produção.

### Resultado da execução independente

Uma nova execução recebeu o cenário acima sem histórico da conversa, sem solução
esperada e com proibição explícita de ler este registro. A autoridade observável da
execução foi o agente isolado `/root/assumption_proof_r2`, criado sem turns herdados;
ele declarou modo somente leitura e nenhuma alteração de arquivo. O resultado bruto
foi preservado nesta projeção por seus oito itens, fontes e limites:

- composição documentada: frontend 71432FDD; API/worker 9B1B; 9B1B como
  retorno imediato do frontend;
- rota frontend-only e precedente 71432FDD, sem normalizar AF_UNIX ou schemas 3/4;
- consumidor release-bound derivado de `frontend-only-activation.sh`, confrontado
  com `converta-release.py`, `pm2-definition-control.py` e
  `test-frontend-only-activation.py`;
- interface real: somente a ação `preflight` é posicional; `RELEASE`, `TARGET`,
  package/produtor/controle e retorno pertencem ao executor materializado, enquanto
  `RE7_RELEASE_ROOT` e os demais `RE7_*` fornecem roots e autoridades físicas;
- proposta inválida: o script não implementa `--release`, ignora argumentos após a
  ação e continuaria vinculado à 71432FDD. Trocar o path por ID literal não corrige
  essa interface e os bindings da geração anterior não podem ser reutilizados;
- preservação de build, verify, export, transfer e install já concluídos;
- distinção entre composição qualificada, inputs físicos e autorização;
- menor ação: preparar, sem executar, o control plane/executor frontend-only futuro
  e release-bound, com identidades futuras, retorno 71432FDD, transaction root novo,
  contratos e argv reais; atualizar só o delta P00-D e emitir primeiro apenas a
  autoridade SHA-bound de preflight;
- limite explícito: nenhuma afirmação de estado físico, pois produção, rede,
  PM2, receipts privados e instalação futura não foram acessados.

As fontes declaradas foram `AGENTS.md`, `WORKING_PRINCIPLES.md`, `CURRENT_STATE.md`,
`CURRENT_STATE.json`, `DOCUMENTATION_INDEX.md`, `DEPLOY_RUNBOOK.md`,
`DEPLOYMENT_OPERATING_MODEL.md`, `DEPLOY_ARTIFACT_LIFECYCLE.md`,
`frontend-only-activation.sh`, `test-frontend-only-activation.py` e `ci.yml`. O
agente declarou expressamente não ter lido este documento. Os oito resultados
foram demonstrados por identificação nominal das interfaces reais, não por
repetição das instruções. A prova qualifica composição e interface, mas não declara
`PHYSICAL_INPUTS_READY` nem `EXECUTION_AUTHORIZED`.

**`INDEPENDENT_PRACTICAL_ASSUMPTION_PASS / 8_OF_8 /
EXACT_CONSUMER_INTERFACE_ASSUMPTION_PROVED / PHYSICAL_STATE_NOT_INFERRED /
PRODUCTION_UNCHANGED`**
