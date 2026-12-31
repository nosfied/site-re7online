# Relatórios gerenciais — retrospectiva da geração 95FD82B9 e continuidade 9B1B0FA7

## Homologação controlada no Demo — 30/12/2026

No recorte 11h07–11h30 UTC−03, houve três conversas, três ciclos Visual Flow
e dois fechamentos com responsáveis distintos. A Web Session processou as 16
entradas; repetir a opção de Registro no mesmo ciclo preservou uma escolha
inicial. O Owner aceitou o detalhe por contato e o consolidado no Demo com
ressalvas. O cenário Meta do #525, a consulta HTTP dos dois casos do CRA-PR
e o aceite contratual seguem independentes.

- **A1 — Escopo histórico.** No perfil supervisor, Fiscalização retornou nenhum
  ciclo e um concluído. Antes da leitura de ciclos, Conversas exigia setor no
  cadastro da conversa, que estava nulo. A candidata confere snapshot e
  eventos do mesmo ciclo, setor e fila autorizados. Autoria, escolhas,
  situação e métricas não atribuíveis a ciclos autorizados ficam fora.
- **A2 — Responsável.** O responsável ADMIN ativo ficava fora do catálogo do
  supervisor, e o detalhe mostrava «Usuário removido» na tela e nas saídas.
  A candidata resolve nomes somente para responsáveis em linhas autorizadas
  do tenant. O catálogo e o RBAC de usuários permanecem preservados.
- **A3 — Referência temporal.** Os quadros distinguem a hora da consulta de
  início, evento, fechamento, criação de pesquisa, login e competência.
  Tela, CSV e impressão carregam as referências. Filtros incompatíveis
  com contagem atual exibem «Não aplicável»; zero observado continua zero.
  A data de geração não certifica atomicidade.

Os PRs #486, #495, #506, #507 e #525 preservam unidades, evidência de
participação e compatibilidade das saídas. O espaço inicial da impressão
continua não bloqueante. O #534 foi implantado na 55554CCC em API/frontend.
A CI 1727 confirmou 31 cenários de relatórios no navegador e as regressões
de autoria, escopo do supervisor e histórico legado. A revalidação humana
no Demo após a correção permanece pendente. As competências encerradas
e o worker 44144D3E foram preservados.

### Revisão consolidada do PR #534

- **R1.** O histórico sem snapshot mantém protocolo, início e encerramento
  quando há um único ciclo fechado consistente, o cadastro já autoriza a
  conversa e nenhuma autoridade de estado contradiz esse vínculo. O setor
  permanece identificado como setor do cadastro, sem prova de setor ou fila
  no fechamento. Histórico multiciclo ambíguo sem essa prova não amplia
  acesso. O relatório informa as exclusões no escopo documentado. O caso
  se aplica ao legado anterior aos snapshots, como o recorte de novembro
  do CRA-PR com 199 protocolos operacionais e nenhum snapshot, mantido
  como evidência histórica. A prova reproduziu as duas rotas em
  PostgreSQL isolado; o recorte produtivo não foi reaberto nem recontado.
- **R2.** O agregado ADMIN sem filtros por ciclo preserva o universo e a
  unidade de métricas por conversa, inclusive com ciclo fora do recorte.
  A seleção histórica parcial exclui tempos que não podem ser isolados.
  O subtotal setorial usa apenas conversas agrupáveis. A cobertura expõe
  denominador integral, numerador disponível e exclusões na API, tela,
  CSV e impressão.
- **R3.** Outbounds persistidos na fixture cobrem autoria no ciclo aceito,
  ciclo sucessor fora do setor, identidade divergente, protocolo inválido
  para aquele ciclo e gravação posterior ao encerramento. A atividade só
  incorpora a mensagem ligada ao ciclo autorizado e à sua janela.
- **R4.** A falha local do CSV de concluídos é reproduzível na baseline.
  A fixture lega telefone e lead sem a identidade de canal exigida para
  resolver contato. A saída indisponível é coerente com o contrato de
  privacidade; a expectativa da fixture está desatualizada. Em Satisfação,
  o Chrome alcançava o botão com a autoridade ainda carregando. Na
  baseline foi observado o botão desabilitado imediatamente antes do
  clique. A verificação passa a aguardar a habilitação pelo consumidor
  real, sem mudar timeout, dados sintéticos ou exportador. A suíte de
  navegador concluiu 31 verificações no checkout corrigido. A limitação
  histórica registrada no aceite funcional permanece preservada.

## Auditoria residual CRA-PR — 22/12/2026

A evidência externa sanitizada de novembro confirmou paridade dos 199 protocolos
entre Conversas e Automação, 185 contatos disponíveis, 14 indisponíveis e canal
lógico WhatsApp. Os quatro formatos compartilham os mesmos campos e passaram
quanto à consistência. Os PDFs têm, respectivamente, uma página de visão geral,
12 de Conversas, 11 de Automação e duas de Atendentes. O consolidado gerencial
não foi apresentado e permanece `NOT_OBSERVED`.

Os 199 ciclos de novembro são anteriores ao ledger prospectivo implantado na
9B1B. Não há eventos de participação, escolha operacional ou escolha de setor,
snapshots concluídos ou atividade humana atribuível. Assim, o relatório
corretamente expõe autoridade insuficiente; o setor “Automação” apenas descreve
o runtime BOT legado. Uma amostra de outubro comprova o detalhe concluído por
contato; novembro não possui linha legítima que pudesse ser fabricada. Essa
amostra é evidência técnica dos campos do consumidor. O aceite agregado por
atendente permanece `PASS`; o aceite humano específico do detalhamento por
contato está `PENDING` e não é inferido da amostra.

