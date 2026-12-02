# Cooldown tenant/account-scoped da WhatsApp Web Session

**Estado: INTEGRADO E IMPLANTADO NA RELEASE 7F8870F4 EM 01/12/2026**

Esta frente corrige somente a elegibilidade temporal de reconexão do worker Web
Session. O texto abaixo preserva a qualificação anterior à promoção. No estado
vigente, API e worker `7f8870f4` estão ativos, frontend A+B permanece selecionado,
ED74 é retorno imediato do worker, #444 continua rollback durável de API/frontend
e a raiz durável do Inbox foi preservada.

## Causa e contrato

O polling global ocorria a cada 15 segundos e chamava o backoff com tentativa zero
e teto igual ao próprio polling. `reconnectCount` era durável, mas servia apenas à
telemetria. Assim, uma conta reconectável podia iniciar nova tentativa em todo
ciclo do worker.

A correção mantém o polling global apenas como mecanismo de descoberta. Cada
conta passa a possuir, no metadata `webSession`, a autoridade durável
`nextReconnectAt`, calculada uma única vez quando uma falha consecutiva é
registrada. Antes desse instante o worker pula somente aquela conta, sem aguardar
nem bloquear outras contas do mesmo tenant ou de tenants diferentes.

## Semântica e parâmetros

- `reconnectCount` conta falhas consecutivas do ciclo vigente, limitado a 1000 para
  compatibilidade com a normalização histórica do lifecycle;
- a primeira falha usa tentativa zero, e cada falha seguinte aumenta a tentativa;
- base: 15 segundos, correspondente ao polling existente;
- teto: 60 segundos, correspondente ao teto padrão já existente no produtor de
  backoff;
- jitter: 25%, já definido pelo produtor existente, aplicado somente na criação do
  prazo e persistido junto com ele;
- metadata histórico sem `nextReconnectAt` usa `lastDisconnectedAt`/`lastErrorAt`
  e atraso determinístico sem jitter, evitando bypass por restart e sem regravar o
  prazo continuamente;
- `CONNECTED` validado zera `reconnectCount`, remove `nextReconnectAt` e limpa o
  erro; a falha seguinte recomeça na tentativa zero.

Esses valores são parâmetros internos operacionais do Converta. Não representam
limite, penalidade, janela ou requisito imposto pelo WhatsApp.

Cada encerramento preserva a classificação de sua autoridade. Timeout de abertura e desconexão
explicitamente reconectável produzem `RECONNECTING/pending` e uma nova janela
durável. Exceções genéricas de importação, configuração, storage, autenticação ou
criação do socket preservam o contrato anterior `ERROR/error`; elas não são
convertidas em retry automático sem autoridade nominal. Identidade inválida,
conflito ou falha de promoção também permanecem terminais.

Uma coordenação serial por tentativa arbitra timeout, QR, validação de identidade,
`CONNECTED`, desconexão e falha terminal antes de qualquer escrita assíncrona. O
contador usado pelo callback pertence ao ciclo vivo: depois de `CONNECTED`, uma
desconexão do mesmo socket inicia novamente em `reconnectCount=1`, mesmo que a
tentativa tenha começado com metadata histórico elevado. Callbacks duplicados ou
obsoletos não podem reprogramar o prazo, sobrescrever o ciclo nem retirar/reliberar
o socket de uma tentativa sucessora. Locks PostgreSQL dedicados e a proteção de
socket ativo permanecem inalterados.

Uma ação administrativa explícita de conexão inicia um ciclo novo. Quando a API
A+B instalada produz o estado histórico `CONNECTING`, o worker candidato trata a
tentativa como contador zero; a integração futura do mesmo código também remove o
contador e o prazo diretamente no escritor administrativo, sem relaxar
autorização, ownership ou QR.

## Preservações e compatibilidade

`QR_REQUIRED`, inclusive conflito 440, continua fail-closed e sem reconnect
automático. Disconnect administrativo continua terminal. Envio continua bloqueado
sem conta e socket observados como `CONNECTED`. Autenticação, transporte explícito
Meta/Web e ausência de fallback silencioso permanecem cobertos pelas suítes
existentes.

