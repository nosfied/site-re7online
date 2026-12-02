# Resiliência, alertas duráveis e disponibilidade da Web Session

**Estado:** `INTEGRADO E IMPLANTADO EM 7F8870F4 / PRODUÇÃO SAUDÁVEL / RETENÇÃO DO BUILDER PENDENTE`

**Baseline canônica:** `fdc83826e96da3ee42f40c727dabe0b733bbe55a`

**Produção vigente:** API+worker `7f8870f4`; frontend A+B; retornos imediatos API
A+B/worker ED74; rollback durável #444. A baseline abaixo é histórica da
implementação, não a identidade produtiva atual.

## Objetivo e limites

Esta frente corrige exclusivamente a continuidade temporal dos alertas de
indisponibilidade, a resolução da versão Web usada no handshake e a observação
funcional coletiva. Ela não altera conversas, janelas Meta, seleção de transporte,
fallback, tarifação, campanhas, automações, CSAT, opt-out ou configuração de tenant.
Não há migration nem novo serviço.

O RCA institucional é uma autoridade documental separada. A implementação não
transforma hipótese do incidente de 30/11 em causa comprovada.

## Autoridades e fronteiras preservadas

| Fronteira | Autoridade versionada | Consumidor preservado |
| --- | --- | --- |
| Configuração e opt-in tenant | `config/tenantOperationalConfig.ts` | API, rotas administrativas e schedulers |
| Seleção META_CLOUD/WEB_SESSION/híbrida | `crm/crmConversationStart.ts` e `whatsapp/transportCapabilities.ts` | CRM, automações e outbound reativo |
| Elegibilidade temporal/janela | `whatsapp/reactiveOutboundPolicy.ts` e runtime de conversas | submissão reativa e automações |
| Execução Web Session | `web-session/webSessionOutboundService.ts` | worker dedicado |
| Billing | `billing/activeMessageBilling.ts`, `billing/receptiveSessionMeter.ts` e `billing/metaUsageLedger.ts` | ledgers e relatórios |
| Lifecycle técnico da sessão | `web-session/webSessionLifecycle.ts` | API e worker |
| Alertas tenant/account-scoped | `web-session/webSessionDisconnectAlerts.ts` | worker para QR e monitor da API para indisponibilidade prolongada |
| Alertas internos sanitizados | `metrics/internalAlertManager.ts` | endpoint/observabilidade administrativa existente |

A decisão de negócio termina antes da execução do transporte. O lifecycle técnico
apenas observa o transporte já selecionado; indisponibilidade ou reconexão não
chama o seletor, não abre janela, não troca provider e não produz outbound.

## Semântica durável do incidente

`webSession.disconnectIncidentStartedAt` usa o JSON de lifecycle existente:

- `RECONNECTING` ou `ERROR`, com estado desejado `CONNECTED`: abre o incidente
  somente quando ainda não existe autoridade temporal;
- nova tentativa, timeout ou encerramento de socket: preserva o início original;
- `CONNECTED` validado: fecha a autoridade temporal e o evento de alerta existente;
- `DISCONNECTED` administrativo: encerra sem alerta recuperável;
- `QR_REQUIRED`: encerra o incidente recuperável e permanece no fluxo terminal de
  alerta de QR já existente.

O monitor da API consulta somente contas habilitadas `whatsapp/web_session`, usa o
grace period canônico de três minutos e a identidade imutável do registro
`ChannelAccount.id`, a mesma autoridade historicamente usada pelo worker para
abrir e fechar fingerprints. `channelAccountId` continua sendo referência de
transporte/negócio e não participa da identidade do alerta. Um restart não reinicia
o prazo porque o início vive na metadata persistida.

Antes de emitir, o monitor reabre o registro e exige que tenant/conta, desejo,
estado, habilitação e `disconnectIncidentStartedAt` ainda correspondam ao snapshot.
Recuperação, QR, disconnect administrativo, desativação ou incidente sucessor
tornam o snapshot obsoleto. Cada evento carrega a geração durável do incidente.
A consulta PostgreSQL filtra `fingerprint` no JSON antes de ordenar, portanto
eventos de outras contas do mesmo tenant não podem ocultar a autoridade procurada.

`claimed` registra apenas a aquisição lógica e não é evidência de tentativa nem de
entrega. Uma claim sem `attempt` é recuperável após restart. O `attempt` com
`requestId` determinístico faz a admissão SMTP por CAS entre emissores concorrentes;
uma tentativa iniciada sem resultado durável fica bloqueada como entrega ambígua e
jamais é reenviada automaticamente. O estado distingue falha comprovadamente
retryable, falha terminal, resultado ambíguo, entrega confirmada, cancelamento por
geração obsoleta, orçamento esgotado e fechamento do incidente. Não há promessa de
SMTP exactly-once.

O orçamento SMTP é de no máximo três tentativas iniciadas no incidente e é
reconstruído dos eventos após restart. Somente falhas comprovadamente anteriores à
entrega consomem retry; timeout/socket após admissão é ambíguo e terminal. Exaustão
publica `web_session.disconnect_alert.retry_exhausted`, que impede orçamento
ilimitado a cada 15 segundos. A geração é reaberta antes da admissão e imediatamente
antes do sender, além de cada retry. Falha de persistência ou entrega vira métrica e
alerta interno; não é tratada como sucesso.
Callbacks obsoletos continuam subordinados à propriedade da tentativa integrada
pelo PR #467.

## Handshake e fallback

