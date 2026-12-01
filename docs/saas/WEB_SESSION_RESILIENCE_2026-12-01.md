# Resiliência, alertas duráveis e disponibilidade da Web Session

**Estado:** `IMPLEMENTADO EM BRANCH DE REVISÃO / NÃO INTEGRADO / NÃO IMPLANTADO`

**Baseline:** `02a31a98ba9126d50159cf841a070cf31daf13e4`

**Produção preservada:** API/frontend A+B, worker ED74 e rollback #444.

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
grace period canônico de três minutos e a deduplicação/retry SMTP existentes. Um
restart não reinicia o prazo porque o início vive na metadata persistida. Falha de
persistência ou entrega vira métrica e alerta interno; não é tratada como sucesso.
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

As métricas coletivas contêm apenas contagens. Alertas de conta continuam usando
destinatários autorizados do próprio tenant. Ausência de tráfego não é sinal de
indisponibilidade e nenhum tráfego sintético é produzido.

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

As regressões cobrem lifecycle, restart, múltiplas tentativas, deduplicação, retry
SMTP, recovery, novo incidente, QR, disconnect administrativo, isolamento entre
contas/tenants, falhas do alerta, versão válida/inválida, timeout/fallback e alertas
coletivos sanitizados. As suites históricas cobrem transporte puro/híbrido, janela,
billing e configuração de tenant.

Após CI e revisão arquitetural independente, a próxima fronteira legítima é decisão
do Owner sobre integração. Build de release, instalação e promoção exigem autoridade
operacional posterior e não fazem parte desta frente.
