# Reconciliação final do backlog — 30/11/2026

**Estado: AUDITORIA READ-ONLY CONCLUÍDA / PRODUÇÃO PRESERVADA**

> **Nota temporal:** esta matriz preserva o estado observado em 30/11. O cooldown
> e a prevenção Web Session foram depois integrados e implantados na release
> `7f8870f4`; sua retenção administrativa foi encerrada complementarmente em
> 02/12. A ordem abaixo permanece somente como fotografia histórica de 30/11 e
> não possui autoridade sobre a prioridade funcional vigente. Consulte
> `CURRENT_STATE` e o registro produtivo vigente.

> **Nota temporal de 02/12/2026:** o Owner reordenou o backlog funcional e colocou
> relatórios/faturamento CRA-PR, relatórios de automação, detalhe por atendente e
> apresentação gerencial na primeira posição. A origem cadastral foi movida para
> standby indefinido. Campanhas Utility e IMAGE/VIDEO passam a ser tratadas como
> capacidade implementada/implantada, com uso CRA-PR confirmado pelo Owner e
> reconciliação contratual ainda separada. Para PDF, a decisão vinculante é
> reutilizar HTML + impressão do navegador; não existe pendência de gerador ou
> download binário próprio. Esta nota não reescreve a fotografia de 30/11.

Portanto, qualquer texto abaixo que ordene origem cadastral, Event Retention ou
86D.2 como próximas frentes está explicitamente superado pela decisão de
02/12/2026, sem perder seu valor como evidência histórica.

Esta reconciliação parte do HEAD canônico
`aeb531da8d72be88362a85ac045720f527a6a4d1`. Ela registra estado observado e
ordena o trabalho restante; não autoriza cron manual, retenção, mutação de
conversa, migration, deploy ou limpeza.

## Matriz definitiva

| Demanda | Classificação | Evidência decisiva | Intervenção | Menor próxima ação |
| --- | --- | --- | --- | --- |
| Backup P1 V2 | `CONCLUÍDA E VERIFICADA / SCHEDULED_JOB_VERIFIED / DO_NOT_REPEAT` | Cron diário às 02:40 UTC; execuções naturais de 28, 29 e 30/11 terminaram com `exit_code=0`. `latest` aponta para `20261130T024001Z`; dump com 638 objetos, 19 arquivos/15.018 bytes da raiz de read-state, manifestos/checksums válidos, retenção 7/4/3 e snapshot protegido `20260812T011558Z` preservado. | Não. | Manter observação operacional normal; não repetir backup ou restore para comprovar este fechamento. |
| Campanha CRM `out.10` | `CONCLUÍDA E VERIFICADA / CONTROLLED_SCHEDULED_CASE_VERIFIED / DO_NOT_REPEAT` | Scheduler natural de 07/10/2026: previsto 10:40 Fortaleza, início 10:40:06, término 10:40:07, um job/tentativa, `completed`, 1/1 enviado e zero bloqueados. | Não. | Nenhuma para este caso controlado. |
| Tendência — conversa final 3209 | `HISTORICAL_INCONSISTENCY_RESOLVED / NO_INTERVENTION_REQUIRED` | Readback tenant-scoped: conversa aberta e operacional, departamento e fila válidos/ativos, atribuição e handoff ativos, runtime e projeção concordantes. Não há receipt de reparação dirigida; o estado evoluiu pela operação normal. | Não. | Preservar; só reabrir se surgir nova negativa observável. |
| 62C — Event Retention | `EXECUTADA COM PENDÊNCIA` | A única limpeza comprovada, em 13/07, removeu 12.912 eventos `NOISE` de 65.193. Não existe cron/systemd equivalente. Em 30/11: 1.799.084 eventos e 2.225.790.976 bytes; a política da release A+B classificou 5.676 candidatos `NOISE` com mais de 30 dias, mas a maior massa antiga é `OPERATIONAL`. | Sim, não destrutiva primeiro. | Produzir dry-run version-correct da release A+B; após revisão e autorização próprias, considerar somente `NOISE`. Nunca usar `--confirm-operational` por inferência. |
| Quarentena 86D.2 | `EVIDÊNCIA INSUFICIENTE` | O histórico comprova apenas a inclusão do padrão `.data-runtime-json-legacy-*.tar.gz` no `.gitignore` e a documentação do arquivo como retorno do runtime JSON. Não foi localizado registro nominal 86D.2, caminho original, manifesto, custody ou receipt de retirada; busca física dirigida nas custódias canônicas não encontrou o archive. | Não nesta rodada. | Recuperar a referência nominal/custódia original fora das fontes canônicas, se existir. Preservar qualquer artefato que reapareça até autenticação; não inferir retirada pelo `.gitignore`. |
| Origem de contatos/leads | `EXECUTADA COM PENDÊNCIA` | A origem é projeção derivada do primeiro evento de proveniência, não campo de `Contact` ou `Lead`. Há cobertura para CRM manual/CSV, campanha e vários canais inbound; o caminho oficial Meta/WhatsApp que cria apenas `Lead` não grava a mesma autoridade. A projeção também depende da retenção de `Event`. | Sim, funcional/versionada. | Fechar primeiro a cobertura dos escritores com o mecanismo de eventos existente e garantir retenção da autoridade; considerar schema apenas se essa autoridade não puder ser tornada durável. |
| Cooldown WhatsApp Web Session | `IMPLEMENTADO EM CANDIDATA / PR E DEPLOY PENDENTES` | A candidata separa polling global de elegibilidade por conta, persiste `nextReconnectAt`, usa `reconnectCount` consecutivo no backoff existente e reseta o ciclo após `CONNECTED` validado. Regressões determinísticas cobrem restart, isolamento, teto, QR_REQUIRED/440, timeout, callbacks duplicados, locks, outbound e alertas. | Revisão e integração; implantação futura separada. | Revisar o PR desta frente. Não tratar código integrado como worker instalado nem substituir ED74 sem procedimento de release próprio. |