O worker valida uma versão como tupla de três inteiros seguros e não negativos.
`fetchLatestWaWebVersion` é a fonte primária. `isLatest=false`, isoladamente, não
nega uma versão estruturalmente válida. Timeout, erro declarado ou formato inválido
acionam uma única tentativa explícita com `fetchLatestBaileysVersion`. Falha das
duas autoridades encerra com `wa_web_version_resolution_failed`; não há versão
numérica fixada nem retorno silencioso a uma versão sabidamente incompatível.

Logs registram somente fonte, versão, `isLatest`, uso de fallback e duração. Erros
brutos, credenciais, identidade e conteúdo não são publicados.

## Detecção coletiva

O scheduler interno da API executa uma observação não sobreposta a cada 15 segundos.
Ele distingue:

- infraestrutura: health de processo/banco já existente;
- aplicação: falha do próprio monitor ou da entrega de alerta;
- disponibilidade funcional: incidente persistido além do grace period.

As métricas coletivas contêm apenas contagens e uma série estável por métrica; o
estado deixa de ser label, portanto a amostra nova substitui a anterior e a
recuperação resolve o alerta interno. Alertas de conta continuam usando
destinatários autorizados do próprio tenant. Ausência de tráfego não é sinal de
indisponibilidade e nenhum tráfego sintético é produzido.

## Compatibilidade de implantação e retorno

| API | Worker | Efeito sobre a nova autoridade | Cobertura de alerta durável |
| --- | --- | --- | --- |
| A+B | novo | worker cria/preserva os campos; escritores A+B preservam membros JSON desconhecidos | disponível após a primeira escrita do worker novo; monitor novo ainda não existe |
| nova | ED74 | ED74 preserva membros JSON desconhecidos | incidentes já abertos continuam observáveis; ED74 não abre a nova autoridade em incidentes novos |
| nova | novo | produtores e consumidor completos | integral |
| retorno API para A+B | novo ou ED74 | metadata preservada, sem migration | monitor durável suspenso enquanto API nova não estiver ativa |
| nova | retorno worker para ED74 | campos existentes preservados | incidentes existentes permanecem observáveis; incidentes novos aguardam retorno do worker novo |

A ordem operacional mínima é API nova antes do worker novo. A limitação explícita
de ED74 não bloqueia conexão, envio ou retorno independente; apenas impede prometer
cobertura durável para um incidente iniciado exclusivamente por bytes antigos.
Nenhum writer apaga `nextReconnectAt` ou `disconnectIncidentStartedAt` por não
reconhecê-los. Não há migration nem dependência oculta de frontend.

## Matriz antes/depois

| Cenário | Antes | Depois | Invariante |
| --- | --- | --- | --- |
| META_CLOUD puro, dentro/fora da janela | políticas canônicas | idêntico | nenhuma chamada nova ao seletor ou sender |
| WEB_SESSION pura conectada | transporte Web selecionado | idêntico | monitor somente observa CONNECTED |
| WEB_SESSION em reconexão | mesmo transporte, tentativas técnicas | idêntico; prazo/alerta tornam-se duráveis | nenhum fallback Meta |
| WEB_SESSION desconectada administrativamente | sem reconexão recuperável | idêntico | incidente técnico encerrado |
| Híbrido | seletor canônico decide por intenção/elegibilidade | idêntico | monitor não influencia decisão |
| Templates/campanhas | Meta e categorias vigentes | idêntico | nenhum arquivo de política alterado |
| Billing/tarifação | ledgers vigentes | idêntico | nenhuma escrita nova de billing |
| Configuração tenant | opt-ins e flags vigentes | idêntico | somente leitura de destinatários autorizados |

Critérios obrigatórios comprovados por regressões dos consumidores reais:

- `TRANSPORT_POLICY_INVARIANT`
- `META_WINDOW_POLICY_INVARIANT`
- `HYBRID_ROUTING_INVARIANT`
- `BILLING_POLICY_INVARIANT`
- `TENANT_CONFIGURATION_PRESERVED`

## Impacto por componente

| Componente | Necessidade futura | Motivo |
| --- | --- | --- |
| API | sim | persiste/observa a autoridade temporal e executa monitor coletivo |
| Worker | sim | preserva lifecycle entre tentativas e aplica resolução confiável da versão |
| Frontend | não | nenhum contrato visual ou rota de produto mudou |

O control plane worker-only do PR #468 permanece válido para promoções realmente
worker-only, mas não entrega sozinho esta frente consolidada. A menor composição
futura é API+worker dentro do pacote integral canônico; frontend deve ser autenticado
e preservado sem seleção. Essa conclusão não autoriza build ou deploy.

## Provas e próxima fronteira

As regressões cobrem lifecycle, restart, identidade com `id != channelAccountId`,
claim abandonada antes de SMTP, admissão concorrente por CAS, retomada após falha
retryable, teto acumulado de três tentativas, resultado ambíguo sem resend,
recuperação antes da primeira emissão e durante o retry, incidente sucessor,
snapshot obsoleto, mais de 25 eventos intervenientes de outras contas, QR,
disconnect administrativo, isolamento entre contas/tenants, falhas do alerta,
sequência coletiva 0→4→2→0→novo incidente e o caminho 405 realista
classificação→persistência→monitor→alerta. As suites históricas cobrem transporte
puro/híbrido, janela, billing e configuração de tenant.

Após CI e revisão arquitetural independente, a próxima fronteira legítima é decisão
do Owner sobre integração. Build de release, instalação e promoção exigem autoridade
operacional posterior e não fazem parte desta frente.
