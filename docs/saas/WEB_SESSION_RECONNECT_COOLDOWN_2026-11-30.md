# Cooldown tenant/account-scoped da WhatsApp Web Session

**Estado: IMPLEMENTADO EM CANDIDATA / PR E DEPLOY PENDENTES**

Esta frente corrige somente a elegibilidade temporal de reconexão do worker Web
Session. A produção continua usando o worker ED74 até uma promoção futura
autorizada; API/frontend A+B, rollback #444 e a raiz durável do Inbox não são
alterados por esta implementação.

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
sem conta e socket observados como `CONNECTED`. Alertas, grace period,
deduplicação/retry SMTP, autenticação, transporte explícito Meta/Web e ausência de
fallback silencioso permanecem cobertos pelas suítes existentes.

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