## 62C — relatório de retenção sem limpeza

### Compatibilidade do produtor

A release ativa é `immutable-5c67aee4-external-20261125T211634Z`. Seu módulo
compilado `dist/events/eventRetentionPolicy.js` corresponde à árvore A+B. O
checkout legado `/opt/re7online/site-re7online` contém o mesmo script de retenção,
mas uma política com bytes diferentes; por isso ele **não** foi executado como
dry-run canônico. O pacote ativo não transporta o script operador. A classificação
abaixo reproduziu somente a consulta read-only e consumiu a política compilada da
release ativa.

| Métrica em 30/11/2026 | Resultado |
| --- | ---: |
| Linhas de `Event` | 1.799.084 |
| Relação total | 2.225.790.976 bytes |
| Heap | 677.314.560 bytes |
| Criados nas últimas 24 h | 26.820 |
| Criados nos últimos 7 dias | 191.391 |
| Criados nos últimos 30 dias | 779.774 |
| `CRITICAL` total / com mais de 30 dias | 10.155 / 8.052 |
| `OPERATIONAL` total / com mais de 30 dias | 1.778.079 / 1.005.582 |
| `NOISE` total / com mais de 30 dias | 10.850 / 5.676 |

Os candidatos `NOISE` com mais de 30 dias são exclusivamente
`allowlist.check` (3.268), `webhook.status.received` (2.388) e
`webhook.status.orphaned` (20). O benefício lógico máximo desta seleção é 5.676
linhas; a liberação física não pode ser prometida sem manutenção do PostgreSQL.
O maior nome observado, `chatbot.inactivity.handoff.skipped`, possui 1.491.038
linhas totais e 795.193 antigas, mas é `OPERATIONAL` na política vigente e fica
preservado. Billing, CSAT, privacidade, campanhas, importação, idempotência e
auditoria não entram na seleção `NOISE`.

A rotina continua manual por desenho: relatório, dry-run e decisão explícita.
Não existe manutenção automática equivalente nem evento `events.retention.*` que
prove nova execução. Eventos chamados `retention.executed` pertencem a outra
rotina e não autenticam Event Retention.

## 86D.2 — limite da evidência

Os commits da Sprint 86D tratam do quadro de operações. Logo depois, o commit
`5ea9effc5c24238f486f22fe6fc9318e1f2f881c` passou a ignorar archives e dados
runtime; `3af38689b079e15b14debf7bf9d45a8d74df0823` registrou a limpeza de eventos.
Esses fatos não demonstram que “86D.2” seja um arquivo específico nem que tenha
sido removido. `ARCHITECTURE_POSTGRES_RUNTIME_STATE.md` descreve
`.data-runtime-json-legacy-*.tar.gz` como retorno do antigo runtime JSON, mas não
fornece caminho, hash ou receipt. A classificação correta permanece
`EVIDÊNCIA INSUFICIENTE`, sem nova varredura massiva e sem disposição.

## Origem de contatos e leads

`Contact` e `Lead` não possuem coluna de origem. O read model do CRM calcula
`importedSource` pelo evento de proveniência mais antigo e oferece filtro por
origem. A origem de criação não deve ser confundida com canal da conversa,
campanha posterior ou interação mais recente.

