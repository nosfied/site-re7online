# Estado canônico do Converta

## 55554CCC — API e frontend ativos e encerramento registrado

A geração `immutable-55554ccc-external-20261231T133212Z` está ativa em API e frontend.
O worker permanece em 44144D3E, PID 1942327 e zero reinícios. Target e control
plane `55554cccc69739aecbd8f523b8cadb11761297b7`, tree
`6e17597f3f95920b6cbca27cc2647d977270ed3f`, CI 1727 com quatro checks aprovados.
A [autoridade estruturada](CURRENT_STATE.json) é `apiFrontend55554cccActive20261231`.

O acceptance V2 confirmou Inbox **14/14**. O finalize nominal registrou um save,
marker e dump autenticados, retirement com zero comandos e zero paths removidos,
e lock ausente. O journal conserva literalmente `DEPLOYED_RETENTION_INCOMPLETE`.
Os receipts posteriores registram o builder e o wrapper em
`SANITIZED / CLOSURE_RECORDED`. O grafo final inclui 55554CCC e 44144D3E.
44144D3E é a seleção do worker e o retorno imediato da API e do frontend.
A [P00-D](DEPLOY_ARTIFACT_LIFECYCLE.md#encerramento-produtivo-55554ccc--31122026)
vincula os resultados e as custódias.

A correção A1/A2/A3 do #534 está implantada e tecnicamente verificada. A
revalidação humana no Demo após a correção continua pendente, assim como a
confirmação HTTP dos dois casos naturais do CRA-PR e o aceite contratual.

## 44144D3E — seleção integral ativa e encerramento registrado

Nesta fotografia histórica, a geração
`immutable-44144d3e-external-20261227T213105Z` estava ativa em API, frontend
e worker. O target de aplicação é
`44144d3ee7da3b2997df72ceb3de2d76df0e4249`; a transação conserva o control plane
original `66beab7f994e3546c0da4a340f1e022deba0cb7b`. O acceptance schema 2
`8c87ed5d…3100` passou com continuidade do Inbox **14/14**, receipt
`7973b63a…d549`. Os campos legados de deployment preservam a fotografia que seus
validadores autenticam. A autoridade histórica é
`integral44144d3eActive20261227` no [estado estruturado](CURRENT_STATE.json).

O finalize V2 registrou `saveCount=1`, marker DEPLOYED `0874d64e…5e63`,
dump PM2 `b4630ceb…47ab` e lock ausente. O journal histórico `2283309b…3f37`
conserva o estado literal `DEPLOYED_RETENTION_INCOMPLETE`. Em 29/12, a resolução
schema 5 pelo sucessor E9928BD7 emitiu receipt complementar `b8e3bc4d…0104`
e receipt de retirement `b65f6018…7ea9`, com zero comandos, zero paths
removidos e lock liberado.

O builder terminou `SANITIZED/CLOSURE_RECORDED` com 2/2 efeitos verificados
e custódia de export preservada. Os control planes 08F95684 e E9928BD7
atingiram o mesmo estado administrativo, com 13 controles custodiados e
ambas as worktrees e seus registros Git ausentes. O control plane original
já estava sanitizado. A [trilha de lifecycle](DEPLOY_ARTIFACT_LIFECYCLE.md#44144d3e--custódia-entre-hosts-e-sucessão-documental-v2)
liga os receipts à reconciliação administrativa.

O grafo terminal `64e4154d…2679` confirma 12A/4E/B6 como retornos imediatos
de API/frontend/worker, respectivamente. A projeção histórica conserva
23DF/80E/CA636 por componente; os retornos duráveis C282/80E/4E permanecem
distintos. O readback depois dos consumes confirmou a seleção, a identidade
PM2, o dump e o grafo. A homologação humana de mídia segue `NOT_PERFORMED`,
e os aceites do detalhe por contato e do consolidado no Demo foram registrados
em 30/12 com ressalvas. A correção A1/A2/A3 e as confirmações específicas
CRA-PR permanecem no backlog existente.

## Inbox — compatibilidade de mídia e mensagens de erro

`INBOX_MEDIA_COMPATIBILITY_AND_ERROR_UX` usa a sequência sanitizada do Demo
final 9614 como referência. O PR #529 foi integrado no target 44144D3E e
está ativo nos três componentes. A correção cobre classificação Meta de
eventos técnicos, reconciliação de contraparte com identidade híbrida,
formatos por transporte e mensagens de erro. As regressões cobrem promoção
atômica de placeholder, filtros antes da seleção de atividade, documentos
representativos, submissão incerta e a preservação do cursor operacional
quando existem diagnósticos mais recentes. Os dois `UNKNOWN` históricos
permanecem preservados. Consulte a
[matriz de mídia](../whatsapp/web-session.md#compatibilidade-de-mídia-da-inbox--candidata-de-27122026).


## Demo — homologação humana do transporte híbrido — 26/12/2026

O Owner homologou os cenários exercitados no Demo em API 12A / frontend 4E /
worker B6: Automático, preferências Meta e Web, processamento único,
contingência Web→Meta com `QR_REQUIRED` e retorno do envio à Web após
reconexão. O #511 está integrado desde CA636 e o #514 está ativo no worker B6.
O [relatório sanitizado](../whatsapp/HYBRID_DEMO_HUMAN_ACCEPTANCE_2026-12-26.md)
registra a matriz, a evidência de envio e os limites por tenant.

## CRA-PR — observação prospectiva da automação na API 12A — 26/12/2026

A leitura do CRA-PR desde a seleção da API 12A em 23/12 às
10:34:56 UTC até 26/12 às 19:33 UTC encontrou 36 inbounds e cinco participações
Visual Flow. Em duas participações, no dia 23/12, a mesma requisição Meta
abriu o ciclo sem Conversation vinculada e registrou depois a participação
`visual_flow_committed` com Conversation, ciclo e protocolo do mesmo tenant.
O registro terminal 12A conserva `NOT_OBSERVED` como fotografia do finalize.

A prova produtiva cobre a persistência da participação. A integração do
PR #525 comprovou a projeção pelo consumidor real em PostgreSQL isolado,
incluindo a resposta HTTP e a idempotência. A resposta HTTP produtiva para
os dois casos e os aceites humanos do detalhamento por contato e da
apresentação gerencial seguem pendentes. A
[matriz CRA-PR](../bids/2026/cra-pr/CONTRACT_ADHERENCE_MATRIX.md#obrigações-contratuais-residuais--26122026)
e o
[roteiro de homologação](../bids/2026/cra-pr/READINESS_NOTES.md#homologação-residual-cra-pr--roteiro-de-26122026)
consolidam as verificações restantes.

## Saneamento da VPS concluído — 27/12/2026

A leitura de `df` em **27/12/2026 às 09:04:36 em Fortaleza** confirmou
**50% de ocupação**, com **41.118.113.792 bytes livres** e **9.549.261 inodes
disponíveis**. A meta foi atingida após o `apt-get clean` da leitura final.
A limpeza removeu dois caches binários gerados pelo APT e recuperou
**120.872.960 bytes** na janela de 51% a 50%.

Os sete lotes excepcionais tiveram **244/244 retiradas verificadas** e ganho
medido de **30.496.862.208 bytes**. As duas janelas de limpeza ordinária
somaram **596.357.120 bytes**. O ganho acumulado foi de
**31.093.219.328 bytes**, pela soma dos deltas medidos em cada janela.

| Lote | Alvos retirados | Bytes livres ganhos na janela | Escopo |
| --- | ---: | ---: | --- |
| 1 | 4 | 1.016.066.048 | Três pacotes históricos duplicados e um archive redundante. |
| 2 | 25 | 9.763.840.000 | Onze subárvores de releases históricas, um pacote intermediário, sete pacotes duplicados e seis archives ou evidências. |
| 3 | 23 | 7.987.499.008 | Dependências e derivados históricos, uma worktree removida pelo Git sem força, pacotes e archives administrativos. |
| 4 | 108 | 5.946.351.616 | Seis subárvores de releases inativas, dois derivados de checkout legado, 96 logs arquivados e quatro archives de preparations. |
| 5 | 45 | 2.433.859.584 | Saídas de build de releases inativas, dependências históricas e cinco arquivos administrativos. |
| 6 | 18 | 2.167.853.056 | Dez cópias de pacotes de instalação, quatro arquivos administrativos e quatro derivados do worker legado. |
| 7 | 21 | 1.181.392.896 | Dois arquivos de manutenção, oito cópias de dumps administrativos, dez derivados de E2E7 e um archive de código do worker. |

A [reconciliação estruturada](CURRENT_STATE.json) em
`vpsSanitationClosure20261227` vincula os sete manifests, as evidências de
execução, a limpeza ordinária e a leitura final por SHA-256. No terceiro lote,
a checagem de um lockfile já retirado encerrou com código 1. O readback
posterior confirmou as 23 ausências, o lock de deploy liberado e o lockfile na
custódia externa. A primeira chamada do quarto lote parou antes de qualquer
retirada. A retomada autenticou a identidade física do PostgreSQL e concluiu
os 108 alvos sob a mesma autorização.

A produção manteve **API 12A / frontend 4E / worker B6**, retorno imediato
**23DF**, demais retornos autenticados, identidades PM2, grafo e dump. Health e
banco passaram e o lock de deploy estava ausente. Foram preservados o
PostgreSQL e WAL, os 15 dumps em retenção, os quatro exemplares primários de
dumps administrativos e os snapshots necessários. Permanecem os envelopes
privados, custódias externas, sessões, configurações e dados dos tenants.
O dump histórico de manutenção passou por decodificação integral isolada.
Nenhum banco recebeu restauração. O planejamento funcional e contratual
CRA-PR permanece vigente.

## Saneamento excepcional da VPS — 26/12/2026

Os dois lotes autorizados encerraram com **29/29 alvos retirados**. O ganho
medido foi de 1.016.066.048 bytes no primeiro lote e 9.763.840.000 bytes no
segundo. O ganho acumulado nas duas janelas de execução foi de
**10.779.906.048 bytes e 216.893 inodes**. A ocupação passou de **89% na
qualificação para 76% no readback final**, com **20.370.685.952 bytes livres**.

| Lote | Escopo retirado | Evidência vinculada |
| --- | --- | --- |
| Prioritário, 4/4 | Pacotes 02A31A98, 236A527C e 71432FDD em `preparations` e archive redundante de `automation-20260929T220203Z`. | Manifesto `3d177c86…fe9`, execução `e0d8907e…2ad`. |
| Abrangente, 25/25 | Onze subárvores reconstruíveis de oito releases históricas, um pacote de `releases/incoming`, sete pacotes duplicados de `preparations` e seis archives ou evidências históricas. | Manifesto `22786561…013`, execução `5e96393a…f06`. |

O [estado estruturado](CURRENT_STATE.json) registra os 29 paths literais em
`vpsExceptionalSanitation20261226`, por classe, e os nomes e SHA-256 integrais
dos manifests e das evidências privadas de execução, custodiados fora do Git.
A primeira chamada do lote abrangente parou em `KeyError: 'currentProduction'`
antes de qualquer retirada. O lock foi liberado e os 25 alvos foram comprovados
intactos antes da retomada pela mesma autorização SHA-bound. A retomada confirmou
a ausência dos 25 alvos, sincronizou os diretórios-pai e liberou o lock de deploy.

A produção manteve **API 12A / frontend 4E / worker B6**, com os mesmos PIDs,
start ticks e contadores de restart. O retorno imediato da API continuou em
23DF. Grafo, demais retornos e dump PM2 permaneceram íntegros, com health e banco
OK. As raízes das releases, os envelopes privados `.data`, 195D, snapshots,
dados, mídias, sessões e configurações dos tenants ficaram preservados. As
evidências administrativas complementam os receipts, índices, markers e
lifecycles históricos, mantidos byte a byte.

As custódias externas verificadas e a recuperação byte-exata dos artefatos
históricos estão registradas no
[ciclo de vida dos artefatos](DEPLOY_ARTIFACT_LIFECYCLE.md#disposição-excepcional-complementar--26122026).
Segue a política de retenção local mínima, descarte tempestivo dos derivados
dispensáveis e custódia externa do material histórico necessário.

## 12A12FA1 — API ativa, frontend 4E e worker B6 preservados; retenção encerrada — 23/12/2026

**`12A_API_ACTIVE / FRONTEND_4E_PRESERVED / WORKER_B6_PRESERVED /
ACCEPTANCE_SCHEMA2_PASS / INBOX_CONTINUITY_14_OF_14 / SAVECOUNT_1 /
MARKER_DEPLOYED / RETIREMENT_ZERO_ACTION / LOCK_ABSENT / BUILDER_CLOSED /
WRAPPER_CONTROL_PLANE_CLOSED / PRODUCTION_HEALTHY`.** A release API-only
`immutable-12a12fa1-external-20261222T211747Z`, target
`12a12fa1b004934d8117b95bde41287faf1e028e`, tree
`cbcaa8be83de317adc99f0c4b155344ba2179da8`, estava selecionada na API nessa fotografia histórica, com frontend 4E e
worker B6. A 44144D3E sucedeu essa composição. O package
`b3174d46dc6edad6b366f7becda428d6716d6e5041be8ffab430b17a1845d740`
e as cinco autoridades exportadas permanecem na custódia privada.

O release graph terminal
`8ca919c41aea36a6d65b2f459c1bb904ecf951d3754828beca0c3f4c877dd977`
contém 12A, 4E e B6 como releases ativas. 23DF era o retorno imediato autenticado
da API; 4E e B6 estavam selecionadas pelo frontend e worker, com seus papéis
históricos e transitivos preservados pelo grafo. O acceptance schema 2
`d03c81243d37845995e56cdf64198b0dcac78d206c1d6bcd54d5339e36587584`
passou com os 14 requisitos permanentes do Inbox.

O journal produtivo conserva literalmente `DEPLOYED_RETENTION_INCOMPLETE`, SHA
`958a92c4e9bc62833e2df23ea9b563537d5d6a5a6f987ea48e0ddca8d56f4206`;
as closures posteriores o complementam sem reescrevê-lo. O finalize terminou
com `saveCount=1`, dump
`90994ff3aaac2f7526844197efef1da61a086584fdd7757e11550948c3306288`,
marker `03746c77cb182e827af2588088717023d49c1d5750c9506b05776c4150efaf25`,
retirement zero-action
`f2e737414f0aadb7dcd2e8d94d0e5098d031efefa488bf2840ba304736806240`
e lock ausente.

O builder encerrou `SANITIZED/CLOSURE_RECORDED`, 2/2 comandos, lifecycle
`de05395f04be25149765aba44903f7ea5f3a52d0ccc9f011ba734ab604021cd5`,
journal `02641423be1bc43440cf00978957f7b9b87082455654d438c7976b8b2e59b79a`
e terminal receipt
`b92630c0bd30120245d8089bab36ee64e8fc6d035f43fb6ac436c77ab48c6740`.
Foram retirados 2.517.323.776 bytes e 75.903 inodes; root e registro Git estão
ausentes, e a custódia exportada foi preservada. O receipt V5 recuperado
`469dcf2a51a34c5ffe941273fb4ad1112feeb7a23e23d5817cb2a8bf1ff6e5c8`
registra `RECOVERED`, helper byte-exato no mesmo inode e `sudoersChanged=false`.
O wrapper control plane encerrou `SANITIZED/CLOSURE_RECORDED`, outcome
`TERMINAL_SUCCESS`, lifecycle
`dd865b60ab963fea17ad013563b46d8a013127a3b611cb139773647c54b9ecec`,
operation receipt
`267c20670e34cc4bb7339beec4fd67cb24e6c7035de98d4c9e17c51b258bda63`
e terminal receipt
`677afbe667a71567795f29b9c533e6881fa86deee28913368eff4bd5fa249331`,
com cinco controles custodiados byte-exatamente e checkout/registro ausentes.

O PR #525 está integrado e tecnicamente implantado na API 12A. Suas regressões
do primeiro inbound Meta, confirmação cumulativa de efeito e isolamento
multitenant permanecem aceitas. No finalize, a observação funcional prospectiva
em tráfego produtivo natural era `NOT_OBSERVED`. A leitura de 26/12 registra a
evidência posterior. A competência CRA-PR de novembro permanece fechada.

## CRA-PR — evidência residual de relatórios e auditoria prospectiva — 22/12/2026

**`NOVEMBER_REPORT_REPRESENTATION_CONSISTENT / HISTORICAL_AUTOMATION_AUTHORITY_UNAVAILABLE /
PROSPECTIVE_AUTOMATION_PROJECTION_FIX_DEPLOYED_TECHNICALLY_ACCEPTED /
COMPLETED_CONTACT_SAMPLE_PROVEN / COMPLETED_CONTACT_HUMAN_ACCEPTANCE_PENDING /
MANAGEMENT_PRESENTATION_NOT_OBSERVED /
API_12A_DEPLOYED / TENANT_DATA_PRESERVED`.** A evidência
externa autenticada pelo Owner para 01–30/11/2026 contém 199 conversas/ciclos e
protocolos idênticos entre Conversas e Automação, 185 contatos demonstrados e 14
indisponíveis. Canal lógico e setor são coerentes nas quatro representações. O
rótulo de setor **Automação**, porém, é uma projeção do runtime legado
(`mode=BOT` sem atribuição), não prova participação do chatbot. Os 199 ciclos de
novembro antecedem a implantação do ledger prospectivo na 9B1B; o banco contém
199 `conversation.protocol.started`, zero snapshots concluídos, zero mensagens
humanas atribuíveis e nenhum dos três eventos prospectivos de participação ou
escolha. Portanto `automation=0`, `human=0` e `insufficient=199` representam
ausência de autoridade histórica, não prova de ausência de atividade.

A auditoria tenant-scoped encontrou uma lacuna prospectiva separada: 74 eventos
reais `chatbot.automation_participated.v1` foram gravados sem `conversationId`.
Não são 74 ciclos ausentes inferidos: o readback provou 74 ciclos distintos
afetados dentro de 169 eventos e 101 ciclos totais. Antes da ativação produtiva
do PR #495 havia 29 eventos/ciclos legados nulos; depois dela, 45 eventos/ciclos
`VISUAL_FLOW` nulos. O produtor Meta aceita
`directConversationForInbound?.id ?? null`, enquanto
`loadConversationReportCycleAuthorities()` consulta somente eventos cujo
`conversationId` pertence aos candidatos e descarta os nulos. Eventos íntegros
continuam corretamente projetados; os 84 eventos de primeira escolha examinados
possuem conversa, ciclo, identidade, rótulo e instante. A menor correção futura é
agora um delta funcional isolado: a prova PostgreSQL do primeiro inbound Meta
Visual Flow falhou na baseline com `conversationId=null`, embora Conversation,
ciclo, efeito e resposta existissem. O produtor passa a concluir a participação
somente após `persistConversationSafe()` fornecer a autoridade exata, reutilizando
`persistedConversationAuthorityIds`; a projeção HTTP real então prova
`VISUAL_FLOW`. A persistência gerencial continua subordinada aos pontos
históricos de confirmação: resposta enviada, handoff aceito ou conclusão
legítima sem resposta. Ausência temporária da autoridade apenas posterga a
tentativa; falha depois do início da escrita não produz retry implícito. As
regressões PostgreSQL de janela fechada e rollback mantêm zero participações.
O delta foi integrado pelo PR #525 e está tecnicamente implantado na API 12A.
Não há backfill ou inferência retroativa autorizados. A evidência prospectiva
em produção foi registrada na leitura de 26/12, acima.

Novembro não possui atendimento concluído elegível: zero
`CompletedServiceSnapshot`, fechamento, atribuição ou autoria humana. Isso é
`NOT_OBSERVED`, não defeito. Uma amostra legítima de outubro comprova, pelo
consumidor atual, protocolo, fechamento, responsável e identidade de contato
com telefone; setembro preserva quatro amostras consultáveis e quatro
anonimizadas. Essa amostra é prova técnica do consumidor e não é homologação
funcional. O aceite agregado anterior por atendente permanece `PASS`; o aceite
humano específico do detalhamento de atendimentos concluídos por contato está
`PENDING` e permanece no backlog residual.

As quatro saídas externas têm consistência compartilhada **PASS**. A apresentação
gerencial consolidada não integra a evidência e permanece `NOT_OBSERVED`. O
achado não bloqueante `PRINT_FIRST_PAGE_WHITESPACE` passa a abranger Conversas,
Automação e Atendentes. O CSV integral de Conversas expõe identificadores técnicos
preservados deliberadamente pelo PR #486 a partir do produtor HTTP; isso é uma
necessidade residual de apresentação/linguagem simples, não autorização para
mudar o formato. Detalhes e critérios de homologação permanecem na retrospectiva
de relatórios e nas autoridades CRA-PR.

## 23DF6798 — fotografia histórica da API e retorno imediato da 12A; retenção encerrada — 21/12/2026

**`23DF_API_HISTORICAL / CURRENT_API_RETURN_FOR_12A / FRONTEND_4E_PRESERVED / WORKER_B6_PRESERVED /
ACCEPTANCE_SCHEMA2_PASS / INBOX_CONTINUITY_14_OF_14 / SAVECOUNT_1 /
MARKER_DEPLOYED / RETIREMENT_ZERO_ACTION / LOCK_ABSENT / BUILDER_CLOSED /
WRAPPER_CONTROL_PLANE_CLOSED / PRODUCTION_HEALTHY`.** A release API-only
`immutable-23df6798-external-20261220T113341Z`, target
`23df67987e6ee2e71439e5b1294b9737c52abee5`, tree
`c20acf19698e41052cf433c18a161d8ed7c87ecd`, foi a seleção da API até a
promoção 12A e agora é seu retorno imediato autenticado. O frontend permanece
na 4E e o worker na B6. O package
`321c3ec11c0565f476886aeda1592b3ca15024fd9916fb1205558b6324c2fd2e`
e suas custódias exportadas permanecem preservados.

O release graph terminal
`c4e79ea4cd8e240ea743c001a1e5fc12aecbaab4d1b1fcd04a43ead07641fbba`
contém 23DF, 4E e B6 como releases ativas. B6 continua simultaneamente seleção
viva do worker e retorno imediato autenticado da API. O acceptance schema 2
`042985ddbf2a72f47fc12d8092fdee60def314e84ae5807188d89a02919ec980`
passou com os 14 requisitos permanentes do Inbox.

O journal produtivo conserva literalmente `DEPLOYED_RETENTION_INCOMPLETE`, SHA
`0c92ef889c48460ce78c050ec6f5b04cd6f64e3dc27ff1e78fda0e9b4ff00999`;
as closures posteriores o complementam sem reescrevê-lo. O finalize terminou com
`saveCount=1`, dump
`e660347d760c0c78b1662d0c699499eb1450bd25342ebaf548c2d94e46813f2f`,
marker `7563262c68d90698aa0b5a2555612166149dad260270ae69a25bfa12d09d13a7`,
retirement zero-action
`22c7f58e0277bac8159cbfe3c62ce69beeb8366927dd8aa5b2271a3266e96cdb`
e lock ausente.

O builder encerrou `SANITIZED/CLOSURE_RECORDED`, 2/2 comandos, lifecycle
`da4cc83ec0629219e629db5881f9bc980da61dd218103117b32f877cdc09d206`,
journal `45226108bcaa745ce0d6e252611109a38dcd58c0383479510bb57d24b552dc49`
e terminal receipt
`040201889f0d939ba7482105cffa96e1050ed2a24eac1cee7b3eb07cd4fa6875`.
Foram retirados 2.517.327.872 bytes e 75.895 inodes; root e registro Git estão
ausentes. O wrapper control plane encerrou `SANITIZED/CLOSURE_RECORDED`, outcome
`TERMINAL_SUCCESS`, lifecycle
`9dfbfdfc4b274f255cc967baaa10e0c2b4d1fcd8273c4315a670c60bb7f162de`,
operation receipt
`8aeeb9fe28e8261ca9411137471e6728999f13030715aa982e440cb25ab60bad` e
terminal receipt
`c21e239f461f7f9d7f913085dd3762f239c2dbf65cd355a042856fc8906a011b`,
com cinco controles custodiados byte-exatamente e checkout/registro ausentes.

## META generic close — projeção histórica implantada e Demo 3410 homologada no escopo ADMIN — 21/12/2026

**`META_GENERIC_CLOSE_VISIBILITY_REGRESSION_CLOSED_FOR_ADMIN_LISTING /
HISTORICAL_CLOSED_PROJECTION_DEPLOYED / TECHNICAL_VALIDATION_PASS /
DEMO_3410_ADMIN_HUMAN_VISIBILITY_PASS / SECULT_CONTRACT_PRESERVED`.** O caso Demo
sanitizado `3410` comprovou que o encerramento genérico Meta preservava
`CompletedServiceSnapshot` e `lastClosedServiceCycle`, mas a listagem removia a
conversa depois que o runtime limpava todos os marcadores operacionais vivos. A
configuração de consulta própria estava habilitada; ela é uma concessão de
`AGENT` e não corrige a projeção anterior de uma sessão `ADMIN`.

O delta implantado autentica em lote a autoridade terminal por tenant, conversa,
ciclo, protocolo e `closedAt`, usando-a apenas como fallback de projeção
`CLOSED`. Não restaura runtime, não amplia SUPERVISOR/AGENT e preserva os 505/505
encerramentos Web Session observados na SECULT. A prova composta atravessa o
encerramento Meta e os consumidores HTTP/DB reais. A correção entrou na API 23DF,
foi preservada na API 12A e integra o target 44144D3E. Em 21/12/2026, na
composição então vigente, o Owner confirmou que Moto Entrega,
final sanitizado `3410`, reaparece em **Todas** e **Encerradas** na Inbox
`ADMIN`, tanto com a flag `allowAgentOwnClosedConversations` marcada quanto
desmarcada. Isso é coerente com o RBAC: a flag concede acesso adicional aos
próprios encerrados somente para `AGENT`, sem reduzir permissões preexistentes de
`ADMIN`/`SUPERVISOR`. Abertura integral do histórico e smoke humano `AGENT` não
foram reportados e permanecem explicitamente `NOT_REPORTED`. Detalhes e limites
estão em
[META_GENERIC_CLOSE_HISTORICAL_PROJECTION_2026-12-19.md](META_GENERIC_CLOSE_HISTORICAL_PROJECTION_2026-12-19.md).

A revisão residual limita a consulta suplementar ao `ADMIN` e à rota obrigatória
SECULT quando a flag de `AGENT` está ativa. Falha isolada da nova leitura degrada
somente a projeção histórica adicional de `ADMIN`: atendimentos ativos e
encerramentos legados com projeção viva continuam disponíveis, sem converter a
falha em concessão. `SUPERVISOR` não consome o suplemento; falhas gerais de banco
continuam propagadas. `CURRENT_STATE.json` registra a mesma fronteira.

## CRA-PR — medição novembro/2026 homologada, faturada e tecnicamente fechada — 19/12/2026

**`CRA_PR_NOVEMBER_2026_MEASUREMENT_HOMOLOGATED /
ITEM3_221_CONFIRMED / ITEM4_256_CONFIRMED /
TENANT_UI_CONFIRMED_BY_FISCAL / TENANT_PDF_CONFIRMED_BY_FISCAL /
FISCAL_ACCEPTANCE_RECEIVED / NOVEMBER_2026_NFSE_ISSUED /
NOVEMBER_BILLING_ACCEPTED / CLOSE_COMPETENCE_CONSUMED /
TECHNICAL_CLOSE_COMPETENCE_RECORDED`.** Por
informação formal do Owner, o fiscal Eduardo Emilio Gunha Ceza conferiu a
competência autenticado no próprio tenant, examinou a tela completa de
**Indicadores > Medição** e o PDF produzido pela aplicação, confirmou os
quantitativos e autorizou o faturamento. O Owner confirmou também que a NFS-e de
novembro foi emitida e aceita pelo CRA-PR. Esta autoridade documental registra a
proveniência declarada — captura de tela, PDF e comunicação formal do fiscal —
sem publicar anexos privados, número de nota, datas não informadas ou hashes
inexistentes. Ela não prova pagamento recebido nem aceite integral de todas as
obrigações contratuais.

A autoridade externa informada pelo Owner registra 199 conversas operacionais;
esse número provém da conferência tenant-facing e não integra a fotografia
contratual `CLOSE_COMPETENCE`. A competência homologada contém 221 sessões
receptivas faturáveis e 256 mensagens Utility faturáveis. O PDF contém 221
registros detalhados de sessões. Seis campanhas processaram 4.971 destinatários;
256 entregas foram faturáveis, na distribuição contratual 252 + 4, e campanhas
sem entrega geraram zero unidade contratual. Conversa operacional e sessão
contratual são autoridades distintas; a diferença 199 ≠ 221 é legítima e não
deve ser reconciliada por igualdade artificial.

A memória financeira interna homologada é: licença R$ 150,00; Item 3 = 221 ×
R$ 0,0050 = R$ 1,1050; Item 4 = 256 × R$ 0,0444167 =
R$ 11,3706752; total exato R$ 162,4756752 e total monetário final R$ 162,48.
Somente o arredondamento monetário final é aplicado.

O entrypoint compilado vigente executou a rota homologada
`CLOSE_COMPETENCE` prepare → `AUTHORIZE_ONCE` → consume → status/readback. O
request `d9fe5dd678b4d1ee255233fc8ebecc41df698e6e137096014fc8f8457b1b11f8`
foi autorizado por
`2cfcdbfa4aef5f97287a362665446acd71a7a3d50328e27273687f8d59dcd628`
e produziu receipt externo
`8c0134c5b2a7db2d58df7c46bb515301514a14d29177697577b5fc266114a60f`
e receipt persistido
`e9edaa25db20de3cdcfcac862ef1b509662c4652abcd731af8667d605a8f4668`.
A fotografia `monthly_unfiltered`
`8326e481a9bf41ed5e022084cd93dc0c051a425582af4f58dec31995b6821817`
vincula a closure
`7cfa8cca9ffd6f062a9c296a3b27633ba1b198d1fe27b032bbb71391f4282e56`.
O readback retornou `closed/proven`, 221/256 e os mesmos totais homologados.
Setembro e outubro permaneceram byte-semanticamente inalterados,
`supersededClosureAuthorities=[]`, e a reconstrução da pré-imagem reproduziu o
binding integral
`ccd8fdb44540b6a26249bd5c9c6933c00eb46338153c20cd206cb4ce1920f6ee`;
logo, nenhuma outra configuração do tenant foi alterada.

Saem da fila imediata a validação humana da medição de novembro, a conferência
tenant UI/PDF e a autorização de faturamento. Permanecem residuais, sem aceite
presumido: relatórios de automação, detalhamento por contato de atendimento
concluído, apresentação gerencial e o pacote contratual de SLA/suporte,
treinamento, LGPD, backup e canais adiados. A única falha visual comprovada do
relatório é `PRINT_FIRST_PAGE_WHITESPACE`, classificada
`UX / PRINT_LAYOUT / NON_BLOCKING`; a barra de rolagem da tabela foi confirmada
pelo fiscal e não constitui correção pendente. As obrigações contratuais
residuais continuam independentes; a regressão
`META_GENERIC_CLOSE_VISIBILITY_REGRESSION` foi encerrada no escopo humano
comprovado de listagem `ADMIN` pela release 23DF.

## B6B1935E — fotografia histórica API/worker; worker ainda ativo e retenção encerrada — 17/12/2026

**`B6B1935E_HISTORICAL_API_WORKER_SELECTION / WORKER_STILL_ACTIVE /
FRONTEND_4E_PRESERVED /
ACCEPTANCE_SCHEMA2_PASS / INBOX_CONTINUITY_14_OF_14 / SAVECOUNT_1 /
MARKER_DEPLOYED / RETIREMENT_ZERO_ACTION / LOCK_ABSENT / BUILDER_CLOSED /
ORIGINAL_AND_WRAPPER_CONTROL_PLANES_CLOSED / PRODUCTION_HEALTHY`.** A release
`immutable-b6b1935e-external-20261217T134417Z`, target
`b6b1935ec01be86ebc6f3834317821641478f4ae` e tree
`557568c5c170f6e34ff46769f69340ad994a2a86` foi selecionada em API e worker na
fotografia B6. Após a promoção API-only 23DF, B6 permanece selecionada pelo
worker e protegida como retorno imediato da API. O frontend continua na release
`immutable-4e565c5b-external-20261215T112500Z`; o pacote físico B6 3/3 não promoveu
frontend. Em `predecessorReleases`, a seleção imediatamente anterior é CA636CC1
para API/worker e 4E para frontend. O release graph terminal
`2054a7d52745a9cac26aeabcb1561c3b06c63285e4a7af3895d935def882afea`
emite como `immediateRollbackReleases` CA636CC1 para API/worker e 80E058BE para
frontend. Separadamente, o runtime manifest conserva em `rollbackReleases` a
cadeia histórica por componente 4E para API/worker e 80E058BE para frontend; ela
não é o retorno imediato B6. O retorno transitivo C282/#444 permanece autoridade
durável independente.

O acceptance schema 2
`d6de809e301fb32467e62da12f2c9fe94b2d2911d42fd4d9ffc8bfd7a1d33259`
passou com os 14 requisitos permanentes do Inbox. Não se fabrica aceite humano:
essa autoridade registra acceptance técnico e continuidade operacional. A
transação preserva literalmente o estado histórico `DEPLOYED_RETENTION_INCOMPLETE`
no journal
`78ed767826ed7a8a5ef2402f8e4a705063ad26af9c789c7f08281926393a4315`;
os receipts administrativos posteriores complementam, sem reescrever, essa
fotografia. O finalize terminou com `saveCount=1`, dump
`773933d3b8debfaa8ad37acaad87ee3973535950d680e1ae02e12096dc6cee0f`,
marker `DEPLOYED`
`a49ce361b471e23927cddf26eff4ebd41bfa3320e3609f82686a3f672bec0800`,
retirement zero-action
`21a908245934256fdee48591f30b9e7b850145e2344c99f24163fdf7c52672b7`
e lock ausente.

O builder B6 encerrou `SANITIZED/CLOSURE_RECORDED`, 2/2 comandos, com lifecycle
`e3a4ce2680ab64cff48e78228bee7a7d80d4e7782e0bac35ca8b2cfa437a3e61`,
journal `13c8efcf6f5e3db6de87f0ce1fd3b3058c6c5ec3aa115461ec88786362920ec8`
e terminal receipt
`9a00b86d2e32294361ccdd56b5cadb7d80161ed4a043639266f1cc604522f09d`.
Raiz, worktree e registro Git estão ausentes; a custódia exportada e o pacote
`d52213dc8e7f6c658fdca1c465e9d637944b472cbcdab8953f4e6ec4feb63169`
permanecem preservados. O receipt registra 3.397.865.472 bytes e 92.294 inodes
retirados.

Os dois control planes B6 também terminaram `SANITIZED/CLOSURE_RECORDED`. O
control plane original tem lifecycle
`26551fc39cf70fdf8e2e059cddebb10b9520ac3f2360d458d4e127b2c70ecfdc`,
operation receipt `36a7bcf27c6ac534025747f687aafbbe966b41027174ce776c60176592ebb351`
e terminal receipt `f380a21d4410f5ac6e15e14062667d22144a6f4a257131f8521d3b155b2084bd`;
a consumed execution original é
`efdc1d5b3bd5d0f6294488e704872dcbaea6a3e36536d96a788e693bcc5340aa`.
O control plane rematerializado do wrapper tem lifecycle
`c5059fb80421de0162e5f76f01ed5d27d2b16e5b21d965836c556eda420bebd3`,
operation receipt `2a3cad9115f4bca18d1c398c797141ccfdadfdff3bfac4122659a6dede0be62a`
e terminal receipt `832ff6a17b0c11a3c5ae52058eeae4a53c89aaf9bba8a1a2075759b05af30874`;
cinco controles foram custodiados, checkout/registro Git estão ausentes e
82.923.520 bytes/3.792 inodes foram retirados.

A fotografia de capacidade de 17/12/2026 — 94% usados e 5.009.170.432 bytes
disponíveis — foi superada pelo saneamento estrutural de 19/12/2026 descrito
abaixo. Ela permanece apenas como baseline histórica anterior aos efeitos.

A política permanente do Owner passa a ser: retenção local mínima dos runtimes
ativos e retornos autenticados; histórico operacional essencial compacto por no
máximo dois meses; retenção local zero de derivados descartáveis após cumprirem
sua finalidade; custódia externa somente do material histórico necessário;
fechamento tempestivo de reservas administrativas; e proibição de acumular
resíduos entre implantações. A política não altera consumidores nem converte
idade, por si só, em autoridade de exclusão.

Permanecem frentes independentes e preservadas: builder/dívida administrativa
CA636, PR #512, PR #515, retirement administrativo CB2 e gerações `FAILED` sem
autoridade terminal. Nenhuma foi reaberta pelo encerramento B6.

### Saneamento estrutural físico e lote legado concluído — 19/12/2026

O lote físico retirou exclusivamente as releases inativas 71432FDD, 02A31A98 e
236A527C e os derivados `node_modules` e `apps/whatsapp-agent/dist` da worktree
`ef7db111-prep`. Antes do efeito, 71432FDD foi preservada externamente com pacote
SHA-256 `a7b08d55…5774`; 02A31A98 e 236A527C conservaram pacotes externos
`489e9acf…9dbb` e `a542b170…6f26`. Nenhuma `.data`, authority privada, seleção,
retorno ou persistência de tenant entrou no efeito. A evidência administrativa
não canônica `a4c98cb2…9edf` registra os cinco paths literais e a retirada de
4.326.461.440 bytes alocados.

Dez control planes `OPEN` históricos foram depois preparados para `consume` sob
o manifesto `689eac48…a15`. As chamadas canônicas negaram antes da custódia e da
disposição com `deploy_control_consume_drift`, porque a própria invocação Python
criou bytecode dentro das worktrees. Os dez terminal receipts
`TERMINAL_FAILURE`, requests e lifecycles históricos
`RETENTION_DEBT/CLOSURE_RECORDED` permanecem byte-exatos e não foram
reescritos. A disposição física posterior foi expressamente excepcional: 50/50
controles, dez bytecodes e a derived copy B8D foram preservados fora da VPS em
`control-plane-sanitation-20261219-batch01`; os manifests externos são
`491117ec…8696`, `c3fdfe9b…9443` e `73a19a5c…ee44`. As dez worktrees e registros
Git foram retirados sem força. A evidência complementar
`c39723d9…22b9` declara `canonicalReceipt=false`, recuperou 799.141.888 bytes
líquidos e não fabrica `TERMINAL_SUCCESS` nem lifecycle `SANITIZED`.

Entre o baseline imediatamente anterior ao lote de releases e o readback
terminal dos 37 checkouts legados, o espaço disponível subiu de 5.034.356.736
para 13.096.800.256 bytes; o uso caiu de 94% para 85%. A seleção permaneceu API
B6, frontend 4E e worker B6, com PM2 3/3 online, health/banco `ok`, CB2
`4aeeaf665823` e backup `5ad85d7ad0e4` preservados.

O inventário legado de 47 checkouts sem lifecycle consumível foi retomado sem
auditoria global. Dos 3.057.389.568 bytes então presentes, 37 worktrees Git
registradas somavam 2.921.164.800 bytes; dez roots sem `.git`, totalizando
136.224.768 bytes, permaneceram excluídos e fisicamente preservados. Das 37, 25
estavam integralmente limpas e 12 continham somente bytecodes, cópias byte-exatas
de controles ou `.next`/`node_modules` e `next-env.d.ts` reconstruíveis.

Sob autorização vinculada à qualificação `d3f9f443…bd91`, os 37 alvos passaram
novamente por CAS de identidade, HEAD/tree, refs, status, holders e PM2. Foram
custodiados externamente 104 controles/resíduos pequenos em
`control-plane-sanitation-20261219-batch02`; o tar de transporte é
`29b168e0…dc9`, o manifesto SHA-256 é `1ceb512e…a7e8` e o manifesto físico é
`e1d807a1…f49`. O readback VPS × custódia foi byte-exato. Depois da retirada
literal dos resíduos enumerados, as 37 worktrees foram removidas por Git sem
força; paths e registros Git ficaram 37/37 ausentes, sem alvo preservado por
drift. A evidência administrativa `4d092349…797` declara a disposição
excepcional, não fabrica lifecycle/receipt canônico e registra
2.921.164.800 bytes qualificados retirados. O ganho real adicional de espaço
disponível foi 2.939.994.112 bytes, incluindo metadados Git externos aos roots.

Nenhum archive de `preparations` foi qualificado. O inventário P00
`f9acb9a9…b728` mantém esses roots como `EVIDENCE_PRESERVE`, e o inventário
detalhado `5a6d380f…c43` não fornece owner/evento de retirada para archives
volumosos nessa raiz. Evidências `.tar` conhecidas continuam protegidas; ausência
de adapter não foi convertida em autorização excepcional ou nova frente de
desenvolvimento.

## 4E565C5B — fotografia histórica 3/3, finalizada e administrativamente encerrada — 15/12/2026

**`4E565C5B_ACTIVE_3_OF_3 / ACCEPTANCE_SCHEMA2_PASS / INBOX_CONTINUITY_14_OF_14 /
FINALIZE_V2_PASS / SAVECOUNT_1 / MARKER_DEPLOYED / RETIREMENT_ZERO_ACTION /
LOCK_ABSENT / BUILDER_CLOSED / SUCCESSOR_CONTROL_PLANE_CLOSED /
PRODUCTION_HEALTHY`.** A release
`immutable-4e565c5b-external-20261215T112500Z`, target
`4e565c5b68eb0ffa917bdd9bee6261e6fcfa683b` e tree
`5ed01d35754cf9ffba72dd1d314f7635f8f92829` esteve selecionada em API, frontend e
worker nesta fotografia. Promoções parciais posteriores a superaram em API e
worker; seu frontend permanece ativo na composição B6 vigente. Os retornos
imediatos daquela transação eram CB2CB40E para API, 80E058BE para frontend e
D3C32FE1 para worker; o rollback durável #444 permanece autoridade separada. O
PR #509 está integrado e sua CI pós-merge concluiu 4/4 PASS. O PR #508 também
está `MERGED/CLOSED` no merge assinado
`cb51092d5bb3c6e6d908af73c2563ac8b01b1e28`; seus resíduos exclusivos de
worktree, ref local e ref remota foram retirados por CAS/lease, preservando o
checkout principal, stashes e as demais worktrees.

A transação
`immutable-4e565c5b-external-20261215T112500Z-api-frontend-worker-4e565c5b-once`
terminou em `DEPLOYED_RETENTION_INCOMPLETE`. O acceptance schema 2
`2323ea3605550b02730a1587c37135fd4f5b4e15c32f3c22aa87b500235c4a83` passou,
incluindo continuidade permanente do Inbox 14/14. O journal
`1ef8e4249817db2088e25c04210efa023fe393db134d7cd14cfb1645ee776c83`
registra `saveCount=1`. O dump pós-save é
`520274e38a779d2900d77e673424aff92b45a5826e3947cfd6e17d4ee50f6956`,
o marker `DEPLOYED` é
`03b48c21215b9a712028b78b51e80dc53ad47c939c59595f9b9a4bcc2749b99b`
e o retirement VPS terminou zero-action, receipt
`3c668e4b6c03a95383d9fb4a697aea27803c9c7183b0917435196c308b53fc03`,
sem comando tentado ou path removido. O lock está ausente.

O finalize nominal V2 reutilizou o control plane sucessor CB51092D sem substituir
a consumed execution original 4E. A autoridade `NEXT_IMAGE_CACHE_V1` é
`6d63a975bb76415bc31f4acd2e52efcf063e31853eb3ee2164250d783ead9439`
e o request V2 é
`e4ef7599938dd1a58c3c3aa16a6d5468309ba90a5a0120d4dbbdbd39812c524a`.
O driver original consumido continua `c25aa7e…fc2a`; o sucessor documental não
reescreveu target, release ou autoridade de execução.

O builder 4E terminou `SANITIZED/CLOSURE_RECORDED`, com terminal receipt
`d693a24a1fcde5543102a719e429fa91510b9321e53d5aa10dc18ef58a36415e`,
journal `7e2aa4e2f5db3bcb697e5d6df77b07fbff62c1d0a1bd351088e43d48508c7201`
e lifecycle `a298cb1b347b080b023fcd6f34b241c33440400dfbe30073cf09d1b5e801762f`.
Os dois comandos foram concluídos, raiz/worktree/registro Git estão ausentes,
a custódia exportada e o pacote `6dcb5a31…de29` permanecem preservados e foram
recuperados 3.396.923.392 bytes e 92.251 inodes.

O successor CB51092D também terminou `SANITIZED/CLOSURE_RECORDED`. O mesmo request
`2ff7bf0d8668730fe8b4920234c6e681ac4f82ec95893b9825a585d4c0125d67`
produziu operation receipt
`4f9a9fe9cca55796368528d3eae8f221ffb8f1b48229ffda1abf7ddb17d1d237`,
terminal receipt
`7edc9c7eca18b5413e34dbe98a71512c3bd28e38d42cbbeafb2dc904e396e1fc`
e lifecycle
`3b49a2a971a80fddd0ee3865ba80d3520b82f7a644c88371e931a72dabd45929`.
Cinco controles foram custodiados byte-exatos; checkout e registro Git estão
ausentes. A negativa anterior por `outputRoot` inexistente foi pré-efeito, e a
retomada criou somente o destino já selado no request, modo `0700`.

Na última observação autenticada, API, frontend e worker estavam online e com
readiness 3/3; health local/público e banco estavam `ok`. CRA-PR, SECULT-PE e Syer
Rodrigues estavam `CONNECTED`. Demo estava legitimamente
`desiredState=DISCONNECTED / observedState=DISCONNECTED`; esse estado natural não
é falha de acceptance e nenhum tráfego foi fabricado. O incidente Web Session de
14/12 permanece registrado de modo proporcional: houve recuperação operacional,
o CRA-PR conservou continuidade Meta Cloud e o PR #509 integrou a contingência
híbrida reativa e a proteção de credenciais sem ampliar o escopo documental do
PR #508.

As dívidas administrativas históricas permanecem independentes: o retirement
administrativo CB2 continua aberto com suas custódias protegidas, e gerações
`FAILED` sem autoridade de closure permanecem preservadas. Nenhuma dessas dívidas
foi reclassificada, reconstruída ou encerrada pela closure 4E.

## 80E058BE — fotografia histórica; builder SUCCESS e control plane encerrados — 14/12/2026

> Fotografia histórica superada pela promoção integral 4E565C5B. A release
> 80E058BE permanece retorno imediato do frontend.

**`FRONTEND_80E058BE_HISTORICAL / API_CB2CB40E_PRESERVED / WORKER_D3C32FE1_PRESERVED /
OWNER_TECHNICAL_ACCEPTANCE / SAVECOUNT_1 / LOCK_ABSENT / SUCCESS_BUILDER_CLOSED /
CONTROL_PLANE_CLOSED / FAILED_BUILDER_DEBT_PRESERVED / PRODUCTION_PRESERVED`.** A seleção daquela janela era
frontend `immutable-80e058be-external-20261213T221820Z`, API
`immutable-cb2cb40e-external-20261211T022825Z` e worker
`immutable-d3c32fe1-external-20261209T234502Z`. O retorno imediato do frontend é
3E1E46F9; os retornos da API e do worker permanecem D3C32FE1 e 9B1B,
respectivamente, sem substituir o rollback durável #444. O pacote autenticado é
`8aeb9bc4d38259fd2bfef0df716b983355ec9df7a98a0e616384d5bb97655e4e` e o
BUILD_ID ativo é `YoSfhvPQVS47mhhsLoOX3`. Os PRs #506 e #507 estão integrados.

O Owner concedeu aceite técnico, sem sessão autenticada no tenant CRA-PR e sem
converter respostas controladas em teste pessoal ou aceite contratual. A
homologação funcional terminou 17/17 e a continuidade permanente do Inbox 14/14;
a limitação conhecida do CSV de Satisfação permanece registrada no aceite. O
relatório funcional é `4484d1e2…f0d4`, a regressão completa `a9e6647b…08191`, os
resultados permanentes `e20131c5…1f7e9` e o acceptance permanente
`facab2e6c41cf272bdf6cd9b6eead22a749d4eeeedc547f4ce98a08514a01ce1`.

O primeiro attempt de finalize negou antes do save porque o retirement tool privado
estava em `0644`, fora do contrato `0600`. A continuidade ordinal 02 reutilizou o
mesmo request e lock autenticados, preservou o attempt original e concluiu sem
restart adicional. O journal terminal
`efec7bec962f8ddb0b19714b7b08aea4e2f8026bd02adaa84aca5c4685f9191b`
conserva literalmente `DEPLOYED_RETENTION_INCOMPLETE`; o finalize receipt é
`3bdab7be…`, o dump final `f644c053…`, o marker `a8dece72…` e o retirement
zero-action `bf40a78d…`, com zero comandos e zero paths removidos. `saveCount=1`,
holder encerrado e lock ausente estão autenticados.

O builder SUCCESS `immutable-80e058be-external-20261213T221820Z` terminou
`SANITIZED/CLOSURE_RECORDED`: intent `a101d246…04b72`, autorização
`fbbaada7…6d865`, terminal receipt `1d4d35e4…ef063`, journal
`2bb61e6f…b5e58` e lifecycle `20aa4085…2d9b75`. Os dois comandos foram concluídos,
a raiz e o registro Git estão ausentes e a custódia exportada foi preservada;
2.516.054.016 bytes e 75.848 inodes foram recuperados. O control plane funcional
`80e058bedbec` também terminou `SANITIZED/CLOSURE_RECORDED`, com operation receipt
`6764f267…ba992`, terminal receipt `53c90038…6e685`, lifecycle
`8fe56fbd…aaa5a` e driver authority `ae1cb348…c05e06`; os 19 controles estão
custodiados byte-exatos e checkout/registro Git estão ausentes.

O predecessor `immutable-80e058be-external-20261213T214848Z` permanece FAILED,
separado e fisicamente preservado. A negativa literal é
`RELEASE_DENY:node_version:v22.13.0`; o lifecycle administrativo continua OPEN
(`191a24b6…707a9`) porque o `failure-evidence.private` exigido pela rota de export
FAILED nunca foi materializado. Essa dívida não foi convertida em pacote, intent
ou autorização do SUCCESS e não autoriza repetir build, activate, acceptance,
finalize, save ou retirement VPS.

A autoridade CRA-PR permanece inalterada: setembro 15/0 e outubro 208/0 fechados;
novembro 221/256 como snapshot, total exato R$ 162,4756752 e total monetário
R$ 162,48. O aceite contratual do CRA-PR permanece pendente.

## 3E1E46F9 — frontend ativo e implantação operacional encerrada — 12/12/2026

> Fotografia histórica superada no frontend pela promoção 80E058BE. A release
> 3E1E46F9 permanece retorno imediato do frontend.

**`FRONTEND_3E1E46F9_ACTIVE / API_CB2CB40E_PRESERVED / WORKER_D3C32FE1_PRESERVED /
OWNER_TECHNICAL_ACCEPTANCE / SAVECOUNT_1 / LOCK_ABSENT / BUILDER_CLOSED /
CONTROL_PLANE_CLOSED / PRODUCTION_PRESERVED`.** A seleção
vigente é frontend `immutable-3e1e46f9-external-20261212T140841Z`, API
`immutable-cb2cb40e-external-20261211T022825Z` e worker
`immutable-d3c32fe1-external-20261209T234502Z`. O retorno imediato do frontend é
CB2CB40E, o da API é D3C32FE1 e o do worker é 9B1B; esses retornos por componente
não substituem o rollback durável #444. A API CB2 conserva seu overlay privado
`.data`, sem cópia para a candidata frontend-only. O pacote autenticado da 3E é
`bcd8668f581e76b987ec88dbbbb28d818d396f390cfec13964537d8e861f60d1` e o
frontend ativo publica BUILD_ID `8iVOTGZVpheJIbRzQCMl3`.

Os PRs #501, #503 e #504 estão integrados. O Owner concedeu aceite técnico à
3E1E46F9 com base na homologação controlada (relatórios 26/26, Inbox 10/10 e CSV),
reconhecendo expressamente que não houve sessão autenticada no tenant CRA-PR e
que respostas controladas não constituem teste pessoal integral nem aceite
contratual do CRA-PR. O acceptance técnico é `6a9e2742…8ee5`, o permanente V2 é
`deaaf6a8…60b0` e a evidência permanente 14/14 é `644b5ba6…a47f`. O finalize
nominal terminou com journal
`c137160660ef917649592f818082e48132f67f4c864882a1c70a3c9c4887f51f`, receipt
`fe350c8ee3f1607284af98d432fae0f783420d03bc5140d3c84545a99fea5db8`,
`saveCount=1`, dump `075516cd…6698` e marker `25832f0d…aee9` autenticados,
retirement VPS zero-action com receipt
`453ebf68def678ed63c08e664d8121e4a3e6acc11e7be8b91534c8f59dc135af` e lock
ausente. O journal histórico conserva literalmente
`DEPLOYED_RETENTION_INCOMPLETE`; os receipts posteriores complementam sua
interpretação e não o reescrevem.

O builder 3E1E46F9 terminou `SANITIZED/CLOSURE_RECORDED`, receipt
`929309a01d14814dafc65af29fe11b29b238452479f76f442dd93a781b5c8af7` e lifecycle
`ba42dea2091eac9663f2ecda779a12c66c18e85c3e74787e5a0c1556fb7e4348`; o journal
terminal é `6c6bb2b0…103bc` e a closure recuperou 2.515.587.072 bytes e 75.849
inodes. O builder CB2 já estava igualmente encerrado. O control plane funcional
`/opt/re7online/deploy-control/3e1e46f9d9be` terminou
`SANITIZED/CLOSURE_RECORDED`. O request schema 3
`61f790f6a5e725f6edfd4647d833a3a5c9bad72fd3e14b10434fbca375a76776` custodiou
19 controles byte-exatos; operation receipt `8140a4f6…e9cf`, terminal receipt
`350288d7…fc63`, lifecycle terminal `2527a513…c2ec` e driver authority
`6227c2e7…07d8` foram autenticados. Checkout e registro Git estão ausentes. O
control plane CB2 `4aeeaf665823` e as custódias ligadas à dívida administrativa
histórica CB2 permanecem protegidos.

O campo legado `activeDeploymentRecord` permanece apontando para o registro
7F8870F4 exclusivamente por compatibilidade com consumidores schema 9. Ele não é
a autoridade da seleção vigente. Esta fotografia histórica permanece em
`frontendOnly3e1e46f9Active20261212`. A seleção vigente deriva de
`apiFrontend55554cccActive20261231` no estado estruturado, com API e frontend
em 55554CCC e worker em 44144D3E, conforme o início deste documento.

O saneamento estrutural SHA-bound autorizado após o encerramento B6 terminou nos
lotes documentados acima. Os dez roots sem Git e os archives sem autoridade de
retirada continuam preservados; eventual lote posterior exige qualificação
própria. O retirement administrativo histórico CB2 e as obrigações contratuais
residuais CRA-PR permanecem pendências independentes, sem prioridade automática.

## CB2CB40E — fotografia histórica da seleção API/frontend e negativa pré-save — 11/12/2026

> Fotografia histórica superada pela promoção frontend-only 3E1E46F9. A API CB2
> permanece ativa, mas o frontend CB2 passou a ser retorno imediato. A transação
> produtiva CB2 concluiu posteriormente `saveCount=1`, dump e marker; sua dívida
> administrativa de retirement zero-action permanece aberta e não autoriza
> reescrever esta evidência histórica.

**Fotografia histórica:** `API_FRONTEND_CB2CB40E_ACTIVE / WORKER_D3C32FE1_PRESERVED /
FINALIZE_FAILED_PRE_SAVE / SAVECOUNT_0 / MARKER_ABSENT / RETIREMENT_NOT_STARTED /
PRODUCTION_PRESERVED / HISTORICAL_SNAPSHOT`.** A release
`immutable-cb2cb40e-external-20261211T022825Z`, target
`cb2cb40ea0416dc093863fca7df97156b139941f`, estava selecionada em API e
frontend; o worker permanecia na D3C32FE1. A homologação e a configuração
contratual concluídas antes do finalize permanecem preservadas. O journal
`444bcacca4146fe9b7c215268b90c0a780baae012ba7ae94e46b4ddb6cbbaa9a`
está literalmente em `FAILED/recoveryAction=finalize`, com `saveCount=0`, marker
ausente, dump anterior `0d9d78f9…881e` preservado e lock BOUND no device/inode
`64769:787453`. Não houve receipt de retirement, comando de retirada ou path
removido. Esse estado não autoriza retry, finalize, save ou liberação do lock.

A negativa externa observada foi
`GENERATION_RETIREMENT_DENY:external_handoff_runtime_cache_marker`, encapsulada
pelo driver como `DEPLOY_DENY:external_retirement_verification`. A causa é a
classificação do perfil operacional pela composição física `api,frontend`: esse
mesmo payload é usado tanto pela promoção frontend-only quanto pela promoção
fixed-current API/frontend. No fixed-current, a verificação externa ocorre antes
do save e do marker; exigir nesse ponto o marker futuro criou uma circularidade.
Composição física, seleção efetiva, perfil operacional e fronteira temporal são
autoridades distintas.

A correção do PR #502, integrada no merge `3e1e46f9…37ae4`, derivou a exceção
pré-save somente do conjunto autenticado journal fixed-current + runtime manifest
+ autoridade `NEXT_IMAGE_CACHE_V1` + lock + intent de retirement. O inventário
vivo permaneceu estrito e confinado; frontend-only e fases pós-marker continuaram
exigindo o readback/marker aplicável. A continuidade ordinal 02, request
`7a600eda…7d86`, ficou fechada ao request anterior, acceptance, journal FAILED,
outputs literais, consumidor antigo que reproduz o predicado interno, retirement
tool sucessor autenticado como blob Git, driver/wrapper sucessores e recaptura do
cache. Ela foi executada sem editar o journal histórico nem os consumidores
originais e produziu journal terminal `119ee2ce…962`, `saveCount=1`, dump
`c4ea86ee…bb57`, marker `390eff0f…c11c3d` e liberação do lock.

A negativa administrativa posterior ocorreu antes do retirement zero-action:
`GENERATION_RETIREMENT_DENY:external_handoff_installation_verification:RELEASE_DENY:forbidden_release_entry:api-runtime/.data`.
Não há receipt de retirement CB2; foram executados zero comandos e removidos zero
paths, e o overlay `.data` permanece preservado. O builder CB2 terminou
`SANITIZED/CLOSURE_RECORDED`, com receipt `6b1d7457…c073`, journal
`fa1fdb7d…29d8e`, lifecycle `5999dc09…8dd4`, 2.515.623.936 bytes e 75.852 inodes
recuperados. O control plane histórico `4aeeaf665823` permanece protegido; o
sucessor `3e1e46f9d9be` foi encerrado após custódia byte-exata de suas dependências.
A resolução futura reutiliza essas custódias e os consumidores existentes de
retirement, lock e receipt sob autorização distinta; não pressupõe reconstruir o
checkout encerrado.

## CRA-PR — autoridade contratual e entrypoint operacional implantados — 10/12/2026

**`PR499_PR500_MERGED / CONTRACTUAL_DECISIONS_APPROVED /
OPERATIONAL_ENTRYPOINT_DEPLOYED_IN_CB2 / CONFIGURATION_INITIALIZED /
CRA_PR_CONTRACTUAL_ACCEPTANCE_PENDING`.** O PR #499, integrado no merge
`65240bfde014db8099df279fbb45767093e5d2cf`, estabelece um único read model
tenant-scoped para quantidades contratuais e duas projeções: a gerencial entrega
somente canal lógico WhatsApp, sessões receptivas e mensagens Utility; a interna
RE7, protegida por superadmin, acrescenta preços, licença, subtotais, total exato,
arredondamento e evidência técnica. Valores financeiros, provider, transport e
identificadores internos não são serializados para API, CSV, impressão/PDF ou
navegador do tenant, inclusive administradores do tenant.

A autoridade receptiva usa `InboundMessage.createdAt`, identidade canônica e
deduplicação somente por identidade lógica persistida pelos produtores; conflito,
anonimização ou identidade não comprovada interrompem a equivalência, sem heurística
por telefone. A janela rolling de 24 horas vale a partir de novembro/2026. Inbound genuíno do usuário
continua elegível mesmo quando `management_only`; somente evidência sintética,
interna ou callback técnico é excluída por essa classificação. Setembro/2026 e
outubro/2026 permanecem fechados sob a autoridade histórica fixed-anchor em 15 e
208 sessões por autoridades de fechamento SHA-bound e preços da própria competência;
aplicar rolling retrospectivamente a setembro produz 13 e não reescreve o
fechamento. A mensagem Utility exige campanha real, template e categoria históricos,
aceite do provider como instante efetivo de envio, primeiro evento imutável
delivery/read, último inbound
canônico estritamente anterior e janela maior ou igual a 24 horas, com negativas
para test-send direto ou aninhado, Marketing, duplicidade, opt-out anterior e
evidência insuficiente. Leitura posterior não desloca a competência da primeira
entrega reconhecida; `OutboundMessage.createdAt` e status final mutável não são
substitutos de evidência de entrega.

A reconciliação somente leitura preservada autenticou novembro em 221 sessões e
256 mensagens Utility. A fixture sanitizada reproduz os mesmos quantitativos e a
memória interna `150 + 221 × 0.0050 + 256 × 0.0444167 = 162.4756752`, com total
monetário 162.48; fixture não é homologação produtiva. Não há migration nem
backfill: o read model usa evidência persistida existente e consultas temporalmente
limitadas pelas autoridades de cobertura. A equivalência pode ser `insufficient`;
nesse estado nenhuma memória financeira definitiva é publicada. O produtor interno
da configuração schema 2 preserva propriedades preexistentes, autentica tenant,
JSON anterior, vigências, coberturas, preços e fechamentos. Essa descrição é a
qualificação histórica anterior à materialização: a configuração foi depois
inicializada na API CB2 por request e autorização próprios.
Na R2, sessões e Item 4 passaram a consumir o mesmo universo normalizado de
inbounds; entregas conhecidas sem instante imutável e eventos contraditórios
degradam a equivalência, e retries lógicos não mudam de competência. Os indicadores
operacionais de campanha continuam derivados do agregador já homologado, enriquecidos
somente pela unidade contratual. A projeção tenant-facing trata explicitamente
`proven`, `not_proven` e `insufficient`; competências fechadas exportam a quantidade
consolidada mesmo sem fabricar linhas históricas. A configuração consumida exigiu
request, autorização externa `AUTHORIZE_ONCE`, CAS, lock, readback e receipt durável;
update ordinário não pode retirar fechamentos, enquanto retificação usa ação e
autoridade de supersessão próprias. Sua autoridade durável permanece preservada.
Na R3, o agregador operacional reutilizado recebe os limites da competência em
`America/Fortaleza` e observa callbacks pelo instante imutável de delivery, sem
alterar seus consumidores UTC legados. Inconsistências anteriores só bloqueiam a
competência quando podem influenciar sua borda de 24 horas; entrega conhecida sem
instante bloqueia apenas o intervalo demonstrável entre aceite e observação. A ação
`CLOSE_COMPETENCE` acrescenta exatamente um fechamento ligado à fotografia canônica,
preserva byte semanticamente os anteriores e mantém retificação separada. A sequência
initialize → apuração → autorização → fechamento → readback → reapuração foi provada
em ambiente isolado. Na R4, a fotografia de fechamento passou a vincular também o
tenant, a autoridade financeira completa, a vigência e o SHA dos preços, moeda,
licença, preços unitários, subtotais e total; quantidades iguais com preços distintos,
tenant distinto, competência aberta e fotografia filtrada por campanha são negativas.
O escopo `monthly_unfiltered` integra request e validação do consumidor; relatórios
filtrados permanecem consultáveis, mas não fecham a competência. Evidências descartadas são
consideradas enquanto puderem alcançar a competência por renovações rolling sucessivas
ou influenciar Utility aceita antes e entregue dentro dela, sem bloquear inconsistência
histórica irrelevante. A cadeia física INITIALIZE → apuração → autorização →
CLOSE_COMPETENCE → persistência/readback → reapuração, replay negado e substituição
ordinária de fechamento negada foi exercitada no PostgreSQL local isolado. Retificação
excepcional conserva no receipt o conteúdo integral da autoridade substituída, não
somente seu hash.

O complemento operacional mínimo do PR #500 compila
`src/billing/contractualMeasurementConfigCli.ts` para
`api-runtime/dist/billing/contractualMeasurementConfigCli.js`, incluído pelo
produtor existente que copia todo `dist`. `prepare`, `consume` e `status` reutilizam
os produtores/consumidor do PR #499, arquivos privados canônicos, criação
exclusiva, SHA/readback, lock tenant-scoped, CAS, `AUTHORIZE_ONCE` e receipt
persistido. O banco alvo é derivado somente de um processo API vivo autenticado
por PID/start ticks/executável/CWD; não se inicia servidor, worker ou scheduler e
nenhuma credencial ou memória financeira é emitida em stdout. PostgreSQL isolado
exercitou as quatro ações, retomada posterior ao commit sem replay, negativas e
isolamento. A composição implantada foi API/frontend; o worker ficou fora do
grafo transitivo desse delta. O entrypoint foi introduzido na API CB2 e permanece
disponível na API B6 ativa; a configuração CRA-PR foi inicializada e permanece
preservada. Na fotografia de 10/12, a
homologação técnica controlada e o aceite técnico do Owner ainda não substituíam
sessão autenticada nem aceite contratual. Essa pendência foi parcialmente
superada em 19/12 pela homologação externa, faturamento e fechamento técnico de
novembro registrados no início deste documento; as obrigações contratuais
residuais continuam separadas. Revisão, integração, deploy, `INITIALIZE` e
`CLOSE_COMPETENCE` de novembro não são pendências atuais e não devem ser
repetidos.

## D3C32FE1 — produção integral 3/3 e retenção administrativa encerradas — 10/12/2026

**`DEPLOYED_3_OF_3 / HUMAN_ACCEPTANCE_7_OF_7 / PERMANENT_ACCEPTANCE_14_OF_14 /
SAVECOUNT_1 / LOCK_ABSENT / ADMINISTRATIVE_RETENTION_CLOSED / PRODUCTION_PRESERVED`.**
A release `immutable-d3c32fe1-external-20261209T234502Z`, target
`d3c32fe1c84eb3d55f57a184c2172c9b8f2a8164`, está selecionada em API,
frontend e worker. Os retornos imediatos permanecem, por componente, API/worker
9B1B e frontend 71432FDD. O finalize nominal V2, o acceptance, o save único, o
marker e o retirement zero-action estão concluídos; o lock está ausente. O
journal histórico `32eed630f806127f723bfcf8b3f862c6aada98325109f0de0de04642393e061a`
conserva literalmente `DEPLOYED_RETENTION_INCOMPLETE` e não deve ser reescrito.

A retenção administrativa foi encerrada sem reescrever o journal produtivo. O
builder exportado preserva contrato, admission, lifecycle, export receipt e
custódia; o contrato físico
de capacidade `2e617802d94b23ab63ca320fab799fbfb4b457840be28b0767400aaed022fdbf`
foi serializado fora da forma canônica cuja projeção é
`de829115913ee10a5619e98a9f01a1decdd9b3715d1d8dbaa4411a7a987f4fba`.
O helper V4 negou corretamente `DURABLE_DISPOSABLE_ADMISSION_BINDING` antes da
publicação da intent ou de qualquer efeito. A sucessão V4
`0fd0812d8335db380ac9fdf24a930c93a1eca97e283853624d7c62e556152216`
e todas as autoridades históricas permanecem byte-exatas.

O PR #496 integrou a correção preventiva e a continuidade excepcional fechada à
capacity histórica, ao admission report `5d359a20…3d0c`, ao lifecycle
`479f7459…5594` e ao export receipt `d026a5f8…17d3`, sem substituir seus bytes.
A continuidade `956d2a51…9b9e`, a sucessão V4→V5 `094f5304…959c` e o helper V5
`3d4d8953…42e` permitiram o prepare e o execute únicos. O builder terminou
`SANITIZED/CLOSURE_RECORDED`, com lifecycle `c4e92856…e045`, journal
`e3cfe5fd…e20d` e receipt `22eee3d9…8ebf`: 2/2 comandos concluídos, raiz,
worktree e registro Git ausentes, 3.394.949.120 bytes e 92.208 inodes
recuperados, locks livres e custódia exportada preservada. A causa foi a
transformação genérica de autoridade imutável com canonicalização parcial; para
novas gerações, a admission agora nega capacity não canônica antes de `OPEN` e
alocação.

O control plane D3 já estava `SANITIZED/CLOSURE_RECORDED` no readback anterior ao
execute do builder e não foi consumido novamente. Sua árvore física histórica
`f5809555…5a30`, lifecycle terminal `4aa2b147…19ca`, receipt operacional
`fd389aa2…b180` e receipt terminal `cd3a0da1…23fe` permanecem custodiados.
Nenhuma fase operacional ou administrativa dessa geração permanece aberta. A
próxima frente canônica é `CRA_PR_CONTRACTUAL_RECONCILIATION`: começa pela
conciliação das obrigações e evidências já existentes, sem presumir nova
implementação, deploy, migration ou backfill.

## Frontend-only 71432FDD — implantação e retenção administrativa encerradas — 08/12/2026

**`FRONTEND_DEPLOYED / API_WORKER_9B1B_PRESERVED / SAVECOUNT_1 /
ADMINISTRATIVE_RETENTION_CLOSED / LOCK_ABSENT / PRODUCTION_PRESERVED`.**
A release `immutable-71432fdd-external-20261207T133109Z`, target
`71432fddf35df6549bf1f2a654312262b8895d58`, foi selecionada somente no
frontend naquela fotografia. API e worker permaneciam em
`immutable-9b1b0fa7-external-20261205T213545Z`; 9B1B também era o retorno imediato
do frontend. A seleção foi superada pela D3C32FE1 integral 3/3; os releases
71432FDD e 9B1B permanecem somente nos papéis de retorno imediato declarados no
registro D3. O acceptance humano efetivamente registrado foi 7 PASS, 0 FAIL e 0
NOT_TESTED; a evidência permanente foi 14/14. Isso não constitui aceite
contratual do CRA-PR.

O finalize publicou journal histórico
`2661d0707c76a52d07bfd0067258c4517584e6453d6d4699731b5291fbe2eb8c`,
dump PM2 `c3a03f41749760a037e9f28bb1ad2f2a0db7787ac8cdf1901afe2228ac7ed297`,
marker `51925907a5438f436ed73846918c6a73965489a6896d2b1faff4aa75eff389d1`
e receipt de finalize
`3058085ecaf47eb157d825d6b696020c163a1378cf6fbe6b9777867b6324e56a`.
`saveCount=1`, holder encerrado e lock produtivo ausente. O journal conserva
literalmente `DEPLOYED_RETENTION_INCOMPLETE`; a resolução administrativa posterior
não o reescreveu.

O primeiro handoff falhou porque o pathname absoluto `AF_UNIX` possuía 157 bytes.
O PR #490 integrou endpoint relativo confinado e disposição autenticada do lock
`ROLLED_BACK`; a transação independente posterior ativou o frontend. Na closure,
a primeira tentativa administrativa de retirement foi negada antes de qualquer
comando pelo predicado
`evidence_destination_parent_missing:deploy-lock-v2-receipts`. O PR #492 separou
prova histórica, materialização autorizada do pai e continuidade schema 4. A
execução terminal produziu receipt zero-action
`a11e0a64fc81f49a810fc527ac784b2cddd064671f23e9f3da1cb403681c3cbd`
e receipt complementar
`ee190f1af0ad19b86111e25340f3d99223e3a085964fa8623671a13b547d8278`:
zero comandos, zero paths removidos e lock liberado. Attempts, negativas e
autorizações consumidas permanecem preservados; não normalizar essas recuperações
como rota esperada.

O builder terminou `SANITIZED/CLOSURE_RECORDED`: lifecycle
`d1d328de881d19012ddbc27e2a8213806afed5baf6f9e44e3a44ecefec0977b0`,
receipt `42a4a88dc37b6ba1f94d7c677de405728ae96a98588305b0a89547cf8c44d34d`
e journal `6ffc1ac0fbdef177ea5e4c32a408ee3fa108eca90e82d2de840f647abbd4ed7c`.
Foram recuperados 2.514.464.768 bytes e 75.819 inodes; raiz, worktree e registro
Git estão ausentes, com a custódia exportada preservada. O control plane funcional
original `71432fddf35d` também terminou `SANITIZED/CLOSURE_RECORDED`, com receipt
operacional `229cfc4f05b17e2c980fccc7ed3989c937ae5fb87ace5f71e05945978428a5e2`
e receipt terminal
`764feedaea34e265437540bfaff4ae5e931a6777bae62ef62cb3254632ca17dc`;
seus três controles selecionados permanecem na custódia privada. Worktree,
registro Git e branch exclusiva do PR #492 foram retirados por identidade e
CAS/lease. Os control planes sucessores já encerrados não foram repetidos.

## Metodologia operacional vigente — reutilização e qualificação P00-D

A qualificação de novas gerações reutiliza a única matriz produtor → consumidor
→ fase → host de `DEPLOY_ARTIFACT_LIFECYCLE.md`; não cria matriz, wrapper ou
coordenador paralelo. A condução aplica `REUSE_FIRST`, `CONSUMER_VERIFIED`,
`PHYSICAL_READY` e `EXECUTE_ONCE`, distinguindo `CODE_REVIEW_PASS`,
`COMPOSITION_QUALIFIED`, `PHYSICAL_INPUTS_READY` e `EXECUTION_AUTHORIZED`.

A rota é selecionada pelo perfil e pelo consumidor real. 9B1B é a referência
prioritária nominal integral V2; 7F8870F4, a referência parcial `api,worker`;
71432FDD, a referência frontend-only. V3 e schemas 3/4 são recuperações
excepcionais. Os demais perfis versionados permanecem suportados. Estado físico
volátil é recapturado apenas na fronteira consumidora; prova estável válida não
é repetida. Detalhes executáveis permanecem exclusivamente no `DEPLOY_RUNBOOK.md`.

O precedente D3C32FE1 torna explícito que reutilizar não é transformar uma
autoridade selada por ferramenta genérica. A preparação recupera os produtores e
consumidores canônicos, chama suas funções de canonicalização e valida também os
consumidores transitivos da closure antes do primeiro selamento. O helper efetivo
é o exigido pelo lifecycle e autenticado fisicamente — V5 na closure D3 — enquanto
V4 permanece predecessor histórico. A continuidade V4→V5 resolve somente a
autoridade histórica não canônica e não integra a rota nominal futura.

Indicadores retrospectivos reutilizam somente evidências existentes. As cinco
linhagens enumeraram 34 follow-ups (`14 + 6 + 5 + 2 + 7`); esse total inclui
correção, prova, governança, closure e documentação e não representa 34 defeitos.
Cada geração produtiva preservou build-once e save único; a 195D acrescentou um
build integral instalado e inativo, sem ativação. Os registros não oferecem
telemetria contínua confiável de horas, intervenções humanas ou custo computacional.
Bytes e inodes recuperados medem capacidade, não desperdício financeiro.

## Release de relatórios 9B1B0FA7 — fotografia histórica 3/3 de 06/12/2026, retenção encerrada

**`DEPLOYED / ADMINISTRATIVE_RETENTION_CLOSED / SAVECOUNT_1 /
MARKER_DEPLOYED / LOCK_ABSENT / PRODUCTION_PRESERVED`.**
A fotografia terminal de 06/12/2026 registrou a geração integral
`immutable-9b1b0fa7-external-20261205T213545Z`, target e
control plane original `9b1b0fa757015d81b88f1ae6ef2917cd79d6be66`, tree
`91023b3c447b9a6c684abd2b559317973f52391a`, selecionada então em API, frontend
e worker. Essa seleção 3/3 é histórica: primeiro foi superada pela promoção
frontend-only 71432FDD e, depois, pela D3C32FE1 integral 3/3. Na fotografia
intermediária de 08/12/2026, API/worker continuavam 9B1B, frontend era 71432FDD e
9B1B era o retorno imediato do frontend; atualmente os três componentes usam
D3C32FE1. O PR #483 foi integrado e a CI pós-merge
`47569021315` passou 4/4. Na fotografia 3/3, a 95FD era o retorno imediato
protegido; #444 continua rollback durável. O HEAD canônico do control plane após a
continuação normal V2 é `84fd138e6ee8ce674e3c411c24cebcb4dfcfc4c6`.

O journal produtivo terminal possui SHA-256
`bf677818d391a75e2abe76e83cd39d45807d0308e86a39939d3b2dc443c1e3ab`
e conserva literalmente o estado histórico `DEPLOYED_RETENTION_INCOMPLETE`;
ele não foi reescrito pela closure administrativa posterior. O dump PM2 é
`fc33849846d2cc368e738d9b042a67c79777e8c8ed4ce7e1d1e6535891cce4f1`,
o marker `DEPLOYED` é
`8dec9d9fdce59130e2c94562388ea59e1dc2bbea48ed2ff11aca19d144661336`,
o receipt de retirement zero-action é
`7fa1697a7c1188e97c9e51407abe61161bb703d74099c1df06e7bb6d8b3ba6ab`,
`saveCount=1` e o lock está ausente. O acceptance schema 2 anteriormente
materializado permanece autenticado, sem republicação.
A homologação humana registrada é 14 PASS, 0 FAIL e 2 NOT_TESTED; o aceite
contratual CRA-PR permanece pendente. Os dois itens não exercitados foram a
impressão/PDF individual e a ausência de repetição do valor contratual agregado
em cada sessão. Não fabricar PASS nem interpretar essa manifestação como aceite
contratual do CRA-PR.

O finalize normal V2 foi concluído pelo control plane sucessor `84fd138e…c4c6`,
com request final `667edba5ead3c9e0332b3cbb614ae4ef5c5fb23c044e3509cd78a8cf4d6d18a3`
e autoridade de cache V2 efetivamente consumida
`f42f656a0d4045c715bb174a37e022b0f5b323d79c5e595574190565c206d10b`.
O request inicial `5c394198…fb70` permanece evidência distinta e não substitui
o derivado consumido. Driver original, consumed execution, controles e custódias
permanecem protegidos.

O builder terminou `SANITIZED/CLOSURE_RECORDED`: lifecycle
`5c7d08e7b60d19a7fab94c7441d730f139ee68a53eef90a7ab1fdd307f1528a0`,
receipt `aeba7f9c65bc03c519ec0e5a1ef6a5adf7294663f245daaa7bb34bc2cf40c42e`
e journal `793d7c4021e2fa4b4dda59f4c1abfa83bd01beef7f539433ca43015a6bd3b545`.
Foram retirados 3.394.752.512 bytes e 92.201 inodes; raiz, worktree e registro
Git estão ausentes, com custódia exportada preservada. O control plane 84FD
encerrou com receipt operacional `c6db0c1f…2149`, receipt terminal
`227e8d99…bc2a` e lifecycle `325970e7…1278`; a worktree auxiliar de closure foi
retirada sem força e não possuía referência própria.

A homologação determinou refinamento posterior: um CSV e uma ação
**Imprimir / Salvar PDF** para cada aba ativa, ambos integrais sobre os resultados
filtrados e independentes da paginação. Controles redundantes por tabela, card,
distribuição, detalhe ou seção devem ser removidos; a saída consolidada final deve
ser preservada. Em 06/12/2026, a implementação frontend-only foi concluída na
branch candidata `feat/reporting-output-simplification-20261206`: a página real
Next passou 22 cenários Chrome/CDP com 137 registros, incluindo completude,
readback temporal, guardas e uma única ação por saída. A revisão terminal congela
1d, 7d, 30d, mês anterior UTC e período personalizado em limites exatos aceitos
pelo parser real do backend; avanço do relógio não produz falso drift, enquanto
alteração real continua negada. Conversas preserva no
mesmo CSV integral os campos e autoridades do produtor HTTP original — inclusive
escolhas operacional e histórica de departamento, contato, protocolo,
participação, canal, status e tempos — e incorpora na impressão os atendimentos
concluídos por setor. Satisfação autentica snapshots completos antes e depois do
CSV HTTP e preserva seus bytes e quoting; Conversas também nega publicação diante
de divergência do recorte de atendimentos concluídos. Controles granulares
inertes foram retirados. Os metadados de Conversas e Satisfação agora derivam dos
snapshots coerentes efetivamente exportados, sem reutilizar totais ou referências
temporais da tela anterior e sem prometer atomicidade entre requisições HTTP.
Atendentes e Satisfação mantêm suas projeções integrais;
Medição preserva autoridades separadas e não duplica valor agregado por sessão.
A aba consolidada permanece inalterada. Esse delta foi integrado pelo PR #486 no
merge canônico `2cb1436a885729184a5ccd3d94d3c5215dd90fac`, tree
`e9faa58727c49f62886b7234b67ceb88c63c51cb`, com CI pós-merge
`47732719971` 4/4. O refinamento foi implantado pela promoção frontend-only
71432FDD, homologado pelo Owner em 7/7 e encerrado operacional e
administrativamente. A fotografia humana anterior 14 PASS / 0 FAIL / 2 NOT_TESTED
permanece evidência histórica da 9B1B; o aceite contratual CRA-PR continua distinto
e não foi inferido.

A qualificação preventiva posterior da rota frontend-only corrige somente duas
fronteiras materiais antes de qualquer build: `tests/browser/**` é superfície de
prova sem runtime, mantendo caminhos desconhecidos em negativa conservadora; e a
projeção do grafo mantém simultaneamente a release anterior em `activeReleases`
quando ela continua servindo API/worker e como retorno imediato do frontend. A
cadeia reutiliza o pacote integral `api,frontend`, promove somente `frontend`, sela
preflight antes da seleção e faz `activate` consumir seu SHA exato. No contrato
externo, o cache permanece ausente no `prepare`; se Next o criar depois da
ativação, a projeção instalada o autentica exclusivamente por
`NEXT_IMAGE_CACHE_V1`, sem alterar contrato, manifesto, índice ou métricas
seladas. O finalize moderno exige acceptance permanente schema 2 derivada de
relatórios reais, vincula seu SHA e `ACEITE TÉCNICO PASS` ao marker antes do save,
executa retirement canônico zero-action e libera o lock apenas após terminal
autenticado. PM2/readiness continuam simulados no ensaio isolado; materializador,
wrapper, executor, verificador e retirement são os consumidores versionados reais.
Essa qualificação foi consumida pela implantação frontend-only 71432FDD e não é
mais backlog funcional. Suas provas isoladas continuam distintas da homologação
humana 7/7 e do aceite contratual CRA-PR ainda independente.

## Release de relatórios 95FD82B9 — implantação encerrada, aceite funcional com ressalvas — 04/12/2026

**`DEPLOYED_RETENTION_INCOMPLETE_HISTORICAL_JOURNAL /
ADMINISTRATIVE_RETENTION_CLOSED / SAVECOUNT 1 / MARKER DEPLOYED /
LOCK ABSENT / PRODUCTION PRESERVED / REPORTING_ACCEPTANCE_PARTIAL`.**
A geração integral `immutable-95fd82b9-external-20261203T094652Z`, merge
`95fd82b9ad2856b969384708329687775a83b93c`, está instalada e ativa 3/3. A
continuação V3 ordinal 02 foi executada uma única vez pelo wrapper sucessor após
revalidação integral do inventário vivo. O journal terminal é
`303822bf5a775a2e0adfac8019dfecaa936923501a64fd5394f55011c277228b`, o
dump PM2 é `8ba6bd7de858a29891dafccac0ddf9aaeb7fa1c41fe549642233d9f9db7fa152`,
o marker `DEPLOYED` é
`fa73c4f906a82e2410b3aa286839a48b108b947de32530109113d7d7ddca9635`,
`saveCount=1` e o lock está ausente. Retirement foi estritamente zero-action:
receipt `d6486e10c20af4ed5e382d321db46170d184d88b83ae9f637c7b3ee76d4f8914`
e review `aa41ef95e4221128cd8ac8c76b86e096b52b294c8157d4b68d8cf1a0ebc173d2`;
o journal terminal histórico permanece `DEPLOYED_RETENTION_INCOMPLETE`, sem
reescrita. A dívida externa foi posteriormente quitada pela closure administrativa
complementar. API, frontend e worker permanecem em 95FD, health e
banco passaram, quatro Web Sessions produtivas estão `CONNECTED` e o laboratório
histórico continua `QR_REQUIRED`. Os parágrafos seguintes preservam a cronologia
pré-terminal e não substituem essas autoridades terminais.

Em 04/12/2026, a closure administrativa complementar terminou sem efeito
produtivo. O builder 95FD alcançou `SANITIZED/CLOSURE_RECORDED`, terminal receipt
`029d5042df972c7a7c970a7be47f205a2a542347665028e63b9a4abba454a182`,
journal `00d56d6b79339959af69fdf82a0b9970d3312ec60add99f334da584481075c4a`
e lifecycle `660d6190550f7d50cc5afe497073980d46197365b62a8cb2d0ebd982ee551687`.
Os dois comandos selados concluíram; raiz e registro Git estão ausentes;
3.394.101.248 bytes e 92.186 inodes foram recuperados; custódia e export receipt
permanecem preservados. O control plane original encerrou com receipts
`e2189eaa…7d1c` / `78e66a92…beac` e lifecycle `95346f26…e0d6`; o sucessor,
com `c452cd69…4ce0` / `fa4038c6…841b` e lifecycle `5eff9183…002f`. As duas
worktrees exclusivas e a branch documental do #480 foram retiradas por
CAS/lease; controles privados e driver consumido seguem custodiados. A geração
195D permanece instalada, inativa e protegida sob autoridade separada.

A
intenção zero-action `5eb6058f…97f3` foi autorizada por
`01e92548…41f7`, e `check-external-retirement` retornou
`EXTERNAL_RETIREMENT_READY`. A única chamada autorizada de preflight foi negada
antes de transaction root, journal e lock porque o argv forneceu um caminho no
campo `--release`, cujo contrato exige o ID literal. Não houve retry nem mutação
produtiva. Após a conectividade retornar, current, PM2, dump, health, lock,
candidata, geração `195d4157` e ausências transacionais foram recapturados. O
`check-external-retirement` reabriu o root policy do control plane consumido e
retornou `EXTERNAL_RETIREMENT_READY`. A chamada sucessora usou o ID literal,
alcançou `PREFLIGHT_PASS` e criou o journal
`178d8445…621c86`; o lock ficou ausente após a chamada. Após nova autenticação
temporal, a única ativação autorizada promoveu API, frontend e worker e terminou
em `AWAITING_ACCEPTANCE`. O journal vigente é `b8acb1c8…64ebf1`, current 3/3
aponta para 95FD, readiness e health local/público passaram, o banco respondeu
`ok` e CRA-PR, SECULT-PE, Demo e Syer retornaram naturalmente a `CONNECTED`. O
laboratório histórico permanece `QR_REQUIRED`. `saveCount=0`, o dump anterior
`eb1dc911…e9f` permanece byte-exato e o lock `124ed2ad…ed72` está presente como
exigido pela fase. O acceptance schema 2 foi materializado canonicamente com SHA
`de574572…17324`, perfil `0dc6c91a…328569` e continuity evidence
`74ccb058…44b11`. O request normal `dfe6314b…2caae` derivou o driver da consumed
execution. A única chamada autorizada do wrapper terminou antes do save com
`DEPLOY_DENY:runtime_cache_reconciliation_binding`: a árvore ativa continha
extras legítimos de runtime cache, mas o request foi selado com
`optionalAuthorities={}`. O journal passou a `FAILED/recoveryAction=finalize`,
SHA `c26fe883…11f9`; `saveCount=0`, dump, marker ausente e lock permaneceram
intactos. Não houve retirement nem segunda chamada. A raiz externa do Inbox
preservou identidade física. A geração
bloqueada `195d4157` permanece preservada e não pode ser reutilizada como
sucessora.

O Owner decidiu manter a versão atual, sem rollback, e registrou aceite humano
parcial: continuidade de lido/não lido, atribuição/continuidade do Inbox,
relatórios por atendente e continuidade geral passaram; relatórios de Automação
e Imprimir/Salvar PDF falharam; CSV e apresentação gerencial não foram testados
pelo Owner. Esses resultados não foram ampliados nem convertidos em PASS. O
aceite funcional integral dos relatórios e o aceite contratual CRA-PR continuam
pendentes e pertencem ao backlog incremental.

O acceptance transacional permanece separado desses resultados funcionais. O
perfil canônico de continuidade do Inbox contém 14 requisitos e foi novamente
confrontado com a CI exata do target `95fd82b9` (run `47078669340`, 4/4 PASS),
com os relatórios de integração do driver/gate/árvore efetiva e com o readback
físico pós-ativação. API, frontend e worker seguem online em 95FD; quatro Web
Sessions produtivas estão `CONNECTED`; o laboratório histórico permanece
`QR_REQUIRED`; a raiz persistente do Inbox, retornos e releases protegidas estão
presentes. Isso demonstra a compatibilidade técnica 14/14 sem fabricar novo
teste humano. O acceptance físico existe e permanece autenticado; a autoridade
V3 foi consumida exatamente uma vez e encerrou a continuação. Não repetir
wrapper, driver ou save.

O inventariador canônico foi executado em modo somente leitura sobre a árvore
viva. Manifest `6e16a55b…ddee7` e index `6303c45b…561b4` permanecem
imutáveis; os únicos extras admitidos são `frontend-runtime/.next/cache` e
`images`, onze diretórios de chave `0755` e onze arquivos regulares `0644`
(`png`, `webp` ou `jpeg`), todos confinados pela política
`NEXT_IMAGE_CACHE_V1`, com tamanho e SHA-256 individual registrados. Nenhum
`.data` ou overlay alheio foi reclassificado. O produtor sucessor recapturou e
selou essa fotografia na autoridade V3 `14f6a249…3a4d`; qualquer drift material
posterior deve negar a execução, nunca ser congelado ou corrigido apagando cache.

O PR corretivo #481 foi integrado canonicamente no merge
`f78f5bc4201ee03353fe6a3ec10aad8a154e9883`, tree
`b980d6ac392def98c2d09580d83104e2ed71cd61`. Ele preserva V1 e os perfis
históricos, amplia a rota normal V2 para
`api,frontend,worker` e introduz uma continuidade V3 fechada à negativa atual.
Ela autentica request/evidências anteriores, acceptance, lock, manifest/index,
runtime manifest, consumed execution, driver original, checkout/driver sucessor,
retirement zero-action e inventário exato, usando ordinal e outputs exclusivos.
As regressões locais concluíram 20/20 no produtor composto, 24/24 no wrapper e
151/151 no driver. A R1 (`5c987389…9d23`, tree `6b49329d…2030`, CI
`47372097996` 4/4) provou V2/V3 com o acceptance textual histórico
`ACEITE TÉCNICO PASS\n`, SHA `1427ff7d…e7a`; ela não comprovou o materializador
schema 2 da 95FD. A R2 corrige somente essa fidelidade e restaura a matriz
permanente: rota normal sem cache, V2 3/3 com cache vivo e V3 após a negativa
real. No HEAD `5b8720d6…7302`, tree `b980d6ac…cd61`, CI `47379950541` 4/4,
as três rotas executaram o materializador e consumidor reais do acceptance
schema 2, binding durável 3/3, driver consumido, PM2 real, save único, dump,
marker, retirement zero-action, terminal, lock ausente e replay negado. A V3
produziu primeiro `runtime_cache_reconciliation_binding` e preservou os bytes do
acceptance `a45b85cf…9f6` até a closure. O precedente `fa10f4f5` já registrava o
predicado; a novidade provada é 3/3 + `consumedControlPlaneExecution` +
acceptance schema 2 derivado da autoridade durável.
O control plane sucessor foi materializado em
`/opt/re7online/deploy-control/f78f5bc4201e`, contrato
`34d2e608…1cc3`, lifecycle `75ad0596…ee69`, receipt `aa86d93f…90eb` e
physical tree `13712469…6770`. O produtor integrado recapturou o inventário
vivo `NEXT_IMAGE_CACHE_V1` (13 diretórios, 11 arquivos, 578.974 bytes), publicou
o snapshot byte-exato do journal `c26fe883…11f9`, o manifesto V3
`14f6a249…3a4d` e o request ordinal 02 `1e887178…0fd`. O request de
materialização é `c1406317…709a`; wrapper sucessor `cc3b68c5…1101`, driver
sucessor `6eff4c6f…5b10` e driver original consumido `7c0f38ff…90b0` permanecem
autoridades distintas. Os destinos de stdout/stderr/exit da tentativa 02 foram
publicados pelo único wrapper autorizado; exit 0 e stdout autenticado encerraram
a transação. O acceptance permaneceu byte-exato, `saveCount=1`, marker presente,
retirement zero-action concluído e lock ausente.

Antes da closure administrativa, o builder 95FD estava
`EXPORTED/AUTHORITY_EXPORTED`: contrato `38d2f7e1…6e90`, lifecycle inicial
`271eb573…fe3`, export receipt `9b536ac0…47d5`, raiz presente e custódia
preservada. Os control planes `95fd82b9ad28` e `f78f5bc4201e` mantinham
lifecycles `OPEN`, e os requests `a87943a1…ccdf` e `59343fbe…2286` ainda não
haviam sido consumidos. Essa fotografia é cronologia histórica e não descreve
o estado vigente: o builder encerrou no lifecycle `660d6190…1687`, e os control
planes nos lifecycles `95346f26…e0d6` e `5eff9183…002f`, todos
`SANITIZED/CLOSURE_RECORDED`, com custódias e controles privados preservados.
A geração 195D continua `EXPORTED`, instalada inativa e protegida; sua disposição
exige qualificação e autoridade próprias, pois ainda aparece como candidata no
release graph final e não herda nem bloqueia a closure 95FD.

A retrospectiva, causas, gates permanentes e cadeia #476–#479 estão no
[registro consolidado](REPORTS_RELEASE_RETROSPECTIVE_2026-12-03.md).

### Closure privilegiada do builder V2 — precedente histórico encerrado

O `prepare` real do builder 95FD foi negado por
`DURABLE_DISPOSABLE_CONTRACT` antes da publicação de intent e antes de qualquer
comando de disposition. O contrato V2 introduzido pelo PR #479 é canônico, mas
o helper privilegiado V3 instalado admitia somente o conjunto fechado do
contrato V1; além disso, o lifecycle exportado fixa nominalmente helper,
instalador e executor. Portanto, autenticação sudo disponível não era a única
precondição e atualizar somente um desses consumidores seria incompatível.

O PR #480 qualificou a composição completa sem tocar a geração real durante sua
revisão:
helper V4 preserva V1 e admite somente V2 fechado com
`admissionRequired=true`; admission/capacidade físicas são recapturadas em
`PREPARE` e `EXECUTE`; o instalador autentica exclusivamente o predecessor V3 e
preserva o sudoers; e uma sucessão explícita vincula executor histórico e
executor sucessor antes de selar a intenção. A prova privilegiada ocorre somente
em runner isolado e percorre admission → OPEN → export → instalação V3→V4 →
duas observações → intent/autorização → dois comandos descartáveis → receipt
terminal → `SANITIZED/CLOSURE_RECORDED`, com replay sem novos efeitos.
O ambiente sudo permanece fechado: aceita o formato histórico de quatro
autoridades e o formato atual que acrescenta somente `SUDO_HOME`, autenticado
contra o home cadastrado do chamador; qualquer outra variável `SUDO_*` é negada.

Naquele checkpoint, contrato `38d2f7e1…6e90`, lifecycle `271eb573…fe3`, export
receipt `9b536ac0…47d5`, raiz, worktree e custódia 95FD permaneciam byte-exatos;
helper V3 ainda estava instalado, não existia intent real e nenhuma retirada
havia sido executada. Posteriormente, V4 foi instalado e autenticado, a sucessão
do executor foi consumida, a intent real `55312545…65ea` foi executada uma única
vez e o builder encerrou em `SANITIZED/CLOSURE_RECORDED`. Os dois requests de
control plane também foram consumidos uma única vez e encerraram seus lifecycles.
Esses efeitos são terminais e não devem ser repetidos.

## Prioridade funcional CRA-PR — relatórios, automação e medição contratual — 02/12/2026

**`FUNCTIONAL_IMPLEMENTATION_INTEGRATED / RELEASE ACTIVE 3/3 /
OPERATIONAL_ACCEPTANCE_MATERIALIZED / REPORTING_ACCEPTANCE_PARTIAL /
FINALIZE_COMPLETE / SAVECOUNT_1 /
PRODUCTION PRESERVED`.**
Por decisão do Owner, CRA-PR ocupa a primeira posição do backlog funcional. A
medição/faturamento de novembro foi homologada externamente em 19/12 e saiu da
fila imediata. As frentes residuais permanecem, nesta ordem: relatórios de
automação, detalhamento por atendente e contato e apresentação gerencial
multitenant. Origem cadastral de contatos/leads fica em standby
indefinido; não iniciar schema, migration ou backfill para essa demanda.

Classificação vigente integral: a frente de medição de novembro está homologada
e faturada, sem inferir aceite das demais representações; as três frentes
residuais acima são imediatas e `PRINT_FIRST_PAGE_WHITESPACE` é UX não bloqueante;
SLA, backup e continuidade são altas; documentação contratual segue paralela;
Campanhas Utility estão implementadas/implantadas, com uso CRA confirmado pelo
Owner e reconciliação documental residual; IMAGE/VIDEO estão
implementados/implantados e devem ser preservados. Marketing, Instagram,
Messenger e Webchat ficam em standby, sem extinguir obrigações contratuais.
Validações funcionais residuais são posteriores; Event Retention está adiada;
86D.2 só retorna com nova evidência nominal; B3 permanece
`PREEXISTING_MITIGATED`, dívida não bloqueante; origem cadastral fica em standby
indefinido e na última prioridade geral. O PR #477 foi integrado no merge
`37a8ef363db6fca90f5dd2bf807c770ed7c0bd58`, tree
`de12c08f1aa8d91d8b10efb46bdc90e02de0e9bc`, com as cinco frentes
multitenant. A sucessora `95fd82b9` foi construída uma única vez e instalada
inertemente, alcançou `PREFLIGHT_PASS` e foi ativada 3/3. A implantação ainda não
é terminal: o acceptance operacional 14/14 foi materializado, mas o primeiro
finalize normal negou `runtime_cache_reconciliation_binding` antes do save. O
aceite funcional dos relatórios permanece
parcial e não bloqueia, por si, a closure operacional quando for preservado como
ressalva explícita.

A condicionante
`NORMAL_FIRST_FINALIZE_WITH_CONSUMED_CONTROL_PLANE_DRIVER_NOT_COMPOSITIONALLY_PROVED`
foi fechada no control plane versionado: o materializador normal deriva o driver
físico da `consumedControlPlaneExecution`, enquanto autentica separadamente o
wrapper e seu checkout sucessor. A prova isolada obrigatória executa
materializador → wrapper real → subprocesso do driver custodiado → um `pm2 save`
→ dump → marker → `generation-retirement.py` físico → retirement zero-action →
receipt/review canônicos → journal terminal → closure → lock ausente, e nega
replay sem segundo save. A intenção e a autorização reais possuem zero comandos
e `approvedPaths=[]`; contrato, intenção, autorização, journal, receipt e review
são autenticados individualmente. Essa closure de retirement na VPS não é a
closure do lifecycle do builder.

Na rota normal sem sucessão de cache, o driver continua derivado exclusivamente
da autoridade consumida e o wrapper sucessor possui autoridade separada. Quando
uma autoridade de runtime-cache sucessora for aplicável, as regressões existentes
exigem a identidade 3/3, autenticam checkout/executor sucessores e negam árvore,
autoridade ou transação divergentes. Isso preserva os perfis históricos, sem
criar política nova de cache nem transformar
`FAILED/recoveryAction=finalize` em requisito da rota normal. A execução física
95FD demonstrou que a classificação “sem cache aplicável” não correspondia à
árvore viva; a continuação deve autenticar os extras e a autoridade efetivamente
exigida antes de selar qualquer request sucessor.

Campanhas Utility e suporte IMAGE/VIDEO não são nova frente de desenvolvimento:
o mecanismo genérico está implementado e implantado, e as campanhas manuais com
mídia possuem homologações técnicas registradas. O Owner confirmou uso de
campanhas pelo CRA-PR. Essa manifestação atualiza a classificação de uso, mas não
substitui um extrato sanitizado tenant-scoped nem constitui, por si, aceite
contratual formal de cada variante. Pendências restantes pertencem à documentação
contratual e à medição, não à reconstrução de Campanhas ou mídia.

A inspeção dirigida dos consumidores atuais confirmou que a superfície de
relatórios já possui consultas e CSVs tenant-scoped para conversas, sessões,
mensagens ativas, consumo Meta, satisfação e atendimentos concluídos. Lacunas
comprovadas: escolha histórica do primeiro menu da automação não tem autoridade
persistida confiável; o detalhe de atendimento concluído não expõe contato; o
export de sessões possui limite fixo de 100 registros; e a impressão atual usa
amostras/página carregada e limita protocolos a 12.

Diretrizes vinculantes da futura implementação:

- **Automação:** preferir o `Event` existente somente após comprovar vínculo
  tenant/conversa/ciclo, escolha de menu de departamentos efetivamente aceita,
  identidade histórica da opção, idempotência, concorrência e proteção perante
  retenção. Não confundir essa escolha com consentimento ou primeiro nó
  arbitrário. História sem autoridade permanece indisponível.
- **Atendimento por usuário:** usar os relacionamentos existentes, inclusive
  `CompletedServiceSnapshot.conversationId`, apenas quando a identidade histórica
  estiver comprovada, preservando anonimização e RBAC. Examinar também atribuição,
  participação e atividade humana; não reduzir a demanda a concluídos.
- **Medição:** preservar autoridades e semânticas separadas de sessões receptivas,
  mensagens ativas faturáveis, custos Meta e valor contratual. Compartilhar
  período/filtros/memória de cálculo não autoriza fundir métricas nem alterar
  política de billing.

O Owner declarou suficiente o mecanismo existente de HTML + impressão do
navegador em `handleGeneratePdf`. A ação deve ser apresentada como **Imprimir /
Salvar PDF**, reutilizando consultas, filtros, templates e estilos existentes.
Não criar biblioteca, endpoint, worker, fila, serviço externo, armazenamento de
PDF ou download binário próprio. Resumo e detalhe devem ser explícitos; nenhum
resultado parcial pode ser apresentado como relatório completo. CSV permanece
preservado.

A implementação integrada em 02/12/2026 contém as cinco frentes sem schema ou
migration. A projeção tenant-scoped apresenta WhatsApp como canal funcional e
remove provedor, identificadores e custos internos de JSON, CSV e impressão,
preservando consumidores internos. Persiste prospectivamente a escolha aceita do
primeiro menu de departamentos alcançável após consentimento e nós intermediários,
vinculada a tenant, conversa e ciclo, com idempotência concorrente e categoria de
retenção `CRITICAL`; falha do ledger gerencial não interrompe o inbound válido.

Atendimentos concluídos só exibem nome e telefone quando a identidade histórica
exata do canal está comprovada, inclusive telefones internacionais válidos, sem
heurística de registro mais recente, LID, UUID ou dado anonimizado. A visão por
atendente inclui atribuição, atividade e detalhe de protocolo/contato. Exportações
e impressão usam limite seguro de 5.000 linhas, conferem total estável e unicidade
entre páginas e negam o recorte em vez de publicar resultado parcial.

Histórico de escolha sem a nova autoridade continua indisponível. Parâmetros
arbitrários de preço ou moeda enviados pelo tenant não constituem autoridade
contratual; valores não configurados permanecem explicitamente ausentes. A
implementação reutiliza HTML/impressão do
navegador e os endpoints/formatadores existentes. Build frontend e backend,
regressões do fluxo de chatbot, ledger, retenção e exportação superior a 100
linhas passaram no PR #477 e na CI canônica 46937591565, 4/4 PASS. Não houve
consulta ou mutação produtiva, e integração Git não equivale a implantação ou
aceite funcional do Owner.

A matriz entre a produção por componente (`7f8870f4…` para API/worker e A+B para
frontend) e o merge #477 exige pacote e promoção `api,frontend,worker`. Embora o
PR #477 não edite diretamente `apps/whatsapp-web-worker`, o entrypoint do worker
`apps/whatsapp-web-worker/src/whatsappWebSessionWorker.ts` importa
`../../whatsapp-agent/src/web-session/webSessionInbound.js`, cuja fonte é
`apps/whatsapp-agent/src/web-session/webSessionInbound.ts`, alterada pelo PR. A
classificação backend+worker dessa superfície é material e não foi relaxada; o
frontend também mudou. A próxima geração legítima é integral 3/3.

A revisão R2 fixou a abrangência como produto multitenant: CRA-PR permanece o
motivador contratual, mas não existe hardcoding de tenant. Duas configurações de
tenant distintas são exercitadas com isolamento negativo. As rotas tenant de
custos Meta continuam negadas, enquanto o consumidor interno de alertas de
limite permanece ativo e deduplicado sem expor custo ou transporte ao tenant.
Escolhas de departamento só ganham autoridade gerencial depois da confirmação
do estado operacional; rollback, CAS perdido ou handoff rejeitado não fabricam
aceite. A identidade dos detalhes atribuídos usa a mesma tupla histórica exata
dos concluídos, sem LID, UUID, identificador técnico ou dado anonimizado.

As contagens de sessões receptivas e mensagens ativas são evidências técnicas
dos respectivos ledgers. Sem autoridade contratual específica, sua equivalência
ao faturamento permanece `not_proven`, e preço permanece `not_configured`; isso
não bloqueia os relatórios gerenciais independentes nem altera billing.

### Evolução incremental de relatórios integrada na 9B1B — 05/12/2026

**`PR483_MERGED / RELEASE_9B1B_ACTIVE_3_OF_3 /
FUNCTIONAL_ACCEPTANCE_PARTIAL / FINALIZE_PENDING / PRODUCTION_PRESERVED`.** A branch
`feat/reporting-incremental-20261205`, derivada da baseline canônica
`f8653dc7f92de3cf1916105efcd96eac98815db7`, implementa o backlog incremental
sem migration. O PR #483 foi integrado no target `9b1b0fa7…be66` e compõe a
release ativa 9B1B; o aceite funcional permanece parcial e a 95FD é retorno.

O ledger prospectivo agora distingue a primeira opção operacional explícita da
escolha de departamento e registra participação da automação por
tenant/conversa/ciclo. Identidade estável, CAS, idempotência concorrente,
retenção `CRITICAL` e consumidores Meta Cloud/Web Session preservam ciclos
sucessores e negam seleção inválida ou rota automática. História sem autoridade
permanece `Indisponível`; `Não se aplica` só pode ser emitido quando houver prova
positiva dessa condição.

Os relatórios preservam a distinção entre participação comprovada e
exclusividade comprovada: ausência de evento não fabrica `automation_only` ou
`human_only`. Filtros de atendente, participação e escolha precisam ser
satisfeitos pelo mesmo ciclo; mensagens, atribuições e escolhas usam sua
autoridade por ciclo, enquanto tempos historicamente definidos por conversa são
excluídos de recortes multiciclo parciais, com denominador explícito. Identidade
estável sobrevive a label/reordenação; fallback legado incorpora a definição da
opção e permanece rotulado como legado, sem equivalência histórica fabricada.
Escolha operacional e escolha histórica de departamento continuam separadas.

A UI identifica `generatedAt` e `dataAsOf` como fotografia, nega exportação
durante atualização de filtros e compara conteúdo integral no readback. CSV e
**Imprimir / Salvar PDF** reutilizam os consumidores existentes, com saídas
consolidadas e individuais por aba, tabela e detalhe, abrangendo o recorte além
da paginação. Fórmulas CSV são neutralizadas e, acima do limite seguro de 5.000
linhas, nenhuma saída parcial é gerada. A prova isolada cobre 137 registros e
múltiplas páginas físicas. Não foi criada infraestrutura própria de PDF.

A qualificação R1 executou PostgreSQL isolado, consumidores HTTP reais e Chrome
real para filtros, CSV integral, detalhe e impressão nativa. A dependência
compartilhada do inbound Web Session mantém impacto transitivo 3/3
(`api,frontend,worker`). Integração e ativação foram concluídas pelas autoridades
posteriores; este registro não fabrica aceite humano/contratual nem autoriza o
finalize pendente.

#### Continuidade dos dois perfis de automação — frente incremental de 09/12/2026

A autoridade funcional reconhece somente os dois perfis legítimos já existentes:
`AI_ORCHESTRATOR`, conversacional e sem menu obrigatório, e `VISUAL_FLOW`, com
consentimento/menu/opções. A classificação decorre da configuração e da execução
reais; nome, slug ou identidade de tenant não são autoridade. Ambiguidade
permanece como evidência insuficiente e não autoriza inferir perfil, escolha ou
exclusividade.

Prospectivamente, ambos convergem no evento durável
`chatbot.automation_participated.v1`, tenant/conversa/ciclo scoped. O fluxo visual
publica sua participação somente após commit do runtime/resposta; o orquestrador
publica após resposta controlada efetivamente enviada ou após efeito válido de
estado confirmado pelo write fence (`outbound_text_sent` ou
`orchestrator_state_committed`). Geração, rejeição, fallback genérico, CAS perdido
e handoff independente não constituem participação. O payload registra o perfil
e a autoridade do efeito executado. A identidade de canal do
inbound WhatsApp usa a tupla exata `tenant + channel + provider + account +
externalUserHash`: Web Session preserva o Contact comprovado e Meta Cloud passa
a materializar `ContactChannelIdentity` sem inventar Contact ou Lead.

O fechamento R1 preserva múltiplos perfis legítimos no mesmo ciclo: a
idempotência inclui `automationProfile`, enquanto o consumidor continua contando
um único ciclo e apresenta o conjunto de perfis comprovados. Na rota AI, a
autoridade de conversa/ciclo é capturada antes do efeito assíncrono e permanece
imutável até a persistência posterior ao envio; handoff sem resposta, negativa
do guardião e falha de envio não criam participação positiva.

As materializações de identidade Meta Cloud e Web Session compartilham o mesmo
lock consultivo tenant/identidade usado pela anonimização. A tupla existente não
pode ser silenciosamente reatribuída a outro Contact, `lastSeenAt` é monotônico e
replay Meta repara uma identidade ausente a partir do inbound durável sem repetir
inbound, billing, automação ou handoff. Conversa anonimizada continua sendo uma
negativa limpa, inclusive sob concorrência. No fechamento R2, a reconciliação
Meta passou a consultar o mesmo resolvedor canônico do ingresso sob esse lock,
incluindo variantes legítimas; falha isolada do escritor preserva o inbound e o
replay lógico recupera a identidade uma única vez sem reidratar anonimização.

Na interface, a seção agregada **Escolhas iniciais comprovadas** deixa de ser
exposta. A escolha operacional por ciclo continua no detalhe e no ledger. O
filtro correspondente só aparece quando a autoridade histórica do recorte prova
`VISUAL_FLOW`; filtros residuais são descartados quando o perfil não é aplicável.
CSV e impressão seguem o mesmo recorte e não reintroduzem a distribuição
agregada removida.

A API distingue nominalmente quatro estados de aplicabilidade:
`visual_flow`, `ai_only`, `mixed` e `historical_authority_unavailable`. Assim,
resultado visual vazio não é confundido com ausência de autoridade histórica;
recortes AI-only não fabricam escolha inicial e recortes mistos aplicam o filtro
somente às autoridades visuais comprovadas. Em período totalmente vazio, uma
configuração visual ativa pode tornar o controle atual aplicável, com autoridade
explícita `current_configuration`, mas não cria escolha ou perfil histórico. Um
período não vazio sem autoridade de perfil permanece indisponível. Evento visual
legado e evento perfilado coexistentes continuam convergindo para um único ciclo
gerencial.

Reconciliação histórica continua **plano apenas**: antes de qualquer backfill,
enumerar por tenant, período e ciclo os eventos de handoff/IA sem conversa ou
ciclo, conversas sem tupla de identidade e escolhas visuais sem autoridade
estável; classificar cada item como determinístico, ambíguo ou irrecuperável;
exigir dry-run, amostra sanitizada, idempotência, isolamento multitenant,
preservação de anonimização e autorização operacional própria. Esta frente não
executa backfill nem altera registros históricos.

## Resiliência Web Session implantada — 01/12/2026

**`API_WORKER_DEPLOYED / FRONTEND_PRESERVED / SAVECOUNT_1 /
RETENTION_CLOSED / PRODUCTION_PRESERVED`.** API e worker usam
`immutable-7f8870f4-external-20261201T212910Z`, target
`7f8870f42d2992d6b246de8d08524413f24111d6`; o frontend permanece na A+B
`immutable-5c67aee4-external-20261125T211634Z`. O registro verificável vigente é
[WEB_SESSION_RESILIENCE_7F8870F4_2026-12-01_DEPLOYED_RETENTION_INCOMPLETE.json](releases/WEB_SESSION_RESILIENCE_7F8870F4_2026-12-01_DEPLOYED_RETENTION_INCOMPLETE.json).

O perfil parcial promoveu somente `api,worker`. O retorno imediato da API é A+B;
o retorno do worker é ED74; #444 continua rollback durável exclusivo de
API/frontend. A raiz viva `/opt/re7online/runtime-data/inbox-read-state` permanece
`deploy:deploy 0700`, sem reconciliação histórica ou restauração de estado. Quatro
Web Sessions foram observadas `CONNECTED` depois do finalize. O Owner relatou
“aparentemente tudo pass”; essa manifestação não é ampliada para cenários humanos
específicos. QR, SMTP real, indisponibilidade provocada e caminhos de falha/retry
não foram exercitados em produção.

O finalize consumiu uma continuação autenticada: o wrapper do merge
`e163a93cc8582b2b06d06e177a52a3a0bd32e087` autenticou e executou o driver
original já consumido, sem reconstruí-lo e sem autoridade artificial de cache.
Journal terminal `ec5fe0c72031bcbbcfdca3abb8b5773ee31c277e4b81cd987adbe35582982bcd`,
marker `86df644eb54ecf3604e3cfa093922ba5f448febfa5984082a16d7533cf16b200`,
dump `eb1dc91168def8d7b71e5e8606c2667e4853fded40c6177a9fd657c376d63e9f`,
`saveCount=1`, lock ausente. O retirement foi zero-action, receipt
`0dfb8eaa05e4c125e2a0a506c42bc258d87d0bcecbe559c8b8506d9c210fb89f`,
sem comandos ou caminhos removidos.

O journal produtivo histórico permanece byte-exato em
`DEPLOYED_RETENTION_INCOMPLETE`; ele não foi reescrito. A closure administrativa
complementar terminou em 02/12/2026: builder `SANITIZED/CLOSURE_RECORDED`, terminal
receipt `f2b89556…0b01`, lifecycle `6249893e…e7b3` e journal de disposição
`51c93446…f298`. A raiz e a worktree estão ausentes, 3.393.208.320 bytes e 92.160
inodes foram recuperados, e a custódia exportada permanece protegida.

Os control planes finalizadores também foram encerrados. O finalizador original
`7f8870f42d29` preservou o failure receipt pré-efeito `4f0fc440…eebe` e concluiu
pela resolução canônica, receipt `67817b71…71d8`, lifecycle final
`d785ee07…111a`. O wrapper sucessor `e163a93cc858` concluiu consume normal, operation
receipt `992834e1…1556`, terminal receipt `4d50d94f…022a` e lifecycle final
`69dd1a0f…aef5`. Ambas as worktrees estão ausentes; o driver consumido
`7c0f38ff…90b0`, controles privados, receipts e custódias permanecem autenticáveis.
Os dois resíduos Git locais e a referência local/remota exclusiva do PR #473
também estão ausentes por retirada sem força e CAS.

A closure comprovou uma lição operacional: modos privados aplicados durante a
execução precisam ser reconciliados com o modo do blob Git antes do consume
administrativo. A negativa previsível não é etapa normal. A lacuna nominal do
primeiro finalize normal com consumed control plane foi posteriormente fechada
pela prova composta descrita na primeira seção; a recuperação extraordinária do
#473 permanece precedente, não requisito da rota normal.

Linagem integrada: #467 cooldown por conta; #468 control plane recorrente do
worker; #469 resolvedor de versão Web; #470 RCA/autoridade institucional; #471
alertas duráveis e disponibilidade coletiva; #472 geração terminal e perfil
API+worker; #473 continuação de finalize com separação wrapper/driver consumido.

## Resiliência Web Session — checkpoint anterior à implantação

**`CHECKPOINT HISTÓRICO SUPERADO`.** A
[frente consolidada](WEB_SESSION_RESILIENCE_2026-12-01.md) torna durável a
autoridade temporal dos alertas tenant/account-scoped, endurece a resolução da
versão Web e acrescenta monitoramento funcional coletivo sanitizado. A mudança
foi posteriormente implantada em API+worker; frontend permaneceu sem alteração. Políticas Meta,
roteamento puro/híbrido, fallback, billing e configurações tenant foram preservadas
e protegidas por regressões. A revisão R2 separou claim, tentativa SMTP e resultado,
recupera claim abandonada, preserva o teto durável de três tentativas e bloqueia
retry quando a entrega é ambígua. O estado produtivo vigente está na seção acima.

## Incidente coletivo Web Session — 30/11–01/12/2026

**`RCA CONSOLIDADO / GATILHO INDETERMINADO / PREVENÇÃO IMPLANTADA`.** Quatro contas ficaram continuamente
indisponíveis por aproximadamente 11h44–11h50. ED74 permaneceu selecionado e as
sessões voltaram sem deploy, troca de autenticação ou QR. Não foi identificada via
causal entre as operações Codex registradas e a VPS; a leitura privilegiada
residual dos logs de sistema ficou inconclusiva porque `sudo -n` não estava
disponível.

O [RCA institucional](WEB_SESSION_INCIDENT_RCA_2026-12-01.md) confirma reconnect
storm e o defeito no timer do alerta. Cooldown, resolução/fallback da versão,
alertas duráveis e detecção coletiva foram posteriormente implantados em
`7f8870f4`; o gatilho original permanece indeterminado. As candidatas anteriores
`236a527c` e `02a31a98` permanecem inativas e não foram reclassificadas nem
retiradas por esta documentação.

## Control plane worker-only — 30/11/2026

**`CAPACIDADE INTEGRADA / PERFIL WORKER-ONLY NÃO FOI A PROMOÇÃO FINAL`.** A
[qualificação](WORKER_ONLY_CONTROL_PLANE_2026-11-30.md) preserva o formato de
pacote integral `api,frontend,worker` e acrescenta somente o escopo transacional
`worker` ao fixed-current. API/frontend A+B são autenticados e preservados sem
restart ou troca de symlink; ED74 permanece retorno do worker e #444 permanece
rollback durável de API/frontend. A implantação final selecionou o perfil distinto
`api,worker`, preservando somente o frontend A+B.

## P1 Web Session cooldown integrado — 30/11/2026

**`INTEGRADO / IMPLANTADO EM 7F8870F4`.** A
correção versionada de reconnect separa polling global da elegibilidade temporal
tenant/account-scoped, persiste `nextReconnectAt` no lifecycle existente, aplica o
backoff com `reconnectCount` consecutivo e zera o ciclo somente após `CONNECTED`
validado. Parâmetros e provas estão em
[WEB_SESSION_RECONNECT_COOLDOWN_2026-11-30.md](WEB_SESSION_RECONNECT_COOLDOWN_2026-11-30.md).
O PR #467 foi integrado pelo merge `7201121c64141b2ed1cc1ae0142332a8b9d942ce`,
tree `866626729a571e3ce8cad575acfbbafdcc865324`. Não houve migration; o worker
ED74 passou a retorno imediato e o worker `7f8870f4` está selecionado.

## Reconciliação final do backlog — 30/11/2026

**`AUDITORIA READ-ONLY CONCLUÍDA / PRODUÇÃO PRESERVADA`.** A
[matriz definitiva](FINAL_BACKLOG_RECONCILIATION_2026-11-30.md) encerra sem
repetição o backup P1 V2 agendado, o caso CRM `out.10` e a inconsistência
histórica da conversa Tendência 3209. Os crons naturais de 28–30/11 estão
autenticados; `latest` é `20261130T024001Z`, com dump, read-state, checksums e
retenção 7/4/3 válidos. A conversa 3209 evoluiu operacionalmente e hoje possui
destino válido, sem prova ou necessidade de reparação dirigida.

Quatro anotações foram reconciliadas: Event Retention permanece manual, sem
scheduler equivalente, com 5.676 candidatos `NOISE` antigos e incompatibilidade
de bytes entre a política da A+B e o checkout operacional legado; a quarentena
86D.2 não possui proveniência/receipt suficientes; origem de contato é projeção
por eventos com lacuna no escritor inbound oficial Meta/WhatsApp; e a lacuna Web
Session foi posteriormente integrada e implantada em `7f8870f4`. Ordem funcional
remanescente: proveniência de contatos, dry-run version-correct
de Event Retention e, por último, recuperação nominal 86D.2 se houver nova fonte.
Nada foi limpo, executado, reconectado ou alterado em produção.

## Continuidade institucional e governança Git — 30/11/2026

O ponto de entrada obrigatório passou a ser o [`AGENTS.md`](../../AGENTS.md), que
define hierarquia de autoridades, ordem de leitura, papéis Owner–Arquiteto–Codex,
protocolo universal de dez perguntas e regras de encerramento. A
[prova documental isolada](PROJECT_ASSUMPTION_CONTINUITY_2026-11-30.md) demonstrou
que identidade, estado, invariantes, precedentes, pendências e próxima ação podem
ser reconstruídos pelas fontes versionadas, sem memória de conversa e sem efeito
produtivo.

A baseline anterior a esta atualização documental é HEAD canônico
`c3dbbf6aeca8045f4beee694ef12f3a3abf53e22`, tree
`0c2883be5abf4e80b99278f5901b487430e92902`. O HEAD corrente deve sempre ser
reaberto na referência remota. Readback público independente confirmou a branch
`review/campaign-recovery-20260926` protegida, enforcement `everyone` e quatro
checks obrigatórios do App `15368`. O Owner confirmou PR obrigatório, resolução
de conversas, administradores abrangidos, proibição de force-push/exclusão,
preservação de merge commit e commits assinados. Esses controles administrativos
e o readback público são fontes distintas.

A chave SSH dedicada tem fingerprint
`SHA256:pTf5ON498wOhh75RLahIc+uyZY+7R48U+zupUgbmerQ`; a deploy key foi preservada.
O commit isolado `102f16e35733b2a5d5ee3f19bcab8170e18b01ba` recebeu do GitHub
`verified=true/reason=valid`, com a mesma tree da baseline. Receipt terminal da
prova: `8fe68e599fd531278e603c9cfeada0ecaa346d521809b1c77f794308d5144c79`.
A governança efetiva está em
[GIT_INTEGRATION_GOVERNANCE_2026-11-30.md](GIT_INTEGRATION_GOVERNANCE_2026-11-30.md).
Nada nesta seção altera a produção descrita abaixo ou concede autorização
operacional.

<a id="precedente-histórico-ab--ativa-e-aceita-em-29112026-hoje-frontend-e-retorno-da-api"></a>

## Precedente histórico A+B — fotografia aceita de 29/11/2026, posteriormente superada

**`A_B_DEPLOYED / ACCEPTED / RETENTION_CLOSED / PRODUCTION_PRESERVED`.** API e
frontend usavam `immutable-5c67aee4-external-20261125T211634Z`; o worker ED74 foi
preservado e o rollback durável #444 continua instalado e protegido. O primeiro
cutover durável terminou com aggregate CB-only 17/17 verificado, nove aceites
humanos e quatro complementos técnicos PASS. O registro verificável dessa fotografia é
[CONVERTA_AB_5C67AEE4_2026-11-29_DEPLOYED_RETENTION_CLOSED.json](releases/CONVERTA_AB_5C67AEE4_2026-11-29_DEPLOYED_RETENTION_CLOSED.json).

Readback registrado naquela fotografia: target `5c67aee49ace8d16a4f69b6c7a4379bfa92a1f56`,
API `/opt/re7online/current/api`, frontend `/opt/re7online/current/frontend`,
API entry SHA-256 `304ef14eb3db321a4380af768534750ac0a6823438bdae6fb3cb265b5d11bff1`,
BUILD_ID `CLHGA2Frg9voBv6HPHPX3`, marker DEPLOYED
`53462596971607efddaa7d01c36dcb4017d19d78db1a2ba117b1baa90d4b20d7`,
frontend `fork_mode` e dump PM2 atual
`58c2198e2b9475adb135de59a99282972d7f8ac49d12e5304290c5b59e5f609b`.
O dump predecessor preservado é
`02402c127c328f088a36d2663b547297f0f4a337a5324ce63611d58236e43ade`.

A raiz `/opt/re7online/runtime-data/inbox-read-state` foi registrada com aggregate
CB-only 17/17 verificado. Persistência durável e atribuição humana estão
implantadas e aceitas; o aceite consolidado separa nove verificações humanas de
quatro complementos técnicos. O backup P1 V2 possui snapshot real
`20261127T222651Z`, manifesto
`6259ff96e1613a4932440955a94f713b39c45de32b405862d3dbf2b7622f0ff5`,
checksums `bbf0deaca82da9079b42804a3828806d2dd6d28553a5ab2cd7a36edb82b5df6d`
e restore isolado autenticado. B3 permanece `PREEXISTING_MITIGATED` no backlog.

**Invariante permanente do Inbox:** deploy, atualização, restart, reload, troca de
release, rollback e recuperação preservam leitura/não leitura, `lastReadAt`,
`manuallyUnread`, dot, escopos, estados operacionais, atribuições/destinos,
anonimização, RBAC e tenants. A raiz externa permanece a autoridade viva; futuras
releases compatíveis não repetem CB-only nem importam 41D/CB3721D4. Operações
funcionais legítimas continuam podendo evoluir o estado depois da ativação.

O journal produtivo histórico permanece byte-exato em
`DEPLOYED_RETENTION_INCOMPLETE`, SHA-256 `16144029…74b`; ele não foi reescrito.
A dívida posterior foi fechada por receipts complementares: builder A+B
`SANITIZED/CLOSURE_RECORDED`, receipt `3c3e184f…1ea7`, lifecycle
`121b7ad6…ec8`, journal `326d2c2d…bbb`; raiz e registro Git estão ausentes e a
custódia exportada permanece. Os control planes `45bac`, `530af`, `666599` e
`9177fa7b` também possuem closures terminais autenticadas. O retirement
zero-action A+B é autenticado pelo receipt
`9b2a02fd1736bbbf98e91a9d947c23cab863f07b4e0fd609f189c09be3efa927`.

O saneamento administrativo Git retirou exatamente 231 registros prunable após
custodiar seus metadados e preservar 57 HEADs destacados em refs de auditoria.
Receipt `3ce0e353…d6c4`; manifesto `d027119a…731`; 23 registros legítimos, sete
worktrees dirty e dois stashes permaneceram. A organização posterior retirou por
CAS exatamente 192 branches lógicas: 192 refs locais e 183 remotas, totalizando
375 operações autenticadas. Receipt consolidado `36ea1ae6…5cf0`; inventário
terminal `64bd4dd5…9baf`; zero itens pendentes, zero registros prunable, 57 refs de
auditoria e dois stashes preservados. Os registros vigentes são
[GIT_ADMINISTRATIVE_SANITATION_2026-11-29.json](GIT_ADMINISTRATIVE_SANITATION_2026-11-29.json)
e [GIT_BRANCH_ORGANIZATION_CLOSURE_2026-11-30.json](GIT_BRANCH_ORGANIZATION_CLOSURE_2026-11-30.json).

Os checkpoints históricos abaixo descrevem o estado de suas datas e não
substituem este estado físico mais recente.

## Contrato mínimo de provisionamento read-state — 23/11/2026

**CHECKPOINT HISTÓRICO SUPERADO.** As ausências e pendências descritas nesta
seção eram verdadeiras em 23/11 e não descrevem a produção A+B vigente.

**`PROVISION_CONTRACT_LOCAL_VALIDATED / PR_REVIEW_REQUIRED / NOT_DEPLOYED`.**
O baseline integrado da branch operacional é
`6a5839e7078fde0926829e542da69852118c1ca6`, árvore
`38baff99c1208497b956c742c593b0c8c44b2561`; ele contém as Frentes A+B e os
contratos integrados dos PRs #436–#443, #445 e #446. A correção local atual
mantém o mecanismo `scripts/read-state-cutover-authority.py` e separa a
autorização física mínima da raiz da autorização administrativa completa do
cutover. O fluxo novo publica intent sem efeito, exige `AUTHORIZE_ONCE` literal,
mantém journal/lock, autentica o readback físico e produz receipt que passa a
ser entrada obrigatória do plano de cutover V2. O contrato V1 do #446 continua
aceito byte-exatamente.

Nada foi provisionado. A raiz
`/opt/re7online/runtime-data/inbox-read-state` continua ausente; extensão P1,
backup/restore, inventário privado, rollback #444, reconciliação e release A+B
continuam pendentes de gates e autorizações próprios. Este registro não é uma
autoridade do Owner e não autoriza `mkdir`, reconciliação, geração ou deploy.

## Fechamento local da durabilidade A — 22/11/2026

**CHECKPOINT HISTÓRICO SUPERADO.** Este texto preserva a qualificação local de
22/11; raiz, reconciliação, aggregate e deploy foram concluídos posteriormente.

**`CONVERTA_READSTATE_CANONICAL_CUTOVER_IMPLEMENTED_LOCAL / PR_REVIEW_REQUIRED / NOT_DEPLOYED`.** Sobre o baseline canônico pós-#442 `8c855a7526c662c017461ff88e8155a367e29ba4` / árvore `f6bb89abc8da8cc08b6715f4448ac9d19358e1fc`, uma branch isolada estende o driver existente com o cutover journaled e o gate V3 `PENDING → VERIFIED`: quiesce da API antiga, prova de ausência do writer, recaptura de fontes seladas, reconciliador V2/aggregate, readback físico, activation e retomada sem repetição. O contrato também exige rollback mínimo compatível com a raiz durável; CB/41D históricas não são aceitas silenciosamente. Nada foi integrado ou implantado.

O baseline composto anterior integra #440 (merge `39fb64f5`) e #441 (merge `b8f45210`), HEAD histórico `b8f45210665d9657b607ab91355c3f646f9079d9`, árvore `e333b74a074cd8e934aba40b38da5af02f9f5af8`. Os escritores reais e o reconciliador estão fechados sobre lock autenticado recuperável e writes com `fsync` de arquivo/diretório; testes cobrem escritor ativo, autoridade desconhecida, `SIGKILL`, retomada e replay.

O primeiro cutover produtivo permanece condicionado a revisão/integração desse delta, provisionamento autorizado da raiz, autoridades finais de inventário/fontes/exclusões, release candidata e rollback mínimo compatível. A raiz `/opt/re7online/runtime-data/inbox-read-state` continua ausente, sem backup/restore P1 e sem reconciliação produtiva. Detalhes no [contrato especializado](DURABLE_RUNTIME_PERSISTENCE_2026-11-21.md).

## Frentes A+B reconciliadas na árvore efetiva — 22/11/2026

**CHECKPOINT HISTÓRICO SUPERADO.** `NOT_DEPLOYED`, CB ativa e rollback 41D são
atributos daquela fotografia, não autoridades do estado operacional vigente.

**`CONVERTA_A_B_EFFECTIVE_TREE_RESTORED / MERGED / NOT_DEPLOYED / OWNER_VALIDATION_PENDING`.** A branch `review/campaign-recovery-20260926` incorpora #435 (merge `2634bb46261dab97ef6157420d31b7f60bec07a7`), #436 (merge `41a420540f1309b58b404eb3abe41080960e1054`), #437 (merge `611ecadfed0398e4158474e8ce3760a6ed02c487`) e a reconciliação corretiva #438 (merge `b6bfbc5b3b7375aa209ab4638558396a95efab0f`, árvore `754582eeb17ed4ff4dcecc4581c2b084eea7a7d3`). A CI do #438 executou **4/4 PASS** no HEAD `62b53f8824c592d72efb2ca6273ae497a84e5237`, inclusive a nova guarda `scripts/ci/verify-converta-ab-effective-tree.py`. Readback pós-merge provou igualdade da árvore efetiva com a revisada. A guarda verifica presença simultânea dos componentes das duas frentes, sem substituir testes comportamentais.

**Incidente fechado apenas no Git:** o merge #437 registrou #436 na ancestralidade, mas sua árvore física suprimiu read-state durável, reconciliação V2, gates e allowlist PM2. A reconstrução #438 reutilizou a árvore aprovada da Frente A e os blobs da Frente B por SHA; não houve novo build ou replay de PR funcional. Ver [reconciliação e lição operacional](../reviews/CONVERTA_AB_EFFECTIVE_TREE_RECONCILIATION_2026-11-22.md). **Regra permanente:** nenhum merge se conclui sem comparar pós-merge árvore/contratos efetivos com os dois conjuntos funcionais e sem CI no HEAD composto. Git ancestry e CI de PRs isolados não substituem essa prova.

**Frente A — método e dados:** código/read-state externo e lifecycle V2 estão `MERGED / NOT DEPLOYED`. A raiz proposta `/opt/re7online/runtime-data/inbox-read-state` ainda não foi provisionada; o backup composto não a cobre. Fontes históricas 41D/CB exigem reconciliação única por tenant/escopo com exclusões de anonimização autenticadas; há divergências de `manualUnread`. O rollback histórico 41D continua lendo read-state no CWD; continuidade bidirecional não está demonstrada. **Não criar geração nem ativar** antes de resolver provisionamento, recuperação/backup, autoridade de anonimização, receipts e decisão explícita sobre rollback.

**Frente B — produto:** transações de claim/assign/transfer e UI estão `MERGED / NOT DEPLOYED`; casos Tendência/CRA-PR/Demo e RBAC foram validados em ambiente isolado, mas não aceitos pelo Owner em produção. A conversa `tendencia-modas` final 3209 permanece `HUMAN/IN_PROGRESS` com `departmentId=null` e `queueId=null`, segundo auditoria anterior; sua reparação exige autorização específica, versão/token frescos e preservação do atendente/histórico.

**Produção e outras frentes:** última autoridade produtiva conhecida: API/frontend CB3721D4, worker ED74, rollback 41D, privacidade 34/34 terminal. Staging VPS `EVIDENCE_REQUIRED_RETAIN`; limpezas P00 `DO_NOT_REPEAT`. Backup P1 instalado e protegido, porém sua validação de cron permanece **suspensa** e sem resultado terminal verificado neste trabalho. Não houve deploy, migration, transferência 3209, backup manual, restart, PM2 save ou exclusão decorrente desta reconciliação.


## Registro histórico de prioridades arquitetural e funcional — 21/11/2026

**CHECKPOINT HISTÓRICO PR #435, ANTERIOR AO ENFORCEMENT V2; NÃO REINTERPRETAR COMO ESTADO ATUAL.** Duas frentes independentes permanecem em revisão: (1) frente A #436, arquitetural/metodológica, corrige localmente `READ_STATE_RELEASE_LOCAL_STORAGE`, cujo gate ainda estava `IMPLEMENTED_NOT_ENFORCED` nessa fotografia anterior ao PR #436 V2; (2) frente B #437, funcional de produto, corrige localmente `HUMAN_ASSIGNMENT_MISSING_DEPARTMENT_QUEUE`. `LOCAL VALIDATED`, `MERGED`, `DEPLOYED` e `OWNER VALIDATED` são níveis distintos; esse checkpoint comprovava somente o primeiro. A conversa 3209 não foi modificada. A P1 de backup permanece suspensa; **não** declarar implicitamente cron PASS nem executar backup manual.

**1 — Estado de leitura entre releases.** `apps/whatsapp-agent/src/inbox/readStateStore.ts` resolve `.data/app-read-state` a partir de `process.cwd()`. A 41D e a CB3721D4 usam CWDs físicos diferentes; os arquivos da 41D estão preservados, mas ausentes da projeção da CB. Correção a qualificar: raiz persistente externa a releases, tenant-scoped, permissões/backup explicitamente autenticados, migração/reconciliação uma única vez de `shared` e `assigned`, aliases, maior `lastReadAt` válido e `manuallyUnread` com política determinística de conflitos, travas, CAS, receipts, rollback antes de commit e verificações pós-restart e pós-troca de release. Não copiar `.data` integral nem sobrescrever o estado mais recente da CB. Sem criar estado fictício de leitura.

**2 — Atribuição humana sem destino operacional.** A conversa final 3209 (`tendencia-modas`) está `HUMAN/IN_PROGRESS`, handoff ativo, atribuída a Suporte Re7online, com `departmentId=null` e `queueId=null`. `/app/conversation/:waId/transfer` nega `409 conversation_department_required`. Samyra é SUPERVISOR ativa no setor Atendimento Geral; sua presença offline não é a negativa. A transição anterior `BOT/IA → claim/assign HUMAN` admitiu `requireDepartment=false`. Corrigir o invariante na transição que persiste atribuição humana: resolver handoff explícito ou destino existente válido, senão departamento operacional padrão configurado e respectiva fila do mesmo tenant; negar atomicamente se inexistentes, sem atribuir parcialmente. **HUMAN/WAITING sem responsável durante handoff pendente não deve ser confundido automaticamente com atribuição humana concluída**: preservar o contrato histórico `TENDENCIA_HANDOFF_PERSISTENCE_P00`. Não inventar fila pelo nome ou permitir acesso intertenant. Prévia/transferência dirigida 3209 somente com autorização operacional separada; testes cobrem Tendência IA, CRA-PR menus sem handoff e Demo handoff explícito, mais regressões RBAC/concorrência e UI que não ofereça transferência inválida.

**Ordem proposta:** qualificação mínima comum de código/estado → implementação e regressões independentes → ensaio integrado e eventual release única pelos gates canônicos, se ambas estiverem aprovadas → aceite funcional → reparo dirigido da conversa 3209 sob autorização própria. Preservar CB3721D4 API/frontend, ED74 worker, rollback 41D, Privacy 34/34, staging e backup protegido. A frente P1 de backups permanece suspensa, com instalação já concluída e primeiro cron ainda não validado no último readback; sua retomada ocorre só após as duas prioridades, sem repetir a instalação.


## P1 — Backup composto protegido instalado; validação do cron adiada — 21/11/2026

**CHECKPOINT HISTÓRICO SUPERADO.** A espera pelo primeiro cron foi encerrada por
snapshot P1 V2 real e restore isolado autenticado; não repetir essas operações.

**Estado confirmado: `CONVERTA_P1_BACKUP_PROTECTED_RETENTION_INSTALLED / AWAITING_SCHEDULED_JOB_VALIDATION`.** O instalador canônico do PR #432 (merge `5ad85d7ad0e47b500260813238503dcd4f932986`) publicou contrato `root:root 0600`, observador privilegiado `root:root 0500`, sudoers fechado `root:root 0440` e rotina `root:deploy 0750`. Receipt privado de instalação: `2b394d97175dfbbeaba2045e570e45f39c2d27190241337303952b0db0626a31`. Readback `visudo`/ `bash -n` PASS; atestação `VERIFIED / SHA256SUMS_PASS / RETAIN_REQUIRED`, SHA `9cc6fb53a246840217977f215c4a985eaa62172c6763e5e22e058736da810b6b`. O PR #433 (merge `24000d2b415bef92dc39a2bbdb128c8e23b3ded6`) documentou a separação entre backup protegido, lifecycle e limpeza extraordinária P00.

**Ainda não foi comprovado sucesso nem falha do primeiro cron após instalação.** Última observação: 21/11 às 20:32 de Fortaleza, instalação às 19:54, cron diário `02:40 UTC` (23:40 do dia anterior em Fortaleza), backup ativo 0; snapshot mais recente `20261121T024001Z` foi produzido **antes** da instalação. Cron SHA `2e83a6778e25fe0a7edcaaea0178804ef5ce68821fe8f14da697665f7d9699fb`. Não afirmar novo snapshot sem readback. O primeiro cron elegível será 22/11/2026 02:40 UTC, correspondente a 21/11 23:40 em Fortaleza; se a retomada ocorrer mais tarde, verificar a primeira execução realmente ocorrida após a instalação, não disparar outra.

Snapshot histórico `/opt/re7online/backups/converta-persistent/snapshots/20260812T011558Z`, device/inode `64769:788249`, `root:root 0750`, `nlink=4`, permanece `RETAIN_REQUIRED`: único conteúdo Training identificado. Manifesto SHA `71601150d1a7441787c4f6ff4b408087482f075195d1198ea66aaf367d272bf7`; SHA256SUMS SHA `5f9d1e7157e764500f0a5a30f006285114c6485a7915bfe460048796d18da20e`. Não retirar ou alterar; exceção literal não autoriza limpeza normal ou extraordinária de outros caminhos.

**Retomada agendada por decisão do Owner para uma janela futura:** somente leitura do cron existente: confirmar execução única, snapshot, dump/ `pg_restore --list`, SHA256SUMS, `latest`, `retention_preserved`, retenção 7/4/3, um terminal com exit coerente e ausência de efeitos imprevistos. Se houver falha, parar no predicado real; nenhum backup manual, retry, restart, chmod/chown, restore ou exclusão. Os próximos trabalhos P1 (alerta produtivo, offsite criptografado, custódia de configurações/chaves e restore drill isolado) são separados e ainda não receberam autorização de implantação.

**Produção preservada:** API/frontend CB3721D4, worker ED74, rollback 41D e Privacidade 34/34 VERIFIED. O staging da VPS segue `EVIDENCE_REQUIRED_RETAIN`, e o read-state `KNOWN_NONBLOCKING_DEBT`. Os históricos e receipts terminais não devem ser repetidos.


## CB3721D4 ativa e finalizada; builder encerrado; retenção VPS incompleta — 21/11/2026

**FOTOGRAFIA HISTÓRICA SUPERADA PELA A+B.** CB3721D4 e 41D permanecem
precedentes autenticados, mas não representam a seleção nem o rollback imediato
atuais.

**DEPLOYED_RETENTION_INCOMPLETE / PRODUCTION HEALTHY / BUILDER
SANITIZED/CLOSURE_RECORDED.** API e frontend selecionam
`immutable-cb3721d4-external-20261120T220635Z`, target
`cb3721d4db5c1c870c5c5fbdbab063a6e1c654b9`, árvore
`e82a394b5f0d6089edcbea9656c503c5c89b1029` e BUILD_ID
`bOUQ9jqNzeIyNWBatLW6L`. O worker permanece na ED74; a 41D é o rollback
imediato protegido de API/frontend.

Os contratos de privacidade dos PRs #425/#426 foram aceitos 5/5. O finalize
executou um único `pm2 save`: journal
`3fc712a54894df663eff4ce4cc067c83ac15d080c1b20b30d7e134fa5b062374`,
dump `be3b34691773d1008e438533ef1e9c8fa0c6ff13d8d44b87fdcc025baf813082`
e marker `60c2e0987ce84dae0c04f7ab2008eb22cabb8b1b062f66710b7bae3937974013`.
O retirement VPS publicou receipt
`6eb40c8e7d8a6d125a9dd719eac955c31d9e51eac4e6cd4cf8829aaf5f44b84d`
com zero comandos; por isso o journal histórico continua corretamente
`DEPLOYED_RETENTION_INCOMPLETE`, sem ser reescrito como sanitizado.

O builder terminou `SANITIZED/CLOSURE_RECORDED`: receipt
`a41ff8aaf0714093fd14cdbb5f968c1410d0b7a9956649e57d6d39531965b7c4`,
journal `9dc272969ec6860a9debdc5d28d8b47a16c81c26174781237ea3200444c69332`
e lifecycle `085d266a936190867b2e15849bfe605143c81f124155b44c15c5bbdec34d9501`.
Raiz, worktree e registro Git estão ausentes; custódia e os cinco artefatos
exportados permanecem íntegros. A retirada bruta atribuível foi
2.510.548.992 B/75.690 inodes; a variação global observada foi
+2.503.200.768 B/+75.683 inodes e não substitui o inventário selado.

O staging VPS
`/opt/re7online/backups/converta-persistent/preparations/external-package-cb3721d4-install-v1`
permanece `EVIDENCE_REQUIRED/RETAIN`, com 154.824.704 B/24 inodes na leitura
dirigida. Fechamento do builder, retenção VPS e estado produtivo são autoridades
separadas. O registro vigente é
[PRIVACY_CB3721D4_2026-11-21_DEPLOYED_RETENTION_INCOMPLETE_BUILDER_SANITIZED.json](releases/PRIVACY_CB3721D4_2026-11-21_DEPLOYED_RETENTION_INCOMPLETE_BUILDER_SANITIZED.json).

### Retrospectiva 41D → CB3721D4

As duas gerações percorreram `qualification → admission → open → build →
verify → export → transfer → install → preflight → activate → acceptance →
finalize → retirement → closure`, com build, instalação, ativação, aceite,
save e retirement não repetidos. A CB reutilizou as fronteiras da 41D e tornou
explícitas as seguintes negativas e correções:

| Predicado/fronteira | Causa e consumidor real | Solução/regressão vigente |
| --- | --- | --- |
| `root_policy_schema` | `converta-release.py build` recebeu a política durável do lifecycle, não `canonicalRoots` | lifecycle recebe `disposable-builder-root-policy.v1.json`; produtor recebe `deploy-artifact-roots.private.json`; teste integrado do PR #427 |
| `disposable_contract_canonical` | helper privilegiado exige bytes canônicos; contrato histórico não podia ser reserializado | continuidade autenticada preserva original e vincula projeção; novas gerações só admitem contrato canônico |
| `args.repo.resolve(strict=True)` | `open` cria subraízes, não o checkout | materializar worktree detached antes de `validate_build_paths()` e antes do build |
| `disposable_lock_identity`/modo privado | controles e `deploy.lock` fora do modo fechado | qualificar owner, modo `0600`, inode e SHA antes do primeiro efeito; nunca relaxar consumidor |
| cache Next.js de runtime | o finalize precisa reconhecer `.next/cache/images` criado depois da ativação | contrato V2 `NEXT_IMAGE_CACHE_V1` do PR #428, inventário estrito e `load_request()` antes do wrapper |
| `CONTROL_PLANE_NOT_INSTALLED` | materializador sucessor não existia na VPS | qualificar antes da ativação a rota de staging autenticado; exigir checkout sucessor somente quando desenvolvido e autorizado |
| efeito não repetível | falha/interrupção poderia induzir nova chamada | receipts, ordinais, destinos exclusivos e journals impedem repetir build, install, activate, acceptance, save e retirement |

Permanece `KNOWN_NONBLOCKING_DEBT` o predicado
`READ_STATE_RELEASE_LOCAL_STORAGE`: `process.cwd()/.data/app-read-state` separa
as projeções por release. O caso 7784 e 20 chaves/aliases não projetados foram
autenticados; os arquivos 41D continuam preservados. A correção futura deve
externalizar o read-state e reconciliar tenant, aliases, escopos, timestamps e
`manualUnread`, sem cópia oportunista nesta release.

Correção local preparada, `CANONICALLY_ENFORCED / NOT_DEPLOYED`: raiz externa obrigatória por
`INBOX_READ_STATE_ROOT`, reconciliador tenant-scoped com journal/receipt e gate
versionado de qualification a retirement, invocado pelos consumidores canônicos
quando a geração declara a superfície durável. A fronteira de admissão nega V1/V2
para materialização nova (`request:legacy_schema_new_generation`), aceitando-os
somente como reopen de report histórico 41D/CB3721D4 selado; API nova exige V3/V2 e frontend-only
continua sem gate indevido. Nenhum arquivo histórico foi migrado;
a dívida só encerra após provisionamento, reconciliação autorizada, deploy e
aceite. Ver [contrato especializado](DURABLE_RUNTIME_PERSISTENCE_2026-11-21.md).

### Privacidade por titular encerrada — 34/34 VERIFIED

`PRIVACY_34_OF_34_ANONYMIZED_VERIFIED`. O inventário privado autorizado
`620833264d94ed9ce2433f4bada99ae4fd9c74702707665fe35c3e5ff269bacc`
foi consumido de forma dirigida no tenant `demo-converta`: piloto 6306
`VERIFIED`, seguido pelos 33 titulares restantes em ordem determinística. Foram
34 POSTs totais, sem replay, todos HTTP 200 com cleanup `verified`; 238 chaves
de RuntimeStorage foram verificadas e não houve estado pendente, negado ou
inconclusivo.

O readback agregado autenticou 34 Contacts, 34 Leads, 102 ChannelIdentity e 68
Conversations sanitizados, com os 68 RuntimeState originais ausentes após os 34
cleanups verificados. Nenhum evento de anonimização foi observado em outro
tenant durante o lote. O journal privado
`b461e4fa3d03cf066abfbab396262f183845228bfa955b8cbc19c6a0e137e572`
e o manifesto de custódia
`8d54f3e7e70810f5629e30b1bd2f55e16ab270c0cca482887167f8cb6eb83980`
permanecem fora do Git; receipts e identificadores privados não são publicados.

Esse fechamento não altera o deploy histórico
`DEPLOYED_RETENTION_INCOMPLETE`, o builder
`SANITIZED/CLOSURE_RECORDED` nem o staging VPS
`EVIDENCE_REQUIRED_RETAIN`. Também permanece separada a dívida
`READ_STATE_RELEASE_LOCAL_STORAGE / KNOWN_NONBLOCKING_DEBT`.

## 41D histórica e finalizada; builder encerrado; retenção VPS incompleta — 20/11/2026

**FOTOGRAFIA HISTÓRICA, SUPERADA PELA CB3721D4 EM API/FRONTEND.**
`DEPLOYED_RETENTION_INCOMPLETE / PRODUCTION HEALTHY / BUILDER
SANITIZED/CLOSURE_RECORDED` era a situação de 20/11. Naquele momento, API
e frontend selecionavam
`immutable-41d70b53-external-20261118T214122Z`, target
`41d70b5368bc413ea34ee517b79351d7b8cd526b`, árvore
`b524f008d7034121beb09ea805cdafd0a3c6328c` e BUILD_ID
`xj_9UjisQqYxu-19xA1TT`. O worker permanece na ED74
`immutable-ed74c483-external-20261115T162015Z`; a ED74 também é o rollback
imediato protegido de API e frontend.

A correção Meta DB-first do PR #422 foi aceita 5/5 e finalizada pela continuação
de cache do PR #423. O único `pm2 save` produziu dump
`02402c127c328f088a36d2663b547297f0f4a337a5324ce63611d58236e43ade`,
marker `DEPLOYED`
`f54a57ea87829d2db3ab844627b111cdbb851456ba7407e812fe0d6939256b32`
e journal terminal
`c2aa10bac483e32c949fbfafc9b09043d3d5767f46a9fdeabd2131c8e5e2ab0b`.

O builder durável 41D concluiu canonicamente `SANITIZED/CLOSURE_RECORDED`:
receipt `d81cbd0430aaecb822fabe8e5d95b071beb06a82b16652457e4edc18e0640294`,
journal `a6c1d14188142340e2eb27d05ad811689607c2bbac9f8f444636108d0e9577a0`
e lifecycle `0b35f450f948e8377caf00fd08e17bad526cb8f7c93a2b96fb20aa7ebd565c69`.
Raiz, worktree e registro Git estão ausentes; custódia preservada. A recuperação
atribuível selada é 2.509.905.920 B; a variação global observada foi
+2.505.949.184 B e não substitui o valor atribuído pelo receipt.

A retenção VPS continua incompleta: receipt
`84aa82247eb5f15d94553cd2f743a67edc16dda3b34fdc08913e4e9d99fa1ca7`
com zero comandos. O staging
`/opt/re7online/backups/converta-persistent/preparations/external-package-41d70b53-install-v1`
ocupa 154.820.608 B/24 inodes e permanece
`EVIDENCE_REQUIRED / RETAIN`. Não declarar `DEPLOYED_SANITIZED` nem retirar esse
staging sem outra autoridade. O registro verificável vigente é
[META_DBFIRST_41D70B53_2026-11-20_DEPLOYED_RETENTION_INCOMPLETE_BUILDER_SANITIZED.json](releases/META_DBFIRST_41D70B53_2026-11-20_DEPLOYED_RETENTION_INCOMPLETE_BUILDER_SANITIZED.json).

Após o reboot local de 20/11, foram reconfirmados por leitura: branch remota no
control plane `01eeb9fa1915f2b27eb5247ce02c53394ca26b5f`, custódia e hashes
terminais 41D, ausência da raiz e do registro Git, API/frontend 41D, worker ED74,
dump PM2 e health API/PostgreSQL. Isso comprova persistência de autoridades
encerradas, não retomada de uma geração aberta durante reboot. O helper
privilegiado permanece vinculado ao receipt de instalação; seu readback vivo
`0500` exige autenticação administrativa e não foi repetido nesta tarefa
documental.

**Pendências conforme fotografia de 20/11, não roteiro vigente:** a identidade
Meta de `demo-converta` estava `REPAIR_QUALIFIED / OWNER_WRITE_AUTHORIZATION_REQUIRED`
e `syer-rodrigues` estava `REPAIR_BLOCKED_BY_CANONICAL_BASE_CONFIG_AUTHORITY`.
A reconciliação operacional do caso 6306 então cogitada foi superada pela
anonimização real, `VERIFIED`, em 21/11. Não repetir essa intervenção. Qualquer
futura reparação Meta ou de `baseConfig` exige revalidação dirigida e autorização
própria; a conclusão da Privacidade não altera automaticamente seus gates.

## Builder externo durável homologado sinteticamente — 18/11/2026

**EXTERNAL_BUILDER_STANDARD_INTEGRATED / SYNTHETIC_CLOSURE_VERIFIED.** Os PRs
#417–#420 integraram raiz durável, paridade estrutural admissão→retirement e o
observador privilegiado `DISPOSABLE_BUILDER_DURABLE_PROC_V1`. A geração isolada
`immutable-durable-proc-v1-synthetic-20261118T143839Z` concluiu dois efeitos e
seis eventos `ATTEMPT → RESULT → VERIFIED`, recuperou 49.152 B/12 inodes e
terminou `SANITIZED/CLOSURE_RECORDED`; journal `efbd0a0a…020a`, receipt
`fb4bd2b5…6d49`, lifecycle `febff099…930`, raiz/worktree ausentes, custódia
preservada e locks livres.

Esta prova não altera produção nem reclassifica a ausência externa da ED74.
41D comprovou a primeira release produtiva usando conjuntamente #417–#420.
Continuam pendentes apenas reboot real entre `open`/retomada de uma geração
aberta e replay checks não efetivamente invocados na homologação real. Detalhes
e limites estão na
[consolidação definitiva](../reviews/CONVERTA_EXTERNAL_BUILDER_CONSOLIDATION_2026-11-17.md).

<a id="precedente-ed74--histórica-em-apifrontend-e-hoje-retorno-do-worker--17112026"></a>

## Precedente ED74 — fotografia histórica de 17/11/2026, posteriormente superada

**DEPLOYED_RETENTION_INCOMPLETE / PRODUCTION HEALTHY / BUILDER ROOT EXTERNALLY
ABSENT.** Esta entrada é a fotografia terminal de 17/11 e foi superada pela 41D
para API/frontend. A release
`immutable-ed74c483-external-20261115T162015Z`, target
`ed74c483b35c6cfebbdaa1a0a16e233101c46dd4`, permaneceu selecionada no worker e
protegida como rollback imediato de API/frontend; seu frontend histórico tem
BUILD_ID `DL7flKybPJUYQKtRLSuch`. O aceite humano
5/5 e o aceite técnico `1427ff7dd23e5a1059295fa400bc9f5d9def1c7d8395ff54a2cb3c47d238de7a`
foram materializados. A continuação ordinal concluiu o único `pm2 save`; o dump
é `04674bf54bb55d86db9494d8475b8835163329f0872d53be5f535a6b1f66cc20`, o
marker `DEPLOYED` é `2bf0d3bb8e5c2183a2dbd365a53e6b8d517f0a9368ab8a8c66e8d048c2e52b7a`
e o journal terminal é
`2a625c3aa326bb9a868a7ef5c8655abae6e6d5e4fc299b97f83a837e62f5bab2`.

O retirement local tinha intenção autenticada com zero caminhos e zero comandos,
mas foi negado por `operational_state_immediate_rollbacks`; não existe receipt
terminal de retirement. A raiz descartável do builder desapareceu externamente,
provavelmente durante o reboot/limpeza de `/tmp`; a custódia está preservada e o
registro Git órfão foi regularizado. A classificação correta é
`ROOT_EXTERNALLY_ABSENT / CAPACITY_UNATTRIBUTED / CUSTODY_PRESERVED`, nunca
`SANITIZED/CLOSURE_RECORDED`. Não há retirada física restante comprovada nem
bytes retiravéis autorizados na VPS. A autoridade histórica preservada é
[INBOX_ED74C483_2026-11-17_DEPLOYED_RETENTION_INCOMPLETE.json](releases/INBOX_ED74C483_2026-11-17_DEPLOYED_RETENTION_INCOMPLETE.json).

## Incidente histórico da primeira transação 3/3 — 15/11/2026 (SUPERADO)

**ROLLED_BACK / PRODUCTION RESTORED / CANDIDATE INSTALLED INACTIVE.** A
transação da release `immutable-ed74c483-external-20261115T162015Z` terminou em
`ROLLED_BACK`; ela é terminal e não pode ser reaberta. O journal terminal tem
SHA-256 `adb85d3d828c7a012ef7c00ef4695c31b3001d0d07ea9626d80cb2360072763f`,
`saveCount=0`, o lock canônico está ausente e o dump PM2 permaneceu
`3a7566603da04a5bd2ac929b0c9c8993ea5aa587e596d23d8d97c113687eb64a`.

A produção voltou fisicamente para API e frontend
`immutable-fa10f4f5-external-20261112T233820Z` e worker
`immutable-e2e7f17a-20261022T005110Z`. Na fotografia forense somente leitura,
os três processos estavam online, API local/pública e banco saudáveis e frontend
HTTP 200. A candidata `ed74c483` permanece instalada e autenticada, mas não está
selecionada: pacote
`0570b8e86ed189d2383a445ebd11c5ef0654dcc387d252e7dfaaad194f536fcf`
e BUILD_ID `DL7flKybPJUYQKtRLSuch`. Não reconstruir, reenviar ou reinstalar
esses bytes.

O incidente expôs duas fronteiras de integração já corrigidas no código: escopo
3/3 do handoff (PR #404) e reconhecimento dos caminhos de log apresentados pelo
PM2 6.0.14 durante rollback do worker (PR #405, control plane
`23819c07d198631a8c8a1827a31bb3bd1e44f23f`). Os bindings/fontes PM2 e as
correções dos PRs #403–#405 permanecem evidências reutilizáveis, mas não concedem
autoridade para outra mutação.

A transação independente posterior satisfez esses requisitos, promoveu ED74 e
terminou no estado vigente acima. Este bloco permanece somente como evidência do
rollback anterior; não descreve a seleção produtiva atual nem autoriza sua
reabertura.

## Auditoria integral e retorno ao backlog — 14/11/2026

**PROJECT_AUDIT_COMPLETE / BACKLOG_READY.** A auditoria única confrontou Git,
código, CI, documentos e uma fotografia somente leitura da VPS. Produção:
API/frontend `immutable-fa10f4f5-external-20261112T233820Z`, BUILD_ID
`4j3t9N75vsvYu9t3DoFq4`, worker
`immutable-e2e7f17a-20261022T005110Z`; três PM2 online, zero reinícios, API/DB
saudável e frontend HTTP 200. Não houve mutação produtiva.

O P00 extraordinário permanece encerrado e não será reaberto. Pendências reais,
sem bloquear trabalho funcional independente: backup offsite/restore atual e
configurações operacionais criptografadas; pacote contratual CRA-PR; auditoria de
presença SECULT; `PWD` histórico do worker; migração dos ponteiros schema v8 deste
JSON; dívida ESLint/tipagem do worker. A matriz, evidências e ordem do backlog estão
em [auditoria integral e prontidão do backlog](../reviews/CONVERTA_PROJECT_AUDIT_AND_BACKLOG_READINESS_2026-11-14.md).

## Atualização terminal de capacidade — 14/11/2026 (PREVALECE sobre os snapshots P00 abaixo)

**P00_EXTRAORDINARY_CLEANUP_CLOSED / RESUME_PRODUCT_BACKLOG.** O lote excepcional das **nove releases privadas** foi retirado com `RETIREMENT_TERMINAL_VERIFIED`: 9/9 caminhos ausentes, journal `f5839ac5161d4138ea42e58eac7574e1a4490c472a0fa28db828fa24f5b677a9` (9 ATTEMPT, 9 RESULT exitCode=0, 9 VERIFIED), receipt terminal `4c834211cf16c0b4b7418e18641bbc090c04280d8e30b7f2b2c4661969f8dc2a`; ganho medido **8.897.097.728 B / 309.433 inodes**. Espaço livre 22.889.132.032 → **31.786.229.760 B** e inodes livres 9.290.172 → **9.599.605**. A custódia/restauração 9/9 permanecem preservadas; nenhuma dependência ativa foi encontrada na observação EXECUTE completa. API/frontend fa10f4f5, worker e2e7f17a, PM2 e health permaneceram saudáveis no receipt, sem restart.

**Consolidação exclusivamente dos cinco lotes excepcionais:** **28 caminhos**, **24.756.744.192 B** e **855.823 inodes** recuperados (5 + 10 + 3 + 1 + 9). Todos são `TERMINAL_SANITIZED / DO_NOT_REPEAT`. Não somar novamente este lote, repetir coleta, autorização, execução ou retirar custódias externas. A fotografia histórica `NO_ELIGIBLE_ECONOMIC_BATCH` era anterior à custódia 9/9 e está **superada para essas nove releases**; não representa estado operacional atual. Os antigos campos `a838` no JSON permanecem ponteiros legados de compatibilidade, não seleção produtiva.

**Método para futuras gerações, cadeia completa de receipts, lições de integração e auditoria de reconciliação:** [fechamento P00 e transferência ao backlog](../reviews/CONVERTA_P00_TERMINAL_CLOSURE_AND_REUSABLE_RETIREMENT_METHOD_2026-11-14.md). O P00 extraordinário encerra as rodadas exploratórias. Dívidas independentes não destrutivas e backlog funcional seguem sem reinício implícito de infraestrutura. Este estado se baseia em receipts operacionais reportados, não inspeção ao vivo posterior.


## Estado vigente — 14/11/2026: Inbox fa10f4f5 ativa, Campaign API histórica sanitizada

**DEPLOYED_RETENTION_INCOMPLETE (fotografia terminal da transação produtiva) / BUILDER_FA10_SANITIZED / PRODUCTION HEALTHY, conforme último report.** API e frontend: `immutable-fa10f4f5-external-20261112T233820Z`, target `fa10f4f59c9a05328e536dd25a1668c3ba25939e`, BUILD_ID `4j3t9N75vsvYu9t3DoFq4`; worker `immutable-e2e7f17a-20261022T005110Z`. O record anterior `a838bd33` é **histórico e retorno da API**, não release viva. O frontend anterior `b8d284b6` é retorno imediato.

Journal terminal da implantação SHA-256 `45579306a46dbd79a963b9176531673124147e8a7e667eaef72fec7591bf11e5`; `saveCount=1`; dump `3a7566603da04a5bd2ac929b0c9c8993ea5aa587e596d23d8d97c113687eb64a`; marker `ef3cb8edde127f4de841f49f5a329e74fde4a7d34b5fe787463b20d7228fcf5d`; receipt retirement VPS `f12d8260d27f1bc041afddfe8badc0b46cd9f9a8b0a9a732f71b2ebd6a8fa18b` com **zero comandos e zero remoções**. Lock canônico liberado; três PM2 online, health local/público e guarda aberta na geração 47 na última observação. VPS: `7.080.562.688 B` e `8.743.987` inodes livres no último checkpoint informado — não é medição atual.

Builder descartável desta release terminou `SANITIZED/CLOSURE_RECORDED`: receipt `4b4f1a295e5c24acad2d03a8b816925ec46efb790db6ceddbece1c898f93ca7d`; lifecycle `b28caeaf78e0ce006736f8721a8a6ed2a855de8330f7b0934d5654c0b77d69e0`; raiz ausente, worktree ausente no Git; ganho físico atribuído `2.508.197.888 B` e 75.640 inodes com a raiz. **Não repetir deploy, save, marker ou retirada desse builder.** Permanece separada a geração falha `211724Z`, ~78.295.040 B, e as retenções históricas a838 v1/v2 protegidas; não declarar recuperação nem autorização para elas.

O lote excepcional fechado dos cinco runtimes pré-contrato terminou em
`TERMINAL_SANITIZED / DO_NOT_REPEAT`: receipt
`3fcb72eaebb343c233d417102749f7bdd0fe1b93e1bd243384ba1e6c27c1fa06`,
journal `1fb2c129e86e4f33cfa310ec4461ff0592287b50102067f63738fd116e805c94`,
5/5 comandos concluídos e ausência física verificada. O saldo passou de
`7.087.513.600 B` e `8.743.902` inodes livres para `12.142.841.856 B` e
`8.924.606`; recuperação medida de **5.055.328.256 B e 180.704 inodes**.
Produção, retornos, worker e `.data` externo foram preservados. A custódia
integral no ThinkPad, archive `e806a178…a739`, índice `43e84827…cd5` e receipt
de preservação `f9151e22…31c2` permanecem evidência recuperável e não entram em
limpeza. A autorização foi específica para os cinco caminhos e não constitui
política genérica para releases legadas.

O controle excepcional efetivamente executado foi o commit isolado
`fc58a1f3f320bfa1827af5cf4fdb6ce021d5346b`, árvore
`a18513473953272fe5011faa29a1d43a211323fa`, consumidor SHA-256
`a0cf7090…ec4c9`, helper `aedc012b…57a` e instalador `4d363aa0…f8f4`.
Ele permanece evidência histórica fechada, não control plane geral. As condições
de eventual reaproveitamento metodológico estão na política de capacidade.

O lote excepcional seguinte de dez releases legadas terminou igualmente em
`TERMINAL_SANITIZED / DO_NOT_REPEAT`, sem ampliar a autorização do lote 5/5.
A intenção válida `c92549c1184998c2b1e0bcba2a98bbc1b2ac1cd40864d7d26380846990802e2f`,
a autorização `988bd303c66d0234638c07084b89f0ef499b856586873ad33384b2e97f998802`,
o journal `46aa4366817c719eecedb2425a11006946402efde0d5db6568962a4bd646f8fc`
e o receipt `25788ae257beb85d6c342cd2a06678617792e3a06b69de88c43b1997cf16c451`
comprovam 10/10 efeitos concluídos e ausência física. A variação atribuída pelo
receipt foi **8.523.984.896 B e 279.130 inodes**, de `12.114.100.224 B` e
`8.924.565` inodes livres para `20.638.085.120 B` e `9.203.695`; o readback
posterior observou `20.638.040.064 B` e `9.203.694`, diferença concorrente que
não altera a medição terminal. API e frontend `fa10f4f5`, worker `e2e7f17a`,
health público/local, PostgreSQL por health da API, tenants e `.data` externo
permaneceram preservados; os locks foram liberados.

A custódia integral `p00-ten-releases-exceptional-20261114-v1` permanece no
ThinkPad: archive `464c60ef94ba7fd9c46e6f85a08772b2e611a24ffc250fa8350bfd436ab110c8`,
índice `054989cbc839c0358ae1431f90a88112586f78e153b38b0915fcc5c2d9f8ccdf`
e receipt `cb1926e7b09e9a2e42984b15965c48fd139377924e4a9e3526436304006af361`.
A restauração isolada passou e seis symlinks `.data` foram preservados sem seguir
seus destinos. Não repetir preservação, autorização ou retirada deste lote.

O lote fechado dos três frontends históricos também terminou
`TERMINAL_SANITIZED / DO_NOT_REPEAT`. A intenção
`d84d6e4d15d0fa40dcd4f2704e2897c162c32360199e8a4582df779fd8f0921c`, a
autorização `2e805fb27ed7d6aef94d0d5dcbebda13b212db608928459b3abe0075efb193f6`,
o journal `0e2e21d8761390395ceb5c7ae7a6298976019d51517d4ca5573e9c5c90bc14c9`
e o receipt `ece95abecc17a9b74a278f35cbfb9164cde109ecf9159e5cc7075fa37a9365c7`
comprovam 3/3 efeitos `ATTEMPT → RESULT(0) → VERIFIED` e ausência física. A
variação medida foi **1.917.009.920 B e 76.717 inodes**, de
`20.628.643.840 B`/`9.203.667` livres para
`22.545.653.760 B`/`9.280.384`. API/frontend `fa10f4f5`, worker `e2e7f17a`,
PostgreSQL por health, tenants e persistências externas permaneceram saudáveis;
os locks foram liberados.

A custódia `p00-three-frontends-exceptional-20261114-v1` permanece no ThinkPad:
índice `617ded0ac44757c25064f1d905461b481b4df8866aa81d8f424c1e705318027a`,
receipt `86654281c6ed1d6f4fe0c6b45b59b89a4088b91421c6f63ecef86d1a122618be`
e complemento `72291aba550ffa89197956fba668101ca650681ff8fb787b91531d435792fc8b`.
A restauração isolada passou 3/3; nenhum `.data` estava nas árvores e nenhum
destino externo foi seguido. Não repetir preservação, autorização ou retirada.

Os quatro lotes excepcionais somam **19 caminhos terminalmente ausentes**, com
recuperação acumulada de **15.859.646.464 B e 546.390 inodes**. Esse total é a
soma dos quatro receipts terminais, não uma nova medição nem nova autorização.

### Continuidade P00 — workers preservados e Campaign API terminal

Os três workers históricos permanecem fisicamente presentes e a custódia
`p00-three-workers-exceptional-20261114-v1` está
`PRESERVATION_VERIFIED`, com restauração 3/3 PASS. O receipt de preservação é
`1a1314ce4ebf5859dde26a82dd31f158cb231997c7247a21c75144a6867392ec`;
o índice é `a8127b313e9c05c5bcb0acf46714430d6b9b98b83278e9be9868c75d9337148a`.
`b66` e `b9` não aparecem em `current`, PM2 vivo/salvo ou papéis de
produção/rollback e são operacionalmente independentes, mas o consumidor atual
não admite um subconjunto 2/3 e não existe observação privilegiada fechada para
esses caminhos. Nenhum `prepare` ou intenção foi materializado.

O terceiro candidato, `worker-minimal-reactive-afbb7455-verified`, aparece apenas
como `PWD` herdado no ambiente vivo e no dump do processo produtivo. O PID
reautenticado executa efetivamente a release
`immutable-e2e7f17a-20261022T005110Z`: cwd e entrypoint estão em
`worker-runtime`, não existem FDs ou mapas nativos nos candidatos e o código
consultado não lê explicitamente `process.env.PWD`. A origem é a contaminação de
definição PM2 já documentada. A allowlist canônica do worker não contém `PWD`,
mas a definição limpa ainda não pode ser construída sem uma fonte privada
autenticada contendo somente as variáveis legítimas. Não derivar essa fonte do
ambiente introspectado nem editar o dump. Qualquer correção futura exige janela
própria, troca controlada somente do worker, rollback comprovado e no máximo um
`pm2 save` depois do aceite; nenhum desses efeitos foi executado.

A Campaign API histórica
`/opt/re7online/releases/campaign-eligibility-recovery-final-reviewed-20261008`
terminou `TERMINAL_SANITIZED / DO_NOT_REPEAT`. A intenção `7fdbb80a…899d`, a
autorização `9933be4d…2e7e`, o journal `c899d701…a52c` e o receipt
`8c6e5013…6082` comprovam `ATTEMPT → RESULT(0) → VERIFIED`, ausência física e
recuperação medida de **363.323.392 B e 9.839 inodes**. O saldo passou de
**22.550.335.488 B / 9.280.357 inodes** para **22.913.658.880 B / 9.290.196
inodes**.

A custódia externa `p00-campaign-api-exceptional-20261114-v1` permanece
`PRESERVATION_VERIFIED`: archive `167bd932…786b`, manifesto `4fe74088…5263`,
suplemento `2c6b80dd…19bf`, receipt `0c8f6d00…da6a` e restauração isolada de
8.821 arquivos e 11 symlinks. `.data` não foi seguido e seu destino externo
permaneceu disponível. A observação privilegiada de execução foi completa, com
zero referências, writers e falhas. API/frontend `fa10f4f5`, worker `e2e7f17a`,
PM2, dump, banco reportado pelo health e persistências dos tenants permaneceram
fora do efeito. Não repetir preservação, autorização ou retirada deste caminho.

`worker-package-audit`, com 365.674.496 B documentados, está
`ECONOMICALLY_SUSPENDED_BELOW_5GB`. O audit v5 e a negativa posterior
`HELPER_PROOF_IDENTITY` permanecem preservados; o PR #396, HEAD `fdc69b64…`,
árvore `7b69126d…`, CI `43618491422` 4/4, foi encerrado sem merge por decisão do
owner. Não repetir o audit, instalar o helper sucessor, criar `prepare` ou retirar
esse candidato. As regressões e a sucessão fechada continuam somente como prova
histórica reutilizável. A manutenção PM2 do worker produtivo permanece separada,
sem restart, save ou mutação.

A seleção econômica seguinte usou a fotografia estrutural autenticada de 13/11 e
uma única recaptura estrutural dirigida em 14/11, SHA-256
`cc8fa5959f8097a237ea1b7ffa7c194995220e7332a068ae62fbcff97f772024`,
47,3 s, sob `ionice`/`nice`, sem hashing de conteúdo. Após excluir os 19 caminhos
terminais, há **zero lotes elegíveis de pelo menos 5.000.000.000 B**. Todos os
históricos não qualificados ainda presentes em `releases` somam apenas
2.510.159.872 B. Os grupos acima do piso não são diretórios integralmente vitais
nem lotes prontos. Nas nove releases com dependência privada, somente 1.167.360 B
correspondem a `.data` físico identificado; 8.895.963.136 B são runtime derivado
potencial. A diferença material para os lotes concluídos é que `.data` está dentro
do caminho que seria retirado, não em symlink externo preservado. Sem prova de
preservação, restauração e disponibilidade operacional dessas persistências, o
grupo fica `PENDENTE POR PROVA ESPECÍFICA`, não `PRESERVE` integral nem
`RESÍDUO COMPROVADO`.

`build-output` + `release-sources` somam 5.558.226.944 B, mas não formam lote:
`build-output` guarda pacotes/manifests/índices/evidências e está isoladamente
abaixo do piso; `release-sources` contém duas fontes históricas únicas. As
preparações misturam receipts/journals indispensáveis com payloads possivelmente
duplicados, sem partição física autenticada. Resultado permanece zero lote
diretamente compatível com a metodologia comprovada. A VPS tinha
22.894.850.048 B e 9.290.193 inodes disponíveis na captura; nenhuma produção ou
dado tenant foi alterado.

A leitura dirigida seguinte das nove releases privadas tem SHA-256
`d164399b2ac6d51a3d44e2950d4452856391ac72117f18adbf5e0eb1c61e3354`.
Ela confirmou zero seleção `current`, zero referência PM2 viva/salva e somente
registro em `installedVerifiedReleases`; nenhuma release foi retirada. Os nove
`.data` são internos e somam 1.167.360 B/158 entradas. Assim, o lote material de
8.895.963.136 B derivados fica `MIGRATION_OR_CUSTODY_REQUIRED_BEFORE_RETIREMENT`.
A política sucessora limita novas releases à ativa + um retorno por componente,
nega persistência tenant dentro da raiz imutável e exige orçamento de bytes/inodes
e destino terminal antes da alocação. Nenhuma migração, custódia ou exclusão foi
executada nesta frente.

A custódia sucessora `p00-nine-private-releases-exceptional-20261114-v1`
encerrou em `PRESERVATION_VERIFIED / RESTORE_9_OF_9_PASS`. O receipt integral é
`46d3049a71396c7f7fcef8cae511a79bc5eb28bbf21ba09b9d65c6afbfb3ad87` e o
índice privado da custódia é
`48eb52f4736fb0a3f9eebf00490df04a9424792dbc8f67b8534ec501a9d41699`.
Foram preservados 1.351.376.292 B de pacotes autenticados e 747.520 B de
complementos `.data` separados, total útil transferido de **1.352.123.812 B**.
As nove restaurações isoladas cobriram integralmente índices, arquivos, modos e
symlinks, sem seguir destinos externos e sem efeito destrutivo. A variação física
do restore (8.899.563.520 B) decorre da alocação do filesystem local; o potencial
físico do lote na VPS permanece **8.897.130.496 B**. API/frontend `fa10f4f5`,
worker `e2e7f17a`, PM2 e health local/público permaneceram saudáveis; os nove
candidatos continuam presentes. A próxima fronteira é observação privilegiada
completa e intenção literal 9/9. A retirada continua sem autorização.

A autoridade consolidada de capacidade, classes, recibos terminais, pendências e futura preferência por build externo é [CAPACITY_INVENTORY_AND_EXTERNAL_RELEASE_STANDARD_2026-11-13.md](CAPACITY_INVENTORY_AND_EXTERNAL_RELEASE_STANDARD_2026-11-13.md). O fluxo executável não mudou e continua sujeito ao runbook e aos princípios fundamentais. Os parágrafos a seguir são **fotografias históricas**, superadas por esta seção quando discutem API ativa, frontend ativo, dump e espaço atuais.

---

**DEPLOYED_RETENTION_INCOMPLETE / API A838BD33 ACTIVE / PRODUCTION HEALTHY**

## Estado vigente — API-only a838bd33 ativa, retenção externa incompleta

A reconciliação direta de 12/11/2026 confirmou a API em
`immutable-a838bd33-external-20261110T130618Z`, target
`a838bd33ea00ea49be52d61e025a36320a4154c1`. O frontend continua em
`immutable-b8d284b6-vps-20261108T132846Z`, BUILD_ID
`zguwjBfQne4CTh6dLIlfq`, e o worker `immutable-e2e7f17a-20261022T005110Z`
foi preservado. Os retornos imediatos são `b8d284b6` para a API e `36b94c6d`
para o frontend. O dump PM2 vigente é
`67006b026e108d7ab1cb728624e0eb790434227dda5d9117193fcfd835be2171`.

A implantação API-only foi aceita e finalizada com um `pm2 save`, mas permanece
`DEPLOYED_RETENTION_INCOMPLETE` por dívida no builder externo. O worktree v2
retém 1.027.608.576 bytes em `PRESERVED_RETENTION_DEBT` até 10/12/2026 às
20:59:59 de Fortaleza; faltam o inventário detalhado original autenticado e a
cobertura privilegiada de processos para o caminho exato. O worktree v1 retém
671.199.232 bytes, tem lifecycle `FAILED` e exige auditoria dirigida própria.
Esses escopos são independentes. Os dois runtimes v2 foram retirados de forma
terminal, com 982.900.736 bytes recuperados; não repetir essa retirada.
O backlog não bloqueante vigente é `EXTERNAL_BUILDER_RETENTION_DEBT`; a antiga
classificação `PREEXISTING_BATCH_ELIGIBILITY_N_PLUS_ONE` foi superada pela API
a838bd33 e permanece apenas no histórico.

A fotografia histórica de capacidade registrou na VPS 8.168.931.328 bytes e
8.778.841 inodes livres, com 91% de ocupação. No builder, registrou
198.923.218.944 bytes e 28.009.941 inodes livres; o cache npm compartilhado
ocupava 4.378.787.840 bytes. Esses valores não são reservas atuais.

A guarda de campanhas está aberta na geração 47, com zero tarefas e `fault=null`.
O grafo vigente é `b41713ac…d156`, o estado operacional `e239d8dc…20a` e o
marker `50039ed6…ecad`. O registro verificável é
[CAMPAIGN_MULTIBATCH_ELIGIBILITY_A838BD33_2026-11-11_DEPLOYED_RETENTION_INCOMPLETE.json](releases/CAMPAIGN_MULTIBATCH_ELIGIBILITY_A838BD33_2026-11-11_DEPLOYED_RETENTION_INCOMPLETE.json).

A auditoria de transição E0 encerrou a árvore histórica órfã com um único
`SIGTERM` dirigido à busca; `sort` e shell saíram naturalmente. Seleções, três
processos produtivos, dump, health, guarda e locks foram preservados. Registro:
[CONVERTA_E0_HISTORICAL_AUDIT_PROCESS_TERMINATION_2026-11-12.json](releases/CONVERTA_E0_HISTORICAL_AUDIT_PROCESS_TERMINATION_2026-11-12.json).

`nextBuildBlocked=true` no registro ativo é um gate de coordenação da geração
externa e dos escopos equivalentes, não um flag global do runtime. Uma geração
independente continua condicionada à admissão canônica, lifecycle novo,
reservation root própria e capacidade suficiente; as dívidas v1/v2 permanecem
preservadas e não podem ser apagadas ou ignoradas.

## Histórico — resultado por destinatário b8d284b6 concluído

O Codex local reportou em 08/11/2026 o fechamento `DEPLOYED_SANITIZED` de
`immutable-b8d284b6-vps-20261108T132846Z`, target
`b8d284b6b2e269e6d284dfaaadda0e79a4685572`. API e frontend estão saudáveis,
com BUILD_ID `zguwjBfQne4CTh6dLIlfq` no frontend. O worker
`e2e7f17a` foi preservado e `36b94c6d` é o retorno autenticado dos dois
componentes. O dump do único `pm2 save` tem SHA-256 `2fca8bcc84f897cc1f3df37996f55d92a661ddb3279009090babba6395e2d695`.

A reconciliação anterior ao preflight retirou somente o papel histórico de
`785bde80` da lista de rollbacks, preservando sua release e o overlay privado.
Após o aceite técnico, a finalização confirmou a ausência dos três derivados
selados e removeu o lock de deploy pelo procedimento canônico. A alocação
selada era 2.010.021.888 bytes, e a variação líquida observada foi de
2.001.498.112 bytes. O saldo final foi de 9.507.028.992 bytes e 8.813.126 inodes.
As custódias de controle ficaram fora da retirada 3/3.

A guarda estava fechada na geração 45 na fotografia do deploy. A operação
normal foi restabelecida posteriormente na geração 47, com zero tarefas e
ledger sem falha. O plano histórico `afaf9831…` foi aplicado e a tarefa foi
arquivada. Consulte o [fechamento da nov.03](CAMPAIGN_OPERATIONS_READINESS.md#campanha-teste-nov03--resultado-de-submissão-desconhecido).
Os hashes e a origem das evidências do deploy constam no
[registro terminal](releases/CAMPAIGN_RECIPIENT_RESULT_B8D284B6_2026-11-08_DEPLOYED_SANITIZED.json).

## Histórico — continuidade de campanhas 36b94c6d concluída

Fonte: execução canônica e recaptura somente leitura do Codex local em
07–08/11/2026.

A release API+frontend `immutable-36b94c6d-vps-20261107T165118Z`, target
`36b94c6da7a1f3e07d4a123d0629b35bea48b014`, está `DEPLOYED_SANITIZED`.
API e frontend apontam para a release, health local/público passou, e o worker
`e2e7f17a` foi preservado sem restart. A release anterior `17cc77a8` permanece
como retorno autenticado de API e frontend.
Os caminhos estáveis são `/opt/re7online/current/api` e
`/opt/re7online/current/frontend`; o frontend permanece `fork_mode`, BUILD_ID
`jftfT1w1Kx9ULQ1MRA5eL`.

A continuação autenticada da finalização executou um único `pm2 save`, validou o
dump `9101b1c995f07ebb4032a362812d601cee453e5884f513222b4efcf8a2ada398`,
criou o marker, retirou 3/3 derivados e encerrou o lock canônico. O journal
terminal é `12d8db1f…5562b`, o receipt de retenção é `ea418a0f…b3fd` e o
journal `ATTEMPT → RESULT → VERIFIED` é `9e5e2449…2768`. Registro:
[CAMPAIGN_UNCERTAIN_CONTINUATION_36B94C6D_2026-11-08_DEPLOYED_SANITIZED.json](releases/CAMPAIGN_UNCERTAIN_CONTINUATION_36B94C6D_2026-11-08_DEPLOYED_SANITIZED.json).

Não repetir build, instalação, ativação, save ou retenção dessa geração. O saldo
terminal medido foi 10.834.006.016 bytes e 8.847.872 inodes. A intenção selada
registrava 2.009.645.056 bytes alocados nos três derivados; o receipt não mede
bytes, mas comprova 3/3 e a ausência dos caminhos. A variação de `df` entre os
checkpoints pré e pós-finalização foi 2.017.529.856 bytes. São fontes e métricas
distintas, não um ledger aritmético, e o saldo não é capacidade reservada. O
índice autenticado contém 34.381 entradas:
30.953 arquivos, 3.387 diretórios e 41 symlinks.

A fotografia terminal confirmou API e frontend físicos em `36b94c6d`, worker
`e2e7f17a`, retorno `17cc77a8`, health local `ok=true/db=ok`, health público
HTTP 200 e lock canônico ausente.

### Custódia de controle sucessora — SANITIZED

A custódia `36b-runtime-cache-finalize-control-c7896c3d-v1` encerrou em
`SANITIZED / CLOSURE_RECORDED` pelo consumidor integrado no merge
`def461d550ff7d43115ed87ba2cd8153470e603e`. O lifecycle original
`557bea22…3000`, o receipt de materialização `3ec9ce42…9082` e o contrato
`e90ee680…0f66` permanecem preservados; o lifecycle terminal é
`4cc1bdbd…304b`.

O request schema 2 `400fd075…fdd0` vinculou exclusivamente as duas cópias
privadas às autoridades rastreadas no commit `c7896c3d…acdc`. Os receipts
individuais são `79059ea7…f1b3` para o driver e `b4b48ced…8a01` para o wrapper;
o receipt da operação é `0a0966ba…8aa` e o receipt terminal
`6a247a42…2b94` registra `TERMINAL_SUCCESS`. As autoridades preservadas mantêm
os hashes `28eeb2f3…2f98` e `c87300a0…e930`, em arquivos privados `0600`.

O worktree `/opt/re7online/deploy-control/c7896c3dd0a3` está ausente do disco e
do registro Git. Entre as leituras imediatamente anterior e posterior ao consumo,
o saldo passou de 10.713.362.432 para 10.791.366.656 bytes e os inodes livres de
8.847.843 para 8.851.504: variações observadas de 78.004.224 bytes e 3.661
inodes. A alocação original de 77.492.224 bytes e a leitura posterior do worktree
de 77.647.872 bytes continuam métricas históricas distintas, não um ledger
aritmético. O fechamento da custódia é separado e posterior à retenção 3/3 da
release; nenhum efeito da release foi repetido.

### Validação funcional posterior — criação integral e incidente de execução

No tenant Demo, a campanha `5d1e71b1-d2a4-497a-9c2d-25761d94416c`
(`Campanha teste nov.02`) foi criada com 963 destinatários persistidos. Isso valida
a correção de criação integral desta release: não houve o corte anterior em 25.

A execução posterior processou somente as três primeiras posições. Depois do
cancelamento, o plano pós-cancelamento
`0ba2823978c148ad6d144a7cc311cd00858a8660a36734b4edbf28431bac933a`
foi aplicado uma única vez, o receipt
`272cb403-94cd-42ef-9187-e31e09d73246` foi verificado e a tarefa vinculada ao hash
`ffbfc9afc11515d45ff7bba6453dbde822bd084b67688e0193612edc9a898040`
foi arquivada. A campanha permaneceu `cancelled`, com `sentCount=2`, sem reenvio;
o plano anterior `bddc415429edd96e5e20333de12fddc3fd765866b61222d5bf3da1bb53837fde`
é histórico e não consumível após a mudança de estado.

### Continuidade posterior — campanha teste nov.03

Em 08/11/2026, o Codex local relatou uma aplicação de `afaf9831…`, receipt
verificado e uma execução de `ack-task`. A guarda passou de fechada na geração
45 para fechada e sem tarefas na geração 46. Após inventário global somente
leitura, uma abertura por CAS restabeleceu a operação normal na geração 47.

O scheduler encerrou o único job reclamável como `cancelled` pelo motivo
`campaign_status_cancelled`, sem lease remanescente ou chamada adicional à Meta.
A campanha permaneceu `cancelled`, com `sentCount=587`. Permaneceram 588
intenções, 587 aceites e 587 outbounds. O ordinal 588 segue com resultado
`unknown`, sem retry, e as 374 posições posteriores seguem fora da execução.
As evidências constam no [registro operacional](CAMPAIGN_OPERATIONS_READINESS.md#campanha-teste-nov03--resultado-de-submissão-desconhecido) e no
[estado estruturado](CURRENT_STATE.json).

## Continuidade de 30/10/2026 — recuperação concluída; Tendência inerte

Fonte: relato do owner/Codex local, sem nova inspeção da VPS pelo editor. O lote
mínimo concluiu 3/3 e não deve ser repetido; recibos e saldo histórico estão no
[lifecycle](DEPLOY_ARTIFACT_LIFECYCLE.md#recuperação-mínima-de-30102026--completed).
A sanitização global do acervo ainda não terminou.

A release Tendência `immutable-059ea95a-vps-20261030T122714Z` teve build único e
instalação inerte verificada. A retenção prepare negou por fingerprint PM2 ausente;
não houve preflight/ativação. Reutilizar o pacote e a release, renovar somente a
fotografia operacional e validar o contrato do consumidor. Identidades, hashes e
retomada estão na [frente Tendência](backlog/TENDENCIA_HANDOFF_PERSISTENCE_P00_2026-10-30.md).
Naquela fotografia histórica, a produção relatada era API 754281d3 / frontend
aa9527cc / worker e2e7. Ela não descreve a seleção vigente.

A revisão de prevenção e a lacuna da admissão estão no
[plano de convergência P00-D](backlog/DEPLOY_PREPARATION_PREFLIGHT_CONVERGENCE_2026-10-29.md).
As regras de retomada estão no runbook existente; não há segundo procedimento
executável criado por esta atualização.

## Control plane de recuperação de capacidade

O repositório contém `scripts/capacity-recovery.py`, com fases separadas de
auditoria, preparação e execução autorizada. O escopo cobre o cache literal
`/home/deploy/.npm/_cacache`, runtimes derivados autenticados sob `build-output` e
classes fechadas de archives individuais de preparação. A execução relatada de
30/10 e os lotes `automation`/`hybrid-b9` são terminais; suas retiradas não devem
ser repetidas.
O `execute` recaptura referências operacionais ao vivo somente depois dos locks;
o cache exige allowlist canônica de grupo e modo próprio não gravável por
grupo/outros.
O inventário transacional reconhece os formatos canônicos fixed-current e
frontend-only, preserva como não terminais os layouts legados com referências e
nega qualquer diretório sem classificação fechada.
Consulte [CAPACITY_RECOVERY_POLICY.md](CAPACITY_RECOVERY_POLICY.md).

A fase `audit` produtiva do perfil fechado `ef7db111-deploy-control` também está
encerrada. O plano `d9aadc3614bd1ef592f55db4ad113b677d83fe3a472d8bb88bb271703b7a3d31`
terminou DENY, exit 2, com zero efeitos: duas árvores somaram 602.820.608 bytes
qualificados e duas negaram identidade interna porque continham arquivos
graváveis pelo grupo. A enumeração dirigida registrou quatro folhas Prisma em
`0775` e 1.119 folhas `.next` em `0664`, sem outro tipo de incompatibilidade.
Custódia, plano e diagnóstico são terminais; não repetir audit, não normalizar
permissões e não tratar os dois candidatos qualificados como autorização. Detalhes
e hashes estão na [política](CAPACITY_RECOVERY_POLICY.md#audit-produtivo-ef7-terminal--01112026).

A tentativa de 01/11 do lote fechado de três archives terminou por sinal antes de
plano ou efeito. A correção de cardinalidade foi integrada pelo merge
`b66fc5fd0178b4dcd87e5aa4618d3a955efaa204`; não foi executada em produção.
O ensaio complementar com subprocesso real comprovou que `SIGTERM` é registrado
pelo supervisor, mas pode deixar o registro SQLite privado no pai da telemetria;
esse resíduo é limitado e deve ser preservado/classificado por caminho literal,
não presumido como limpo pelo contexto Python.
O escopo 3/3, a telemetria preservada e a proibição de repetição estão no
[plano P00 de sanitização](backlog/PROJECT_SANITATION_AND_RETENTION_P00_2026-10-30.md).

A tentativa posterior sob o merge de control plane
`c0146133f5c2e03cce8623876c61cfe320de0c5b`, custódia
`p00-capacity-three-archives-c0146133-v1`, também é terminal e irrepetível.
O supervisor autenticou o cgroup de 256 MiB e encerrou em
`AUDIT_MEMORY_MAX`: `scopeMemoryPeakBytes=268435456`, `exitCode=-9`, escopo
vazio/encerrado e nenhum plano ou efeito. O primeiro archive concluiu 7.056
membros; o segundo chegou a `before_authority_compare`, sem progresso de membro
persistido, e o terceiro não iniciou. `memory.stat`, consumo individual dos PIDs
do escopo e progresso interno no intervalo final não foram coletados, portanto a
composição do OOM produtivo não é declarada. Request, terminal e telemetrias
permanecem na custódia; produção, dump, guarda e locks ficaram preservados.

O ensaio local dirigido mostrou a lacuna do orçamento, sem atribuir retroativamente
a causa produtiva: 180 MiB físicos aconselhados como frios, sem residência inicial
medida, autenticados pelo mesmo percurso, levaram
o cgroup exatamente a 256 MiB com aproximadamente 249 MiB em `file`, enquanto o
RSS observado permaneceu perto de 31 MiB; o kernel local conseguiu reclaim e o
ensaio passou. Payload esparso de 200 MiB e 3.000 arquivos/192 MiB descompactados
também passaram com picos do cgroup de aproximadamente 33/28 MiB. Assim, cardinalidade,
payload lógico e RSS isolados não explicam o evento; nova operação exige orçamento
com residência inicial e recuperação medidas, além de regressão de `memory.stat`, não replay do
request `2b1d438d...`.

A entrega local complementar preserva essa negativa e acrescenta observabilidade
limitada no supervisor/executor. O perfil sintético 3/3 reutilizou
458.973.184 bytes apenas como escala física declarada do lote — não como volume
descompactado produtivo — e seus archives somaram 459.113.917 bytes lógicos. A
qualificação única reutilizou a fixture e capturou sua residência imediatamente
antes do lançamento: zero de 224.144 páginas residentes, sem lacunas e sem
hashing/leitura intermediária. O autenticador 3/3 concluiu em 4,146 s no teto de
512 MiB: `oom/oom_kill/high=0`, `max=1508`, `file=515.809.280`,
`anon=19.091.456`, `kernel=1.880.064`, dirty/writeback/shmem zero e RSS somado
30.838.784 bytes. As alocações anônimas e o RSS permaneceram estáveis enquanto
`file` dominou a pressão. O cgroup desapareceu após o término, sem amostra direta
de decaimento posterior.

Não há fundamento para a fórmula pico + 128 MiB: 128 MiB era orçamento de disco
da custódia. A conclusão vigente é
`SYNTHETIC_PROFILE_512_MIB_QUALIFIED / VPS_OPERATIONAL_BUDGET_NOT_APPROVED`.
O perfil sintético frio foi qualificado; ele não prova o volume descompactado
produtivo nem explica a composição do OOM anterior. Código, regressões e essa
qualificação são somente entrega local/em revisão; nenhum novo `audit`, `prepare`
ou `execute` foi executado na VPS. Resultado, terminal, telemetria do supervisor
e plano: `1601d3ea7a357046bb3b38f24f2ea765e5f7fd33cdff3771e65bde9956e6d337`,
`2a2a4d2e20080d2de1d2a6050f636fa0d5cdff96bca2be820c4b84805f1390f0`,
`cf0357ff48713f39372f1c3616edb2c2e92b9a01a281776411f844a78e494548` e
`cc496bdb21ca7aa808fc2ed2ef875dc6eae249c26964a0583f6374c04ef3f2a5`.

A auditoria única seguinte, já terminal e irrepetível, usou o merge
`3950b67c01c10f9a3db84a06f51d45b023d9e527`, custódia
`p00-capacity-three-archives-3950b67c-v1` e request
`1d0ad4d9dae5e21bb65ea2c7150b3ddc36570e804a9c07cb83022676aa92d762`.
O scope de 512 MiB terminou em `AUDIT_MEMORY_MAX`, com pico
`536870912`, `oom=1`, `oom_kill=2`, sinal 9, encerramento confirmado, plano
ausente e zero efeitos. Terminal `9cca7e1bc6f8176f2c97e1bff941e887a4483bc997db6983c9b0b8b7ff3f3034`;
telemetrias `3240fb4dc6cdc141269e23cb0d9d568926354c7606a4977ac0d684165db22064`
e `ab4f7caa183003c9ec9148f8b3b36e6e4053e93aacc4f87af50c78663c2035f1`.
Produção, PM2, dump, guarda e locks permaneceram iguais.

O código integrado tinha um loop reproduzível para membro tar normalizado `.`:
`_authority_leaf()` subia de `root.parent` até `/` e continuava quando
`parent == current`. A correção local mínima trata `.`, `./.` e `./` como o
diretório raiz autenticado, sem subir, prova confinamento de descendentes e
mantém tipos não diretório, escapes, raiz `/`, material protegido e duplicatas
normalizadas em negativa. A reprodução anterior expirou no limite local de cinco
segundos; a regressão corrigida termina, preserva autoridade e produz digest
determinístico. Os registros históricos do 9f4 não contêm a linha de listagem ou
o comando de criação que provariam o membro `.`, portanto a causa produtiva
permanece hipótese e não conclusão.

A correção foi integrada pelo merge
`916f8d6b4e8696c821c40eec910dbca39449a319`, com árvore
`38fd61326d494a1d312a723653bfaee10d92a12d` idêntica ao HEAD testado
`e75c48280c1e56bd96e497e59acc21107a45bf31` e CI `41343829157` 4/4 PASS.
A auditoria única posterior, custódia
`p00-capacity-three-archives-916f8d6b-v1` e request
`113abf0a6f770d6353abfc1fb7479134e599b329f572d0fdd409fe3819f73c15`,
terminou antes da classificação dos candidatos com
`FILE_SHA256:operational-state.schema2.private.json`. O arquivo materializado
teve SHA-256 `fd2c68d8d0889cc55799695f55225495b4c6cf2136f3a151b93fd0e731ed0d96`,
mas o request conservou o SHA anterior `6641d581af300cd81f13ba3febffef377e4f78feb40ede7d82d886994953ea6c`.
Logo, esta foi uma negativa de binding da entrada operacional, não resultado de
nenhum dos três candidates.

O scope terminou confirmado, exit code 2, sem OOM, timeout, plano, `prepare`,
`execute` ou efeito. Terminal
`4ab144e806a8ea8ec43d013f40a6479c9d95bd557917ce51493697b3d944bdec`,
telemetrias do executor e supervisor
`7235a80d617eaa1aa25df8828798a26c2ddb657083fc3bd2a71ea9dd75ed24b5`
e `d41fde756979d9b340243d39bef0439a263b18613575fa1bc4be6abffc86596e`;
índice privado
`d2902c27a570e4a9e7d69e3278eb4ad2b3180b1a576b6fc2930a7b0a8130ce6f`.
PM2 antes/depois permaneceu byte-idêntico em
`99a4cae95105dde9391e3be83bd5cdc2f5d771a03cd972e84e37a02efcf8c308`;
current, dump, health local/público, guarda e locks permaneceram iguais. Os três
archives e as três autoridades seguem presentes. A custódia e o request são
terminais e não podem ser reutilizados.

A montagem corrigida foi consumida uma única vez na custódia
`p00-capacity-three-archives-916f8d6b-v2`. A fotografia final
`7c719d20…` foi autenticada antes da geração do request
`4cfaab66…`; a conferência integral dos bindings ficou selada em
`d53ca8c…`. O audit terminou `P00_CAPACITY_RECOVERY_AUDIT_PASS`, exit 0,
3/3 qualificados, `458.973.184` bytes/3 inodes, plano `502cc4b7…`, sem efeitos.
O cgroup atingiu 512 MiB sob reclaim, mas registrou zero OOM/kill; RSS pico do
filho 57.942.016 bytes e duração 165,185 s. A comparação posterior
`e5327224…` comprova PM2, current, dump, health, guarda e locks preservados; os
três candidatos continuam presentes. Índice `5b2635c2…`. `prepare`, `execute` e
exclusão não foram executados nem autorizados por este resultado.

O plano PASS `502cc4b7…` foi reutilizado byte-exatamente no `prepare` contido;
outro `audit` ou `prepare` é proibido. Intenção, comandos e manifesto resultantes
estão selados na custódia operacional e não são regenerados nem reescritos por
esta revisão. Nenhum `execute` produtivo foi executado ou autorizado por este
registro.

A extensão local subsequente, também somente para revisão, aplica a mesma
contenção de 512 MiB agregados, swap zero e prazo monotônico ao `execute`. A
intenção, autorização, comandos, locks e executor não são reescritos. O
supervisor autentica o journal/receipt produzidos pelo executor depois do
encerramento: três efeitos e receipt íntegro resultam em reconciliação completa;
drift antes do primeiro `ATTEMPT` comprova zero efeitos; interrupção após um
efeito resulta em `RECOVERY_PENDING`, sem replay nem receipt fabricado. Os testes
usam somente caminhos sintéticos e preservam um sentinela externo ao scope. Isso
não constitui autorização ou execução produtiva.

O `execute` autorizado posteriormente foi consumido uma única vez na custódia
`p00-capacity-three-archives-4e85ff75-execute-v1`. A contenção passou com 512
MiB, swap zero e encerramento confirmado, mas a recaptura sob locks negou antes
do primeiro efeito com
`EXECUTE_RECAPTURE_DENY:DISPOSITION_MANIFEST_FIXED_BINDING`. Receipt
`0e9631f8668abca9ce4f0be5278f66b33170b23768ba26efd2cd3bb9380b75ea`,
journal `9a2762bc291ed2230c9c324296623a72e7839b1052f03679f9b67eabed2c4cf4`
e terminal `63da187595ce756a77dd6dcc1b1062476c7b4cc956191287ada0def821a4df2a`
comprovam `FAILED_RECONCILED`, zero `ATTEMPT`, zero `VERIFIED` e zero bytes
recuperados. Os três archives permanecem presentes; saúde local continuou
`ok=true`, `db=ok`; capacidade observada após o encerramento foi
`8.388.939.776` bytes e `8.727.643` inodes disponíveis. A autorização foi
consumida e a operação é terminal: não repetir `audit`, `prepare` ou `execute`.
Não houve fechamento bem-sucedido que autorizasse avançar ao inventário ou a
outra retirada nesta janela.

O diagnóstico posterior separou caminho de conteúdo. Plano e intenção preservam
o mesmo manifesto em
`p00-capacity-three-archives-916f8d6b-v2/control/config/capacity-recovery/closed-preparation-manifest-disposition.v1.json`,
SHA-256 `b2b5bff4adeec32f12e9f32e0487a75f85fa334a3273931c88b62338b6d9f78d`.
O `prepare` consumado usou o executor físico desse mesmo control root. Já o
`execute` usou bytes idênticos do executor, SHA-256 `fa323125…`, relocados para
`p00-capacity-three-archives-4e85ff75-execute-v1/control/scripts`; seu `ROOT`
passou a ser o novo `control` e o caminho calculado do manifesto passou a apontar
para a custódia de execute, onde o arquivo não existia. Portanto a divergência
comprovada é de caminho; não houve divergência do SHA selado. A mesma falha já
havia sido antecipada pela materialização `prepare-v1`: copiar executor e
manifesto para um novo `ROOT` conservou os bytes, mas não o caminho absoluto
selado no plano. `prepare-v2` evitou-a usando o control root original; a
materialização de execute repetiu o padrão inválido.

A correção mínima em revisão mantém o audit preso ao manifesto fixo do próprio
control root. Somente `prepare`/`execute` podem reabrir o caminho e SHA
byte-exatos já autenticados na observação do plano, exigindo ainda o SHA
compilado, o mesmo sufixo canônico e confinamento à raiz de preparações. Plano,
intenção, manifesto, autorização e receipt históricos não são editados nem
reutilizados. Regressão sintética percorre roots físicos distintos de audit,
prepare e execute; drift de caminho, SHA ou confinamento continua `DENY`.

O PR #306 foi integrado no merge
`04a9650da1f827e93262873b8813aa50f9dde4b7`; o HEAD testado
`42e4dee8321e970af22e1a38f0105258c3e9c756` e o merge possuem a mesma árvore
`f22c60bacd76c0372faceff4b6ff88f66422e5b6`. A operação sucessora preservou o
plano PASS `502cc4b7…` e a tentativa anterior como terminal, selou intenção
`b3b1e7f745b6f32f0d8233ac585a69fe5be0fc57ac4964a0f4f8c6cd6e872ec0`,
comandos `725ecbdc…` e autorização `2330c848…`, e executou uma única vez na
custódia `p00-capacity-three-archives-04a9650d-prepare-successor-v1`.

O fechamento é `COMPLETED_RECONCILED`: 3 `ATTEMPT`, 3 `RESULT` e 3 `VERIFIED`,
sem `DENY`, com os três archives ausentes e as três autoridades preservadas.
Receipt `6662af796b38018af5285f552fc80090ed4fdfd29f27143bad8fdb255cbc0646`,
journal `b13da490e5dc1452ad1901cb3e84f4e2fa35514f2f2742f6b96d8201221f8744`
e terminal `2445581590eae2ad59fe09ea4c8ac055c500d8d749d4b117022d8e80a69e2ec8`
registram ganho físico de `458.964.992` bytes. O receipt mediu
`8.846.487.552` bytes disponíveis; depois de persistidas todas as evidências, a
observação final foi `8.846.467.072` bytes e `8.727.609` inodes disponíveis.
PM2, dump, grafo, API, frontend, worker, health e locks permaneceram
inalterados. Esse lote é terminal e irrepetível; nenhuma retirada adicional foi
autorizada.

A extensão mínima seguinte está implementada e ensaiada somente em checkout
isolado: `audit` roda em escopo transitório cgroup v2 do `systemd --user`, com
memória agregada, swap zero e prazo monotônico; impossibilidade de aplicar ou
autenticar a contenção nega antes do executor. Casos locais normal, OOM real,
timeout com descendente resistente, cadeia Python/Node/helper e sentinela externo
passaram. `prepare`/`execute` não mudaram. Os 256 MiB do ensaio não são orçamento
produtivo, e nenhuma nova tentativa produtiva está autorizada por esse resultado.
O fechamento revisado autentica `telemetry_started` antes de afirmar execução,
limita toda espera e publica `RECOVERY_PENDING` se não confirmar escopo vazio e
launcher encerrado. O ensaio afetado confirmou timeout com descendente resistente
e sentinela externo preservado; isso continua sem autorizar operação produtiva.

Esta seção preserva uma entrada histórica de continuidade. A topologia operacional
está no [modelo de implantação](DEPLOYMENT_OPERATING_MODEL.md), e o fechamento
ativo está no [registro 17cc77a8](releases/CAMPAIGN_RECIPIENT_CONTINUITY_17CC77A8_2026-11-05_DEPLOYED_SANITIZED.json).
O [registro aa9527](releases/CONSENT_VISIBILITY_FRONTEND_AA9527_2026-10-29_DEPLOYED_SANITIZED.json)
permanece histórico; não substitui o estado vigente.

## Fechamento frontend aa9527 — 29/10/2026

Fonte: relatório operacional e aceite visual encaminhados pelo owner; o editor
documental não realizou inspeção independente da VPS.

A release frontend `immutable-aa9527cc-vps-20261029T222733Z`, target
`aa9527cc39ae24efcd8c2bb6e653a8e04655009b`, BUILD_ID
`lHKJnVlp6Onz0FpycKR_Z`, terminou `DEPLOYED_SANITIZED`. O owner validou na
interface a pergunta e as respostas positiva e negativa de consentimento no filtro
Automação, sem regressão nos demais filtros. API `754281d3` e worker `e2e7`
permaneceram preservados.

A finalização executou exatamente um `pm2 save`, sem restart, e validou o dump
`c7ace2d4d8c8d7edf7ab39e6195bbb9f2318720c6e1e0c08f7f52a149b9f141b`.
Marker: `79e761dbfa404f8a932661550aba7d2a4ab3f1e08815dbefdc3018a3a059634c`;
estado transacional: `9c86b6ebfa6308ee4ea00ef3bbc412c70b60513239cf7dc2cc3a02fc79cb2989`;
recibo final: `c80e37abc9448ed1edf78eec40f420cb1ac595c0ee470964bed84fe139e74a23`.
A retenção concluiu 3/3, sem retry, e deixou zero derivados; recibo
`5693ae8ba680e7ac411a8eb8647916d641d77870bd95e96a8ba4b064df7a64ba`.
Guarda aberta na geração 41, tarefas zero e sem fault; health local/público
`ok=true`, `db=ok`.

## Correção P00 de configuração WhatsApp Meta — API implantada

O incidente observado após troca de release não foi falha de resolução do tenant:
PostgreSQL resolveu e persistiu o inbound, mas o gate reativo ainda dependia da
presença de `<api-runtime>/.data/tenants.json`. A API 0fdec implantou a autoridade
DB-first tenant-scoped depois dos backfills e gates selecionados de Tendência,
Justa e CRA. O fechamento está concluído e não deve ser reaberto. Contrato detalhado em
[WhatsApp Meta tenant runtime DB-first](WHATSAPP_META_TENANT_RUNTIME.md).

O produtor versionado substituiu o piso estático por admissão derivada
do contrato, preservando todos os custos, 4 GiB de reserva e margem igual ao
envelope de evidência de falha. Overrides P00 históricos continuam evidência, mas
não dispensam esse gate. A geração `immutable-911a9708-vps-20261102T221325Z`
usou essa política no build produtivo concluído e verificado; a amostragem registra
o menor saldo observado, sem alegar captura de todo pico temporário.

## Campanha integral — 911a9708 DEPLOYED_SANITIZED

O merge `911a970838233ae92e00a45ef371f619511d8602` contém a correção API/frontend
do corte em 25 destinatários. A geração
`immutable-911a9708-vps-20261102T221325Z` concluiu build único, instalação
inerte, ativação API+frontend e retenção 3/3 em `DEPLOYED_SANITIZED`. O worker
`immutable-e2e7f17a-20261022T005110Z` foi preservado, houve exatamente um
`pm2 save` e os três derivados foram verificados ausentes. Pacote, release
instalada e retornos permanecem preservados. Build, instalação, ativação e
retenção são terminais e não podem ser repetidos.

O fechamento recuperou fisicamente 2.008.760.320 bytes: o saldo passou de
7.397.990.400 para 9.406.750.720 bytes, com 8.757.707 inodes disponíveis no
checkpoint terminal. Receipt `96ddd2f657bd7ea78841d4f81e696c51fa5ea34dcb7e2e702d3e2100704c90fc`,
journal de comandos `925e40c84db1cad6f2987ccc12240051acc8119bac27900399140551e451a1a0`
e journal transacional `ed3f9576550d535121c23e581675daa2849fc2ad68671ec05e8b1460ef6e7946`.
O [registro verificável](releases/CAMPAIGN_AUDIENCE_INTEGRAL_911A9708_2026-11-02_DEPLOYED_SANITIZED.json)
contém os demais bindings.

A correção vale para novas criações de rascunho. `Campanha teste nov.01`
continua preservada com os 25 destinatários originalmente persistidos; reparo,
envio e agendamento permanecem pendentes e não foram efeitos do deploy. Esta
janela comprovou o lifecycle preventivo do produtor de releases. A adoção do
adapter de `preparations` não ocorreu e continua uma frente separada.

### Continuidade local — confirmação de criação e páginas de destinatários

Uma leitura produtiva posterior, exclusivamente read-only, confirmou que a
tentativa com resposta perdida não criou campanha/seed adicional no tenant Demo.
Isso não prova qual camada encerrou a resposta: não houve erro correlato nos logs
PM2 disponíveis e o access log do proxy permaneceu fora da permissão operacional.
O código implantado, porém, ainda combinava timeout comum de 10 s com duas
resoluções integrais e consultas de elegibilidade por contato.

Em checkout isolado está em validação uma correção que reaproveita o read model
em lote e a disciplina de páginas do CRM: tentativa pendente preserva em sessão,
sob chave tenant/usuário, payload e
request id, trata perda de transporte/502/504 como resultado incerto e é
reconciliada antes de nova prévia; o binding transacional cobre todo o conteúdo
aceito. Busca server-side percorre o conjunto inteiro e `Carregar mais` acumula
páginas sem duplicação na prévia e no detalhe. A campanha histórica de 25
destinatários permanece inalterada. Estado: `LOCAL / NOT MERGED / NOT DEPLOYED`;
não autoriza reparo, envio ou agendamento.

## Histórico superado — API 0fdec / frontend b96

Fonte: relatório do Codex local encaminhado pelo owner, com hashes das evidências
privadas; o editor documental não realizou nova inspeção independente da VPS.

Na observação histórica, a API estava na release `immutable-0fdec8b0-vps-20261028T224726Z`; o frontend estava
na `immutable-b96eb779-vps-20261028T025159Z`, target
`b96eb779f4ce091a79cf67e97bcd25be255e1af3`, BUILD_ID
`jRFzvE9WaHEtDCwGbV-EH`. A identidade de processo da API foi recapturada na
auditoria privada de 29/10; frontend: `873615/33441329`, restart 12. Worker preservado:
`2233/17758`, restart 0, release `immutable-e2e7f17a-20261022T005110Z`.
Health local/público: HTTP 200, `ok=true`, `db=ok`. Guarda aberta na geração
41, tarefas zero e sem fault.

O fechamento API-only 0fdec terminou `DEPLOYED_SANITIZED`, com `saveCount=1` e
retenção 3/3. Dump
`f630586b3f66041114cc7ddfa92c7bf3974440ffaa50964cdbaa58875172942a`, marker
`3ed8c45c84b03ebcc197ae37fa96adbee3ef541d5c2a9d15a046f6a3e09d580e`, journal
`ca7bd35a3ec9b3f247fdfc1bb496221ed5db04656caf301833c5aa5d92321778` e recibo de
retenção `7d69a118303bf75ed7385d7a72769137fe77c721776ea3beb212389845117e4f`.
O overlay `api-runtime/.data` foi preservado como `PRIVATE_DATA_NEVER_RETIRE /
ACTIVE_DEPENDENCY`; os três derivados foram retirados e não há dívida da geração.
Frontend b96 e worker e2e7 foram preservados e os locks terminaram livres.

O fechamento b96 terminou `DEPLOYED_SANITIZED`, com aceite técnico/visual integral,
um `pm2 save` e retenção 3/3. Dump
`67c31a1fbd95178a27be2fb248ab3c039352f3ae16c612a780096b6294d2285f`,
marker `8b11c06a10407d0157c055d32ffb91df9e283154b8a23f346212683bdc4daf92`,
journal `6392fc63f21074964c57dcc9140a1ac7ba47b46f43f987568bc40f99bc33b42a`,
recibo `44ef85e0607fd779f65b7611fb1ab2b5621129000ab0ea565b097e4a034321ee`
e recibo de retenção
`ce071492975ff08fcb1930364d22e94bcb45695ccb21ee5d545e87153f2ad1cf`.
Não houve chamada Meta, restart adicional na finalização ou alteração da guarda.

## Aceite visual de Campanhas/Rascunho — 27/10/2026

Relato manual do owner na interface produtiva da release 708f: todos os itens do
roteiro dirigido passaram. Os campos Nome do rascunho e Modelo aprovado ficaram
alinhados; a prévia substitui as instruções principais, as orientações permanecem
recolhíveis e não houve overflow. Um novo rascunho permaneceu vinculado ao ID
retornado, sem reutilizar visualmente a campanha anterior. As apresentações
“Descartada” e “Cancelada” respeitaram o lifecycle persistido e o alerta de resultado
incerto ficou separado. Nenhum envio ou agendamento integrou este aceite.

Estado: **CAMPAIGN_DRAFT_AND_TERMINAL_PRESENTATION_ACCEPTED**. A correção permanece
aceita e não exige repetição de build, deploy, save, IMAGE ou VIDEO.

## Homologação de agendamento estático — 27/10/2026

Auditoria somente leitura relatada pelo owner para a campanha
`Campanha teste out.36` no tenant Demo: agendamento para 20h35 no horário de
Fortaleza, equivalente a `2026-10-27T23:35:00Z`. A campanha estática terminou
`completed`; iniciou às 20:35:24.413 e encerrou às 20:35:29.085. Houve um job
`campaign`, `attempt=1`, dois outbounds e exatamente dois destinatários distintos,
finais 9614 e 7784. Cada destinatário teve uma submissão e um provider message id;
os dois resultados terminaram `read`, com CRM, conversa e
`campaign.recipient.contact_bootstrap_ready` confirmados. Zero retry, duplicidade,
incerteza, lease, job reclamável ou pendência de persistência. Guarda aberta na
geração 41, tarefas zero e sem fault; health local/público após redirecionamento:
ok=true/db=ok.

A API manteve o contrato por fase: em `scheduled`, audiência ainda pendente em
`draftReview.recipients`; em `completed`, os destinatários processados migram para
`messagesMetaStatus`. A interface 708f mostrava nominalmente apenas
`draftReview.recipients` no bloco exclusivo de rascunho, criando uma lacuna visual
sem perda de dados. O primeiro candidato manteve a audiência visível também após
a conclusão, mas o owner rejeitou essa duplicação durante o aceite: campanhas já
processadas possuem a fonte “Situação real por mensagem”. A correção revisada mostra
o resumo somente em rascunho/agendada; depois do processamento, permanece apenas a
situação real por mensagem. Nome/modelo/datas continuam no topo, o texto explicativo
da fila do tenant foi removido e status cru em inglês permanece proibido. Estado:
**DEPLOYED_VISUALLY_ACCEPTED_B96**. Rascunhos e agendadas exibem o resumo; concluídas
mantêm somente “Situação real por mensagem”. A prova de agendamento não precisa ser
repetida.

Evidências privadas: 24 arquivos; índice SHA-256
`0b0079d064e343ba8727f11113aba600e1398896877d671e07a657446f8a39a8`.
O coletor terminou com código 134 somente no teardown posterior à serialização, sem
nova consulta; o snapshot foi produzido em transação READ ONLY / REPEATABLE READ e
permanece válido no escopo registrado. Não repetir envio para obter a mesma prova.

## Continuidade canônica

A rota fixed-current versionada aceita `api` ou `api,frontend`: o pacote segue
completo, mas impacto backend-only promove/reinicia somente API e prova frontend/worker
preservados. O fluxo completo mantém promoção API→frontend, aceite, um save e retirada
da mesma geração. O preflight exige modos privados corretos, pai do receipt
físico `0700` e evidência integral; o dump PM2 6.0.14 aceita suas representações
autenticadas no topo ou em `pm2_env`. Não repetir a ativação, o save nem a retirada
b96. A release 708f permanece dependência de API e retorno do frontend; `a959` e
`f160` são referências históricas, não estado ativo.

## Homologação manual posterior — 26/10/2026

Fonte: relatório do Codex local encaminhado pelo owner, sem nova inspeção da VPS
pelo editor. Uma campanha de vídeo no Demo para um destinatário controlado: um
upload, um job, uma submissão e uma aceitação Meta; campanha/job completed,
tentativa 1. CRM vinculado, webhook sent seguido de read, sem falha, pendência,
reconciliação ou retry. Telefone e IDs privados não são publicados.

Ao final: guarda fechada na geração 40, tarefas zero, drained=true, sem ledger fault,
zero jobs ativos/vencidos reclamáveis e resultados pendentes. Health local/público
ok=true/db=ok. Mídia e campanha preservadas. O hash anterior do ledger não identifica
este estado posterior; o novo hash do ledger não foi fornecido.

Índice privado da janela:
`d0e8cb9eee4977bdb2225413db5b738232788ffa450300c0f52e803bc2c3466f`.
Estado histórico: **SEND_ACCEPTED_GUARD_CLOSED**. IMAGE e agendamento foram validados
posteriormente; nenhum desses testes precisa ser repetido. A guarda está aberta na
geração 41 para uso normal, sem repetir CAS, vídeo, build, deploy ou save.

## Templates de Utilidade — leitura local

Uma consulta PostgreSQL local e `READ ONLY`, sem chamada Meta ou sincronização,
confirmou no tenant `demo-converta`:

| Template | Header | Estado local | Categoria/idioma | Identidade Meta | Template / solicitação / evento |
| --- | --- | --- | --- | --- | --- |
| `justa_confirmacao_agendamento_imagem_v1` | IMAGE | `pending` | UTILITY / pt_BR | presente | 1 / 1 / 1 |
| `justa_preparo_atendimento_video_v1` | VIDEO | `pending` | UTILITY / pt_BR | presente | 1 / 1 / 1 |

As duas solicitações estão em `submitted_to_meta`; as mídias estão `ready` e
possuem handle, sem que o valor seja publicado. `pending` significa submissão
confirmada e aprovação ainda pendente. Esta leitura não prova aprovação remota.

A homologação anterior de `video_previdencia_teste_20261024_v2` permanece como
submissão aceita com aprovação `PENDING`. A tentativa anterior
`video_previdencia_teste_20261024` permanece `failed`; sua causalidade histórica
continua `NOT_PROVEN`.

## Capacidade e retenção

A retirada sucessora da geração histórica b96 encerrou em `SANITIZED` em
03/11/2026. O consumidor `_canonical_retirement_closure()` autenticou os dois elos
da cadeia, com closure normalizada
`73feb66a4ebecfc27bcf54b17f407d2486afdc9857124d044b7d1a03df4e5154`.
Três efeitos anteriores foram reconhecidos e somente a release
`/opt/re7online/releases/immutable-b96eb779-vps-20261028T025159Z` foi retirada nesta
execução. Receipt `15aa21e258fd2fea42ff6ca49041d581d644b049e55db0864821fe0b038629a6`,
journal `a129f919897d87cdb9b21ba6098e39a09df65940421f4203613301b420afa0b7`
e review terminal `4b1c5a2bc32b22418e2761b35b3b4bce9ca07628a10e9bb4ce74a21f9599c7b4`.
A autorização `b5d0b0037eb23a84828ac9445f285deeea65dd8fc6a1b39ff534992a9104a8c1`
foi consumida e não pode ser reapresentada.

O ganho físico medido foi `988.491.776 bytes`: o saldo passou de
`9.268.555.776` para `10.257.047.552 bytes`, ficando `593.371.136 bytes` acima
do gate de build de `9.663.676.416 bytes`. Isso remove somente o bloqueio de
capacidade observado; não autoriza o pacote da campanha, que ainda exige recaptura
e autorização próprias. Produção 911a, PM2, dump, pacote, manifesto, índice,
contrato e lifecycle b96 foram preservados. O sentinel do lock permaneceu físico,
autenticado e livre em `64769:803457`, `deploy:deploy 0600`, SHA-256
`d7cf1d3c2596891ad8208fd6fdd2c8b4ca2028738a51217bc30dfaec8fe99535`.
O [registro verificável](releases/B96_GENERATION_RETIREMENT_2026-11-03_SANITIZED.json)
torna esse lote terminal e proibido de replay. A cadeia
`d7de / 3630 / ec2 / ef7 / a62 / 5c339` continua aberta e separada.

### Campanha 785bde80 — DEPLOYED_SANITIZED

A geração `immutable-785bde80-vps-20261103T103429Z`, target
`785bde80cb8bacbbf6375337dd169247738ab0f9`, concluiu build único, verificação,
instalação inerte, ativação API+frontend e retenção 3/3. O estado terminal é
`DEPLOYED_SANITIZED`, com um único `pm2 save`, worker `e2e7f17a` preservado e
lock canônico ausente. A closure canônica autenticou intent, receipt, journal e
review; o lote é terminal e irrepetível.

O primeiro `generation-retirement prepare` negou antes de
intenção ou efeito porque a montagem manual da custódia copiou três controles e
omitiu `preparation_artifact_lifecycle.py`, apesar de a dependência já integrar as
listas do admission controller e do materializador. Essa v1 e o stderr
`329742ea8998292d2142e0c3d55c2cbb49588b889e4f716de4b53c261f62735f`
permanecem históricos; a montagem manual é desvio e não pode ser repetida.

A custódia sucessora materializou executor e dependência lado a lado, autenticou
novamente os bytes e concluiu uma única preparação. Intenção
`860d67cb7b8467b1117b9bca64c14dd2cc8a2aec42178cd59df94c2bf433eb0c`,
comandos `c5da1a12868dbd9b2e3ebcc7c1fe727ddf494b773938566238e63637aafd3635`
e review `6d0502d050f97e7fafd28586e13d3bff4ef0aebec1974475664558dfc4d9cc8e`
estão selados. Os três comandos alcançam somente worktree, runtime API e runtime
frontend derivados; release instalada, pacote, retornos e worker permanecem
preservados. Não repetir build, instalação ou `prepare`, e não consumir retenção
fora do `finalize` posterior ao aceite.

O sentinel físico deixado pela retirada b96 continua no inode `64769:803457`,
vinculado à intenção terminal b96. A extensão local em revisão autentica essa
closure pelo validador canônico, mantém o mesmo inode sob `flock`, transfere a
janela ao protocolo fixed-current e restaura os bytes originais no mesmo inode se
a adoção falhar antes de efeitos. Ela ainda não foi instalada nem executada na
VPS. Próximas custódias devem ser produzidas pelo materializador integrado e
reabertas integralmente antes da selagem.

A primeira janela de ativação do pacote v2 chegou a `AWAITING_ACCEPTANCE`, com API e
frontend `785bde80` saudáveis e worker preservado, mas a montagem inline do aceite
corrompeu o literal UTF-8 antes de criar `acceptance.private.txt`. Não houve save,
marker ou retenção; o rollback canônico restaurou API/frontend `911a9708`, terminou
`ROLLED_BACK`, removeu o lock terminal e preservou release instalada, intenção e os
três derivados. Journal `b017180c596ba8849bed747cd30b860c917b98e594f08dd17f9ea990787bc992`;
essa transação é terminal e não pode ser reutilizada. O aceite 911a preservado prova
os 21 bytes UTF-8 e SHA `1427ff7dd23e5a1059295fa400bc9f5d9def1c7d8395ff54a2cb3c47d238de7a`,
mas não preserva seu comando produtor. Nova janela exige pacote sucessor e transporte
autenticado pelo materializador versionado, ensaiado até o leitor real antes da VPS.
Essa exigência foi satisfeita pelo pacote sucessor v3. A janela v3 materializou o
aceite autenticado, finalizou pelo wrapper versionado e consumiu somente os três
derivados selados. Receipt `6de66f2a73b84d43096f4d3d030f68a8f3a4ea9ee41a2585e211556b97c65708`,
journal `27b85250c0b9cb9c11c3c3b114d014a2832d0c0010b159419ab2fbf7e03c2c6f`
e review `a364fe7221625d034be3ad7d9c3c44acbd3a8432e5cda2cbdd53a6e3482d2140`
preservam o fechamento. A tentativa v2 continua `ROLLED_BACK`, não foi reescrita
nem se torna consumível pelo sucesso posterior.

Historicamente, a retenção frontend-only inicial da b96 concluiu 3/3 em
`DEPLOYED_SANITIZED` e registrou 12.402.286.592 bytes disponíveis. Esse checkpoint
não é capacidade atual nem inclui a retirada sucessora acima. Também há bloqueio diante
de review não terminal ou quando criaria uma segunda candidata. Retenção incompleta
não pode permanecer como tarefa informal: bloqueia a próxima geração até reconciliação.

O encerramento obrigatório por geração está implementado no produtor e na
ferramenta versionada `scripts/generation-retirement.py`. Novo build exige 12 GiB
livres, ausência de dívida e no máximo uma candidata ainda não instalada. Em
27/10/2026, o gate global aceitou as quatro reviews regularizadas (`123ba`,
`a959`, `d436` e `f160`): não há dívida de retenção bloqueando o próximo build.
Essa conclusão não substitui a medição fresca de capacidade obrigatória. O lote
histórico de dez caminhos terminou 10/10, recuperou 6.942.289.920 bytes e deixou
13.416.599.552 bytes livres; produção permaneceu inalterada e o lock ficou livre.
Esses números são o recibo daquela execução, não uma medição fresca de capacidade.
O finalize API + frontend exige a intenção condicional completa e encerra em
`DEPLOYED_SANITIZED` ou `DEPLOYED_RETENTION_INCOMPLETE`. `SANITIZED` nunca decorre
de retirada parcial. O frontend-only aplica a mesma finalização e não repete save,
restart ou retirada ao retomar. Parcial só é reconciliado por intent/receipt/journal
anteriores autenticados, com cadeia cumulativa em qualquer número de retomadas; nova
autorização cobre apenas os remanescentes. As raízes
vêm da política versionada `config/deploy-artifact-roots.json`, não do snapshot
operacional. O produtor valida repo, output e raiz de releases contra essa política
antes de criar a saída ou executar npm. A candidata `123ba` era a única geração
`LEGACY_PRE_CONTRACT` conhecida: não possuía review v1 nem contrato original. Sua
regularização concluída usou o descriptor fechado versionado, duas leituras estáveis
apenas dos caminhos literais e o bootstrap sem inventário global. Separadamente,
`a959` era a única geração `LEGACY_V1_PRESERVE_NO_CONTRACT`: sua
review v1 existente não pode ser fabricada nem substituída pelo bootstrap. O fluxo
fechado autentica também a release instalada ativa e o receipt/journal do lote
`10/10` que já retirou os três derivados. A ausência só vira `SANITIZED` após a
validação literal dos dez ordinais e a confirmação de que os caminhos não
reapareceram. O bootstrap publica somente contrato e recibo; o `prepare
--legacy-review-sha256` subsequente gera zero comandos, migra a review v1 para v2
`SANITIZED` e permite o gate global sem `execute`. A release ativa permanece fora
de toda intenção destrutiva.

A regularização operacional da `a959` foi concluída em review v2 `SANITIZED` e
não deve ser reaberta. A regularização conjunta de `d436` e `f160` também foi
concluída em 27/10/2026, sem `execute` e sem exclusões: `d436` permaneceu
`ROLLBACK_DEPENDENCY`, com ordinais históricos `2/6/7`, e `f160` permaneceu
`ACTIVE_DEPENDENCY`, com ordinais `3/8/9`. Os dois `prepare` produziram arquivos
de comandos vazios e reviews v2 `SANITIZED`; somente depois, um único gate global
retornou `PASS` para quatro reviews. `123ba`, `a959`, `d436` e `f160` estão
definitivamente regularizadas; não são pendências nem autorização para repetir os
bootstraps.

Evidências autenticadas da regularização conjunta:

- contratos `d436`/`f160`: `317cf901e06e9f76b211fa046dce537bb8fa9df0643cc1ae34350ac332c6ddbc`
  e `a0f224b7c05b792ec978915351544791e648f7b52c5f14d5f16cb1bf80798bdc`;
- recibos de bootstrap: `d7e776b72bf6351b05df6abf4dc3985a1ff995f4d1ed25cebb99f89889e66bc1`
  e `561b29c39275f0509fb87de91c693952a295dff3c498727b55a036f7173f6ac8`;
- intents sem comandos: `0cf61ee0f983f33c2c4441aeaee4efcccccf9bf2eee1bf85e99576fcc87e9e0b`
  e `1c510a43d0471fac954c70a10b42e0d26d2693ddbaab5e3675cf2a1e4e2246e7`;
- reviews v2: `3e3bf9d15ad97997f92f6689fcd044f969c1b76194183bdb7075fb87355d43e2`
  e `8f2deb17acc9305ebd27b1dc98431068af3d5891bb6df0bac81f40761e2b74a6`;
- gate global: `3f3bf713765fa27446bccf8ce3dbbfebada370fb643743591fbaf9f9c7c59bfc`;
  recibo conjunto: `212b736c4cb17ea1c6fbe259548f1a475d7c7dcca4f3951f2a2826c5615221d7`.

A medição ao final registrou 15.083.352.064 bytes livres e 8.939.625 inodes
livres. Produção, PM2 e guarda permaneceram inalterados; ambos os locks canônicos
foram confirmados livres.

A regularização revelou estado mutável legado em `api-runtime/.data` dentro da
release instalada `a959`. O cache de frontend não referenciado foi retirado na
janela autorizada, mas o bootstrap parou em `RELEASE_DENY:release_index_inventory`
antes de publicar contrato. `.data` foi preservado integralmente. O contrato
versionado passa a reconhecê-lo somente para a identidade fechada da `a959` como
`PRIVATE_DATA_NEVER_RETIRE/ACTIVE_DEPENDENCY`, sem relaxar pacote, índice ou outras
releases. Na `f160`, `frontend-runtime/.next/cache` tem natureza diferente:
`EPHEMERAL_RUNTIME_CACHE/ACTIVE_DEPENDENCY`, proibido no pacote/índice e removível
somente junto com a release-pai quando ela deixar as funções ativa e de retorno.

A fotografia somente leitura de capacidade está em
[VPS_CAPACITY_AUDIT_2026-10-24.md](VPS_CAPACITY_AUDIT_2026-10-24.md). Ela classifica
candidatos para revisão, mas não autoriza remoção, arquivamento, retenção, alteração
de cron ou execução de scripts. Nenhum arquivo ou serviço foi alterado na auditoria.

A fotografia global de 26/10/2026 está em
[VPS_CAPACITY_AUDIT_2026-10-26.md](VPS_CAPACITY_AUDIT_2026-10-26.md). Ela registra
6,45 GB em outputs, 4,09 GB em worktrees, 29,94 GB em releases e 13,48 GB em
preparações, sem inferir que tudo seja removível. O ganho seguro imediato é zero; a
intenção condicionada permanece `NOT_AUTHORIZED`. PR #240 e a candidata `123ba7bd`
foram superados pela correção de apresentação terminal e continuam preservados.
A regularização contratual da geração foi concluída; não existe retirada pendente.

## Release rejeitada ef3a retirada — 28/10/2026

A geração `immutable-ef3a2128-vps-20261028T001820Z` terminou `SANITIZED`.
Foram retirados exatamente quatro caminhos literais: release instalada, worktree e
runtimes derivados de API/frontend; staging já estava `SANITIZED`. A execução
concluiu 4/4 comandos, sem retry ou falha, recuperou 2.995.449.856 bytes e 106.570
inodes e deixou 13.597.659.136 bytes livres. Recibo
`9369b666359c9840e7546612843f0026c4fc9472a9edf68591370e52771ece30`,
journal `35bfedcffc58d01454251a8fcfd54b22906b2a23762fb5e1bde8807c14775dd4`
e review `e3f2533863eac885a35b7b5a8871098ccba6b0442d36f1d69ea228085980086a`.
Pacote, manifesto, índice, contrato e lifecycle permanecem preservados. Produção
continuou em 708f; worker, PM2, guarda e serviços não foram alterados. Não repetir
a preparação nem a retirada da ef3a.

## Rota operacional

### Lifecycle preventivo de preparações volumosas — rota canônica integrada, não instalada

A admissão schema 2, o adapter `operational_preparers_v3.py` e o review terminal
de `generation-retirement.py` agora compartilham o contrato fechado
`preparationArtifacts`. A transição ensaiada é admissão → `OPEN` antes da cópia →
`SANITIZED` ou `RETENTION_DEBT`; reuso é verificado antes de nova alocação e
interrupção preserva dívida nominal. A custódia inclui as dependências executáveis
pinadas e o teste chama o entrypoint copiado fora do checkout. Pelo procedimento
canônico, API/frontend devem usar `deploy-preparation-admission.py
--run-preparation`, que autentica custódia, report, contrato e input e executa o
produtor materializado a partir dos bytes já autenticados. A correção local de
04/11 retirou a mutação API/frontend do CLI do produtor: a admissão carrega os
bytes copiados e chama o entrypoint interno; chamada direta, mesmo com FD e pipe
montados pelo chamador, nega antes da alocação. Isso ainda não constitui adoção
comprovada nos
fluxos produtivos. A cobertura
permanece limitada à `reservationRoot`, não a produtores históricos ou ao
filesystem inteiro. A implementação não foi instalada nem executada na VPS e não
altera recuperações ou déficits históricos.

O grafo sucessor passa a poder registrar `immediateRollbackReleases` por
componente. Uma ativação completa estabelece os dois bindings; uma ativação
parcial exige previamente os dois bindings autenticados e só atualiza o componente
selecionado. Grafo legado precisa passar pela reconciliação autenticada existente;
o retorno ausente não é inferido da seleção ativa. A
lista histórica `rollbackReleases` não é reduzida pela ativação: papéis antigos só
saem por reconciliação autenticada. Se o binding por componente já existe e a
lista contém qualquer papel além dos dois retornos imediatos, a próxima ativação
nega antes de efeitos com `rollback_role_reconciliation_required`. A reconciliação
autenticada precisa encerrar o papel substituído antes de uma segunda ativação
parcial; até lá, o retorno do componente não alterado e o papel histórico anterior
permanecem protegidos. A reconciliação
de um pai privado pode retirar somente o papel operacional antigo porque o próprio
pai continua protegido em `privateDataParents`. Assim, o inventário não é
confundido com o retorno imediato, a lista não cresce por ativações sucessivas e
nenhuma referência desconhecida desaparece por omissão. Mudança local e ensaiada;
ainda não implantada.

### Reconciliação dos papéis de releases — versionada, não operacional

O checkout isolado contém uma reconciliação não destrutiva do grafo de releases e
a proteção do pai de dados privados. Ela separa inventário histórico de proteção
operacional, preserva arestas sem fechamento autenticado e impede `prepare` ou
`execute` de retirar uma release com `api-runtime/.data`. O ensaio cobre
condicionalmente `708f`/`d436`/`f160`, preserva `0fdec`/`a959`, ativos e rollbacks
imediatos e autentica a projeção schema 2 no consumidor. O potencial de
2.965.995.520 bytes não foi recapturado nem recuperado. Nenhum grafo produtivo foi
alterado e nenhuma retirada foi autorizada.

Atualização terminal de 02/11/2026: d436 foi posteriormente fechado em
`SANITIZED`, validado por `_canonical_retirement_closure()` e não pode ser
reaberto. Receipt `b638b25a20823acfbc0797c0bdca037edf95e9d214578022c0c1d703c503ed5c`,
journal `525ab03b5b414a90bc6e8703597f1c7d7953cbfa192a9e17cd00225dfeba975c`
e review `11a301e4b266994eac124e54eadd0ae5178002a4e1f5d50f59672b948e4ffb52`.
O ganho líquido medido foi `988.528.640 bytes`; a capacidade passou para
`9.756.708.864 bytes`. Produção, PM2, dump e grafos permaneceram inalterados.
f160 foi executada posteriormente por autorização v4. O único comando histórico
removeu a release; o cache `WITH_PARENT_RELEASE_ONLY` desapareceu com o pai e não
entrou em `removedPaths`. O receipt parcial
`36d0d69fbb22a920fcbd7e6c38bceae0ab0532368943e174c537900cf9aeb26b`, o journal
`905737bfb83042f6e0d98c37a4576adb5819e9cd45ebe074ba5ea1b0568648d2`, a autorização
consumida e a cópia da review parcial
`610d43815c145dea7c57308e8d25f07bd604b88120b45cc638288611f513e690` permanecem
byte-exatos.

O fechamento sucessor foi concluído sem nova retirada. Intent
`371c585f59f550be44575bcbc3d9101d5383d491b98b41d4ba5185e152890d3a`, autorização
de caminhos vazios `a8080e4a92cde71dd1b0bc1219ea4a4ac04ff28b5c3795198ef16955ebf7bc90`,
receipt `cf89aee59cd499a421b71321b79619e0c9f7c57e8449db640ee67e37c566e3a8` e journal
vazio `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` formam a
segunda ligação da cadeia. O receipt terminal é `SANITIZED`: conserva
`completedCommands=1` e `removedPaths` somente com a release-pai, registra o cache
somente em `subordinateAbsences` e tem `attemptedCommands=0` nesta fase. A review
terminal é `4663caa1a25594a5868cf4257d56a1f8a3063d179498066247ba0c9aac654816`.
`_canonical_retirement_closure()` aceitou a cadeia; a evidência sanitizada dessa
validação é `1739c4956d2aa1558648a7563dc176a2ca3482d526304561caa7a29c6ceb02f8`.

O fechamento adicionou zero ganho de armazenamento: nenhum comando destrutivo novo
foi emitido ou executado. O ganho líquido já medido permanece `988.590.080 bytes`
para f160 e `1.977.118.720 bytes` no conjunto d436+f160. As duas retiradas são
terminais e irrepetíveis. A integração preventiva do lifecycle com os produtores
reais de preparações volumosas continua pendente; o fechamento não a declara
instalada nem globalmente aplicada.

A primeira materialização operacional foi interrompida antes de qualquer escrita:
a ativação frontend `aa9527cc` usa o formato frontend-only do control plane
`9441de5a569219d38303c711d82c45870e8755cc`, não o journal fixed-current. A
cadeia original preservada é completa: executor
`36d3d623620fc5557a689270842cc5aba9322b8c8b7e026e6163fde01057ba99`,
selection intent `6cce115f61e32e9f0675e894d1b1996d7f55bd92816919934eb826a206583fad`,
activation intent `a48886eaee0ec2325aa29e05be0955d2f80486d378a2caff127e1c6546421f9f`,
estado anterior `f1340234a0207e36a3f5205b098b37fa8eb4c2f25046b7f8a4a57a5008ad44c0`,
aceite `c90b66aefb98dc842e2a2f4f6929de8744cc4e3f2a1e422be70eb2db3f20a694`,
receipt final `c80e37abc9448ed1edf78eec40f420cb1ac595c0ee470964bed84fe139e74a23` e
estado terminal `9c86b6ebfa6308ee4ea00ef3bbc412c70b60513239cf7dc2cc3a02fc79cb2989`.
O leitor fechado desse formato e o consumidor independente da projeção foram
preparados e ensaiados localmente. O consumidor preserva receipts legados, aceita
explicitamente `FIXED_CURRENT` e reabre todos os bindings de `FRONTEND_ONLY_V1`
antes de derivar as proteções. Ambos ainda dependem de revisão e integração antes
de qualquer operação. O pacote v2 anterior permanece não consumível e não deve ser
reapresentado.

A única instrução executável vigente é o [runbook canônico](DEPLOY_RUNBOOK.md).
O modelo é build once / promote the same artifact, com release imutável, seleção
API→frontend, worker apenas quando impactado, três amostras de readiness, smoke
GET-only, aceite e um único `pm2 save`.

Build no checkout/runtime ativo, `deploy-normal-release.sh`, Deploy V2, PR #190,
Next em `cluster_mode` e executores temporários em `/tmp` são históricos e
obsoletos. Instruções históricas de cron ou retenção descrevem o estado de sua época;
não autorizam instalação, reativação, alteração ou limpeza atual.

## Reabertura geral confirmada — 26/10/2026

Relatório do Codex local encaminhado pelo owner: CAS único da geração lida 40 para
41, open=true, tarefas 0, sem ledger fault. Disponibilidade administrativa autenticada
confirmada; zero jobs reclamáveis, campanhas vencidas, controladores recuperáveis,
jobs queued/running/needs_review, submissões/aceitações pendentes e incertezas antes
e depois. O scheduler não executou trabalho histórico. Health local/público ok=true,
db=ok. Não houve build, deploy, restart, save ou envio de teste nessa abertura.

Recibo/disponibilidade SHA-256:
`a89c999d631df355fdbd3d5be13bd62283d404ff574296309006e09671b9bff3`.
Índice privado: `12f127ffad54a27a3f27ac1e1d43ca95335182472d3cc551717d6dab3bbad501`.
Fonte documental: relatório operacional, sem nova inspeção independente pelo editor.
Estado **GENERAL_OPERATIONS_OPEN**; manter aberta para uso normal, sem repetir
abertura ou fechar por fim de homologação. Proteções canônicas permanecem ativas.

## Homologação IMAGE concluída — 26/10/2026

Relato do Codex local encaminhado pelo owner: campanha `Campanha teste out.27`,
template `imagem_previdenciario`, completed, uma imagem armazenada/vinculada,
upload Meta confirmed em uma tentativa e um job concluído. O escopo efetivamente
executado incluiu **dois destinatários**, diferente do roteiro inicialmente proposto
de um: duas aceitações Meta, uma por destinatário, sem retry ou duplicidade.
CRM confirmado para ambos; webhooks correlacionados read para um e delivered para
outro. Telefones e IDs privados não publicados. Sem falhas, incertezas ou pendências
globais. Guarda aberta na geração 41, íntegra, sem tarefas; health local/público
ok=true/db=ok. Mídia, campanha e evidências preservadas, sem build/deploy/restart/save.

Índice final privado:
`0b98ed13f0c4ca1c71a424c4ed8c3de02f2c02c20e59248aab506d280d21a0ae`.
Aceite IMAGE e VIDEO controlados: PASS. Não repetir os testes nem reabrir a guarda.
Agendamento/multilote e aceites específicos não são inferidos desses resultados;
preparar o próximo escopo conforme [roteiro](CAMPAIGN_OPERATIONS_READINESS.md).
# Atualização operacional complementar — 29/11/2026

As duas dívidas registradas na fotografia anterior foram encerradas sem repetir
deploy: `45bac40b5867` pelo receipt de resolução `90500331…08d` e o builder A+B
pelo receipt terminal `3c3e184f…1ea7`. O control plane sucessor `9177fa7b13c9`
também terminou `SANITIZED/CLOSURE_RECORDED`. O inventário histórico permanece em
`LIFECYCLE_DEBT_RECOVERY_ADMIN_INVENTORY_2026-11-29.json`; seu resultado vigente e
as classificações administrativas estão no manifesto de saneamento Git.

## Enforcement permanente do Inbox — 30/11/2026

A baseline produtiva não foi alterada. A próxima atualização compatível passa a
exigir a fase nominal e transacional `rollback`, a regressão dedicada do indicador
visual e o acceptance schema 2 com evidências físicas 14/14. Os requests históricos
continuam byte-exatos; `rollback` é uma invocação implícita restrita ao driver e ao
journal autenticado. A matriz e as fronteiras estão em
[Persistência durável](DURABLE_RUNTIME_PERSISTENCE_2026-11-21.md). A proteção
efetiva da branch canônica, os checks obrigatórios e a assinatura SSH qualificada
estão em [Governança Git](GIT_INTEGRATION_GOVERNANCE_2026-11-30.md).
