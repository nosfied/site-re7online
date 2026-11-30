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

Timeout de abertura, falha de inicialização e desconexão reconectável produzem o
mesmo estado `RECONNECTING/pending` e uma nova janela durável. Um guard single-use
impede que callbacks duplicados do mesmo socket incrementem ou reprograme o ciclo.
Locks PostgreSQL dedicados e a proteção de socket ativo permanecem inalterados.
Uma ação administrativa explícita de conexão inicia um ciclo novo, zerando o
contador e o prazo anteriores sem relaxar autorização, ownership ou QR.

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

## Provas antes da integração

As regressões usam relógio e aleatoriedade controlados para provar crescimento,
teto, bloqueio antes do prazo, elegibilidade no prazo, isolamento entre contas,
restart, contador histórico elevado, reset e callback duplicado. As suítes reais
de lifecycle, administração, outbound, alertas, identidade, locks, socket e
transporte preservam QR_REQUIRED, 440, ações administrativas, envio bloqueado e
isolamento multitenant.

O workflow canônico também instala, compila e testa explicitamente
`apps/whatsapp-web-worker`. Nenhum teste desta frente abre sessão real, gera QR,
envia mensagem ou provoca efeito produtivo.
