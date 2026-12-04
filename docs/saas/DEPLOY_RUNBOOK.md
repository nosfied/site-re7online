# Runbook canônico de deploy

Este documento permanece limitado a 340 linhas pelo validador obrigatório do job
`Repository contracts`; mudanças que excedam o teto devem extrair detalhes para a
documentação operacional especializada, não ampliar silenciosamente o limite.
Esta é a única instrução executável vigente para releases normais do Converta e aplica
os [princípios fundamentais](WORKING_PRINCIPLES.md). Arquitetura e razões dos gates
ficam no [modelo operacional](DEPLOYMENT_OPERATING_MODEL.md).

As fases preservam a nomenclatura de estado `preflight`, `activate`, `finalize`,
`rollback` e `status`; seus resultados nominais são `PREFLIGHT PASS`,
`AWAITING_ACCEPTANCE`, `DEPLOYED`, `DENIED_BEFORE_MUTATION` e `ROLLED_BACK`.

## Pré-requisitos

- target e control plane aprovados em CI;
- release imutável dos componentes selecionados, selada por `scripts/converta-release.py`;
- build único no builder externo descartável é o caminho normal comprovado; build isolado na VPS é fallback excepcional, com decisão, orçamento e autorização próprios, nunca instrução concorrente;
- antes de `open`, no ambiente real que chamará o produtor, autenticar `PATH`, `command -v node/npm`, Node `v20.20.0`, npm `10.8.2` e a mesma resolução em subprocessos. Depois do export, exigir a [qualificação entre hosts](backlog/DEPLOY_PREPARATION_PREFLIGHT_CONVERGENCE_2026-10-29.md#build-externo-e-qualificação-entre-hosts); instalação inerte não autoriza ativação;
- pacote, manifesto, índice, BUILD_ID e entrypoint integralmente verificados;
- release extraída em destino novo sob `/opt/re7online/releases`;
- configuração privada e retorno autenticados, dump anterior e symlinks capturados;
- PM2 6.0.14, lock global livre e autorização da janela; allowlists de ambiente são limites superiores, portanto os requests reproduzem o conjunto efetivo sem preencher opcionais ausentes. Toda atualização preserva o estado operacional do Inbox: `INBOX_READ_STATE_ROOT` externo e idêntico, candidata/rollback compatíveis, leitura/não leitura, `lastReadAt`, `manuallyUnread`, dot, `shared`/`assigned`, atribuições/destinos, anonimização, RBAC e tenants; o gate nominal também precede rollback e o acceptance schema 2 reabre as 14 evidências do perfil `config/inbox-operational-continuity-acceptance.v1.json`, fixado por SHA. Cada resultado automatizado referencia relatório físico, SHA, produtor, SHA do produtor, argv, exit code, target e tree, e o marcador PASS precisa existir nos bytes autenticados; evidência HUMAN referencia a manifestação canônica efetivamente emitida pelo Owner. Runtime schema 6 ou binding durável exige V2 até closure; JSON semanticamente plausível, perfil ampliado, outra release/target ou inferência humana nega. A regressão do dot usa a página real em Chrome/CDP com fonte discriminante; API simulada não é backend real, e troca/rollback são prova composta entre navegador, testes reais de backend/persistência e driver integrado, nunca a troca de uma variável de fixture. Não repetir CB-only, importar 41D/CB3721D4, zerar marcações ou restaurar fotografia antiga. Worker fora do impacto somente quando a matriz o excluir, ou binding candidato/retorno autenticado nos perfis fechados `worker` e `api,frontend,worker`;
- migration/SQL classificados antes da janela; para nova raiz persistente, a extensão de backup precisa ter sido exercida pelo usuário e entrypoint reais do cron, pois instalação não substitui snapshot, checksums, retenção protegida e restore isolado.
- contrato privado de capacidade revisado conforme [ciclo de vida dos artefatos](DEPLOY_ARTIFACT_LIFECYCLE.md), incluindo pico temporário e reserva operacional.
- recuperação extraordinária segue a [política canônica](CAPACITY_RECOVERY_POLICY.md), `scripts/capacity-recovery.py` e o supervisor durável `scripts/capacity-recovery-supervisor.py`; archives são lidos em streaming, `TarFile.members` é liberado por membro e duplicidades usam registro binário privado com cache/disco limitados; `audit`, `prepare` e `execute` exigem orçamento explícito e escopo cgroup v2 autenticado para memória agregada e prazo, sem fallback por RSS. `prepare` reutiliza o plano PASS pelo SHA e continua sem efeitos; `execute` mantém locks/journal, autorização e efeitos próprios. Fechamento sem prova de escopo vazio e launcher encerrado resulta em `RECOVERY_PENDING`, nunca em repetição. Depois de possível efeito, o supervisor somente autentica journal/receipt existentes: não infere zero efeitos pelo exit code, não publica receipt e não repete comandos. Cada fase preserva telemetria limitada e o ensaio local não autoriza operação produtiva.
- após término por sinal, não presumir que o contexto Python retirou o registro de nomes: preservar terminal/telemetria, confirmar o filho encerrado e inventariar qualquer `.capacity-name-registry-*` somente por caminho e identidade literais. Não executar limpeza ampla ou automática da custódia.

Nunca construir no runtime ativo, reconstruir durante ativação, importar ambiente do
shell, derivar definição executável de introspecção, usar `--update-env`, executar
`pm2 flush` ou repetir automaticamente uma tentativa negada. Merge administrativo,
commit efetivo, árvore funcional e control plane são identidades distintas; registrar
os quatro. O control plane não vira target.
Antes de consumir uma tentativa, o health público `https://converta.re7online.com/agent-api/health` deve responder HTTP 200, JSON, `ok=true` e `db="ok"`; host administrativo ou `/health` do frontend não comprova a API.

## Preparação e retomada sem reiniciar a geração

A paridade estrutural admissão→retirement foi integrada pelo #419; o [P00-D](backlog/DEPLOY_PREPARATION_PREFLIGHT_CONVERGENCE_2026-10-29.md) preserva o histórico e as três provas futuras, sem autorizar nova infraestrutura.

| Fronteira | Prova antes da próxima fase | Retomada |
| --- | --- | --- |
| Admissão → materialização | schema completo aceito pelo consumidor; hashes/modos/identidades | corrigir origem; publicar destino novo |
| Produtor → instalação | mesmo pacote, índice, manifesto e target | reutilizar pacote; sem segundo build |
| Fotografia → retenção prepare | contrato/lifecycle, raízes e observações current/PM2/dump/grafo válidas | nova custódia apenas do estado volátil |
| Plano PASS → capacity prepare | artefato estável e inspeção fresca completa e segura | reabrir plano original; contadores são evidência |
| Intenção → execute | autorização delimitada e recaptura sob locks | preservar parciais; continuar só remanescentes |
| Ativação → fechamento | health/identidade/aceite, um save e retenção | retomar journal sem repetir efeitos |

Sequência única: `qualification → admission → open → build → verify → export → transfer → install → preflight → activate → acceptance → finalize → retirement → closure`. Em cada fase, o executor versionado reabre inputs/hashes e precondições, executa apenas o efeito da fase, publica journal/receipt exclusivo, para no predicado nominal e retoma pelo journal. Antes de preflight, renderize o argv: `--release` é o ID literal, nunca caminho/basename; negativa pré-journal exige ausência autenticada de transaction root/journal/lock e nova autorização, não retry. Build, upload, activate, `pm2 save` e retirement são não repetíveis; autorização administrativa, ativação, aceite/finalize e retirada são gates separados. Sucesso terminal exige health/identidades, receipt, raiz/worktree ausentes, custódia preservada e locks livres. Antes de autorizar `activate`, confronte as interfaces reais de acceptance, finalize request/materializer, cache runtime, wrapper/driver, `deploy.lock`, save, marker, retirement VPS, closure do builder e disposição dos control planes. Antes do consume administrativo, compare a árvore física inteira com Git — bytes, modos, owner/group, paths, symlinks e `physicalTreeSha256`; `git status` limpo não basta. Enumere e autorize nominalmente todas as normalizações, sem `chmod` genérico; `resolve-failed-consume` recupera somente negativa pré-efeito real e não é fluxo normal. Para Next.js, qualifique a política de cache e inventário/readback sem apagá-lo. Se houver control plane sucessor, não exija checkout antes de o código existir; exija que a rota canônica de staging Git imutável, autenticação e sucessão esteja qualificada antes da ativação. Nenhuma fase posterior pode depender de basename, modo, schema ou arquivo cuja disponibilização legítima seja desconhecida.
`observations.pm2` exige exatamente `path`, `sha256` e `fingerprintSha256`. O SHA autentica o executável; o fingerprint vem de jlist pela projeção `_pm2_fingerprint()` do consumidor, nunca do hash do binário/dump/JSON bruto. Recapturar também current/dump/grafo e preservar a fotografia negada. Antes de retenção prepare, a admissão e o retirement aplicam o validador estrutural compartilhado; o retirement conserva a recaptura física integral. Fixtures sem blocos obrigatórios não qualificam a fronteira.

Negativa de schema exige correção e regressão; fotografia vencida exige leitura dirigida; mudança real exige requalificação; capacidade exige separar orçamento/reserva de meta adicional; efeito parcial exige journal/receipt. `FAILED` preserva output/evidências/review; sucessora usa ID, raiz, custódia e output novos e protege a predecessora. Sanitização exige lifecycle e autorização. Retry cego, edição de prova e repetição de efeitos são proibidos. Uma transação `ROLLED_BACK` é terminal e não pode ser reaberta. A candidata instalada exige transação independente, fotografia/preflight novos e autorização própria. Se a tentativa anterior deixou destinos parciais, a sucessão administrativa canônica preserva Gate V5, autoridade compilada, candidata/rollback/raiz/anonimização e receipts históricos; reabre journal `ROLLED_BACK/RECOVERED`, exige aggregate anterior ausente, nova operação, V2/V3 correspondentes, transaction root idêntico ao root efetivo do driver, mesmos destinos/tenants, fontes estritamente reduzidas e novos caminhos de snapshot/seal/aggregate. No incidente A+B já encerrado, a autoridade sucessora aprovada exigiu que cada fonte pertencente a cada destino fosse exclusivamente da CB3721D4 (`CB_ONLY`); essa política pertence àquela recuperação e não é regra universal para futuras implantações, que devem autenticar sua própria fonte vigente. O reconciliador aplica CAS aos destinos existentes; a dependência declarada só se resolve pelo aggregate verificado para acceptance/finalize/retirement/closure; reuso da fotografia anterior, ampliação de escopo ou drift de artefatos nega antes do journal sucessor. Os hashes de destino do aggregate permanecem obrigatórios até activation; depois de `CANDIDATE_API_HEALTHY / COMMITTED`, acceptance/finalize/retirement autenticam a transação e a estrutura física/semântica viva, permitindo somente a evolução atômica do conteúdo e do inode sem reescrever receipts históricos. Antes da janela 3/3, a CI deve atravessar num único ensaio o driver real e PM2 6.0.14, incluindo `delete → start`, logs efetivos, falha, rollback inverso e retomada sem duplicar efeitos; provas separadas e `FakeHost` não satisfazem sozinhos esse gate.

## Build once
Sequência vigente: contratos/custódia → toolchain no processo/subprocesso → `open` → worktree detached → validação física `canonicalRoots` → um `build` → `verify` do mesmo pacote → destino `exported` privado `0700` → um `export`. `fa10f4f5` tem receipt `012103fd…a6bb`; `ed74c483` 3/3 tem `c7e97d09…6cbb`; a primeira geração produtiva durável `41d70b53` tem export receipt `a88154a5…e61`, package `7ab39382…99a` e closure `d81cbd04…0294`; a sucessora `cb3721d4` tem export receipt `2a3e6f4d…7ff25`, package `c55bf898…02a68` e closure `a41ff8aa…b7c4`. `open` não materializa o checkout: a worktree detached deve existir e estar autenticada antes de `validate_build_paths()` e do build. Receipt de export não autoriza upload; closure do builder não reclassifica retenção VPS. Antes de materializar controles privados, validar conjuntamente caminho/basename fechados, arquivo regular sem symlink, owner/grupo, modo e SHA. A 41D negou controles `0664` diante do contrato `0600`: corrigir apenas com autorização e readback, nunca relaxar o consumidor. Cache Next.js runtime exige manifesto de reconciliação e ordinal sucessor; o contrato V2 `NEXT_IMAGE_CACHE_V1` autentica o inventário por release sem perfil fixo. Para 3/3, a rota normal sem cache e a V2 com cache são qualificadas antes da ativação; V3 só sucede journal `FAILED` com predicado/evidências, acceptance, lock, consumed execution/driver original e checkout sucessor autenticados, recaptura do inventário vivo e outputs ordinais exclusivos. `runtime_manifest_sha256_mismatch` exige associar o helper à instância que possui a transação, nunca relaxar o SHA. Não apagar cache, reutilizar request negado nem repetir `pm2 save`.

### Gate de dívida e encerramento da geração

Antes da saída, o produtor exige o orçamento contratual completo mais margem igual
a `failureEvidenceBytes`, além de lifecycles terminais e reviews sem dívida. O P00
histórico permanece evidência, mas não dispensa esse gate, inodes ou checkpoints e
não autoriza build/ativação. Candidata pendente, dívida ou review v1 `PRESERVE`
continuam bloqueando.

Antes mesmo do lock de build, a política versionada autenticada deve provar
`--repo` dentro de `build-worktrees`, `--output` estritamente dentro de
`build-output` e `--installed-releases-root` idêntico a `releases`. Não ajustar as
raízes pelo comando operacional; divergência, caminho externo ou symlink nega antes
de criar output ou iniciar npm.

Esse gate pré-build autentica integralmente o hash, schema e conteúdo da política,
mas exige existência física somente das três raízes que participam do build:
`build-worktrees`, `build-output` e `releases`. Raízes opcionais não são criadas
para satisfazer a política. Em particular, a ausência de `/opt/re7online/staging`
é válida enquanto não houver `DERIVED_STAGING` pendente capaz de originar comando.
Um staging já `SANITIZED` e comprovadamente removido pelo produtor também não
reativa essa exigência histórica.

O build publica `generation-artifacts.private.json`; antes de `generation-retirement.py prepare`, `deploy-preparation-admission.py` autentica pedido/provas privados, inclusive `installation-route-qualified`, agrega negativas e só materializa atomicamente `0700`/`0600` com `copied=true`; execute com `-B`/`PYTHONDONTWRITEBYTECODE=1`, instale inertemente apenas por `converta-release.py install` (recuperação somente por manifesto privado vinculado), permita reuso byte-exato e negue extração manual, ausência, lock, symlink, owner/mode/hash ou prova divergente. No adapter versionado de preparação volumosa, admissão schema 2 copia a árvore executável pinada e o contrato `preparationArtifacts`; a criação API/frontend deve passar por `deploy-preparation-admission.py --run-preparation`, que autentica report, contrato, input e o produtor copiado, abre-o com `O_NOFOLLOW` e carrega os bytes conferidos no próprio callsite. O CLI do produtor deve negar API/frontend mesmo com FD/pipe fornecidos pelo chamador; sem a invocação interna da admissão, negar antes de criar a geração. Custo previsto não zero é vinculado à operação, o lifecycle `OPEN` precede o primeiro `copy`/`tar` e extrapolação vira `RETENTION_DEBT`. Equivalente aberto bloqueia o mesmo scope; reservas são somadas somente na `reservationRoot` autenticada/serializada, não globalmente. `generation-retirement.py review-preparation` registra `SANITIZED` apenas com caminhos ausentes ou dívida, sem limpar. Escritores históricos ou manuais fora dessa rota não são cobertos implicitamente e continuam proibidos como produtores canônicos. Para novos worktrees de `deploy-control`, consulte o [lifecycle especializado](DEPLOY_ARTIFACT_LIFECYCLE.md): `materialize` cria a árvore com lifecycle aberto e `consume` copia somente controles rastreados/pinados para custódia privada, nega alterações rastreadas, não rastreadas ou ignoradas, emite receipts, executa `git worktree remove` sem força e fecha `SANITIZED`; no schema 2, cópias privadas enumeradas só podem ser retiradas após equivalência byte-exata com a autoridade rastreada, `ATTEMPT` durável e receipt individual, e a ausência sem `ATTEMPT` é negada. Drift ou falha com árvore presente registra `RETENTION_DEBT` antes de nova alocação equivalente. Isso não reclassifica o estoque histórico nem altera o fechamento comprovado das releases. Gerações novas em builder descartável usam `scripts/disposable-builder-lifecycle.py` conforme o lifecycle detalhado: contrato/custódia externos precedem a alocação, a política versionada de raiz durável é autenticada antes de `open`, cache e temporários são exclusivos, a autoridade é exportada antes de `prepare → AUTHORIZE_ONCE → execute`, e o terminal exige `SANITIZED/CLOSURE_RECORDED`, raiz e registro Git ausentes; o supervisor não instala, ativa, salva PM2 nem retira releases.
Enquanto a autoridade exportada de uma geração descartável bem-sucedida não tiver receipt terminal, o handoff schema 3 autentica contrato, lifecycle e export receipt, publica somente `PENDING_RETENTION_DEBT` e produz intenção da VPS com zero comandos; nunca converte `EXPORTED/AUTHORITY_EXPORTED` em `SANITIZED`. No perfil fechado `fa10f4f5`, `prepare` e `execute` exigem a prova privada do instalador e observações privilegiadas distintas sob os dois locks; execute `sudo -v` antes da janela para a chamada exata não interativa, sem ampliar o sudoers histórico. Antes de `open`, autentique separadamente os contratos dos consumidores: `disposable-builder-lifecycle.py` recebe `disposable-builder-root-policy.v1.json`; o produtor recebe `deploy-artifact-roots.private.json` com `canonicalRoots`. O contrato da geração deve estar em bytes JSON canônicos e a cadeia preparação → lifecycle → produtor deve ser validada antes de consumir o build. Contrato novo não canônico nega antes de locks e alocação. Excepcionalmente, uma geração histórica já `EXPORTED/AUTHORITY_EXPORTED` com `outcome=FAILED` pode materializar a continuidade V1 pelo próprio lifecycle: ela preserva os bytes originais e vincula projeção canônica, lifecycle, export receipt e identidades físicas. A continuidade exige o helper sucessor autenticado, não substitui automaticamente autoridade e não modifica sudoers. Retomada de retirada após negativa privilegiada pré-efeito exige sucessão explícita entre executor exportado e sucessor, preserva o argv histórico e consome a nova `AUTHORIZE_ONCE` sob locks antes do observador; nova negativa conserva consumption/attempt receipts e impede reuso mesmo com lifecycle SHA idêntico. Para `resolve-failed-consume`, a tentativa durável antecede `chmod` e reconcilia somente modo normalizado → worktree ausente → receipt → closure.
Depois da verificação do pacote, execute `scripts/generation-retirement.py prepare` com o contrato, lifecycle e fotografia operacional autenticados. A intenção resultante e seu
hash integram a autorização de ativação; o executor frontend-only autentica ambos
antes de selecionar o symlink. A preparação contém somente metadados, comandos e
hashes, nunca cópia de runtime; `RELEASE_RUNTIME` só entra quando já estiver `RETIREMENT_READY` fora de todos os grafos protegidos.

Exceção única e fechada: `immutable-123ba7bd-vps-20261026T200100Z` foi produzida
antes desse contrato e está classificada como `LEGACY_PRE_CONTRACT`; ela nunca
teve review v1 `PRESERVE`. Autentique por SHA externo o descriptor versionado
`config/legacy-generation-123ba7bd.json` e execute uma única vez
`generation-retirement.py bootstrap-legacy`. O comando observa somente output e
worktree declarados, materializa contrato/review/recibo sem autorização e termina
em `LEGACY_CONTRACT_MATERIALIZED`. Só uma etapa posterior executa `prepare`.
Antes de consumir uma tentativa, contrato, lifecycle e review devem ter o mesmo pai
canônico `<generation-output>`; cópias privadas servem somente como evidência.
Bootstrap, prepare e execute usam a review canônica; arquivos idênticos já publicados
são reutilizados, enquanto o recibo privado é sempre a última publicação.
Não aplicar o bootstrap a outra geração; builds atuais já publicam contrato desde
`BUILDING`.

Há uma segunda exceção, também fechada e não generalizável:
`immutable-a959129e-vps-20261026T023100Z` possui lifecycle e review v1
`PRESERVE`, mas não possui contrato. Seu estado de origem é
`LEGACY_V1_PRESERVE_NO_CONTRACT`. Somente o descriptor autenticado
`config/legacy-generation-a959129e-v1-preserve.json` pode ser usado com
`bootstrap-legacy-a959-v1-preserve`. Esse bootstrap autentica lifecycle, review,
pacote, manifest, index, marker e a release instalada ativa. Os três derivados da
`a959` já foram retirados pelos ordinais `1`, `4` e `5` do lote autenticado
`10/10`; por isso, o bootstrap exige também o receipt e o journal exatos desse
lote, valida literalmente `ATTEMPT(PENDING)` →
`RESULT(COMMAND_EXITED_ZERO, exitCode=0)` → `VERIFIED(result=PASS)`
para todos os dez ordinais e confirma que os três caminhos não reapareceram. Só
então publica o contrato com esses derivados em `SANITIZED` e o recibo privado,
sem inventário global ou recriação de caminho. A review v1 permanece
byte-exatamente preservada. Depois, o `prepare` canônico deve receber
`--legacy-review-sha256`: ele gera zero comandos, migra a review para v2
`SANITIZED` e libera o gate global sem `execute`. A release instalada ativa é
`RELEASE_RUNTIME/ACTIVE_DEPENDENCY` e nunca integra comando destrutivo. O
bootstrap da `123ba` não serve para a `a959`, nem o da `a959` serve para qualquer
terceira geração.

O procedimento legado de `d436/f160` com descriptors fechados e ordinais `2/6/7` (rollback) e `3/8/9` (ativa) foi concluído em 27/10/2026: dois prepares sem comandos, reviews v2 `SANITIZED` e um único gate global `PASS`. Não repetir os bootstraps nem tratá-los como etapa vigente do próximo build. Depois de reconciliação autenticada, novos prepares são montados somente por `scripts/generation-retirement-prepare-materialize.py`: o request fechado vincula o request original, grafo sucessor, projeção, receipt, política, contratos, lifecycles, fotografias e reviews. O materializador reutiliza hashing streaming e cópia/readback exclusivos, aceita somente lote fechado de uma ou duas gerações reconciliadas e exige igualdade exata entre gerações solicitadas, entradas e resultados do receipt. O schema 2 é uma exceção fechada: aceita exatamente as quatro releases literais do lote P00 `3630/d7/ec2/ef7`, vinculadas à prova `LEGACY_P00_INSTALLED_BATCH_QUALIFICATION`; não aceita quinta geração, omissão ou substituição. O schema 3 é outra fronteira fechada e independente: aceita somente o subconjunto qualificado dos cinco runtimes pré-contrato `af26-api`, `af26-front`, `879-api`, `b9-api` e `afbb-api`, exige que qualificados e protegidos particionem exatamente esse conjunto e vincula o request à prova `LEGACY_PRECONTRACT_BATCH_QUALIFICATION`. Assim, autoridade insuficiente protege apenas o candidato e seus descendentes documentais, sem autorizar sua inclusão nem bloquear os candidatos independentes comprovados. Para cada geração, o contrato e a intenção preservam o lifecycle autenticado como `EVIDENCE_PRESERVE/ACTIVE_DEPENDENCY/NEVER_AUTOMATIC` e contêm exatamente uma `RELEASE_RUNTIME`, o único artefato removível e o único comando. O materializador exige concordância semântica entre a prova, cada contrato/lifecycle/review e cada fotografia, preserva reviews anteriores e emite argv fechados para o `generation-retirement.py prepare` real, sem executá-lo ou autorizar retirada. Antes do manifesto final, o request original e todos os bindings são reabertos pelo SHA esperado. No perfil P00, a fotografia também vincula a lista de dependências em arquivo privado; `prepare` recaptura esse arquivo, `current`, PM2 vivo, dump salvo e grafo/retornos, e qualquer referência ou drift novo nega antes da intenção. A qualificação produtiva do lote moderno é `qualify-legacy-p00-installed-batch`; a dos cinco pré-contrato é `qualify-legacy-precontract-five`, vinculada ao inventário dirigido, ao grafo e às autoridades literais de linhagem. Ambas seguem pelo materializador e pelo `prepare`; `capacity-recovery.py audit` não admite `RELEASE_RUNTIME` e não integra esses percursos. Binding divergente, geração não reconciliada/qualificada, grafo operacional diferente, drift, custódia existente ou falha de preservação nega antes da substituição de review; comandos revisáveis alcançam apenas as releases enumeradas e symlinks externos `.data` são dependências preservadas, nunca comandos próprios.
Para cada geração, o materializador também reabre a closure `CANONICAL_RETIREMENT` autenticada pelo produtor da reconciliação e exige igualdade entre entry e result. O último triplo `intent`/`receipt`/`journal` é encaminhado pelos argumentos `--prior-*` já consumidos pelo executor; assim, derivados comprovadamente retirados permanecem efeitos reconciliados e não são reautenticados como caminhos presentes. Prova ausente, alterada, cruzada ou divergente nega antes da criação da custódia.
Em `f160`, somente o cache literal documentado é overlay efêmero; pacote/índice seguem estritos e sua retirada isolada é proibida. No primeiro cutover de read-state, o gate V3 sela a autorização administrativa, paths de saída, runner e rollback durável, sem exigir root externo da CB histórica; sob o journal/lock existentes, o driver quiesce somente a API antiga, prova ausência de referências às fontes e manda o runner materializar a fotografia final estritamente limitada antes de V2/aggregate. Activation exige readback `VERIFIED` e binding efetivo da candidata; ampliação de autoridade, writer remanescente, receipt divergente ou rollback release-local negam antes da promoção, e a retomada não repete selagem/aggregate verificados.
O contrato produzido por gerações atuais deve declarar byte-exatamente `privateDataOverlay` para reservar somente o caminho literal `api-runtime/.data` como `PRIVATE_DATA_NEVER_RETIRE/ACTIVE_DEPENDENCY` na release instalada. `privateDataPolicy` sozinho não habilita overlay. Pacote e índice continuam estritos; o driver autentica contrato/hash, confinamento, diretório físico, owner/group da release, modo sem escrita por grupo/outros e ausência de symlink antes da ativação. Na verificação do pacote ou release-root inerte, o overlay pode estar ausente; as duas observações devem concordar sobre a presença, e a identidade física só é comparada quando presente. A projeção estrutural exclui somente esse subtree: drift externo é `DENY`, conteúdo interno mutável é permitido e o overlay nunca origina comando isolado de retenção. O binding legado da `a959` permanece apenas para seu bootstrap histórico; não é copiado para gerações atuais. Não mover ou indexar `.data`; dados mutáveis futuros devem migrar para persistência externa à release. A retirada do pai também é proibida: `prepare` e `execute` reclassificam a release com descendente privado ou `.data` presente/ambíguo como `ACTIVE_DEPENDENCY`. Papéis históricos só são fechados pelo `reconcile-release-graph`, que autentica grafo anterior e a cadeia emitida (`review → receipt → intent/journal → contract/lifecycle`; nos legados, descriptor e validadores existentes) e publica, sem editar originais ou autorizar retirada, grafo sucessor, projeção schema 2 e receipt. O consumidor deriva novamente a projeção e nega omissões; seleção ativa e rollback imediato são autenticados separadamente por componente na ativação que efetivamente o selecionou. Em API-only, o rollback do frontend continua ligado à ativação anterior do frontend; em frontend-only, vale o equivalente para API. A seleção preservada da janela parcial e PM2/current não substituem essa prova. Produtores atualizam papéis por componente: API-only/frontend-only preservam o componente não selecionado, e rollback desconhecido não desaparece por omissão. Frontend-only legado usa o leitor fechado `FRONTEND_ONLY_V1`: executor, selection/activation intents, estado `AWAITING_ACCEPTANCE` hash-bound, aceite, receipt e estado terminal precisam concordar em release, target, build, transaction root, predecessor, destino, save e `DEPLOYED_SANITIZED`; ausência, cruzamento, ativação antiga ou predecessor divergente nega, sem reescrever originais ou criar journal substituto. O pacote de reconciliação é materializado somente por `scripts/release-graph-reconciliation-materialize.py` na sequência origem Git autenticada → cópia exclusiva `O_EXCL|O_NOFOLLOW` → consumidor copiado → descriptors `d436`/`f160` → readback → selagem; hashes de prompt/resumo não são autoridade, e SHA truncado/divergente, mudança da origem ou drift do request negam. `control-bindings.private.json`/`control-readback.private.json` autenticam apenas o índice imutável dos controles, não o request operacional: este depende de evidências/observações frescas, deriva seus bindings dos próprios bytes e é reaberto e selado por último em custódia sucessora, sem reescrever/reapresentar custódias terminais. Superfícies persistentes seguem os gates de qualification, preflight, acceptance e retirement em [`DURABLE_RUNTIME_PERSISTENCE_2026-11-21.md`](DURABLE_RUNTIME_PERSISTENCE_2026-11-21.md); ausência de raiz externa/continuidade ou dependência não reconciliada é `DENY`, sem autorizar reconciliação produtiva.

A release `0fdec` foi produzida antes do campo explícito. Sua única continuação admitida exige manifesto privado autenticado, fechado à release/target, SHA do contrato original, intenção de retenção e transação já aberta, além da identidade física do overlay e do estado `FAILED/recoveryAction=finalize`, aceite existente e `saveCount=0`. O manifesto é aceito somente por `finalize`: não autoriza preflight, ativação, outra transação ou outra geração. A transação v4 de `36b94c6d` possui uma continuação igualmente fechada, exclusiva de `finalize`, para seis entradas de `.next/cache` criadas após a ativação. O manifesto privado autentica release, target, transação, índice, manifesto, intenção 3/3, aceite, lock e uma cópia byte-exata do journal `FAILED/saveCount=0`; o binding original do control plane permanece no journal, enquanto o HEAD sucessor e os bytes do driver corretivo são autenticados separadamente pelo mesmo manifesto. Antes do único `pm2 save`, o driver revalida todas as entradas indexadas e exige correspondência exata de caminho, tipo, modo, tamanho e SHA das seis entradas adicionais; ausência, drift, symlink ou qualquer sétima entrada negam. Cada request autorizado vincula um ordinal e três destinos exclusivos, preservando os outputs de todas as tentativas. Em retomada após interrupção, o dump durável é reconhecido antes de incrementar `saveCount`, impedindo um segundo save. Esta exceção não autoriza outra release, transação, inventário ou efeito de retenção.
No fluxo fixed-current, o `preflight` aceita somente `--components api`, `--components api,frontend`, `--components worker` ou `--components api,frontend,worker` e exige `--generation-retirement-*` e manifesto privado do runtime. Os dois perfis sem worker preservam schema 1 e comportamento. Os perfis com worker usam schema 2 e o mesmo payload integral 3/3 com `worker-runtime` e bindings PM2 candidata/rollback, materializados e autenticados por `pm2-definition-control.py validate-pair`; `--components worker` seleciona exclusivamente o worker e reautentica API/frontend A+B sem reiniciá-los ou trocar seus symlinks.
O allowlist do worker contém exatamente os 17 nomes funcionais autenticados (`APP_AUTH_SECRET`, `CHANNEL_ACCOUNT_SECRET_KEY`, `DATABASE_URL`, `NODE_ENV`, `SMTP_FROM`, `SMTP_HOST`, `SMTP_PASS`, `SMTP_PORT`, `SMTP_USER`, `WEB_PUSH_SUBJECT`, `WEB_PUSH_VAPID_PRIVATE_KEY`, `WEB_PUSH_VAPID_PUBLIC_KEY`, `WEB_SESSION_MEDIA_ROOT`, `WHATSAPP_WEB_WORKER_CONTROL_HOST`, `WHATSAPP_WEB_WORKER_CONTROL_PORT`, `WHATSAPP_WEB_WORKER_CONTROL_TOKEN`, `WHATSAPP_WEB_WORKER_CONTROL_URL`). Valores nunca entram em documentação ou journal. `PWD`, `PM2_HOME`, `PATH`, argumentos e metadados `pm_*` não são ambiente funcional. Requests do worker devem conter o conjunto completo; subconjunto ou campo extra é negativa. No modo API-only, frontend e worker são dependências preservadas. Após aceite, `pm2 save`, dump validado,
marker `DEPLOYED` e health final, o próprio `finalize` executa uma única vez
`generation-retirement.py execute`. Sucesso encerra em `DEPLOYED_SANITIZED`. Na retirada autônoma pós-rollback terminal, `execute` cria o `deploy.lock` ausente por `O_CREAT|O_EXCL|O_NOFOLLOW`, `0600`, binding à intenção, `fsync` e `flock`; existente continua autenticado, ocupado nega e o arquivo criado permanece físico/livre após o recibo. Uma janela fixed-current posterior pode adotar o sentinel vazio ou um sentinel não vazio cuja retirada terminal seja comprovada pelo manifesto fechado `TERMINAL_GENERATION_RETIREMENT_SENTINEL_V1`. Esse manifesto vincula contrato, lifecycle, review `SANITIZED` e toda a closure canônica; o consumidor integrado executa `_canonical_retirement_closure()`, exige a release-pai ausente e exige que a intenção do último elo seja exatamente os 64 bytes hexadecimais gravados no sentinel. A interface é o par fechado `--retirement-sentinel-closure`/`--retirement-sentinel-closure-sha256`; ausência, binding parcial, closure cruzada, release presente ou prova divergente nega.

Nos dois casos, o driver exige arquivo regular do executor, `0600`, `nlink=1`, abre com `O_NOFOLLOW`, confirma device/inode pelo FD, adquire `flock` exclusivo não bloqueante e revalida identidade/conteúdo. Para sentinel terminal, toda a closure é autenticada ainda sob esse `flock`. No mesmo inode, o driver persiste no journal a transição `PENDING`, grava e sincroniza o binding nominal `CONVERTA_FIXED_CURRENT_V1`, revalida identidade e persiste `BOUND` antes de liberar o descritor. Enquanto a janela estiver vinculada, aquisições autônomas de `generation-retirement.py` e `capacity-recovery.py` negam esse binding; a transferência autenticada por FD ao finalizador continua admitida. Ocupação, substituição, conteúdo ou identidade divergente negam antes de efeitos operacionais. Interrupção depois de `PENDING` e antes da primeira escrita, entre o `fsync` do binding e `BOUND`, ou depois de restaurar/sincronizar o sentinel e antes de `ROLLED_BACK` deixa journal e lock recuperáveis. O `rollback` canônico de zero efeitos aceita os bytes originais somente após reautenticar os bindings de closure persistidos na transição, confirma inode e conteúdo sob `flock`, restaura idempotentemente o sentinel adotado — vazio ou vinculado à intenção terminal — no mesmo inode (ou remove somente um lock criado pela própria transição) e encerra em `ROLLED_BACK`. Conteúdo desconhecido continua negado. O fechamento normal continua autenticando `lockDigest` e removendo o nome pelo fluxo terminal existente, sem unlink genérico.
Falha de retirada não reverte o deploy aprovado: encerra em
`DEPLOYED_RETENTION_INCOMPLETE`, preserva parciais e bloqueia qualquer novo build
até reconciliação. Os cinco comandos públicos do driver permanecem inalterados.
Não usar retry, force, prune, glob ou caminhos alternativos.
Retomadas sucessivas encadeiam cumulativamente os hashes dos intents, receipts e
journals anteriores; cada nova autorização contém somente caminhos ainda pendentes.

Antes de autorizar activation, a qualification deve provar em composição — não apenas em suítes isoladas — os consumidores reais de build/verify/export, instalação, bindings, control plane consumido, preflight, activation, acceptance, produtor de finalize, wrapper, driver executado, save único, dump, marker, retirement e terminal. O confronto obrigatório é: precedente equivalente → negativas históricas → perfil atual → consumidores reais → lacuna comprovada → prova composta. Em continuação, `wrapperControlPlane` é autenticado separadamente de `controlCommit/controlTree` e executa o driver original custodiado; não reconstruir o driver nem criar autoridade artificial de cache. `7f8870f4` é o precedente `api,worker`, com frontend A+B, retornos A+B/ED74, #444, save único e zero-action; seu journal produtivo histórico segue `DEPLOYED_RETENTION_INCOMPLETE`, enquanto a closure complementar do builder/control planes/Git está terminal e não deve ser repetida. O PR #473 prova somente continuação após `FAILED/recoveryAction=finalize`; `consumed_control_plane_driver` não é passo normal. A rota normal qualificada deriva o caminho e SHA do driver exclusivamente da `consumedControlPlaneExecution`, autentica o wrapper/check-out sucessor em autoridade separada e executa fisicamente aquele driver já custodiado na primeira chamada; a CI prova save único, dump, marker, journal terminal, retirement zero-action, closure, lock ausente e replay negado. O precedente `fa10f4f5` já documentou a negativa pré-save `runtime_cache_reconciliation_binding`; para 3/3 com `consumedControlPlaneExecution`, criar cache legítimo depois de activation, recapturá-lo no materializador V2 e executar a cadeia física até closure. A recuperação V3 só é admissível após o consumidor real produzir `FAILED/saveCount=0`; nunca usar `FAILED` como etapa normal nem tratar uma fotografia anterior sem cache como autoridade futura.
Na preparação ou execução da retenção, qualquer `DERIVED_STAGING` ainda pendente
ativa a validação física sob demanda da raiz staging antes do lock e de qualquer
comando: diretório real, sem symlink, identidade e modo autorizados e ancestrais
seguros. Ausência ou identidade divergente é `DENY`. As raízes de evidência são
sempre autenticadas porque recebem intenção/recibo; a raiz persistente canônica
admite `deploy:deploy` em `0700` ou `0750`, nunca escrita por grupo/outros.

O fluxo frontend-only usa o mesmo executor release-bound nas fases `activate` e
`finalize`. Depois do aceite, `finalize` revalida o trio, executa um único `pm2 save`,
valida o dump, publica `DEPLOYED` e chama a retenção exatamente uma vez. Retomada usa
as evidências duráveis: não repete save, restart nem comando de retirada. O estado
terminal também é `DEPLOYED_SANITIZED` ou `DEPLOYED_RETENTION_INCOMPLETE`.

Para uma ativação frontend-only, a ordem canônica é obrigatória: produzir uma
única vez o artefato funcional; obter os hashes finais do pacote e o BUILD_ID;
materializar, em uma alteração separada de control plane, o executor
release-bound a partir do executor versionado homologado; revisar e integrar
esse control plane; preparar a transação exclusiva; e somente então solicitar a
autorização da janela. A ausência do executor da nova release antes do build não
é bloqueio, porque seus bindings dependem da identidade final do artefato. Não
antecipar bindings com valores estimados nem reutilizar um executor vinculado a
outra geração. O commit de control plane que materializa os quatro bindings
(`TARGET`, `RELEASE`, `EXPECTED_PACKAGE` e `RETURN_RELEASE`) é posterior ao
target funcional por desenho; isso não muda o target do runtime nem autoriza novo
build.

Quando o merge apenas integra um head já aprovado, a CI pode ser transferida ao
merge somente com prova Git de igualdade exata das árvores e zero arquivos
diferentes. Preservar SHA das duas árvores, head testado, merge e run da CI. Qualquer
diferença de árvore exige CI própria do target resultante; não criar commit vazio
apenas para fabricar execução. Para `worker-package-audit`, usar somente `scripts/capacity-recovery-worker-package-materialize.py` copiado, sem opção: par comprovado instalador `7b92d8b9…`/helper `a7f1a068…`, prova privada do instalador (sem ler o helper `root:root 0500`), `/usr/bin/node`, PM2 original por FD, fotografia final antes de seu SHA, request novo, readback de fotografia/request/manifesto e fingerprint pela projeção canônica do consumidor; caminho NVM, template anterior, helper presumido, fallback ao checkout ou binding divergente negam antes do supervisor, e custódias anteriores permanecem terminais. Para `ef7db111-prep`, usar o mesmo materializador exclusivamente com `--profile ef7db111-deploy-control` e o par separado instalador `757dc2f2…`/helper `89650e62…`; o instalador fechado `install-capacity-proc-observer-ef7.py` autentica primeiro o helper worker instalado por caminho/SHA/device/inode/UID/GID/modo, preserva sudoers `a1928823…` byte-exato e nega identidade desconhecida antes da substituição. Reutilizar supervisor/contenção/locks/autorização/journal/receipt, materializar consumidor, supervisor, observador, política e manifesto fixo em custódia exclusiva, finalizar fotografia antes do request 4/4 e reabrir todos os bindings; nunca copiar payloads, cruzar pares de perfil, aceitar a raiz de `deploy-control`, o worktree inteiro, um quinto caminho ou converter a publicação em autorização de fase. O percurso schema 3 e 34.298 efeitos completos/parciais foi ensaiado localmente; isso não substitui instalação, audit ou autorização produtiva. Para as duas árvores CRM inativas, usar exclusivamente `--profile inactive-crm-staging`: não há manifesto de disposição separado, pois os dois caminhos e os bindings das autoridades estão fixados no consumidor integrado. O instalador `install-capacity-proc-observer-crm-staging.py` aceita somente o helper ef7 `89650e62…` na identidade histórica autenticada, instala o helper `fb83ba7c…`, preserva o sudoers e nega par divergente antes da substituição; se a troca sincronizada perder apenas a prova, a mesma versão aceita somente o sucessor CRM exato `root:root 0500`, reautentica o mesmo inode e emite `RECOVERED` sem nova substituição. Capturar sua saída completa em `helper-installation-report.private.txt` e executar o materializador com `--capture-helper-proof --profile inactive-crm-staging`; somente após o readback por `helper_binding()` usar `--profile inactive-crm-staging` para fotografia/request. O request deve conter exatamente dois candidatos, sem `dispositionManifest`, e seguir fotografia → request → readback → selagem; instalação não autoriza audit, e audit não autoriza prepare ou retirada. Nesse perfil, `release-graph.private.json` é saída exclusiva: o materializador autentica caminho/SHA do grafo rico vigente, produz schema 3 e o consumidor copiado reabre a fonte e rederiva inventário e proteção antes da selagem. `ea3/d41` permanecem no inventário e só seguem sem papel operacional; omitir ativo, rollback, retorno transitivo, candidate ou rollback imediato nega antes do supervisor. A custódia encerrada por `LIVE_RELEASE_GRAPH_SCHEMA` é terminal e não fornece request, fotografia ou grafo reutilizável.
Para `b58ed195-v3-once`, o perfil de captura `empty-transaction-preservation` autentica exclusivamente o par integrado `install-capacity-proc-observer-empty-transaction.py`/`capacity-proc-observer.py`, o predecessor CRM, `INSTALLED` ou `RECOVERED`, o sudoers e a identidade física atual, grava a prova por criação exclusiva e a reabre por `helper_binding()`, sem admitir materialização de audit/candidatos. Com `umask 077`, executar `sudo python3 <custodia-exclusiva>/control/scripts/install-capacity-proc-observer-empty-transaction.py > <custodia-exclusiva>/helper-installation-report.private.txt` e depois `python3 <custodia-exclusiva>/control/scripts/capacity-recovery-worker-package-materialize.py --capture-helper-proof --profile empty-transaction-preservation`; reabrir modo, proprietário e SHA do relatório/prova. Instalação/captura não autorizam receipt; preservação não autoriza audit do cache.

| Fase | Executor, entrada e efeito | Sucesso, negativa, retomada e autorização |
| --- | --- | --- |
| qualification | operador + Git/CI/política/toolchain; autentica target e orçamento | matriz PASS; drift nega; sem efeito e sem autorização produtiva |
| admission | `deploy-preparation-admission.py` + projeção/provas; publica custódia privada | schema compartilhado PASS; negativa não publica; novo destino exclusivo |
| open | `disposable-builder-lifecycle.py` + contrato/política; aloca raiz durável | lifecycle `OPEN`; raiz/tmpfiles/lock divergente nega; ato de build separado |
| build | `converta-release.py` + target/worktree; produz uma vez | pacote/manifesto/índice; para primeiro cutover, transforma somente o binding V5 `PENDING_BUILD_VERIFY` admitido em autoridade compilada no manifesto schema 2; falha vira dívida; nunca repetir o mesmo efeito |
| verify | mesmo produtor + pacote; verifica árvore/entrypoints | `RELEASE VERIFIED`; reabre request V5, autoridade compilada e bytes dos módulos; divergência nega; pacote permanece evidência |
| export | lifecycle + artefatos; copia autoridade para custódia | export receipt; parcial nega; retoma sem rebuild |
| transfer | transporte autenticado + pacote; upload único | readback/hash; divergência nega; autorização específica |
| install | `converta-release.py install` + pacote; instala inerte | receipt/identidade; reabre o mesmo binding V5 e a autoridade compilada; não ativa; recuperação só por manifesto fechado |
| preflight | driver + runtime/bindings/retornos; observa sem promover | primeiro cutover usa runtime manifest schema 6: `predecessorReleases` autentica a seleção corrente, `rollbackReleases` autentica o retorno durável e admission V5/runtime V3 continuam vinculados; o grafo operacional continua autenticando somente ativações concluídas e seu rollback imediato histórico, sem antecipar papéis da transação futura; schemas históricos preservam o papel único; papel, estado pending, target/hash ou derivação divergente negam antes do journal; ativação exige owner |
| activate | driver + preflight/lock; promove componentes na ordem selada | Contrato temporal de recuperação: antes de `AGGREGATE_VERIFIED`, CB somente quando segura; de `AGGREGATE_VERIFIED` até `CANDIDATE_API_HEALTHY`, #444 sem retorno release-local; depois de `CANDIDATE_API_HEALTHY`, somente rollback durável. `AGGREGATE_VERIFIED` não é o compromisso irrevogável. Readiness/identidade e journal comprovam a fronteira; nunca repetir efeitos |
| acceptance | materializador + journal/testes; vincula aceite humano/técnico | aceite autentica preservação do Inbox e distingue prova humana/técnica; não fabrica mutações produtivas, não exige bytes vivos históricos, não executa save; finalize exige owner |
| finalize | wrapper/driver + aceite; faz no máximo um `pm2 save` e marker | journal terminal ou retomável; save durável nunca se repete |
| retirement | lifecycle/retirement + intent e `AUTHORIZE_ONCE`; efeitos literais | `ATTEMPT→RESULT→VERIFIED`; divergência para; continua remanescentes |
| closure | lifecycle + journal/receipt/inventário; confirma ausência | `SANITIZED/CLOSURE_RECORDED`, custódia preservada e locks livres |

`RELEASE BUILT` e `RELEASE VERIFIED` são obrigatórios. Diagnosticar primeiro
`failure-evidence.private`; seu conteúdo não vai para stdout ou Git. Rebuild cria
nova release. Retry reutiliza o mesmo pacote autenticado.

O produtor nega antes do primeiro `npm` quando worktree, payload, pacote, verificação,
evidência, reserva e margem derivada (`failureEvidenceBytes`) excedem bytes/inodes; não há piso independente. Revalida fases e registra mínimo/inodes/duração/lacunas; amostra não garante pico. Durante a fase, o threshold exclui somente sua parcela ativa e preserva reserva/evidência/margem/fases futuras; consumo autorizado não é dupla contagem. Falha fecha `FAILED/RETENTION_DEBT` e preserva resíduos; `PENDING` proíbe cópia/retirada/retry, e P00 não dispensa a admissão derivada. Para a negativa de `a838bd33`, o binding fechado admite somente o worktree abortado após `prepare`, revisão e `AUTHORIZE_ONCE`; cache, output e custódia permanecem separados, e a capacidade deve ser recapturada após o receipt.

O produtor exclui uploads/dados operacionais da aplicação, mas preserva dependências
sob `node_modules`, inclusive diretórios internos chamados `uploads`. O índice fechado
e a extração independente comprovam que não há cache, segredo, worker ou arquivo
adicional.
### Extração e verificação sob a máscara operacional

O produtor é arquivo regular, legível, não symlink e autenticado por SHA-256;
invocá-lo explicitamente por `python3`. Bit executável não é requisito.
Manter `umask 077` nas evidências privadas. Ao extrair o pacote já autenticado
para staging exclusivo, usar `tar --same-permissions -xJf "$PACKAGE" -C "$stage"`.
A opção preserva os modos do pacote; não autentica os bytes. Executar a verificação
canônica integral do release-root antes da instalação inerte e da seleção.
Não corrigir divergência com `chmod -R`, ignorar modos ou reconstruir o pacote.

Em 26/10, a extração comum sob UID deploy/umask 077 produziu raízes 0700 em vez de
0755. O verificador negou antes da seleção. O produtor já isolava sua própria umask;
isso não protegia o tar externo. O ensaio deve executar o bloco completo de
verificação do pacote → extração → verificação integral → instalação inerte,
na máscara operacional e, quando disponível, no UID executor. Simulação de política
de permissões sob root não deve ser apresentada como ensaio sob UID deploy.

Uma recusa preserva staging e transação. Nova tentativa usa destino novo e mesmo
pacote autenticado, após diagnóstico/correção e autorização aplicável; não faz limpeza.

## Preflight (`preflight`)

1. Adquirir o lock e confirmar ausência de outra janela.
2. Revalidar pacote/release, target, BUILD_ID, entrypoint, symlinks e retornos; autenticar o contrato do overlay literal `api-runtime/.data` e sua projeção antes de qualquer seleção. No grafo vigente, `immediateRollbackReleases` descreve a última ativação concluída e seus valores devem continuar protegidos por `rollbackReleases`. No primeiro cutover durável, não substituir antecipadamente esse papel pela predecessora futura: o runtime schema 6 autentica separadamente a seleção corrente em `predecessorReleases` e o retorno pós-aggregate em `rollbackReleases`; o driver autentica candidata, compatibilidade durável, estado operacional e retirement antes do journal. Use `reconcile-release-graph` somente para fechar papéis já comprovados por efeitos concluídos, preservando os originais e vinculando a fotografia sucessora a uma nova intenção de retenção.
3. Reabrir cada insumo privado e validar tipo, symlink, hash, owner/group e modo exigido pelo driver; modo do checkout não substitui o da cópia privada. Antes da autorização, exigir pai físico do receipt `deploy:deploy 0700` e receipt ausente.
4. Capturar PID, start ticks, CWD, script, argumentos, sockets e restart count do trio. Em `/proc/<pid>/stat`, separar pela última `) ` e usar o campo 20 da cauda; tokenizar o registro inteiro não serve quando o nome contém espaços.
5. Confirmar health, espaço/inodes, zero trabalho impeditivo e migration.
6. Criar evidência/destinos exclusivos e executar o preflight com exatamente os argumentos da ativação; só `PREFLIGHT PASS` autoriza pedir a frase do owner.
7. Autenticar o executor versionado; bloco inline/efêmero não é procedimento. Não executar `pm2 save` no preflight.

Bindings privados são obrigatórios somente quando a janela cria, substitui ou
executa uma definição PM2, ou altera ambiente/argumentos. Eles não são pré-requisito
para ativação API+frontend ou frontend-only que reinicia os registros PM2 existentes
sem `--update-env`. Nesse fluxo, o executor autentica pacote, release e control plane;
captura CWD/script lexicais e hash do ambiente permitido antes da troca; exige os
mesmos valores depois do restart; e chama `wait-existing-readiness` com release,
entrypoint e, no frontend, BUILD_ID autenticados. A introspecção serve apenas para provar
preservação e nunca para gerar configuração executável.

`scripts/pm2-binding-materialize.py` e `validate-pair` ficam restritos ao primeiro caso. Não materializar bindings para uma janela que apenas reutiliza o registro; marker `DEPLOYED` da release de retorno também não participa da observação frontend-only.

No perfil 3/3, a admissão anterior ao build executa em fixture `fonte privada → projeção → request → pm2-binding-materialize.py → validate-pair → preflight` para candidato e retorno. O frontend mantém schema 1; o worker usa somente fontes históricas e identidades físicas fechadas, projeta os 17 campos e vincula o entrypoint. O retorno legado `e2e7f17a` admite apenas `release-manifest.json`/`release-index.json`, marker e entrypoint autenticados; releases modernas não são flexibilizadas.
Se uma release instalada exigir correção do control plane, manifesto schema 2 e requests originais permanecem imutáveis. O schema 3 e `WORKER_PM2_CONTROL_PLANE_SUCCESSION` vinculam por SHA-256 control planes, release/target/pacote, três receipts, requests, bindings e scripts. O checkout sucessor limpo vira autoridade; drift nega antes do preflight, sem repetir build, upload ou instalação. Todo consumidor que reabre pacote ou instalação passa ao verificador o escopo autenticado pelo contrato: somente `api,frontend` ou `api,frontend,worker`, este último incluindo a identidade do entrypoint worker. A CI prova produtor → instalador → consumidor real nos dois perfis e nega worker extra, ausente ou adulterado; ela previne a reincidência `ed74c483`, na qual contratos isolados válidos ocultaram um escopo 2/2 fixado no consumidor 3/3.

O executor deve chamar o observador versionado com `--report`, redirecionar stdout e
stderr para arquivos privados exclusivos e sincronizar esses três artefatos antes de
qualquer decisão de retorno. Em falha, deve conservar literalmente `reason`,
`sampleCount` e `samples`. Relatório ausente, inválido ou não durável é
`READINESS_OBSERVABILITY_DEFECT`; nunca pode ser convertido em causa operacional
genérica.

## Escopo de ativação conforme a matriz de impacto

A matriz é vinculante: `config/deploy-artifact-roots.json` e `config/legacy-generation-*.json` são control plane `no_runtime`;
qualquer outro `config/` permanece desconhecido. Para impacto somente frontend:

1. preservar o symlink e o processo da API, sem restart;
2. capturar antes e depois PID, start ticks, restart count, CWD/script físicos, entrypoint e health da API;
3. promover e reiniciar somente o frontend, aplicando integralmente os gates de readiness, BUILD_ID e smoke previstos abaixo;
4. preservar o worker byte-operacionalmente;
5. em negativa posterior à seleção, retornar somente o frontend ao destino autenticado.

Qualquer divergência na API ou no worker nega a janela. O escopo reduzido não dispensa
lock, verificação integral do pacote/release, capacidade, evidência durável, aceite ou
a regra de um único `pm2 save`. O deploy não altera a guarda de campanhas: seu estado
e geração são lidos dinamicamente e preservados, salvo autorização operacional separada.

Para impacto API+frontend, seguir a sequência completa; para impacto API-only, executar somente os itens 1–3, comprovar frontend/worker inalterados e então os smokes GET-only do item 6.

## Ativação fixed-current

1. Promover atomicamente `/opt/re7online/current/api` ao runtime candidato.
2. Reiniciar `re7-whatsapp-agent` pelo registro PM2 existente, sem `--update-env`.
3. Exigir três amostras consecutivas com PID/start ticks estáveis, symlink correto, um listener 3001 DIRECT ou DESCENDANT, sem restart novo; então health local/público.
4. Só após API PASS, promover `/opt/re7online/current/frontend` atomicamente.
5. Reiniciar `re7-admin-front` pelo registro existente, sem `--update-env`.
6. Exigir três amostras estáveis, listener 3000, BUILD_ID, Login, Inbox, CRM e asset. Não acessar Modelos/Campanhas no smoke sem autorização Meta: suas leituras podem disparar sincronização de templates.
7. Provar os componentes fora do escopo byte-operacionalmente preservados e parar em aceite técnico.

O driver implementa a sequência sem `pm2 delete/start` ou `--update-env`; manifesto e journal selam nomes, retornos, PM2/allowlist, identidades e hash do ambiente permitido.

A ausência transitória do listener permite polling limitado; listener estrangeiro,
PID instável, restart, identidade/hash/BUILD_ID divergente ou health inválido nega a
janela. Preserve o primeiro erro de startup. Não ampliar timeout antes de diagnosticá-lo.

Toda negativa deve persistir o predicado nominal interno produzido pelo observador e
seu relatório sanitizado, além do rótulo da etapa externa. `sampleCount=0` não prova
timeout nem falha do processo: pode significar negativa anterior à leitura do socket,
como identidade lexical/física, symlink, interpreter, entrypoint ou BUILD_ID. Um rótulo
genérico como `readiness_failed_before_first_stable_sample` não basta para corrigir ou
autorizar nova tentativa. Primeiro identificar o predicado interno exato nas evidências
já preservadas, sem repetir a ativação.

## Aceite, persistência e retorno

Materializar `ACEITE TÉCNICO PASS` somente pelo request/hash de
`scripts/fixed-current-acceptance-materialize.py`: ele autentica payload, driver,
transação `AWAITING_ACCEPTANCE` e bindings, usa `O_EXCL|O_NOFOLLOW`, fsync e readback; não interpolar o literal remotamente nem reutilizar janela terminal. Autorização e verificações funcionais permanecem externas. Depois, revalidar o trio sem restart, executar `pm2 save` exatamente uma vez, conferir dump `0600`/hash, criar `DEPLOYED` e liberar o lock. O marker registra `components=["api"]` quando só a API foi selecionada; o frontend permanece na release anterior.

Antes do save, qualquer negativa restaura em ordem inversa somente os componentes
selecionados aos symlinks anteriores, reinicia seus registros existentes sem atualização de ambiente e comprova
identidades, sockets, health e worker. Só então declarar `ROLLED_BACK`; zero save e
zero retry. Depois do save, usar a evidência transacional para completar dump, marker,
lock e journal sem segundo save. O registro durável da execução do save prevalece
sobre journal ainda não reconciliado; preservar o histórico e registrar saveCount=1.
Uma negativa pré-save por hash, transcrição ou evidência incompatível consome somente
a tentativa daquela etapa e não prova mutação. Após um save confirmado, corrigir
exclusivamente o reconciliador/validador comprovadamente defeituoso é continuação da
mesma finalização, mediante autorização explícita, nunca retry da ativação e nunca
motivo para novo `pm2 save`.

Após transferência, continuar somente pelo wrapper versionado do modo: `scripts/frontend-finalization-continuation.py` ou `scripts/fixed-current-finalization-continuation.py`. O protocolo único abre o lock existente sem `O_CREAT`/symlink, exige `deploy:deploy 0600`, mantém `flock` exclusivo no FD 9 herdável e define `RE7_DEPLOYMENT_LOCK_HELD=1`; após finalize terminal autenticado e evidências sincronizadas, o wrapper remove o nome canônico ainda sob o mesmo `flock` e sincroniza o diretório, permitindo a próxima criação exclusiva sem confundir arquivo livre com holder ativo; FD ou variável isolados não concedem autoridade. Na primeira chamada normal com `consumedControlPlaneExecution`, o request não recebe `driver` do operador: o produtor reabre a autoridade consumida, deriva dela caminho/SHA do driver e vincula separadamente `wrapper`, `wrapperSha256` e `wrapperControlPlane`; o wrapper recaptura ambas as autoridades antes do subprocesso. Sem autoridade consumida, permanece o driver rastreado do checkout original. Se a primeira chamada fixed-current falhar e ocupar as três evidências fixas, a retomada usa `action=finalize_continuation`, sem removê-las: o request sucessor vincula por caminho/SHA-256 o request imediatamente anterior, journal `FAILED/recoveryAction=finalize`, `saveCount=0|1` e stdout/stderr/exit anteriores, e reserva três destinos exclusivos pelo ordinal. Quando uma reconciliação de cache versionada exigir código sucessor, o binding original continua imutável, o manifesto autentica separadamente HEAD e blob sucessores e somente o par `--runtime-cache-reconciliation`/`--runtime-cache-reconciliation-sha256` pode ser acrescentado ao argv anterior. O driver exige inventário exato do cache e o recaptura imediatamente antes do save; qualquer entrada, tipo, modo ou conteúdo diferente nega. A continuação exige exit anterior não zero, nega ausência sem negativa vinculada e preserva o aceite. O driver reconcilia `saveCount=0` com dump candidato já durável sem novo `pm2 save`; `saveCount=1` nunca autoriza segundo save. Para a identidade fechada ED74, a reconciliação pode começar antes do primeiro `finalize`: o manifesto V1 vincula uma cópia privada autenticada do journal original `AWAITING_ACCEPTANCE`, `saveCount=0`, em `acceptanceJournal`, sem fabricar estado `FAILED`. O checkout sucessor e o driver continuam autenticados separadamente, e o control plane original permanece no binding da transação. A política reaproveita o inventário estrito do cache de imagens da FA10, admitindo somente diretórios `0755` e arquivos `0644` confinados em `frontend-runtime/.next/cache/images`, nos formatos observados e fechados `webp`, `png` e `jpeg`; symlink, caminho extra, drift de modo, tamanho, SHA, journal, lock ou control plane nega antes de `pm2 save`. Os perfis históricos `36b94c6d` e `fa10f4f5` continuam exigindo sua autoridade negativa original. Para novas transações `api,frontend` que adotem a mesma política fechada, o materializador produz o manifesto V2 antes do primeiro `finalize`, junto com uma cópia byte-exata e exclusiva do journal `AWAITING_ACCEPTANCE`. A autoridade V2 deriva release, target, transação, índice, manifesto, runtime manifest, intenção de retirement, acceptance e lock da própria transação autenticada; não contém lista aberta de paths nem perfil escolhido pelo operador. Materializador, wrapper e driver recapturam independentemente o inventário confinado a `frontend-runtime/.next/cache/images`, recusam symlink, hardlink, path externo, modo, tamanho, SHA ou autoridade divergente e autenticam separadamente o checkout sucessor. A publicação é exclusiva na ordem journal → manifesto → request; uma falha preserva evidência parcial e nunca autoriza replay. Os perfis V1 históricos permanecem inalterados. Este contrato está integrado somente após CI do PR que o introduzir; validação local não constitui homologação produtiva nem autorização de `finalize`. Para 95FD, a ausência de cache durante admission, instalação, `activate` ou `acceptance` não provou ausência no `finalize`: a aplicação criou entradas legítimas depois da ativação. O inventariador `NEXT_IMAGE_CACHE_V1` é a única autoridade para esse escopo e deve rodar na árvore viva imediatamente antes da publicação; não editar manifest/index, congelar nem limpar o cache. A continuação proposta no PR #481 é fechada ao predicado `runtime_cache_reconciliation_binding`, journal `FAILED/recoveryAction=finalize`, `saveCount=0`, marker ausente, request/evidências anteriores e driver original consumido. O manifesto V3 autentica separadamente o checkout/driver sucessor, preserva acceptance e lock, reserva ordinal/outputs exclusivos e recaptura o inventário antes do save. A mesma correção propõe V2 integral 3/3 para primeiras execuções futuras. Enquanto #481 não estiver integrado, revisado e autorizado, nenhuma dessas rotas é operacional nem permite materializar request produtivo.
No fixed-current, o driver reconfirma device/inode, owner/group, modo, herdabilidade e ocupação antes do save, preserva o inode e repassa o FD ao retirement com `--deployment-lock-fd 9`/`pass_fds=(9,)`. O wrapper libera após stdout, stderr, exit code, receipt, journal e diretórios sincronizados; saídas usam diretamente `O_EXCL|O_NOFOLLOW`, sem pré-criação.
O pedido autentica transação/driver/aceite; wrappers inline, republicar aceite, `preflight`, `activate`/restart e segundo save com `saveCount=1` são proibidos.

Validar os três registros por identidade e ambiente permitido, preservando os
valores brutos. No PM2 6.0.14, campos/aliases e variáveis permitidas podem ficar no
topo do registro ou em `pm2_env`; consultar ambos sem inventar outros defaults:

- ambiente permitido: propriedade presente no topo prevalece inclusive para `false`, `0`, vazio ou `null`; usar `pm2_env` só quando ausente, sem ampliar chaves, e negar divergência real;
- `instances` ausente/nulo no processo vivo e ausente/nulo no dump são equivalentes, sem normalização; esse é o caso comprovado do worker;
- `instances=1` no processo vivo e ausente/nulo no dump pode equivaler ao default 1 somente em `fork_mode`, com exatamente um processo vivo e todos os demais campos equivalentes; esse é o caso comprovado de API/frontend. O worker mantém os demais campos estritos e reutiliza `pm2-definition-control.py::validate_runtime_log_paths()` após `start`, no rollback e no dump: o `jlist` real fornece `pm_id`/`pm_out_log_path`/`pm_err_log_path` sem obrigação de repetir `out_file`/`error_file`/`merge_logs`; fixtures artificiais ou relaxamento de PID, start ticks, runtime, ambiente e cardinalidade são proibidos.

Não confundir campo com processo ausente, editar o dump ou repetir o save. Campo
ausente nas duas representações continua ausente; divergência real continua `DENY`.
A prova PM2 6.0.14 é reutilizável e coberta por regressão; o PR #199 é a única implementação da transformação de logs e o rollback do worker não pode duplicá-la ou aproximá-la.

Falha antes de qualquer seleção é `DENIED_BEFORE_MUTATION`, não `ROLLED_BACK`.
Depois de mutação, só declarar retorno após verificá-lo. Falha de retorno ou de
publicação durável do recibo mantém o lock com controlador/detentor autenticável;
não declarar sucesso nem liberar exclusão por ausência de recibo. O handoff não
expira por prazo nem encerra por token inválido/EOF. Liberar somente pelo protocolo
privado após comprovar PID, start ticks e FD; nunca remover o arquivo do lock.

Um GET não garante ausência de efeito: `/app/campaigns/availability` só ocorre após readiness/health; não chama Meta, mas a autenticação pode atualizar a sessão. Modelos/Campanhas seguem roteiro próprio. Tentativas históricas, Deploy V2, `deploy-normal-release.sh` e executores em `/tmp` não são rotas.

## Admissão agregada e selagem integral — obrigatória

Antes de worktree/output/npm, validar conjuntamente target/tree/CI, impacto, migration, reviews, grafo, PM2, health, guarda, locks, capacidade, inodes, ancestrais, parciais, instalador inerte canônico e control plane privado com `copied=true`. Para gerações admission V4, o build reabre o mesmo report/capacity, o lifecycle `OPEN/ROOT_ALLOCATED`, a identidade do builder e o Gate V5 exato; frontend-only dispensa apenas o Gate, não capacity nem OPEN. `converta-release.py install` é a única rota: recuperação exige manifesto vinculado a pacote/target/release/path/device/inode/owner/group/mode, sem rebuild/reextração; pacote é `deploy:deploy 0644` e raiz instalada `0755`. Antes da selagem, avaliar e testar todos os predicados de uma vez; guarda vazia significa `open=true`, geração esperada, `(.tasks | length)==0` e `fault=null`, sem fixar `[]` contra o schema `{}`. Reportar todas as divergências antes de executar; reuso autenticado não repete build, extração, instalação nem `generation-retirement prepare`. O primeiro cutover comprovou uma cadeia única: build-once/verify → export dos cinco artefatos → transporte → instalação inerte → control plane consumido → preflight → activate com fotografia final/CAS → acceptance → finalize com um `pm2 save` → closure/disposition. As correções #459–#462 exigem transaction-root exato, fontes individuais CB-only, binding do control plane consumido até finalize e recuperação irrepetível pré-efeito. Não reescrever journal histórico incompleto: complementar por receipts. Antes de `git worktree prune`, custodiar metadados, preservar HEADs destacados, selar manifesto e repetir o dry-run; `gc`, reflogs, branches e lifecycles exigem autorizações próprias.