| Caminho real | Entidade criada/reutilizada | Autoridade gravada | Projeção atual | Lacuna |
| --- | --- | --- | --- | --- |
| Mensagem receptiva Web Session, Instagram, Messenger, Telegram e Webchat | upsert de `Contact` e `Lead`/identidade tenant-scoped | `crm.contact.created` com source específico do canal | `Atendimento / conversa` | Origem só em `Event`; Telegram também possui evento próprio, mas o read model usa a autoridade CRM. |
| Mensagem receptiva WhatsApp oficial/Meta | cria/reutiliza `Lead` e identidade; `Contact` pode não existir | não há `crm.contact.created` no escritor `lead.service.ts` | pode ficar `Origem desconhecida` | Cobertura comprovadamente incompleta. |
| Início ativo pelo CRM | reutiliza `Lead`/`Contact`; cria/reabre conversa somente após ação permitida | preserva o primeiro evento do contato; registra eventos da conversa | origem histórica permanece | Não deve sobrescrever origem com “início ativo”. |
| Cadastro manual CRM | cria/reutiliza `Contact`, identidade e `Lead` | `crm.contact.created`, source `crm_manual` | `Cadastro manual` | Sem coluna durável. |
| Importação CSV | cria/reutiliza as mesmas entidades | `crm.contact.created`, source `crm_import`, mais controles da operação | `Importação CSV` | Sem coluna durável; controles de importação são críticos. |
| Campanha | rascunho referencia audiência; bootstrap do envio cria/reutiliza `Contact`/`Lead` e conversa | eventos `campaign.recipient.*` e imports de campanha | `Campanha / audiência` | Rascunho sem bootstrap não redefine origem; origem continua dependente de eventos. |
| API pública de campanha | usa o mesmo produtor de rascunho/import e bootstrap | mesmas autoridades de campanha | mesma projeção | Não há produtor autônomo de origem. |
| Integração Support Hub | cria/reutiliza `Contact`, `Lead` e conversa | `crm.contact.created`, source `support_inbound` | `Atendimento / conversa` | Sem coluna durável. |

O estado read-only possuía 4.511 contatos e 5.135 leads. Foram encontrados 3.436
eventos `crm.contact.created`: 2.687 `crm_import`, 650
`web_session_inbound`, 97 sem `source`, um `crm_manual` e um
`instagram_inbound`; também existiam 2.602 eventos de proveniência de campanha
nos nomes consumidos pelo read model. Esses totais medem autoridades, não
cardinalidade de contatos com cobertura, e não devem ser usados para inferir
origem onde falta vínculo.

## Web Session — cooldown e segurança operacional

O lifecycle distingue `DISCONNECTED`, `QR_REQUIRED`, `CONNECTING`, `CONNECTED`,
`RECONNECTING` e `ERROR`. Códigos 408/428/503/515 são reconectáveis;
401/403/411/440/500 exigem QR; disconnect administrativo é terminal. O conflito
Baileys 440 (`connectionReplaced`) é QR_REQUIRED. A string histórica
`Stream_Errored__conflict_` não foi localizada no código, histórico ou
evidências consultadas e não é apresentada como ocorrência comprovada.

QR_REQUIRED limpa a autenticação, desabilita saída e deixa de ser selecionado pelo
worker, evitando loop automático de QR. API e projeção do Inbox bloqueiam envio
quando lifecycle/socket não estão conectados. Alertas distinguem QR e desconexão
recuperável, possuem grace period de três minutos, deduplicação, retry SMTP e
fechamento. Seleção explícita Meta/Web permanece decisão do transporte; não há
fallback automático silencioso entre provedores.

A lacuna foi corrigida na candidata descrita em
[WEB_SESSION_RECONNECT_COOLDOWN_2026-11-30.md](WEB_SESSION_RECONNECT_COOLDOWN_2026-11-30.md),
ainda não integrada nem implantada. O prazo individual é persistido no metadata,
usa a tentativa consecutiva efetiva e é removido somente após conexão validada;
polling, locks, QR_REQUIRED, transporte e bloqueio de envio continuam preservados.

## Ordem recomendada

1. **P1 — cooldown Web Session:** implementação candidata concluída sem migration;
   revisão, integração e release do worker permanecem separadas.
2. **P1 — origem de contatos:** completar cobertura dos escritores e durabilidade
   da autoridade antes de adicionar campo/schema.
3. **P2 — Event Retention:** primeiro fornecer dry-run compatível com a release;
   eventual limpeza fica em autorização operacional separada e somente `NOISE`.
4. **P3 — 86D.2:** recuperar apenas a proveniência nominal se houver nova fonte;
   não bloquear as frentes comprovadas.

P1 backup, CRM `out.10` e conversa 3209 estão encerrados e não entram nessa fila.
Produção A+B, worker ED74, rollback #444, raiz persistente, backup P1 e autoridades
históricas permaneceram inalterados durante toda esta auditoria.
