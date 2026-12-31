# Modelo operacional canônico de implantação do Converta

**Status: CANÔNICO / API E FRONTEND 55554CCC / WORKER 44144D3E / ENCERRAMENTO REGISTRADO**

A seleção vigente combina API e frontend 55554CCC com worker 44144D3E.
O acceptance V2 confirmou Inbox 14/14. O finalize registrou um save, marker
DEPLOYED, retirement zero-action e lock ausente. O journal mantém
`DEPLOYED_RETENTION_INCOMPLETE`. Os receipts administrativos posteriores
registram as closures. O [estado canônico](CURRENT_STATE.md#55554ccc--api-e-frontend-ativos-e-encerramento-registrado)
vincula as evidências. 44144D3E é o retorno imediato de API e frontend.

A [fotografia integral 44144D3E](CURRENT_STATE.md#44144d3e--seleção-integral-ativa-e-encerramento-registrado)
preserva a resolução complementar e as closures daquela transação.

Antes da implantação integral 44144D3E, API 12A12FA1, frontend 4E565C5B e worker B6B1935E
estavam ativos, e 23DF6798 era o retorno imediato autenticado da API 12A.
Na fotografia B6, API e worker estavam em B6 e o frontend em 4E. CA636CC1
era predecessora e retorno imediato de API e worker, e 80E058BE era o
retorno imediato do frontend.

O grafo terminal 23DF autenticado por `c4e79ea4…fbba` contém literalmente
`immediateRollbackReleases={api:B6B1935E, frontend:80E058BE}`. A projeção da
promoção exclusiva da API é somente `api→B6B1935E`; ela não apaga nem reinventa
o papel histórico do frontend e não produz uma chave sintética de worker. O
retorno do worker continua documentado pela autoridade histórica B6, e C282/#444
segue como rollback durável. B6 concluiu acceptance permanente 14/14, finalize,
`saveCount=1`, dump, marker, retirement VPS zero-action, liberação do lock e
closures administrativas do builder e dos dois control planes.

**Fotografia histórica da seleção 3E/CB2/D3, superada pelas promoções
posteriores:**

**Fotografia histórica de 11/12/2026, superada pela promoção frontend-only
3E1E46F9:**

Naquela fotografia, `immutable-cb2cb40e-external-20261211T022825Z` estava em API
e frontend; o worker permanecia em `immutable-d3c32fe1-external-20261209T234502Z`.
O finalize CB2 parou antes do save em `FAILED/recoveryAction=finalize`, com
`saveCount=0`, marker ausente, retirement não iniciado e lock BOUND preservado.
A seleção D3 3/3 anterior terminou operacionalmente com acceptance humano 7/7,
evidência permanente 14/14, `saveCount=1`, marker autenticado, retirement
zero-action e lock ausente; esse é um precedente histórico, não a seleção completa
vigente. Seu journal `32eed630…e061a` permanece literalmente
`DEPLOYED_RETENTION_INCOMPLETE`. A negativa pré-intent
`DURABLE_DISPOSABLE_ADMISSION_BINDING` protegeu a capacity histórica não
canônica. O PR #496 integrou a prevenção nominal e a continuidade excepcional
fechada a essa autoridade. A closure posterior terminou
`SANITIZED/CLOSURE_RECORDED`, com receipt `22eee3d9…8ebf`, raiz e registro Git
ausentes, custódia preservada e 3.394.949.120 bytes / 92.208 inodes recuperados.
O control plane D3 já estava terminalmente encerrado e não foi consumido novamente.

Na fronteira de retirement externo, composição física do pacote não é perfil
operacional. Um payload `api,frontend` pode sustentar tanto uma seleção
frontend-only quanto uma seleção fixed-current API/frontend. Antes do save, a
segunda só pode ser reconhecida pela composição autenticada de journal da
transação, runtime manifest, autoridade de cache, lock e intent de retirement;
nenhuma flag livre, nome de release, tenant, contagem de componentes ou ausência
isolada de marker concede essa classificação. O inventário do cache permanece
confinado e byte-autenticado. Frontend-only e verificações posteriores ao marker
mantêm o readback e a exigência de marker aplicáveis. O PR #502 integrou essa
distinção e sua continuidade ordinal 02 encerrou o finalize CB2 com save, dump,
marker e liberação do lock. A dívida restante é uma negativa administrativa
pré-efeito sobre o overlay privado `.data`: receipt de retirement ausente, zero
comandos e zero paths removidos. A resolução futura reutiliza controles
custodiados e consumidores existentes; não exige reconstruir checkout encerrado.

Na fronteira nominal, admission report e capacity contract são autoridades
conjuntas: a capacity deve estar semanticamente válida e em serialização canônica
antes de `OPEN`, antes da alocação e antes de qualquer build. Uma geração histórica
`SUCCESS` cuja capacity física já esteja selada fora dessa forma somente pode
seguir por continuação explícita vinculada a contrato, admission, lifecycle,
export receipt e projeção canônica; nunca por substituição automática. Sucessões
de helper preservam o documento predecessor e publicam autoridade sucessora
separada.

**Fotografia histórica de 04/12/2026, superada pela D3C32FE1:** API, frontend e worker usavam
`immutable-95fd82b9-external-20261203T094652Z`. A continuação V3 ordinal 02
encerrou o finalize com journal `303822bf…228b`, dump `8ba6bd7d…152`, marker
`fa73c4f9…635`, `saveCount=1`, retirement zero-action e lock ausente. O journal
histórico permanece `DEPLOYED_RETENTION_INCOMPLETE`, sem reescrita, mas a closure
administrativa complementar encerrou builder e os dois control planes em
`SANITIZED/CLOSURE_RECORDED`; recuperou 3.394.101.248 bytes e 92.186 inodes e
preservou custódias, receipts e driver consumido. Esta seção e a fotografia
7f8870f4 abaixo são precedentes históricos, não seleção produtiva atual.

Este modelo deriva dos [princípios fundamentais de trabalho](WORKING_PRINCIPLES.md),
define a arquitetura e os princípios vigentes para sua aplicação à implantação.
A única instrução executável permanece o [runbook](DEPLOY_RUNBOOK.md). O estado
produtivo histórico reconciliado em 01/12/2026 permanece em
[CURRENT_STATE.md](CURRENT_STATE.md) e no registro de compatibilidade
[WEB_SESSION_RESILIENCE_7F8870F4_2026-12-01_DEPLOYED_RETENTION_INCOMPLETE.json](releases/WEB_SESSION_RESILIENCE_7F8870F4_2026-12-01_DEPLOYED_RETENTION_INCOMPLETE.json),
com recibos e limites de inferência em
[CAPACITY_INVENTORY_AND_EXTERNAL_RELEASE_STANDARD_2026-11-13.md](CAPACITY_INVENTORY_AND_EXTERNAL_RELEASE_STANDARD_2026-11-13.md).

**Fotografia precedente de 7f8870f4, sem nova coleta:** API e worker usavam
`immutable-7f8870f4-external-20261201T212910Z`; o frontend permanecia em
`immutable-5c67aee4-external-20261125T211634Z`. Os retornos imediatos são A+B
para API e ED74 para worker; #444 permanece rollback durável de API/frontend.
Houve um único `pm2 save`, marker `DEPLOYED`, lock liberado e a raiz viva do
Inbox foi preservada. O journal operacional histórico continua
`DEPLOYED_RETENTION_INCOMPLETE`, mas a closure administrativa complementar de
02/12/2026 encerrou builder, control planes e resíduos Git por receipts próprios,
recuperando 3.393.208.320 bytes/92.160 inodes e preservando custódias. A+B, ED74,
CB3721D4 e 41D permanecem precedentes e/ou retornos nos papéis declarados, não a
composição produtiva atual completa.

**Fechamento do padrão em 18/11/2026:** os PRs #417–#420 integraram política de
raiz durável, schema compartilhado admissão→retirement e observador privilegiado
durável. Uma geração sintética real percorreu `open`, export, negativa por
referência ativa, `prepare`, autorização e `execute` até receipt terminal, sem
efeito produtivo. A 41D comprovou depois a primeira release produtiva conjunta e
a CB3721D4 repetiu a cadeia com closure terminal. Continua aberta apenas a prova de reboot com geração ainda
aberta e retomada, além de replay real não exercitado; não são lacunas de
arquitetura.

**Compatibilidade de closure V2:** schema novo de builder não termina no
produtor/export. A qualification acompanha contrato e autoridades até o helper
privilegiado instalado fora do checkout, seu instalador, os callsites distintos
de `prepare`/`execute` e o executor literal selado na intent. O helper V4
qualificado preserva V1 e autentica V2/admission de forma fechada; a sucessão do
executor é explícita e integra intent/receipt. Sudo autenticado não supera
incompatibilidade de schema ou identidade. Na 95FD, V4 foi posteriormente
instalado e autenticado; sucessão, intent e autorização foram consumidas uma única
vez, e o builder encerrou no lifecycle `660d6190…1687`. Esse resultado é terminal,
não uma autorização para repetir a closure.

**Incidente histórico 3/3 de 15/11/2026:** a primeira tentativa de promover `ed74c483` terminou em
rollback canônico verificado. API/frontend `fa10f4f5` e worker `e2e7f17a` foram
restaurados, `saveCount=0` e a transação é terminal. A candidata permanece
instalada e inativa, reutilizável apenas por nova transação. PRs #404/#405
corrigiram respectivamente o escopo do handoff e a identidade real dos logs PM2;
eles não converteram o journal terminal em autorização. Uma transação posterior,
independente e autenticada concluiu a promoção atualmente registrada.

**Posicionamento arquitetural vigente:** builder externo descartável é o caminho
normal de produção de novas gerações, comprovado em API-only, API+frontend e no
pacote API+frontend+worker `ed74c483`. A autorização continua sendo por fase:
documentação não autoriza build, transferência ou ativação. Build isolado na VPS
é fallback excepcional sujeito a decisão e orçamento próprios, não uma segunda
rota normal nem motivo para reconstruir geração equivalente.

**Princípio operacional:** build uma vez, transferir uma vez, instalar
inertemente, validar fronteiras/retornos/cache, ativar só os componentes
impactados, aceitar e salvar uma vez, encerrar lifecycle com recibo. A cadeia
`producer → installer → driver → wrapper → finalize → retirement` deve passar
em ensaio integrado representativo antes da primeira mutação, incluindo cache
Next gerado durante execução. O lifecycle durável integrado é o controlador
vigente; não criar mecanismo paralelo nem fazer experimentos no runtime ativo.

**Persistência operacional entre releases:** toda superfície mutável alcançada
por uma release deve ser classificada antes da ativação. Para o read-state da
Inbox, o contrato implantado exige raiz externa privada e gates recorrentes até
retirement; detalhes e matriz estão em
[Persistência durável de runtime](DURABLE_RUNTIME_PERSISTENCE_2026-11-21.md).
Um `.data` preservado dentro da release continua dependência, não solução
durável, e impede retirar sua única cópia recuperável.

O estado operacional do Inbox é invariante permanente de promoção. Releases
compatíveis autenticam a mesma raiz `INBOX_READ_STATE_ROOT`, candidata e rollback,
sem repetir o cutover CB-only, importar 41D/CB3721D4, zerar marcações ou restaurar
fotografia antiga. Depois da ativação, os arquivos vivos podem evoluir somente por
operações legítimas da aplicação; não se exige igualdade byte-exata com receipts
históricos. Mudança indispensável de formato exige plano, retorno, autorização e
qualificação próprios antes da janela.

## Topologia canônica

- O build ocorre uma única vez em worktree Linux `x86_64` isolado no builder
  externo. Antes de `open`, o próprio ambiente chamador prova `PATH`, executáveis,
  Node `v20.20.0`, npm `10.8.2` e herança por subprocessos. O produtor canônico é
  `scripts/converta-release.py`; ativação nunca constrói artefatos.
- A admissão é derivada do contrato: todos os custos, reserva e uma margem igual ao
  envelope de evidência de falha. Não há piso estático independente. Documentos
  históricos `P00_TENANT_ISOLATION_RECOVERY` permanecem evidência autenticável da
  geração, mas não dispensam o gate derivado, inodes, checkpoints, lifecycle ou
  retenção, nem autorizam build ou ativação.
- API, frontend e, quando selecionado pela matriz, worker são artefatos completos,
  versionados e validados por índice, manifesto, extração independente e SHA-256.
- Releases são imutáveis e residem em `/opt/re7online/releases/<release-id>`.
- O PM2 aponta somente para `/opt/re7online/current/api`,
  `/opt/re7online/current/frontend` e, no perfil 3/3, para
  `/opt/re7online/current/worker`.
- Cada caminho estável é um symlink trocado atomicamente para a release aprovada.
  `/proc/<pid>/cwd` resolve o symlink e mostra o destino físico.
- A API usa `/usr/bin/node` e o entrypoint integral da release.
- O frontend usa `/usr/bin/node`, `node_modules/next/dist/bin/next`, argumentos
  `start -p 3000`, `fork_mode` e uma instância. Next não roda em `cluster_mode`.
- O worker fica fora do deploy normal quando a matriz de impacto não o altera. Quando
  impactado, ele usa o mesmo target imutável e é selecionado depois de API e frontend.

## Sequência de promoção

### Índice de rotas por perfil

Selecione a rota pelo perfil e pelos consumidores efetivos, não pela geração
mais recente. As três composições recentes são referências prioritárias, mas não
reduzem os demais conjuntos de componentes admitidos pelo driver.

| Perfil | Referência prioritária | Limite |
| --- | --- | --- |
| integral 3/3 V2 | 9B1B | rota nominal; recaptura cache vivo e usa consumed control plane |
| parcial `api,worker` | 7F8870F4 | pacote 3/3; frontend preservado; o finalize histórico exigiu recuperação |
| frontend-only | 71432FDD | pacote `api,frontend`; AF_UNIX relativo; a primeira ativação histórica voltou por rollback |
| rollback durável | A+B/#444 e transação aplicável | distinto do retorno imediato por componente |
| closure de builder | helper versionado exigido pelo lifecycle/consumidor | V5 para D3C32FE1; V4 somente onde a autoridade histórica o vincula; contrato, sucessão e autorização próprios |
| closure de control plane | `deploy-control-worktree-materialize.py consume` | árvore física integral contra Git e custódia privada |
| recuperação pré-save | V3 95FD | somente após negativa real e journal `FAILED/saveCount=0` |
| recuperação pós-terminal | schemas 3/4 de 71432FDD | excepcional; não reabre finalize, save ou ativação |

Perfis `api`, `api,frontend`, `worker` e `api,frontend,worker` continuam
versionados conforme o driver; a tabela apenas aponta os precedentes recentes mais
completos. A matriz P00-D confirma a compatibilidade produtor/consumidor e separa
prova de composição de prontidão física produtiva.

Cada build é uma geração com contrato de artefatos versionado. A promoção não
termina em `DEPLOYED`: depois do health final e da persistência validada, a mesma
janela encerra os derivados já autorizados da geração. O estado operacional final
é `DEPLOYED_SANITIZED`; o `finalize` canônico API + frontend executa esse
encerramento antes de liberar a janela. Se a retirada falhar, o serviço continua implantado, mas
o estado passa a `DEPLOYED_RETENTION_INCOMPLETE` e o produtor nega a próxima
geração.

O mesmo limite vale ao frontend-only: o executor versionado possui `activate` e
`finalize`; após o único save e o marker, ele executa a retenção uma vez e retoma por
receipt autenticado, sem segundo save, restart ou retirada repetida.
O pacote `api,frontend` não implica promoção da API: a seleção permanece apenas do
frontend, enquanto a release anterior continua ativa se ainda serve API/worker e
permanece o retorno imediato do frontend. A autoridade de preflight é selada antes
da seleção e `activate` exige seu SHA literal; somente as observações temporais são
recapturadas sob o lock. Em projeção externa, a ausência de cache durante
`prepare` é preservada: cache criado após `activate` não altera o contrato e só é
admitido pelo readback estrito `NEXT_IMAGE_CACHE_V1`. Acceptance permanente 14/14
com procedência de execução, marker vinculado antes do save, retirement zero-action
real e liberação terminal do lock reutilizam consumidores versionados existentes.
Uma negativa de retirement anterior à aquisição de lock pode deixar o finalize já
terminal, com save e marker irrepetíveis. Nesse caso, a ação administrativa schema 3
do mesmo wrapper frontend-only autentica o terminal histórico e todas as autoridades
de acceptance/retirement, adquire o lock pelo primitive do consumidor, executa somente
o retirement pendente com FD herdado e libera o nome canônico depois do receipt. Ela
não invoca o executor release-bound e não possui caminho para activation, holder,
restart, save, marker ou finalize. Criação exclusiva e continuação possuem fronteiras
distintas: a continuação autentica binding e identidade física contra o attempt sob
`flock`. Attempt preparado, execução iniciada e receipt concluído distinguem retomada
segura, resultado incerto e conclusão; o receipt exige `failurePredicate=null`, journal
vazio, review vinculado, dívida externa preservada e locks mantidos até `fsync`. O
journal produtivo não é reescrito.

Se a execução schema 3 comprovadamente terminou antes de `receiptRoot`, journal ou
qualquer comando — especificamente por `evidence_destination_parent_missing` — sua
autorização e sua autoridade de execução permanecem consumidas e jamais são repetidas.
A sucessão schema 4 autentica permanentemente request, authorization, attempt,
execution, stdout, stderr, exit e inode/binding do lock. Somente no ingresso inicial,
antes da resolução durável e da materialização do pai, reproduz o predicado pelo
`evidence_destination()` do próprio retirement. Nas continuações, autentica a resolução
vinculada ao SHA do request sucessor e a uma autorização de retirement necessariamente
distinta; depois autentica o receipt físico da materialização, o receipt/review reais do
retirement ou o attempt de liberação, conforme a fronteira já alcançada. Uma
autorização administrativa separada materializa somente o diretório-pai, com attempt
e receipt exclusivos; todos os destinos são revalidados antes de publicar a nova
execution authority. A partir daí, o mesmo retirement zero-action, validadores de
receipt/review, liberação do lock e receipt complementar schema 3 são reutilizados.
Pai presente sem receipt, evidência divergente ou execução sucessora sem receipt são
estados incertos e negam retry. Essa rota não fabrica receipt, não altera a evidência
predecessora e não converte negativas genéricas em retomadas admissíveis.
No perfil frontend-only, a primeira fronteira legítima cria o lock comum ausente
com `O_CREAT|O_EXCL|O_NOFOLLOW`, autentica arquivo regular `deploy:deploy 0600`,
`nlink=1`, persiste sob o mesmo `flock` o binding
`CONVERTA_FRONTEND_ONLY_V1:<sha256>` e sincroniza arquivo e diretório. Reentradas
autenticam esse conteúdo; binding fixed-current, desconhecido ou divergente nega
mesmo sem holder. Antes da seleção, o preflight autentica o transaction root e
exercita um bind `AF_UNIX` efêmero pelo basename relativo, sob descritor de
diretório; o relatório sela o endereço relativo e os paths absolutos de custódia.
Holder e wrapper repetem a autenticação física do diretório, usam bind/connect
relativos com restauração do cwd do consumidor e preservam diagnóstico privado de
exceção/errno. Quando uma transferência encerra o holder anterior, a entrada permitida é somente
o wrapper versionado do modo: `scripts/frontend-finalization-continuation.py` no
frontend-only ou `scripts/fixed-current-finalization-continuation.py` no
fixed-current. No frontend-only, o holder autentica PID/start ticks, inode, FD 9,
FIFO/token e entrega a mesma open-file description ao wrapper por `SCM_RIGHTS`;
o wrapper grava e sincroniza o receipt antes do ACK, sem intervalo livre. O protocolo
terminal comum usa FD 9 herdável com `flock` exclusivo e
`RE7_DEPLOYMENT_LOCK_HELD=1`. No fixed-current, o driver
autentica o FD antes do save, preserva o inode e o repassa ao retirement; o wrapper
retém o lock até o fsync integral e, somente após estado terminal autenticado, remove
o nome canônico ainda sob o mesmo `flock` e sincroniza o diretório. Um lock terminal
legado somente pode ser liberado pelo mesmo wrapper, com journal e SHA externos
vinculados; remoção manual é proibida. stdout/stderr/exit são criados diretamente com
exclusividade. Wrappers inline ou improvisados são proibidos.

Rollback frontend-only comprovado continua terminal e não é reaberto. Se seu lock
permanecer livre, mas nominalmente vinculado àquela transação, a ação versionada
`close-rolled-back-lock` reabre o SHA literal do estado, autentica restauração,
`saveCount=0`, ausência de holder/save/marker, seleção retornada, inode e binding sob
o mesmo `flock`, publica attempt durável, remove o nome canônico e publica receipt.
Somente depois uma transação independente pode criar novo lock e recapturar PID,
restart count, dump, guarda e demais observações temporais; truncar, substituir ou
reaproveitar manualmente o inode terminal permanece proibido.

O driver fixed-current aceita somente os escopos ordenados `api`, `api,frontend`,
`worker`, `api,worker` e `api,frontend,worker`. Os formatos do pacote não mudam: ele permanece
API+frontend nos dois primeiros e sela os três runtimes quando o worker participa.
Assim, a promoção worker-only consome o mesmo pacote integral 3/3, sem criar pacote,
instalador ou schema alternativo. No escopo API-only, somente
`current/api` é promovido e `re7-whatsapp-agent` reiniciado; frontend e worker são
dependências preservadas, reautenticadas antes/depois, incluídas na validação do dump
e nunca selecionadas ou reiniciadas. No perfil worker-only, somente o processo worker
é removido e iniciado pela definição PM2 candidata autenticada; API/frontend A+B,
seus symlinks, processos, PIDs e restart counts são preservados. O retorno do worker
é a definição ED74 autenticada, enquanto #444 permanece rollback durável exclusivo
de API/frontend. `predecessorReleases` registra a seleção operacional A+B/ED74 sem
reclassificar esses papéis de rollback. No perfil 3/3, a ordem autenticada é API,
frontend e worker; antes do worker novo, o registro anterior é removido e uma única
definição PM2 autenticada é iniciada, sem `--update-env`, seguida de três amostras
estáveis de PID/start ticks, CWD físico, entrypoint e hash. Uma falha reverte em
ordem inversa e reutiliza a definição de retorno autenticada. Entre `pm2 delete` e
o `start` válido, ausência do worker é estado intermediário autenticado, não sucesso:
o journal restaura uma única definição limpa, sem `PWD` herdado, e retoma sem
duplicar worker ou repetir efeitos concluídos. O marker registra os componentes.

No escopo `api,worker`, o pacote também permanece integral 3/3, mas somente API e
worker são selecionados, nesta ordem. O frontend vigente é dependência preservada:
symlink, runtime, definição PM2, PID, start ticks e restart count são reautenticados
antes e depois de cada fase e não sofrem restart ou reload. O retorno transacional
imediato é A+B para API e ED74 para worker; #444 continua autoridade distinta de
rollback durável para API/frontend. Esse perfil consome Gate V2 recorrente e não
admite Gate V3 do primeiro cutover.

O precedente produtivo `7f8870f4` fecha também a composição de finalização desse
perfil. Qualification não termina na prova isolada de produtor, instalador,
driver ou wrapper: deve exercitar conjuntamente os consumidores reais de build,
instalação, control plane consumido, preflight, activation, acceptance,
materializador do request de finalize, wrapper, driver efetivamente executado,
save, dump, marker, retirement e estado terminal. Uma continuação pode autenticar
bytes sucessores do wrapper, mas não substitui silenciosamente a autoridade do
driver original consumido. O request deve transportar ambas as identidades e o
wrapper deve executar o driver original no caminho custodiado. A rota comprovada
não usa autoridade artificial de runtime-cache. Testes isolados continuam úteis,
mas não provam sozinhos essa composição integral.

Cache de runtime é estado temporal, não característica permanente do pacote.
Qualification deve exercitar tanto a primeira execução sem extras quanto a criação
legítima entre activation, acceptance e finalize. A árvore viva é inventariada
pela política do consumidor na última fronteira antes da materialização e novamente
antes do save; uma fotografia anterior não pode ser reutilizada como autoridade.
Rota normal, continuação pré-save e retomada pós-save são contratos distintos. A
negativa 95FD demonstrou que provar o driver consumido e retirement isoladamente
não comprovava a composição quando o cache surgia depois. O PR #481 foi
integrado no merge `f78f5bc4`; a autoridade V3 produtiva e o request ordinal 02
foram materializados, autorizados e consumidos uma única vez. A transação encerrou
com journal `303822bf…228b`, save único, marker, retirement zero-action e lock
ausente; V3 permanece recuperação excepcional, não rota normal.

Essa negativa não é inédita: a seção 6 de
`docs/reviews/CONVERTA_E1_4_CONTINUIDADE_E_LICOES_2026-11-13.md` registra o mesmo
predicado em `fa10f4f5`. O diferencial de 95FD é o pacote 3/3 associado a
`consumedControlPlaneExecution`. A qualification deve partir desse precedente,
recuperar suas negativas, comparar o perfil atual e seus consumers e só então
provar a lacuna em composição. A rota V2 normal sela o inventário vivo após
activation sem passar por `FAILED`; a V3 excepcional autentica journal, request e
evidências da negativa pré-save. Nenhuma fotografia sem cache autoriza inferir o
estado na fronteira de finalize.

A qualification inclui a disposição administrativa dos control planes. Antes de
publicar ou consumir seu request, autenticar a árvore física integral contra Git:
bytes, modos, owner/group, paths, ausência de symlink e `physicalTreeSha256`.
`git status` limpo não prova igualdade de modos. Divergências necessárias à
execução privada devem ser enumeradas em conjunto e autorizadas nominalmente antes
do consume; não usar `chmod` genérico. `resolve-failed-consume` existe somente para
recuperar negativa pré-efeito com failure receipt real e tentativa durável, nunca
como primeira rota planejada. Encerramento Git usa worktree remove sem força e
CAS/lease explícita; falha remota não autoriza repetir efeitos locais concluídos.

O produtor registra obrigatoriamente no contrato da geração o único overlay operacional admitido,
`api-runtime/.data`, como `PRIVATE_DATA_NEVER_RETIRE/ACTIVE_DEPENDENCY`. O preflight
autentica contrato, raiz física, confinamento, owner/group e modo `0755` (leitura e
travessia para grupo/outros, sem escrita); pacote e índice jamais contêm o overlay.
O conteúdo interno pode mudar sem mascarar qualquer drift fora desse subtree. Essa
compatibilidade não substitui a migração futura dos dados para persistência externa.
`privateDataPolicy` sem a declaração fechada `privateDataOverlay` é `DENY`. A única
compatibilidade anterior é a continuação `finalize` da transação `0fdec` já aberta,
por manifesto privado autenticado e vinculado ao contrato, intenção, transação,
aceite, `saveCount=0` e identidade física observada; ela não pode iniciar preflight.

Uma intervenção P0 posterior à ativação não é continuidade de deploy. Quando ela
reinicia exclusivamente o registro worker já selecionado, sem `--update-env`, save,
API ou frontend, o finalize nominal continua negando drift. A continuação R1 sem
restart preserva o contrato e a identidade originais, sem authority temporal nem
variáveis excepcionais. Quando houve o P0, a única exceção é a continuação R2
sucessora fechada: evidência privada do restart, journal negativo
`FAILED/recoveryAction=finalize/saveCount=0`, marker ausente, lock idêntico,
transação/release/target/componentes `api,worker`, request e acceptance originais e
identidades worker anterior/posterior são autenticados em conjunto. PID, start ticks
e restart count podem avançar uma única vez; runtime, paths, argumentos e ambiente
permanecem iguais. A representação PM2 comprovada `merge_logs: null → true` é aceita
somente nesse par e não relaxa qualquer outro campo. Novo drift, replay ou restart
não autorizado é `DENY`; presença parcial da authority também nega. Preflight,
activate e acceptance não são repetidos em nenhum dos dois perfis.

O encerramento é determinístico e limitado ao contrato daquela geração. Ele não
refaz inventário global nem comparação entre todas as releases. Package,
manifest, index, evidências, releases no grafo active/rollback/transitive-return e
qualquer `PRIVATE_DATA_NEVER_RETIRE` são invariavelmente preservados.

No primeiro cutover durável, a fotografia operacional de entrada continua sendo
histórica: `activeReleases` e `immediateRollbackReleases` provam a última ativação
concluída. O plano temporal do runtime schema 6 prova separadamente a predecessora
selecionada, a candidata instalada e o rollback durável compatível. O preflight
não pode exigir que esses papéis futuros já constem do grafo; ele autentica a
coerência interna do grafo histórico, a seleção física corrente e as autoridades
do plano. Journal e estado operacional sucessor só passam a provar novos papéis
depois dos respectivos efeitos canônicos.

Rollback terminal não converte o Gate V5 nem o manifesto compilado em autoridade
descartável. Uma tentativa sucessora preserva esses bytes e publica somente uma
autoridade administrativa autenticada: journal anterior `ROLLED_BACK/RECOVERED`,
aggregate ausente, predecessora restaurada, operação nova, plano V2 e V3 novos,
mesmos destinos/tenants e fontes estritamente reduzidas. Fotografia, seal e
aggregate anteriores não são reutilizáveis. Essa sucessão é negada se ampliar
escopo, alterar artefatos, raiz, rollback ou anonimização; o reconciliador usa
CAS sobre destinos parciais e mantém receipts da tentativa anterior históricos.
O root sucessor é o root efetivo do driver, cada fonte pertence à release global
autorizada e a dívida de dependência só se encerra pelo aggregate verificado;
assim acceptance, finalize, retirement zero-action e closure consomem a mesma
prova, sem editar o Gate V5 ou a autoridade compilada.

Contrato temporal de recuperação: antes de `AGGREGATE_VERIFIED`, CB somente
quando segura; de `AGGREGATE_VERIFIED` até `CANDIDATE_API_HEALTHY`, #444 sem
retorno release-local; depois de `CANDIDATE_API_HEALTHY`, somente rollback
durável. `AGGREGATE_VERIFIED` não é o compromisso irrevogável.

1. Produzir e validar um único pacote imutável no builder autorizado com
   `converta-release.py build|verify`. Na alternativa externa, transferir uma cópia
   do mesmo pacote, reconferir os hashes na VPS e verificar antes de instalar.
2. Instalar com `converta-release.py install` em raiz nova e verificar a release
   inerte. Para origem externa, [qualificar o vínculo entre os hosts](backlog/DEPLOY_PREPARATION_PREFLIGHT_CONVERGENCE_2026-10-29.md#build-externo-e-qualificação-entre-hosts)
   antes do preflight. O veredito de instalação cobre apenas a integridade local.
3. Adquirir o lock global e capturar dump PM2 e definições completas de retorno em
   arquivos privados `0600`.
4. Criar symlinks temporários e promovê-los por rename atômico somente para os
   componentes do escopo. Reiniciar por nome somente os registros PM2 existentes e
   autenticados, sem `--update-env`, preservando os demais e toda configuração privada.
5. Selecionar primeiro a API. Exigir três amostras estáveis, identidade, CWD físico
   da release, entrypoint/hash, Node, socket 3001 e health local/público.
6. Selecionar o frontend em `fork_mode`. Exigir três amostras estáveis, BUILD_ID,
   socket 3000, Login, Inbox, CRM e asset `_next`.
7. Confirmar o worker inalterado ou, quando impactado, selecioná-lo na mesma release e
   provar identidade e estabilidade. Executar somente smoke GET/read-only. Aceite
   autenticado tenant-scoped é gate humano separado quando não houver sessão
   automatizável autorizada.
8. Executar `pm2 save` exatamente uma vez, somente depois dos gates e do aceite
   aplicável. Conferir dump regular, modo real `0600` e SHA-256.
9. Criar o marker `DEPLOYED` apenas depois da validação do dump.

### Fronteira entre produção e ativação

`converta-release.py` oferece `build`, `verify` e `install`. O build exige worktree
limpo no target, toolchain previamente autenticada, saída exclusiva e
`SOURCE_DATE_EPOCH`; executa Prisma antes da API, frontend uma vez e, no perfil
3/3, npm/Prisma/build do worker uma vez, selando os componentes completos. Seu
`index.sha256` usa exatamente o schema v1 conferido por `converta-deploy.py`, e o pacote só é publicado após
fechamento, teste xz/tar, extração independente e comparação integral.
O repositório de build deve ser descendente estrito da raiz `build-worktrees` da
política versionada autenticada; uma raiz redefinida no snapshot ou um checkout
externo são negados antes do primeiro npm.

O manifesto registra target, release, componentes, toolchain, BUILD_ID, hashes dos
entrypoints API/worker, índice e campos determinísticos. Caches, `.env`, Git, logs,
evidências, uploads e symlinks externos são negados. O produtor não
possui rede produtiva, PM2, banco, Meta, configuração privada ou seleção de runtime;
essas responsabilidades pertencem à operação de ativação após autorização.

O precedente `fa10f4f5` autentica Node `v20.20.0`/npm `10.8.2` e export receipt
`012103fd…a6bb`. Em `ed74c483`, a primeira geração falhou antes da toolchain porque
o shell herdou Node 22; suas evidências foram preservadas e a sucessora independente
repetiu a prova de ambiente antes de `open`, construiu/verificou 3/3 e chegou a
`EXPORTED/AUTHORITY_EXPORTED`, receipt `c7e97d09…6cbb`. Nenhum desses fatos equivale
a upload, instalação ou deploy.

O modelo é **build once / promote the same artifact**. Builds Next independentes
podem produzir BUILD_ID diferente sem invalidar o produtor; apenas um build é
designado canônico. O empacotamento do mesmo payload congelado é byte a byte
reprodutível, e o SHA-256 do `.tar.xz` identifica o transporte. Transferência,
extração, retry e ativação reutilizam esse mesmo pacote. Reconstruir, mesmo no mesmo
commit, produz outra release com novo BUILD_ID, manifesto, índice e hashes.

### Readiness depois da seleção PM2

`online` no PM2 comprova que o processo foi iniciado; não comprova que a aplicação
já abriu seu socket. O fluxo dirigido exige três amostras consecutivas estáveis
após o restart do registro existente. O observador versionado
`scripts/pm2-definition-control.py wait-readiness`, quando utilizado, fixa prazo monotônico de 30
segundos e polling de no máximo 500 ms; seu uso não reautoriza o
driver histórico de seleção.

Cada amostra vincula PID, start ticks, identidade imutável da release, symlink
`/opt/re7online/current/<componente>`, listener IPv4 ou IPv6 e cadeia de propriedade
do socket. O proprietário precisa ser o PID PM2 (`DIRECT`) ou descendente contínuo
dele (`DESCENDANT`); daemon/ancestral, listener estrangeiro e múltiplos listeners
são negativas nominais. Mudança de PID reinicia a contagem de estabilidade dentro
do mesmo prazo. Ausência temporária do listener apenas continua o polling.

Health local e público são consultados somente depois das três amostras de socket.
O prazo expirado produz `READINESS_TIMEOUT:<component>:<port>` e obriga o retorno
pelas definições autenticadas, sem `pm2 save`, marker `DEPLOYED` ou segunda tentativa.
Os tempos monotônicos, total de amostras e resets de estabilidade são persistidos
sem ambiente ou segredos. API e frontend usam prazo de 30 segundos.

Uma negativa com zero amostras deve conservar a causa interna exata anterior ao socket;
o coordenador não pode substituí-la apenas por uma classificação genérica. Diagnóstico
posterior lê a evidência da tentativa encerrada e não reexecuta seleção/restart.

A integração do observador pertence a executor versionado, persistido e autenticado.
Bash inline não pode controlar janela: ele perde identidade revisável, linhas, comando
falho e, como comprovado na tentativa d436 de 26/10, pode descartar o relatório nominal.
O contrato mínimo é relatório `--report` mais stdout/stderr privados e duráveis; a
ausência de qualquer um em falha resulta em `READINESS_OBSERVABILITY_DEFECT`.

O observador versionado pode ser usado sem duplicar sua lógica. As duas tentativas
do driver encerradas em 24/10 permanecem como evidência histórica. O
`scripts/converta-deploy.py` vigente foi alinhado ao procedimento comprovado: usa os
registros PM2 existentes, caminhos fixed-current, restart sem `--update-env` e
readiness versionado com relatório durável. Não executa `pm2 delete/start` nem exige
bindings de definição para essa ativação.

## Definições PM2

**Metadados de introspecção do PM2 nunca são uma definição executável.** Saídas de
`jlist`, dumps, `pm2_env`, `pm2_env.env` e `/proc/<pid>/environ` servem somente para
observar o estado. Elas não podem ser espalhadas em um descritor de aplicação.

Toda definição nova usa o contrato versionado de
[`scripts/pm2-definition-control.py`](../../scripts/pm2-definition-control.py):

- `name`, `script`, `args`, `cwd`, `interpreter`, `exec_mode`, `instances`,
  `namespace`, políticas de restart/ready, `node_args` e logs são estrutura
  explícita;
- a request escolhe somente um subconjunto da allowlist por componente versionada
  no repositório; estrutura e valores vêm do artefato-fonte privado canônico e nunca
  entram em relatório ou stdout. O worker é a exceção mais restritiva: como sua
  definição é substituída por `delete/start`, o request deve selecionar o conjunto
  funcional completo de 17 nomes, sem omissão ou acréscimo;
- a allowlist separa `common`, `candidate` e `rollbackCompatibility` por componente.
  Compatibilidade de retorno não autoriza uso no candidato nem em releases futuras;
  inventário sanitizado dos nomes presentes nas duas fontes é gate obrigatório antes
  de alterar a allowlist;
- chaves estruturais, internas `pm_*`, `PM2_HOME` e `NODE_APP_INSTANCE` são negadas
  no namespace de ambiente após normalização segura de nome;
- o SHA-256 dos bytes de cada artefato-fonte é confrontado com um hash autenticado
  externamente. O digest da configuração não é autenticação da fonte;
- candidato e retorno são construídos separadamente e `validate-pair` exige papéis,
  requests, arquivos-fonte, proveniências e identidades imutáveis de release
  criptograficamente distintos. A definição PM2 pode ser idêntica entre os papéis
  quando usa `/opt/re7online/current/<componente>`; a seleção da release é provada
  pelo manifesto, hash da árvore, BUILD_ID ou hash do entrypoint e destino resolvido
  do symlink. O retorno parte da última fonte autenticada e comprovada, nunca do
  candidato nem de introspecção;
- antes da janela, ambos precisam iniciar em `PM2_HOME` isolado e portas alternativas.
  A prova compara o arquivo pretendido, o descritor carregado, o processo real,
  socket/health, BUILD_ID, serialização e restauração do retorno. A prova mantém
  `pm_cwd`/`pm_exec_path` lexicais sob `/current`, valida `realpath(__filename)` e
  `/proc/<pid>/cwd` dentro da release esperada e trata `/proc/<pid>/exe` somente como
  identidade do interpretador;
- somente definições privadas regulares `0600`, criadas em destinos novos, podem ser
  consumidas.

Para a API do primeiro cutover durável, a fonte executável histórica autenticada
pode continuar release-local: ela é autoridade de estrutura e ambiente, não o
destino a executar. O produtor projeta candidata e rollback para
`/opt/re7online/current/api` e exige que o PM2 vivo já use exatamente esse caminho
estável. A closure OBS2 histórica é aceita somente quando os dois vínculos reais
`activeCandidateUsesCurrentObs2=true` e `activeDumpUsesCurrentObs2=true` estão
presentes (ou quando a geração posterior fornece o vínculo agregado equivalente).
Metadados históricos fechados são registrados por nome e excluídos da projeção;
variáveis declaradas como apenas da fonte histórica devem estar ausentes no PM2
vivo. Chave desconhecida ou reaparecimento de variável retirada é `DENY`.

O produtor também respeita a versão do manifesto instalado. Schema 2 exige a
request de persistência durável privada e seu SHA-256, e encaminha ambos ao
`converta-release.py verify`; schema 1 nega esse argumento. Assim, autenticar a
fonte PM2 nunca contorna Gate V5 nem reduz a verificação física da candidata.

Os precedentes são cumulativos: PR #199 separou estrutura/ambiente/proveniência;
#200 fechou allowlists por papel; #207 autenticou manifesto privado e fontes; #231
materializou bindings; #233 dispensou bindings quando não há substituição de
definição; #401 acrescentou o worker e rollback. O gate sucessor cobre a dependência
que #401 não exercitou: produtor real de fixture, projeção privada, materializador,
`validate-pair` e preflight do consumidor no mesmo teste. Um perfil não pode ser
admitido se qualquer produtor exigido pelo consumidor estiver ausente.

Os logs possuem duas identidades: `out_file`/`error_file`/`merge_logs` pertencem à
definição canônica; `pm_out_log_path`/`pm_err_log_path` pertencem à identidade
runtime. Para PM2 `6.0.14`, com `merge_logs=false`, o sufixo final `.log` ou
`-<número>.log` vira `-<pm_id>.log`; sem `.log` e `/dev/null` não mudam. Com
`merge_logs=true`, o caminho efetivo deve ser idêntico ao configurado. Qualquer outra
alteração nega o gate.

Para o frontend, `fork_mode`, uma instância, launcher explícito e argumentos
estruturais `start -p <porta>` são obrigatórios. `env.args` é sempre uma colisão e
nega a preparação antes de qualquer processo. O scope `production` fixa a porta
`3000`; o scope `isolated-test` nega as portas produtivas `3000` e `3001`.

O socket é válido quando pertence ao PID PM2 ou a um descendente comprovado por
uma cadeia contínua de PPIDs. Um socket pertencente ao daemon PM2 não comprova a
identidade do frontend. Igualdade direta entre PID PM2 e socket também não pode ser
exigida quando o launcher comprovado cria descendente legítimo.

O registro estruturado representa essa prova com `socketOwnerRelation` (`DIRECT`
ou `DESCENDANT`) e `socketOwnerChain`, ordenada do proprietário do socket até o PID
do processo de aplicação registrado pelo PM2. A cadeia nunca termina no daemon PM2.

## Retorno

Antes do primeiro efeito, preservar as definições PM2 completas, incluindo cwd,
script, interpreter, argumentos, ambiente, controle/run frontend e políticas de
log. Em negativa:

1. restaurar as definições anteriores de frontend e API;
2. restaurar ou remover os symlinks conforme o snapshot inicial;
3. validar identidades, sockets, health e worker;
4. não executar `pm2 save` nem tentar novamente.

`ROLLED_BACK` só pode ser declarado depois da restauração comprovada. Falha em
qualquer comando de retorno mantém a execução em falha.

## Mecanismos obsoletos

Os itens abaixo são históricos e **não utilizáveis**:

- build dentro do checkout/runtime ativo ou concorrente sem capacidade comprovada;
- checkout produtivo como runtime ou destino de build/cópia;
- `scripts/deploy-normal-release.sh` e seu fluxo de cópia para o runtime ativo;
- pipeline experimental da PR #190;
- frontend Next em `cluster_mode`;
- gate que exige socket diretamente no PID PM2 sem considerar launcher/descendência;
- observador ou executor de ativação temporário em `/tmp`, inclusive polling de
  socket com amostra única logo após `pm2 start`;
- Deploy V2, controles single-use e preparações de incidente como rota normal.
- Preparações volumosas sem `preparationArtifacts` autenticado e lifecycle `OPEN`
  antes da alocação quando usam o adapter versionado. Schema legado continua
  compatível. A fronteira de equivalência é o scope; reservas abrangem somente a
  `reservationRoot` comum sob o lock do adapter. Produtores históricos/manuais não
  são tecnicamente interceptados por esse contrato.

## Histórico de produção — observação de 28/10/2026 (superada)

Naquela observação histórica, a produção usava a topologia abaixo. Outra fotografia
histórica posterior registrou API 754281d3 / frontend aa9527cc / worker e2e7;
consulte CURRENT_STATE.json e o registro ativo para as identidades atuais.

- API: target `708f018cb853a06fd6f0f1d5d920b8b35d8fb06a`, release
  `immutable-708f018c-vps-20261027T152109Z`;
- frontend: target `b96eb779f4ce091a79cf67e97bcd25be255e1af3`, release
  `immutable-b96eb779-vps-20261028T025159Z`, BUILD_ID
  `jRFzvE9WaHEtDCwGbV-EH`;
- worker: processo anterior preservado, sem restart.

O registro operacional ativo do frontend é
[`CONSENT_VISIBILITY_FRONTEND_AA9527_2026-10-29_DEPLOYED_SANITIZED.json`](releases/CONSENT_VISIBILITY_FRONTEND_AA9527_2026-10-29_DEPLOYED_SANITIZED.json).
O registro histórico que autenticava a API e a implantação técnica de mídia era
[`FIXED_CURRENT_708F_2026-10-27_DEPLOYED_SANITIZED.json`](releases/FIXED_CURRENT_708F_2026-10-27_DEPLOYED_SANITIZED.json).
Não se deve forçar um único release ID sobre componentes que foram promovidos em
janelas diferentes.

O frontend b96 foi aceito técnica e visualmente e encerrou em
`DEPLOYED_SANITIZED`, com um único `pm2 save`, retenção 3/3 e lock liberado pelo
protocolo privado. O dump final é
`67c31a1fbd95178a27be2fb248ab3c039352f3ae16c612a780096b6294d2285f`.
A omissão de `instances` no dump tem duas regras distintas: API/frontend
vivos com `instances=1` equivalem à omissão somente no PM2 6.0.14 autenticado,
`fork_mode` singleton e com os demais campos idênticos; worker ausente/nulo nos
dois lados é comparado sem normalização.

Para o ambiente permitido, o comparador PM2 6.0.14 decide por presença, não por
truthiness: a chave existente no topo do registro prevalece, inclusive quando vale
`false`, `0`, string vazia ou `null`; `pm2_env` é consultado somente quando a chave
está ausente no topo. A regra vale igualmente para API, frontend e worker, não amplia
o conjunto fechado de variáveis e mantém qualquer divergência real como `DENY`.

A guarda de campanhas permanece aberta na geração 41, sem tarefas ou fault. IMAGE,
VIDEO e agendamento passaram; não há repetição pendente. Multilote e aceites específicos
permanecem frentes separadas. Fonte: relatório do Codex local encaminhado pelo owner;
não é inspeção viva feita pelo editor documental.

## Histórico e retorno — observação de 24/10/2026

O registro estruturado vigente é
[`TEMPLATE_ADMIN_SYNC_ORDERING_2026-10-24_DEPLOYED.json`](releases/TEMPLATE_ADMIN_SYNC_ORDERING_2026-10-24_DEPLOYED.json).
O target `d7de6453aeab6d117e8d79a1dc3a0722875f39cc` roda na release
`immutable-d7de6453-vps-20261024T221500Z`; API e frontend usam `/current`, e o
worker anterior foi preservado. O BUILD_ID é `PkRjG2UDVfxCmwp-DKMQz`. O build único
ocorreu na VPS em worktree isolado por decisão explícita posterior ao upgrade de RAM.
A ativação usou troca atômica dos symlinks e restart dos registros existentes sem
atualização de ambiente. O dump final é
`5d9ae04d6df29856318992638a66deccd29a68719c129be47453d4fd4b757e13`.

A API e todas as telas previstas passaram em smoke GET-only; houve um único
`pm2 save` depois do aceite. Nenhuma migration, SQL, chamada Meta ou envio ocorreu.
A configuração tenant-scoped de Meta App ID permanece pendente em janela própria.

## Registro operacional histórico da API — superado por 911a9708

Na observação encerrada em 30/10, a API ativa da Tendência era autenticada por [TENDENCIA_HANDOFF_FA63994A_2026-10-30_DEPLOYED_SANITIZED.json](releases/TENDENCIA_HANDOFF_FA63994A_2026-10-30_DEPLOYED_SANITIZED.json); frontend aa9527cc e worker e2e7f17a permaneciam selecionados por componente. Esse registro histórico é owner-relayed e não substitui as provas privadas da VPS.

O fechamento posterior API+frontend da campanha integral está autenticado por
[`CAMPAIGN_AUDIENCE_INTEGRAL_911A9708_2026-11-02_DEPLOYED_SANITIZED.json`](releases/CAMPAIGN_AUDIENCE_INTEGRAL_911A9708_2026-11-02_DEPLOYED_SANITIZED.json).
A release 911a9708 substituiu API e frontend, preservou o worker e terminou com
retenção 3/3; agora é o retorno autenticado da geração 785bde80.

O fechamento anterior está documentado em
[`CAMPAIGN_UNCERTAIN_CONTINUATION_36B94C6D_2026-11-08_DEPLOYED_SANITIZED.json`](releases/CAMPAIGN_UNCERTAIN_CONTINUATION_36B94C6D_2026-11-08_DEPLOYED_SANITIZED.json).
A release 36b94c6d ativou API+frontend, preservou worker e retorno 17cc77a8,
executou um único `pm2 save` e encerrou retenção 3/3. A custódia de controle sucessora encerrou em `SANITIZED` em etapa própria. A posição 3
da campanha nov.02 foi reconciliada pelo plano pós-cancelamento `0ba28239…`, o
receipt foi verificado e a tarefa arquivada sem reenvio. A nov.03 permanece
cancelada, com o ordinal 588 em `unknown`. O plano `afaf9831…` foi aplicado
e a tarefa arquivada. A reabertura geral foi executada por CAS separado e a
guarda está aberta na geração 47. O [registro de campanhas](CAMPAIGN_OPERATIONS_READINESS.md#campanha-teste-nov03--resultado-de-submissão-desconhecido)
documenta os efeitos de cada etapa.
# Fronteira de recuperação de lifecycle

Um estado de dívida não é uma autorização implícita de retry. O produtor que
aceita `RETENTION_DEBT` deve demonstrar que seu consumidor privilegiado aceita
o mesmo estado. A sucessão V2→V3 do observador fecha essa interface apenas para
a negativa pré-efeito da A+B e mantém o caminho normal comprovado pela
CB3721D4. Da mesma forma, uma falha terminal de `consume` é resolvida por uma
operação versionada própria, nunca por replay do efeito original.

A sucessão não reescreve o comando selado pelo executor exportado: uma
autoridade separada liga executor histórico, consumidor sucessor e argv exato.
A autorização de retomada é consumida duravelmente antes da observação
privilegiada; negativa pré-efeito não devolve a autorização ao operador. A
resolução de `consume` publica tentativa antes da normalização e retoma por seus
checkpoints físicos até receipt e closure.

Os control planes `530af3c10fa5`, `66659988e49c`, `45bac40b5867` e
`9177fa7b13c9` possuem closure terminal autenticada. O builder A+B também terminou
`SANITIZED/CLOSURE_RECORDED`; seu receipt real complementa o journal produtivo
histórico sem reescrevê-lo.
## Compatibilidade ponta a ponta e fechamento administrativo

Uma fase só está qualificada quando sua saída física satisfaz o consumidor real
da fase seguinte. A prova deve atravessar materialize → consume → driver privado
→ preflight → activate → acceptance → finalize → closure; marcadores de schema ou
testes isolados não substituem essa passagem. Estado operacional vigente, plano
futuro, tentativa journaled e estado posterior ao commit são autoridades
distintas.

O deployment A+B confirmou três regras permanentes: o grafo histórico não antecipa
papéis futuros; o control plane consumido precisa de identidade independente de
`.git`; e uma transação terminal só admite sucessão administrativa explicitamente
autorizada, sem alterar artefatos compilados. A recuperação de lifecycle deve
consumir `AUTHORIZE_ONCE` antes do observador privilegiado, sobreviver a negativa
pré-efeito e negar replay, drift ou efeito parcial.

Closure operacional e saneamento Git são fases separadas. Custódias, receipts,
refs de auditoria, worktrees dirty, stashes, branches não integradas e lifecycles
históricos permanecem até disposição específica. O estado corrente e os hashes
terminais estão no
[registro A+B](releases/CONVERTA_AB_5C67AEE4_2026-11-29_DEPLOYED_RETENTION_CLOSED.json)
e no manifesto administrativo de 29/11/2026.

## Continuidade permanente do Inbox

O estado de leitura é superfície operacional, não payload da release. Qualification,
admission, preflight, activation, acceptance, finalize, retirement e rollback usam
o gate existente. `rollback` é derivado da transação e não é acrescentado aos
requests históricos. Acceptance agrega 14 evidências rastreáveis e distingue
AUTOMATED, INTEGRATION, OPERATIONAL_READ_ONLY e HUMAN; evidência humana jamais é
inferida. Uma release fora do Inbox continua responsável por provar preservação.
O perfil é fixado por SHA e cada resultado é semanticamente vinculado ao requisito,
cenário, execução, release, target, escopo e transação. Runtime schema 6 não pode
contornar acceptance V2 omitindo `durablePersistence`; V1 é compatibilidade histórica
estrita. A regressão visual abre a página real em Chrome/CDP; troca de release e
rollback são provas distintas do driver vinculadas à apresentação, não efeitos
atribuídos ao navegador.

`AGGREGATE_VERIFIED` torna irreversível a escolha da família de recuperação: evidência
agregada posterior ausente ou divergente é qualificada no rollback authority e somente
permite recuperação durável, nunca retorno release-local. Após commit, essa recuperação
preserva a evolução viva legitimamente escrita.

## Admission, capacidade e composição pré-build

Admission e capacidade são autoridades semânticas, não blobs opacos. Seus
schemas, conteúdo e hashes são validados antes de `OPEN` e passam a integrar o
lifecycle e o contrato do builder. Depois da alocação, não podem ser substituídos
por re-admission; uma correção exige preservar a geração e criar sucessora. O
Gate V5 autentica como candidate root o destino definitivo do host consumidor,
`/opt/re7online/releases/<release-id>`, nunca a raiz física do builder. Runner e
`candidateStorage` derivam desse destino. Admission, build, verify, instalação e
handoff reabrem o mesmo Gate e SHA; o handoff usa o schema exigido pelo manifest
compilado. A+B é o precedente Gate V5/manifest schema 2; sua admission histórica
é tratada separadamente. O manifest schema 1 de `7f8870f4` não comprovava essa
interface.

A matriz de componentes percorre dependências transitivas. Arquivo não alterado
diretamente pode exigir promoção quando importa uma superfície compartilhada.
Qualification só fecha quando produtores e consumidores reais formam a mesma
cadeia — inclusive materializador, wrapper, driver consumido, PM2, marker e
retirement canônico — e não quando testes isolados apenas passam individualmente.
O precedente consolidado e suas negativas estão na
[retrospectiva 95FD](REPORTS_RELEASE_RETROSPECTIVE_2026-12-03.md).