O [RCA de 01/12](WEB_SESSION_INCIDENT_RCA_2026-12-01.md) corrigiu uma conclusão
documental desta qualificação: deduplicação e retry SMTP existem, mas o grace
period do alerta recuperável não estava protegido. O timer era cancelado por
`finishTerminal → onTerminal` a cada tentativa. A correção do alerta é uma frente
preventiva pendente e não faz parte do cooldown já integrado.

Não há migration, tabela, scheduler, serviço ou dependência nova. API e frontend
aceitam o campo adicional de lifecycle, mas não dependem dele para autorizar envio.
A alteração é compatível com API/frontend A+B e não modifica o contrato durável do
Inbox integrado pelo PR #464.

A promoção pode ser exclusiva do worker. A API/frontend A+B `5c67aee4` continua
capaz de solicitar conexão com metadata histórico sem `nextReconnectAt`; o worker
candidato normaliza sua ausência. No retorno ao ED74, o campo adicional permanece
um membro JSON desconhecido e preservado, enquanto o worker antigo mantém seu
comportamento anterior sem falhar. O cooldown não é prometido durante esse retorno,
mas nenhum schema ou estado administrativo se torna incompatível.

A comparação foi feita contra os objetos Git reais, não somente contra a fixture
da candidata. A+B `5c67aee49ace8d16a4f69b6c7a4379bfa92a1f56` e ED74
`ed74c483b35c6cfebbdaa1a0a16e233101c46dd4` possuem os mesmos blobs históricos:
`webSessionLifecycle.ts` `aaafe4b790a1bb467afa500095a07389964bd1b9`,
`webSessionConnectionAdmin.ts` `ed258c39bb15d5e137dcbbf33867ea9841b17b1a` e
`webSessionConnectionRuntime.ts` `094b9e018ddb1a0b4e40cc6a8a0d1bb61f6ec74b`.
O escritor histórico combina `existingWebSession` antes do estado conhecido; por
isso preserva `nextReconnectAt` quando ED74 volta a escrever. A ação administrativa
de A+B preserva o mesmo objeto e muda somente o desejo/estado para
`CONNECTED/CONNECTING`; a candidata reconhece `CONNECTING` como nova tentativa,
zera o contador capturado e, após conexão validada, persiste contador zero e prazo
nulo. Assim, rollback para ED74 apenas suspende a garantia de cooldown; não perde a
metadata, e a promoção posterior da candidata a retoma sem depender de bytes novos
de API ou frontend.

## Propriedade assíncrona da tentativa

`auth.save()`, extração/reconciliação da identidade, promoção do auth staging e a
persistência de `CONNECTED` pertencem à mesma transição linearizada
`validate()`. Timeout, disconnect e encerramento administrativo entram na mesma fila
somente para esta tentativa; handlers de mensagens e operações alheias não são
serializados. O advisory lock de identidade e o staging por tenant/conta já
protegiam concorrência e publicação, mas não substituíam essa propriedade de
lifecycle. Uma tentativa sucessora só pode nascer depois de `finishTerminal()`
retirar a tentativa corrente por identidade de objeto e liberar seu advisory lock.

Toda transição terminal usa cleanup em caminho `finally` equivalente: mesmo se a
persistência de timeout, disconnect, falha terminal ou validação lançar, o socket é
fechado, a tentativa/lock é liberada e a fase chega a `TERMINATED`. A exceção
original continua visível para a classificação e observabilidade; ela não é
reclassificada como retry genérico. Regressões específicas comprovam cleanup único,
ausência de `TERMINATING` residual, negação de segunda terminação e ordenação
determinística entre validação e encerramento administrativo.

## Provas antes da integração

As regressões usam relógio e aleatoriedade controlados e o mesmo coordenador
consumido pelos callbacks reais. Elas provam crescimento, teto, bloqueio antes do
prazo, elegibilidade no prazo, isolamento entre contas, restart, tentativa iniciada
com contador 401, reset persistido, primeira falha posterior em 1, progressão
seguinte em 2, timeout concorrente, `CONNECTED` concorrente, callback duplicado e
proteção da tentativa sucessora. As suítes reais de lifecycle, administração,
outbound, alertas, identidade, locks, socket e transporte preservam QR_REQUIRED,
440, ações administrativas, envio bloqueado e isolamento multitenant.

O workflow canônico também instala, compila e testa explicitamente
`apps/whatsapp-web-worker`. Nenhum teste desta frente abre sessão real, gera QR,
envia mensagem ou provoca efeito produtivo.
