# Homologação humana do transporte híbrido no Demo — 26/12/2026

O Owner confirmou a homologação após a reconexão. O escopo é o BOT reativo
do Demo, em API 12A / frontend 4E / worker B6. A leitura do PostgreSQL e dos
logs ficou restrita ao tenant. Esta versão do Result Report usa horários de
Fortaleza e omite identificadores de contato, conta e requisição.

## Diagnóstico inicial

Às 18:09, dois inbounds chegaram pelos dois provedores. A Web Session
persistiu as mensagens e pulou a automação com `automation_disabled`.
A Meta recebeu webhooks com assinatura válida e barrou a automação com
`channel_disabled`. A persistência Meta também estava desligada. Nenhuma
resposta foi gerada.

A conta Meta estava `pending`, com as permissões operacionais desligadas
desde a criação do registro em 20/11. A auditoria registra a remoção de uma
conta anterior em 08/11. O motivo dessa remoção permanece desconhecido. O
[registro 41D](../saas/releases/META_DBFIRST_41D70B53_2026-11-20_DEPLOYED_RETENTION_INCOMPLETE_BUILDER_SANITIZED.json)
indicava regularização qualificada e aguardando autorização. O vínculo do
número e a configuração base estavam presentes, e o snapshot Graph anterior
indicava `CONNECTED / COEXISTENCE`. A mesma conta Web já registrava
`automation_disabled` em 16/12, antes da promoção B6.

## Cenários observados em produção

O Owner habilitou a Meta e operou os controles do Demo no console. Cada
interação abaixo produziu uma única resposta registrada como `SENT`.

| Hora | Condição | Quem processou | Quem enviou e resultado |
| --- | --- | --- | --- |
| 18:40 | Automático, automação Web desligada | Meta. Web persistiu e pulou a automação. | Web. Menu principal. |
| 18:48 | Meta preferida, automação Web desligada, opção 0 | Meta. Web pulou a automação. | Meta. Menu principal. |
| 18:52 | Meta preferida, ambas elegíveis, opção 3 | Web. Cópia Meta deduplicada. | Meta. Setor de Cobrança. |
| 18:54 | Automático, ambas elegíveis, opção 0 | Web. Cópia Meta deduplicada. | Web. Menu principal. |
| 18:56 | Web preferida, ambas elegíveis, opção 1 | Web. Cópia Meta deduplicada. | Web. Setor de Registro. |
| 18:59 | Web preferida, desvinculada pelo celular às 18:58:50, `QR_REQUIRED`, permissões mantidas, opção 0 | Meta. | Meta. Menu principal. Contingência Web→Meta. |
| 19:04 | Web preferida, reconectada às 19:03:06, opção 2 | Meta. | Web. Setor de Fiscalização. Retorno ao transporte preferido. |

O menu CRA-PR pertence ao fluxo institucional de demonstração do próprio Demo.
O status `SENT` comprova o envio registrado. A confirmação técnica de entrega
ou leitura no aparelho ficou fora da matriz.

## Relação com as correções e limites

- As correções dos PRs #467, #469, #471 e #472 tratam conexão e resiliência.
  A sessão Web estava conectada durante o bloqueio inicial.
- O [#509](https://github.com/nosfied/site-re7online/pull/509) rege
  preferência e contingência de envio. A preferência Web permaneceu
  configurada durante a queda e a recuperação.
- O [#511](https://github.com/nosfied/site-re7online/pull/511) foi integrado
  em CA636 e está na composição ativa. A elegibilidade precede a posse da
  mensagem. Quando observada, a segunda cópia foi deduplicada.
- O [#514](https://github.com/nosfied/site-re7online/pull/514) foi integrado
  em B6 e está ativo no worker. A Web passou a processar após o Owner ligar
  a automação, com a conexão em uso.
- #521 e #525 tratam visibilidade de encerradas e projeção gerencial.
  O bloqueio inicial ocorreu na admissão da automação.

A automação da Web governa sua elegibilidade de entrada. Outbound e a
preferência de transporte governam a seleção de envio reativo. Referências:
[política de transporte](../saas/whatsapp-transport-policy.md#primary-transport)
e [Web Session](web-session.md).

O aceite humano cobre os cenários exercitados no Demo. Meta→Web por
indisponibilidade da Meta, campanhas, templates e homologações específicas
de Syer, SECULT ou CRA-PR ficam fora deste aceite. O
[estado canônico](../saas/CURRENT_STATE.md) mantém a frente de relatórios
CRA-PR separada.
