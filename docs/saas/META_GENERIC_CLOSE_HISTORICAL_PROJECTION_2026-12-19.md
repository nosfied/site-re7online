# Meta generic close — historical CLOSED projection

**Status: IMPLANTADA NA API 23DF / VALIDAÇÃO TÉCNICA PASS / HOMOLOGAÇÃO HUMANA ADMIN PARCIAL**

## Diagnóstico comprovado

Um encerramento genérico Meta legítimo limpa `assignedUserId`, `assignedAt`,
`handoffActivatedAt`, departamento e fila do runtime. Desde
`f4fbd1235cb23ac2dbe5df079b474317a9f7252b`, a projeção de uma conversa
`CLOSED` dependia de ao menos um desses marcadores vivos. A composição tornou-se
divergente em `d902206f0640c62798a5287715f8f99b26a3b556`, embora o
`CompletedServiceSnapshot` e o `lastClosedServiceCycle` continuassem íntegros.

O caso real motivador foi uma conversa Meta encerrada no tenant Demo, final
sanitizado `3410`. Persistência, ciclo terminal e snapshot estavam corretos, mas
o `GET /app/conversations` a removia antes de status, pesquisa, paginação ou
filtros do frontend. A configuração `allowAgentOwnClosedConversations=true`
estava persistida, porém é deliberadamente uma concessão de `AGENT`; não corrige
uma exclusão anterior de uma sessão `ADMIN`.

O readback proporcional não encontrou regressão equivalente nos 505
encerramentos Web Session da SECULT: todos preservavam marcador operacional
aceito. Isso não transforma marcador vivo em autoridade histórica; apenas explica
por que o defeito estrutural permaneceu oculto naquele perfil.

## Correção mínima

`loadAuthenticatedClosedConversationAuthorities()` reutiliza as autoridades
existentes e executa uma consulta batelada, limitada aos candidatos terminais.
Uma autoridade só é aceita quando há igualdade cumulativa de:

- tenant;
- `Conversation.id`, que vincula a identidade canônica já resolvida;
- `status=CLOSED` e ausência de ciclo ativo;
- `lastClosedServiceCycle.cycleId`;
- protocolo;
- `closedAt` do runtime, ciclo e snapshot.

A projeção histórica é fallback exclusivo para `CLOSED`; não altera a máquina de
estados nem restaura assignment, handoff, departamento ou fila. Registros legados
já elegíveis continuam usando os marcadores vivos anteriores.

O snapshot não concede acesso autonomamente:

- `ADMIN` conserva a autorização gerencial já existente;
- `SUPERVISOR` não recebe novo escopo histórico e permanece no contrato
  departamental vivo anterior;
- `AGENT` permanece exclusivamente na rota SECULT existente, que autentica flag
  tenant-scoped, autoria do snapshot, ciclo e vínculo departamental atual;
- conversas excluídas, anonimizadas, de outro tenant, com snapshot divergente ou
  reentrada em novo ciclo continuam negadas;
- ações incompatíveis com `CLOSED`, cortes de privacidade, mídia e realtime não
  são ampliados.

Listagem, contagens, pesquisa e `humanInboxVisible` da resposta de lista recebem
a mesma autoridade batelada. Detalhe, timeline, mídia e realtime preservam seus
fences anteriores: o delta não cria uma rota de acesso paralela.

### Continuidade da Inbox

A leitura nova é delimitada aos perfis que efetivamente a consomem:

- para `ADMIN`, ela é suplementar e falha fechada para a nova projeção
  histórica; falha isolada produz mapa vazio e evento diagnóstico, sem ocultar
  atendimentos ativos ou encerramentos legados ainda projetados por marcadores
  vivos;
- `SUPERVISOR` não executa a consulta suplementar, pois snapshot não cria novo
  escopo departamental histórico;
- `AGENT` com a flag tenant-scoped ativa conserva a rota obrigatória SECULT e a
  semântica de falha que já existia; com a flag desligada, não consulta nem
  recebe a autoridade;
- falhas das leituras gerais da Inbox não são capturadas por essa degradação e
  continuam retornando erro.

## Validação técnica

A prova composta PostgreSQL atravessa o endpoint real de encerramento Meta e os
consumidores HTTP reais. Ela comprova:

1. snapshot criado e campos operacionais vivos integralmente limpos;
2. listagem, contagem e pesquisa por telefone/protocolo para `ADMIN`;
3. abertura de detalhe e timeline sem reabrir a conversa;
4. ausência de concessão histórica nova para `SUPERVISOR` e `AGENT`;
5. negativa de protocolo divergente, snapshot cross-tenant, anonimização e novo
   ciclo ativo;
6. bloqueio de ação `CLOSED`;
7. preservação da suíte SECULT, incluindo autoria, departamento, revogação,
   mídia, realtime e isolamento multitenant.
8. `humanInboxVisible=true` para a autoridade íntegra;
9. falha isolada do suplemento sem concessão e sem indisponibilizar ativos ou
   encerramentos legados;
10. Meta CLOSED próprio do `AGENT` com flag ligada, desligada e revogada.

A suíte é incorporada ao check canônico PostgreSQL. Testes unitários de projeção
complementam, mas não substituem, a composição HTTP/DB.

## Implantação e homologação humana

O delta foi integrado e implantado pela release API-only
`immutable-23df6798-external-20261220T113341Z`; frontend 4E e worker B6 foram
preservados. Em 21/12/2026, o Owner confirmou que a conversa Demo Moto Entrega,
final sanitizado `3410`, reaparece em **Todas** e **Encerradas** na Inbox
`ADMIN`. A consulta continuou disponível com
`allowAgentOwnClosedConversations` marcada e desmarcada, coerentemente com o
contrato: a flag concede acesso adicional a atendimentos próprios encerrados de
`AGENT`, sem modificar as permissões existentes de `ADMIN`/`SUPERVISOR`.

O frontend e sua composição local de atalhos não foram alterados, porque não
constituíram o primeiro predicado do caso observado. Abertura integral do
histórico e smoke humano de `AGENT` não foram reportados; estes itens permanecem
`NOT_REPORTED` e não são convertidos em aceite implícito.