A verificação prospectiva encontrou 74 participações gravadas sem
`conversationId`: 29 legadas antes da ativação produtiva do PR #495 e 45
`VISUAL_FLOW` posteriores. São 74 ciclos distintos afetados, não uma conversão
presumida de eventos em ciclos; o recorte completo contém 169 eventos e 101
ciclos. `persistAutomationParticipation()` admite o campo nulo e o chamador Meta
fornece `directConversationForInbound?.id ?? null`; depois,
`loadConversationReportCycleAuthorities()` restringe a leitura à lista de
conversas candidatas e ignora os nulos. A nova prova do primeiro inbound visual
reproduziu a falha na baseline. O delta mínimo aguarda
`persistConversationSafe()`, reutiliza `persistedConversationAuthorityIds` e
passa no consumidor HTTP real. O produtor preserva os fences históricos do PR
#495: somente resposta confirmada, handoff aceito ou conclusão legítima sem
resposta autoriza a projeção gerencial; janela fechada e rollback mantêm zero
participações. A ausência de autoridade antes da primeira tentativa é postergação,
não licença para repetir uma escrita que já falhou. O delta foi integrado pelo PR
#525 e implantado tecnicamente na API 12A, sem backfill. A prova de integração
reutilizável está no
[primeiro inbound Meta Visual Flow](../../apps/whatsapp-agent/src/whatsapp/webhookApiWebWindow.test.ts#L1073):
PostgreSQL isolado, resposta HTTP com `automationProven=true` e perfil
`VISUAL_FLOW`, além de uma única participação após replay.
A [leitura produtiva de 26/12](CURRENT_STATE.md#cra-pr--observação-prospectiva-da-automação-na-api-12a--26122026)
comprovou dois vínculos naturais no banco. A resposta HTTP produtiva para esses
casos segue pendente. O finalize 12A registrou `NOT_OBSERVED` à época.

O achado `PRINT_FIRST_PAGE_WHITESPACE` passa a cobrir Conversas, Automação e
Atendentes, sem bloquear uso. O CSV integral de Conversas mantém os campos
técnicos herdados do produtor HTTP por decisão do PR #486; a simplificação de
apresentação permanece demanda residual, não correção incidental.

## Candidata P1 de paridade tenant-facing — 13/12/2026

Esta seção registra trabalho em revisão e **não** declara implantação. A
candidata frontend reutiliza os consumidores consolidados pelos PRs #495,
#499–#501: projeções sanitizadas, fotografia/readback de exportação, HTML e
impressão nativa, um único par CSV/impressão por aba e saídas consolidadas
separadas.

O diagnóstico material foi uma composição de apresentação, não uma divergência
do algoritmo contratual: a aba Medição mantinha um mês interno independente do
filtro visível; o detalhe receptivo já presente em CSV/PDF não era renderizado
na tela; avisos técnicos permanentes competiam com o resultado; e tabelas não
expunham sistematicamente o total de seu recorte. A correção candidata usa a
competência visível como única autoridade mensal e autentica as fronteiras pelo
perfil declarado pela própria projeção: `contractual_read_model` usa
`America/Fortaleza`, enquanto `technical_ledger` histórico preserva UTC. Não há
classificação por tenant. Respostas assíncronas superadas são ignoradas e o PDF
nega fotografia diferente da exibida. O consolidado deriva a competência
candidata do intervalo operacional mensal explicitamente selecionado, consulta
essa autoridade e só incorpora Medição após validar suas fronteiras e fotografia;
portanto não depende da última competência visitada na aba. Em recortes parciais
ou multimensais orienta a exportação pela aba Medição.

Os rodapés de tela e impressão e os totais contextuais do CSV obedecem ao mesmo
modelo: soma apenas para grandezas aditivas; total deduplicado da projeção para
agrupamentos sobrepostos; `Total de registros detalhados` para detalhe analítico;
total contratual separado do número de linhas disponíveis; e
`Indisponível` quando a unidade contratual não está comprovada. A seção
tenant-facing “Escolhas iniciais comprovadas” não retorna. Preços, provider,
transporte e memória financeira privada continuam ausentes.

O fechamento residual preserva as distribuições individuais de satisfação por
nota, atendente e setor nas três saídas, usando diretamente as distribuições e
totais da autoridade sem reconstruir média ou percentual por soma. Conversas
atribuídas permanecem deduplicadas por `conversationId` quando o detalhe é
integral; detalhe truncado usa a autoridade completa do atendente selecionado ou
rotula explicitamente o alcance como “linhas exibidas” quando essa autoridade não
existe. Ciclos/protocolos detalhados continuam uma grandeza distinta.

Fronteiras preservadas: nenhuma alteração em API/worker, schema, migration,
billing ou configuração; nenhuma operação `INITIALIZE`, `UPDATE_OPEN`,
`CLOSE_COMPETENCE` ou `RECTIFY_CLOSED`; e nenhuma mudança nos resultados
autenticados CRA-PR (15/0, 208/0 e 221/256; novembro exato R$ 162,4756752). A
produção permanece API CB2CB40E, frontend 3E1E46F9 e worker D3C32FE1 enquanto a
candidata aguarda revisão independente.

## Complemento D3C32FE1 — prevenção da divergência da autoridade de capacidade — 10/12/2026

A D3C32FE1 está ativa 3/3 e encerrada operacionalmente; esta nota não reabre a
implantação. Na retenção administrativa, o helper V4 negou antes da intent porque
o capacity contract físico preservado era semanticamente válido, porém não estava
na serialização canônica exigida pelo consumidor privilegiado. A origem permitia
que admission vinculasse o SHA físico sem negar essa diferença de bytes.

A correção mínima mantém a autoridade histórica e sua projeção distintas: a
continuação excepcional autentica ambas junto de admission, lifecycle, export
`SUCCESS`, geração, target e identidade física, e a sucessão de helper preserva a
V4. O percurso nominal agora nega capacity não canônica na admission antes de
`OPEN` e alocação. A exceção histórica não deve ser reutilizada em novas gerações,
e o consume independente do control plane não é condicionado artificialmente à
closure do builder.

O PR #496 integrou essa prevenção e a closure administrativa consumiu a
continuidade `956d2a51…9b9e`, a sucessão V4→V5 `094f5304…959c` e o helper V5
`3d4d8953…42e`. O resultado terminal foi lifecycle `c4e92856…e045`, journal
`e3cfe5fd…e20d` e receipt `22eee3d9…8ebf`, com 2/2 comandos, raiz e registro Git
ausentes, 3.394.949.120 bytes e 92.208 inodes recuperados e custódia exportada
preservada. O journal produtivo histórico não foi reescrito. O control plane D3
já estava `SANITIZED/CLOSURE_RECORDED` e não foi consumido novamente. A
transformação genérica de autoridade imutável com canonicalização parcial fica
registrada como causa; a continuidade excepcional é precedente de recuperação,
não etapa nominal.

## Release 9B1B0FA7 — estado produtivo terminal e closure administrativa — 06/12/2026

A evolução incremental do PR #483 foi integrada no target
`9b1b0fa757015d81b88f1ae6ef2917cd79d6be66`, tree
`91023b3c447b9a6c684abd2b559317973f52391a`, e a release
`immutable-9b1b0fa7-external-20261205T213545Z` estava ativa 3/3 nessa fotografia
histórica, depois superada por 71432FDD e pela D3C32FE1 integral. A CI pós-merge
`47569021315` passou 4/4. A 95FD passou a retorno imediato protegido; este
complemento não reabre sua closure administrativa.

O acceptance schema 2 `476484ec…0446` foi materializado com evidência técnica
14/14 e manifestação humana limitada a 14 PASS, 0 FAIL e 2 NOT_TESTED. Os itens
não exercitados foram impressão/PDF individual e ausência de repetição do valor
contratual agregado por sessão; o aceite contratual CRA-PR permanece pendente.
O finalize normal V2 terminou pelo sucessor `84fd138e…c4c6`, com request derivado
`667edba5…18a3` e cache V2 `f42f656a…d10b`. O journal produtivo terminal
`bf677818…e3ab` conserva literalmente `DEPLOYED_RETENTION_INCOMPLETE`, o dump é
`fc338498…e4f1`, o marker é `8dec9d9f…336`, `saveCount=1`, o retirement foi
zero-action e o lock está ausente.

O inventariador real `next_image_cache_inventory()` autenticou o cache vivo e a
fronteira de consumo o recapturou no manifesto V2 efetivamente usado. A autoridade
inicial e a derivada permanecem distintas; não se rematerializa retorno sobre
overlay vivo nem se presume que fotografia anterior autentique bytes novos.

A rota normal V2 foi comprovada em produção: checkout sucessor distinto do target,
driver e wrapper autenticados separadamente, consumed execution original
preservada e cache recapturado na fronteira de consumo. Os modos privados usados
na execução voltaram nominalmente a `0644` antes do consume administrativo. V3
permanece recuperação excepcional, não etapa nominal.

Lições permanentes: executar `canonical()`/`binding()` antes de materializar;
qualificar a identidade sucessora antes de `activate`; distinguir request inicial
V2 do derivado; recapturar cache no consumo; distinguir sentinel vazio de lock
canônico; restaurar modos Git antes do consume; e separar journal produtivo
histórico da closure administrativa posterior. Transporte deve ser recuperado e
autenticado antes de efeitos irreversíveis. O refinamento de saída permanece
backlog funcional e não se mistura à closure.

### Matriz terminal qualificada

| Fronteira | Autoridade/consumidor confrontado | Resultado e limite atual |
| --- | --- | --- |
| identidade sucessora | `deploy-control-worktree-materialize.py`, `canonical()`, `stable_contract()` e `binding()` | sucessor 84FD autenticado e consumido; control plane original preservado |
| executáveis | blobs Git de `converta-deploy.py`, `fixed-current-finalization-continuation.py` e `fixed-current-finalize-request-materialize.py` | bytes autenticados; modos Git `0644` restaurados antes do consume; driver `6eff4c6f…a5b10`, wrapper `cc3b68c5…391101`, produtor `64a1ca69…e215` |
| modos transitórios | `load_request()` V2 e lifecycle de consume do control plane | somente driver e wrapper: `0644 → 0600` para materialização/execução e `0600 → 0644` antes do consume; bytes imutáveis, normalização nominal autorizada, readback integral e sem `core.fileMode` |
| cache | `next_image_cache_inventory()` real | manifesto V2 `f42f656a…d10b` recapturado e consumido |
| materialização V2 | `fixed-current-finalize-request-materialize.py` | manifesto V2 e request derivado publicados em destinos exclusivos e consumidos uma vez |
| wrapper e driver | wrapper sucessor + driver sucessor; consumed execution original reaberta separadamente | argv derivado conservou control plane/tree originais e `consumedControlPlaneExecution`; `load_request()` real passou antes da execução |
| save/marker | driver `converta-deploy.py` e PM2 real | um save, dump `fc338498…e4f1`, marker `8dec9d9f…336`, terminal e unlock concluídos |
| retirement VPS | `generation-retirement.py` real | zero-action concluído; receipt `7fa1697a…a6ab`, sem retirada física |
| closure do builder | contract V2 9B1B + lifecycle/export receipt + helper V4 | helper V4 `49c5f6f0…dd74` e sucessão V2 `b215607e…d6e9` consumidos; lifecycle `5c7d08e7…528a` e receipt `aeba7f9c…c42e`; raiz e registro ausentes |
| closure do sucessor | `preparation_artifact_lifecycle.py` + receipt de materialização | lifecycle `325970e7…1278`, receipt terminal `227e8d99…bc2a`, worktree e registro ausentes |

O report privado da instalação V4 autenticou o helper como `root:root 0500`,
SHA-256 `49c5f6f0…dd74`, com `sudoersChanged=false`. A sucessão V2 e o executor
foram consumidos na closure; isso não autoriza reinstalação ou nova sucessão.

Data de corte do complemento 9B1B: 06/12/2026 (Fortaleza).

Estado: `RELEASE_ACTIVE_3_OF_3 / OPERATIONAL_ACCEPTANCE_MATERIALIZED /
REPORTING_ACCEPTANCE_PARTIAL / ADMINISTRATIVE_RETENTION_CLOSED / SAVECOUNT_1 /
MARKER_DEPLOYED / LOCK_ABSENT / PRODUCTION_PRESERVED`.

Em 04/12/2026, a continuação V3 ordinal 02 foi consumida exatamente uma vez e
encerrou o finalize: journal `303822bf…228b`, dump `8ba6bd7d…152`, marker
`fa73c4f9…635`, retirement zero-action receipt/review `d6486e10…8914` /
`aa41ef95…173d` e lock ausente. O journal produtivo histórico permanece
`DEPLOYED_RETENTION_INCOMPLETE`, sem reescrita. Em 04/12/2026, a closure
administrativa complementar quitou a dívida externa: builder e dois control planes
terminaram `SANITIZED/CLOSURE_RECORDED`, com custódias preservadas. O aceite
funcional parcial e seu backlog não foram ampliados.

Este registro consolida a rodada documental e funcional dos PRs #476–#479, a
geração bloqueada `195d4157` e sua sucessora `95fd82b9`. Ele não autoriza build,
preflight, ativação, retirement ou repetição de efeitos.

As causas abaixo são comprovadas pelos consumers/receipts, exceto onde a própria
linha declara limitação. O precedente é a autoridade citada na correção; o efeito
consumido e o estado terminal aparecem no fato/resultado. Nenhuma métrica de
tempo foi inventada: os registros não possuem medição contínua confiável.

## Resultado funcional e composição

O PR #476 fixou CRA-PR como motivador da primeira prioridade funcional sem
hardcoding de tenant. O PR #477 integrou as cinco frentes multitenant de
relatórios, mantendo HTML + impressão do navegador como solução de PDF,
autoridade contratual explícita, RBAC, anonimização e neutralidade de transporte.
O pacote necessário é integral `api,frontend,worker`: o worker importa a
superfície compartilhada de inbound alterada pelo PR #477. O PR #478 comprovou
em isolamento a primeira rota normal de finalize com driver consumido e
retirement zero-action canônico. O PR #479 vinculou admission e capacidade antes
da alocação do builder e fechou a composição entre a raiz física do builder e o
candidate root definitivo do Gate V5 no host consumidor.

## Aceite operacional e ressalvas funcionais

Em 04/12/2026, o Owner decidiu preservar a release atual e não realizar
rollback. A manifestação humana efetivamente fornecida foi:

| Escopo | Resultado humano |
| --- | --- |
| Inbox: lido/não lido | PASS |
| Inbox: atribuição e continuidade | PASS |
| Relatórios por atendente | PASS |
| Continuidade geral | PASS |
| Relatórios de Automação | FAIL |
| Imprimir / Salvar PDF | FAIL |
| CSV | NOT_TESTED |
| Apresentação gerencial | NOT_TESTED |

Nenhuma falha ou ausência de teste acima foi promovida a PASS. O aceite
funcional integral dos relatórios e o aceite contratual CRA-PR permanecem
pendentes.

O acceptance transacional usa outra autoridade: o perfil permanente de
continuidade do Inbox, SHA-256
`0dc6c91a8aac45900c3d5b0e713cfa0f8ee3e7d3527309a7f14f9dc936328569`,
com 14 requisitos obrigatórios. O target exato `95fd82b9` passou a CI pós-merge
`47078669340` (4/4), incluindo browser real, driver, gate durável, isolamento
tenant e contratos do repositório. O readback posterior confirmou current 3/3,
health, banco, quatro sessões produtivas conectadas, raiz persistente e lock da
fase. Portanto, a closure operacional é compatível com as ressalvas funcionais.
O produtor canônico materializou o acceptance schema 2, SHA
`de5745721ed0a5abd565172aec094420a8d4ac0392b23e9e912f24cc6ea17324`,
sem ampliar o aceite humano parcial. O finalize normal foi tentado uma única vez
e negou antes do save; closure e retirement não foram executados.

A matriz reaproveitada pelo consumidor integrado é:

| Requisito permanente | Evidência de integração nominal |
| --- | --- |
| lido permanece lido; não lido permanece não lido; manuallyUnread; nova mensagem; reload/restart; rollback compatível; deploy não muta conversa | `test_post_commit_live_read_state_rolls_back_durably_without_restoring_snapshot` |
| dot não reaparece; atribuição e destino | `CONVERTA_AB_EFFECTIVE_TREE_PASS` |
| shared/assigned; isolamento tenant | `test_cross_host_authorization_relocation_is_closed_and_physical` |
| concorrência legítima de writers | `test_aggregate_reconciliation_requires_complete_individual_receipts` |
| troca compatível de release | `test_v2_authority_is_bound_to_every_canonical_phase` |
| anonimização preservada | `test_live_destination_denies_reintroduced_anonymized_key` |

Essa matriz foi substituída, para a transação efetiva, pelos source reports
físicos, produtores, argv, target, tree e marcadores autenticados na custódia
exclusiva. A authority schema 2 é `c369f426…f18df`, a continuity evidence é
`74ccb058…44b11` e o acceptance resultante é `de574572…17324`.

## Ocorrências e causas

| Ocorrência | Causa comprovada | Resolução e regra permanente |
| --- | --- | --- |
| Ajustes sucessivos do #477 em JSON, CSV, HTTP e UI | produtores e consumidores ainda refletiam contratos anteriores; o relatório técnico podia ser apresentado como autoridade contratual | testar o par produtor/consumidor real, manter `technical_ledger`, `contractualEquivalence=not_proven` e `priceAuthority=not_configured` até existir autoridade |
| Avaliação de alertas Meta cara por evento | o consumidor podia percorrer o mês de mensagens depois de cada evento, inclusive com política desabilitada | short-circuit pela configuração e agregação proporcional, sem expor custos nem bloquear envio válido |
| Regressões CSV | assertions HTTP mantinham cabeçalhos anteriores | atualizar os contratos HTTP reais, preservando isolamento, RBAC, privacidade e ausência de custos internos |
| Percepção temporária de CI ausente no #477 | o evento normal `pull_request/synchronize` ocorreu; houve atraso aproximado de seis minutos e consistência eventual entre endpoints. Reboot, reconstrução da worktree e autenticação do push não impediram o evento | consultar o mesmo HEAD nos endpoints de run/checks e aguardar convergência delimitada; não criar commit vazio, branch/PR redundante nem transferir workflow técnico ao Owner sem impedimento real. Assinatura SSH e autenticação de publicação permanecem distintas |
| Reinício inesperado da máquina local | atualização do sistema interrompeu a sessão e eliminou contexto efêmero | reconciliar worktree, HEAD, tree, assinatura, processos e efeitos antes de continuar; nunca inferir conclusão pela interrupção |
| Classificação inicial 2/3 | impacto foi calculado apenas pelos arquivos diretamente alterados | percorrer imports e superfícies compartilhadas; a dependência do worker tornou a composição 3/3 |
| Prova inicial do #478 usava retorno sintético de retirement | wrapper/driver/PM2 reais não comprovavam o consumidor terminal de retirement | executar `generation-retirement.py` físico com contrato, intenção, autorização, journal, receipt e review zero-action reais |
| Recuperação `FAILED` confundida com rota normal | precedente produtivo de continuação era mais visível que a primeira execução | qualificar separadamente o primeiro finalize normal; wrapper sucessor e driver consumido possuem autoridades distintas; recuperação não é etapa esperada |
| Precedentes A+B e 7f8870f4 aplicados à interface errada | A+B é o precedente correto do Gate V5/manifest schema 2 e já usava paths absolutos definitivos do host consumidor; sua admission tinha schema histórico distinto. `7f8870f4` usava manifest schema 1 sem `durablePersistence` compilado e não comprovava essa interface | reutilizar A+B para a autoridade compilada e separar a evolução do schema de admission; escolher precedentes por interface/consumidor, não por geração mais recente |
| Gate V5 apontava candidate root do builder | confundiu-se a raiz física de construção com o destino compilado | Gate V5 sela `/opt/re7online/releases/<release-id>`; runner e `candidateStorage` derivam desse destino. Admission, build, verify, install e handoff reabrem o mesmo Gate/SHA, conforme PR #479 e `converta-release.py` |
| Handoff schema 3 incompatível com manifest compilado | o contrato antigo não carregava a autoridade exigida pelo manifesto atual | usar schema 4 e autenticar manifest/authority/target/tree de ponta a ponta |
| Evidência de capacidade inválida | documentos JSON foram concatenados e tratados como uma única autoridade | cada documento é JSON canônico individual, com hash e consumidor próprios; concatenação é sempre inválida |
| Admission aceitava conteúdo inválido como opaco | a presença/hash não bastavam para provar a semântica consumida | validar schema e conteúdo antes de publicar admission |
| Lifecycle `OPEN` não vinculava admission/capacidade | a alocação podia preceder a prova das autoridades de entrada | #479 tornou esses bindings obrigatórios antes do primeiro efeito de builder |
| Substituição de capacidade depois de `OPEN` | tentativa de corrigir a autoridade após alocação quebrou a identidade selada | negar re-admission; uma geração já aberta não troca autoridade. Preservar e criar sucessora |
| Geração `195d4157` construída e instalada, mas bloqueada | admission/capacidade não estavam vinculados na fronteira pré-alocação | preservar pacote, instalação e evidências como tentativa bloqueada; não ativar nem reciclar sua identidade |
| Bindings iniciais do #479 incompletos | regressões isoladas não atravessavam todos os consumidores | prova composta exige admission → lifecycle → produtor → retirement e negativas de drift/replay |
| Verify do pacote 95FD negou `private_data_contract_binding` | o contrato de artefato foi passado ao perfil de `converta-release.py verify`, que não o consumia naquele argv | reabrir o contrato do consumidor e repetir somente o verify pré-efeito sobre o mesmo pacote; nenhum segundo build |
| Export negou modo e depois parent | `disposable-builder-lifecycle.py export` exige request `0600` e parent exportado `0700`; foram fornecidos `0664`/`0775` | normalizar somente os inputs autorizados, com readback de bytes/modos; o precedente é o lifecycle descartável, nunca relaxar o consumidor |
| Consume do control plane negou output inexistente | `deploy-control-worktree-materialize.py consume` exige outputRoot exclusivo existente e privado | criar apenas a raiz `0700` prevista e retomar sem substituir lifecycle ou request |
| PM2 binding negou diretório pré-criado | `pm2-binding-materialize.py` é dono da criação atômica do output; o operador antecipou o diretório | retirar somente o diretório vazio sem evidência e deixar o produtor materializar seu destino exclusivo |
| Primeiro retirement prepare gerou `PermissionError` | `generation-retirement.py prepare` recebeu o dump em `observations.pm2.path`, que exige o executável PM2 | apontar binário PM2 autenticado e fingerprint derivado do `jlist`; dump permanece autoridade separada; não reutilizar saída parcial |
| DNS local intermitente | resolução do host administrativo falhou no ThinkPad | usar readback autenticado e temporário de endereço somente para transporte, sem alterar DNS/VPS |
| Preflight 95FD negado antes do journal | `--release` recebeu o caminho absoluto, enquanto o relatório external-retirement autenticava o ID literal | o argv deve ser renderizado e comparado campo a campo com a autoridade antes do consumo. A chamada não criou transaction root, journal ou lock e não pode ser repetida sem nova autorização explícita |
| Primeiro finalize normal 95FD negado antes do save | a árvore física continha extras legítimos de runtime cache, mas o materializador recebeu `optionalAuthorities={}`; o driver consumido negou `runtime_cache_reconciliation_binding` | confrontar inventário vivo e consumidor de cache antes de classificá-lo como inaplicável; preservar journal FAILED, lock e evidências, qualificar a menor continuação e nunca repetir o wrapper normal |
| Provas/revisões anteriores aceitaram composição insuficiente | a prova #478 exercitou driver consumido, save, retirement e closure, mas não reproduziu cache surgindo entre activation, acceptance e finalize; pareceres favoráveis refletiram esse limite e não comprovavam a árvore produtiva posterior | registrar o limite explicitamente; para estado mutável, testar a evolução temporal e recapturar a árvore na fronteira real de consumo. Revisão arquitetural não substitui evidência física ausente |
| Predicado de cache tratado sem confronto histórico suficiente | a seção 6 de `CONVERTA_E1_4_CONTINUIDADE_E_LICOES_2026-11-13.md` já registrava `runtime_cache_reconciliation_binding` em `fa10f4f5`; a novidade 95FD era 3/3 + `consumedControlPlaneExecution`, não a classe da negativa | aplicar sempre precedente equivalente → negativas históricas → perfil atual → consumidores reais → lacuna comprovada → prova composta; recuperar a solução histórica antes de propor nova autoridade |

O readback dirigido posterior usou o próprio inventariador exigido pelo consumidor.
Manifest `6e16a55b…ddee7` e index `6303c45b…561b4` continuam imutáveis. O
escopo vivo contém somente as duas bases de cache, onze diretórios de chave
`0755` e onze arquivos regulares `0644` (`png`, `webp` ou `jpeg`) sob
`frontend-runtime/.next/cache/images`; nenhum `.data` ou overlay foi promovido a
cache. A fotografia pode sofrer drift legítimo e, portanto, não é request nem
autoridade operacional reutilizável.

O confronto nominal provou que V2 aceitava somente `api,frontend`, que o driver e
wrapper repetiam a mesma restrição e que a recuperação genérica não admitia a
negativa atual fora do perfil histórico 41D. A continuidade de driver consumido
sem cache aceitava apenas `consumed_control_plane_driver`. Logo, não havia rota
integrada para 95FD 3/3. O PR #481 corrige somente essas interfaces: V2 passa a
qualificar a primeira execução integral com cache, e V3 vincula a continuação
atual ao request/evidências anteriores, journal FAILED, acceptance, lock,
manifest/index, runtime/retirement, consumed execution/driver original, sucessor
autenticado e inventário exato. Perfis V1 e exceções históricas permanecem
fechados. As provas locais passaram 20/20, 24/24 e 151/151. O fechamento R1 está no HEAD
`5c987389…9d23`, tree `6b49329d…2030`; a CI canônica `47372097996` passou 4/4.
Essa primeira prova física usou o acceptance textual histórico
`ACEITE TÉCNICO PASS\n`, SHA `1427ff7d…e7a`; não usou o materializador schema 2
da transação 95FD e, portanto, não fechava essa fidelidade específica.

Os precedentes permanecem distintos: `36b94c6d` comprova continuação incerta e
cache sem representar o perfil atual; `fa10f4f5` comprova o predicado nominal;
ED74 comprova fechamento 3/3/retorno do worker; 41D comprova a primeira geração
durável e suas exceções históricas. Nenhum deles, isoladamente, substitui a
composição 95FD 3/3 com `consumedControlPlaneExecution`.

Na primeira composição R2, a prova negou
`runtime_manifest_sha256_mismatch`: o helper de acceptance havia sido associado
à instância anterior à autoridade consumida, e não à instância que efetivamente
possuía a transação. A correção vinculou o helper à autoridade física da própria
transação; não relaxou SHA, runtime manifest nem consumed execution. Essa
negativa intermediária é parte da prova e não uma etapa normal do finalize.

A prova inicial #478 observava a árvore antes da evolução temporal e, por isso,
não autorizava concluir que o cache seguiria ausente no finalize. O fechamento R1
do #481 separou V2 e V3, porém ainda com acceptance textual. A R2 acrescenta a
rota normal sem cache e faz as três composições consumirem o request de
materialização, o perfil permanente e a evidência fixture 14/14 para produzir um
`CONVERTA_FIXED_CURRENT_ACCEPTANCE_V2` real. A evidência é classificada
`ISOLATED_STRUCTURAL_PROOF_NOT_PRODUCTIVE_ACCEPTANCE`: comprova a composição dos
consumidores, não substitui o acceptance produtivo `de574572…17324`. As três
rotas atravessam PM2, save único, dump, marker, `generation-retirement.py`
zero-action, receipt/review, journal terminal, lock ausente e negativa de replay.

Resultados R2 do job `Repository contracts`, CI `47379950541`: sem cache
terminou em `DEPLOYED_SANITIZED/saveCount=1`, acceptance `b0257cb7…4fea`,
request/journal `b276918f…7b01` / `680dfe18…d577`, dump/marker
`b16ef3e4…a4e8` / `76f31782…658`, retirement receipt/review
`759ad22a…783d` / `0d8a2c32…33d6`. V2 com cache terminou no mesmo terminal com
acceptance `10b32c21…4058`, request/journal `3ca2ada8…22f1` /
`1836e1a1…af67`, dump/marker `76bb9a90…09cc` / `6642c69e…7f98`, retirement
receipt/review `d76bcd0a…8d65` / `c71bb528…0cd8`. V3 produziu primeiro exit 2 e
journal `d0046b12…043d` por `runtime_cache_reconciliation_binding`, preservou o
acceptance `a45b85cf…9f6`, e encerrou com request/journal `f07e1dd6…cf09` /
`40e7ac5d…30eb`, dump/marker `a385a6da…4591` / `2dfb63be…12e9`, retirement
receipt/review `0c231883…da63` / `9fb41194…412c`. Todas tiveram lock ausente e
replay negado.

O HEAD aprovado foi integrado no merge
`f78f5bc4201ee03353fe6a3ec10aad8a154e9883`, tree
`b980d6ac392def98c2d09580d83104e2ed71cd61`, assinatura GitHub válida. A
materialização produtiva posterior recapturou 13 diretórios, 11 arquivos e
578.974 bytes e publicou, sem executar o wrapper: request do produtor
`c1406317…709a`, snapshot byte-exato `c26fe883…11f9`, manifesto V3
`14f6a249…3a4d` e request ordinal 02 `1e887178…0fd`. Wrapper sucessor,
driver sucessor e driver original consumido mantêm autoridades distintas.

## Release sucessora e autoridade atual

- merge/tree: `95fd82b9ad2856b969384708329687775a83b93c` /
  `bfb88f37a2301ed883aea0f69fd3dcd3933563f9`;
- release: `immutable-95fd82b9-external-20261203T094652Z`;
- admission/capacity/Gate V5: `6ecfd884217e51318c73fb50905d623aae50624cfbe7fcfd8e3c19941202740a` /
  `ecea17540321625ed4cd68ed0d2bf7c5759833aa264f2d0e38c165ed5775a6a3` /
  `8e49f6e6b1f823a32115a1994a63baf9c8aebb0932942d54b6c2833bc23f570d`;
- package: `7bb72b2e7d42cfad1d73350c6726046a1e0a2f398de42b73383b577756c260b4`;
- manifest: `6e16a55b44c950bf784e832db547516829467d1a77e5d05f1605cbdde77ddee7`;
- index: `6303c45b3bffcb7af1c5b02ab659a570f7e947ff9a5cf1c98b0db9ef4ee561b4`;
- installation receipt: `813c62429dc850d2679fe245d8c78339afc69f1a66f49bbf5bc688fcf744d86e`;
- consumed execution: `a9eb12e32be9b68b7ae8c4d1a6863d6f14110d2beb8af445f012e792580a2d1d`;
- consumed authority/binding evidence: `63a016373ccc162faafaa068ca4bb495963523a008ea22b0b6f4862e5f02bafc` /
  `470b6a4422180156b1325b7fa2611576fc7d61a9f13b9f2abce70e60520ed174`;
- Gate V2: `ecf641dfd85a1eb494fc3c3bd1ba7f73f47434f14b89cbc23f5a56ddfdfb56ee`;
- runtime manifest: `0dfcc392bd1a2f16328ac85f956288051da63a8ad19ba837ec0cd61bdfe51233`;
- V5 handoff: `fa871d3d344347ecdd34d8cab6902c9db838763c3bdb75315b3aa295bb4df94e`;
- retirement intent: `5eb6058f8ecd096ad68acfd161b28954d2e5158cb87170b054901496d59697f3`;
- retirement authorization: `01e925488b897428a8f09899b871583569a49289bf9d0bd47e5e40ed102341f7`;
- `check-external-retirement`: `EXTERNAL_RETIREMENT_READY`;
- primeira chamada de preflight: `DENIED_BEFORE_JOURNAL/external_retirement_identity`;
  transaction root ausente, lock ausente, produção preservada;
- retomada autorizada: após a indisponibilidade inicial de SSH/health, a
  conectividade retornou e permitiu recapturar current, PM2, PIDs/restarts,
  fingerprint, dump, health, locks, candidata, `195d4157` e ausências
  transacionais;
- revalidação: `EXTERNAL_RETIREMENT_READY`, usando o root policy copiado e
  autenticado pelo control plane consumido (`d398f857…4910f`), sem retirement;
- chamada corrigida: `PREFLIGHT_PASS`, transaction root
  `immutable-95fd82b9-external-20261203T094652Z-api-frontend-worker-95fd82b9-once`,
  journal `178d8445b72f49244e0fbaddadb5ad4d84c52b284b94da9687552cbfff621c86`,
  lock ausente após a chamada e produção preservada.
- ativação única: journal `b8acb1c8521da9bf2bc8433805d3597ec70f5ec7edaa0e2b31a02a4fbc64ebf1`,
  API/frontend/worker selecionados em 95FD, readiness 3/3, health local/público e
  banco `ok`, estado `AWAITING_ACCEPTANCE`;
- acceptance schema 2: `de574572…17324`, continuity evidence `74ccb058…44b11`;
- finalize request normal: `dfe6314b…2caae`; a chamada única terminou com exit 2
  e `DEPLOY_DENY:runtime_cache_reconciliation_binding`;
- fase atual: journal FAILED `c26fe883…11f9`, `recoveryAction=finalize`,
  `saveCount=0`, dump anterior `eb1dc911…e9f` preservado, lock
  `124ed2ad…ed72` presente, marker ausente e retirement não executado. CRA-PR,
  SECULT-PE, Demo e Syer reconectaram naturalmente; o laboratório
  histórico permaneceu `QR_REQUIRED`.
- closure produtiva concluída e retenção administrativa quitada: helper V4
  `49c5f6f0…dd74`, instalação `14dc951b…ac8a`, sucessão `6f262d3b…6b09` e
  intent `55312545…65ea`; builder 95FD `SANITIZED/CLOSURE_RECORDED`, terminal
  receipt `029d5042…a182`, journal `00d56d6b…5c4a`, lifecycle
  `660d6190…687`, dois comandos concluídos, 3.394.101.248 bytes e 92.186
  inodes recuperados, raiz e registro Git ausentes; custódia e export receipt
  `9b536ac0…47d5` preservados;
- control plane original `95fd82b9ad28` encerrado com operation/terminal receipts
  `e2189eaa…7d1c` / `78e66a92…beac` e lifecycle terminal `95346f26…e0d6`;
  control plane sucessor `f78f5bc4201e` encerrado com operation/terminal
  receipts `c452cd69…4ce0` / `fa4038c6…841b` e lifecycle terminal
  `5eff9183…002f`; controles privados copiados e driver consumido preservado;
- worktrees exclusivas do #480 removidas sem força e branch
  `docs/reports-round-retrospective-20261203` removida localmente por CAS e
  remotamente por lease explícito no SHA `0e3617c0…bb33`; retirement VPS
  zero-action e journal produtivo histórico permaneceram inalterados.
  A geração 195D permanece `EXPORTED/INSTALLED_INACTIVE_PROTECTED` e não herda
  elegibilidade da 95FD.

Os hashes abreviados acima são índices de navegação; os contratos privados
continuam sendo as autoridades byte-exatas. A autorização de retirement tem
`approvedPaths=[]` e zero comandos e não autoriza retirement.

## Efeito e retrabalho quantificáveis

- `195d4157`: uma geração integral foi construída e instalada, mas ficou inerte;
  não houve segundo uso da identidade nem ativação. O armazenamento exato não
  foi recapturado nesta retrospectiva e, portanto, não é estimado.
- `95fd82b9`: houve um único build. As negativas de verify, export, consume, PM2
  binding e retirement prepare ocorreram antes do efeito daquela fase e foram
  corrigidas sem reconstruir o pacote. A negativa de finalize ocorreu após
  acceptance, mas antes de save/marker/retirement; não houve retry.
- preflight: a primeira chamada permanece como negativa pré-journal. A
  autorização sucessora foi consumida uma vez com argv corrigido e alcançou
  `PREFLIGHT_PASS`; seu transaction root e journal são evidências distintas da
  negativa anterior. Não houve retry automático nem activate.
- reboot local: uma worktree efêmera precisou ser reconstruída e autenticada;
  não há medição confiável do tempo perdido.

## Gates obrigatórios para futuras gerações

1. Validar semanticamente admission e capacidade antes de `OPEN`; os hashes
   passam a integrar lifecycle e builder sem substituição posterior.
2. Escolher o schema vigente confrontando produtores e consumidores reais.
3. Provar composição completa, inclusive inventário vivo de cache, dependências
   transitivas e consumers de finalize/retirement, antes de build produtivo.
4. Renderizar o argv final e comparar cada identidade com reports e bindings;
   basename, ID e caminho não são intercambiáveis.
5. Tratar negativa pré-efeito como evidência: autenticar ausência de root,
   journal, lock e outputs antes de propor uma autorização sucessora.
6. CI e Git são autoridades remotas: reconciliar HEAD/tree/checks após reboot ou
   falha de rede e tolerar a consistência eventual observada; não atribuir atraso
   ao reboot/push sem evidência nem fabricar eventos por commits vazios.
7. Confrontar nominalmente precedente equivalente, negativas históricas, perfil
   atual e consumidores reais antes de declarar lacuna; `FAILED` é recuperação,
   nunca pré-requisito da rota normal.

## Próxima fronteira

Ativação, acceptance, finalize e closure administrativa 95FD estão concluídos.
Não repetir builder execute, consumes, normalizações ou encerramento Git. O
backlog funcional incremental dos relatórios permanece a próxima frente de
produto, sujeito a nova decisão. A 195D continua instalada, inativa e protegida;
sua disposição futura exige qualificação e autoridade nominais próprias. Nenhuma
dessas pendências autoriza retirar release ativa, retorno, cache vivo, driver
custodiado ou evidência.
