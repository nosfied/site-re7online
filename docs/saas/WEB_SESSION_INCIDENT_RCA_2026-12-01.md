# RCA — indisponibilidade coletiva da WhatsApp Web Session em 30/11/2026

**Estado:** `RCA CONSOLIDADO / GATILHO INDETERMINADO / PREVENÇÃO INTEGRADA E
IMPLANTADA EM 7F8870F4 / PRODUÇÃO RECUPERADA`.

O plano preventivo descrito historicamente neste RCA foi implementado pelos PRs
#467–#472 e promovido em 01/12/2026. Isso não transforma o gatilho externo em
causa comprovada nem reclassifica as limitações da investigação original.

Este registro consolida o RCA original e a investigação complementar. Ele é
sanitizado: não contém números, identificadores físicos de contas, credenciais,
tokens nem conteúdo de mensagens. As evidências privadas originais permanecem
fora do repositório e não são substituídas por este resumo.

## Resumo executivo

Quatro contas Web Session perderam disponibilidade de forma progressiva na noite
de 30/11. O worker produtivo ED74 continuou vivo e tentou reconectar cada conta a
intervalos curtos, mas os handshakes falharam. As quatro contas voltaram a abrir
sessão em 01/12 sem deploy da correção candidata, sem alteração de autenticação e
sem QR.

O gatilho específico não pôde ser determinado. Os dados são compatíveis com uma
degradação comum de protocolo ou upstream, mas isso não constitui causa provada.
As intervenções registradas do Codex no período foram locais ou no GitHub e não
possuem via causal observada para a VPS. O reconnect storm e um defeito interno
que cancelava o alerta recuperável antes do grace period foram comprovados.

## Cronologia e impacto

Todos os horários abaixo usam `America/Fortaleza` (`UTC-03:00`).

| Marco | Horário | Evidência e interpretação |
| --- | --- | --- |
| Primeira oscilação breve | 20:22:47 | Uma conta fechou e reabriu em aproximadamente 8 s. Não iniciou indisponibilidade contínua. |
| Primeiros erros `stream errored out` do período | 20:51:13 | A degradação antecedeu a perda coletiva e ocorreu progressivamente. |
| Uma conta passa a oscilar | 21:02 | Tentativas ainda eram tenant/account-scoped; não houve queda instantânea das quatro. |
| Início dos quatro intervalos contínuos | 21:15:21, 21:15:40, 21:17:42 e 21:21:05 | Cada conta permaneceu em reconnect até a reabertura confirmada. |
| Primeira consulta Codex à VPS | 23:14:05; sucesso read-only às 23:14:22 | Quase duas horas após a primeira perda contínua; não pode ser o gatilho. |
| Recuperação natural confirmada | 09:05:28–09:05:36 de 01/12 | Quatro `connection=open`, sem deploy da candidata e sem troca de autenticação. |

Os intervalos contínuos individualmente observados foram aproximadamente
**11h50m07s**, **11h49m57s**, **11h47m49s** e **11h44m23s**. Os rótulos das
contas foram omitidos deste documento; a correlação nominal permanece somente na
evidência privada.

Na janela agregada de duas horas examinada no banco ocorreram 639 eventos
`connecting`, 642 `reconnecting` e 13 `connected`. Os logs registraram 16 erros
`stream errored out` no recorte relevante. Não houve `loggedOut`,
`connectionReplaced`, `QR_REQUIRED`, conflito de identidade, limpeza de auth nem
mudança administrativa de enablement. O status HTTP exato do primeiro handshake
malsucedido não pôde ser fixado por timestamp; o 405 observado durante o incidente
é evidência operacional, não relógio causal.

## O que foi excluído e o que permanece inconclusivo

O processo ED74 manteve o mesmo PID produtivo desde 15/11 até 01/12 08:18:25; não
há stop, exit, launch ou restart PM2 na janela prioritária de 20h–22h. Symlink,
release, arquivos instalados, dump PM2 e projeções seguras da configuração
permaneceram estáveis. O host apresentava CPU, memória, disco e rede sem saturação
na amostragem disponível; a granularidade de dez minutos não exclui microbursts.

A trilha local autenticada contém 165 comandos na janela prioritária e nenhuma
operação SSH/SCP, PM2, PostgreSQL, sudo ou referência à VPS. CI executou em runner
GitHub-hosted; os testes usaram socket Baileys e PostgreSQL injetados. O primeiro
acesso Codex à VPS ocorreu depois das perdas. Assim, **não foi identificada via
causal entre as operações internas registradas e o incidente**.

O fechamento residual tentou somente `sudo -n true` no contexto efetivo do
executor. A VPS respondeu `sudo: a password is required`. `auth.log`, `syslog`,
`kern.log` e o journal completo de SSH/sudo/rede/firewall permanecem fora da
autoridade de leitura desta sessão. O readback não privilegiado anterior não
encontrou login interativo na janela, mas não exclui ator não interativo ou evento
fora da retenção visível. Este ponto está encerrado como **INCONCLUSIVO POR LIMITE
DE ACESSO**, sem mudança de permissões, sudoers ou retenção.

## Cadeia causal comprovada

1. O gatilho que levou ao primeiro fechamento permanece indeterminado.
2. Sockets fecharam progressivamente e os handshakes subsequentes falharam.
3. ED74 tornou cada conta novamente elegível em ciclos curtos. Isso produziu o
   reconnect storm observado. Não há prova suficiente para afirmar que o storm
   agravou eventual limitação upstream.
4. O alerta recuperável era agendado, mas a tentativa chamava `finishTerminal()`,
   que chamava `onTerminal()` e removia a conexão ativa. Essa remoção cancelava o
   timer pelo caminho `clearRecoverableDisconnectAlertTimer()` antes dos três
   minutos. O defeito impediu o alerta pretendido durante sucessivas tentativas.
5. As sessões voltaram naturalmente. Não foi observada mudança de release,
   configuração, auth ou versão explicitamente registrada que explique a volta.

## Medidas adotadas durante o incidente

- um restart único do worker foi realizado e não produziu recuperação imediata;
- autenticações foram preservadas, sem limpeza, QR ou re-pareamento;
- o PR #469 fixou a prioridade do resolvedor Web e foi integrado;
- uma candidata emergencial integral foi construída, verificada, exportada,
  transferida, instalada inativa e levada até preflight worker-only;
- após a reabertura natural das quatro sessões, a ativação foi suspensa e ED74
  permaneceu selecionado;
- a investigação comparou logs, eventos, PM2, configuração, sysstat, histórico de
  comandos e objetos Git sem alterar produção.

Nenhuma dessas medidas demonstra a causa da recuperação. Em particular, a versão
efetivamente retornada ao ED74 não era registrada; não há base para afirmar que o
resolvedor mudou o valor upstream no instante da volta.

O defeito de alerta existe no worker ED74, no worker A+B, na candidata inativa
anterior e na candidata emergencial. A introdução mais antiga confirmada é o
commit `afdcfb94a5cfc4fcbb98bd78b57d5f3215009799`, de 22/08/2026. O cooldown
integrado no PR #467 e a prioridade de `fetchLatestWaWebVersion` integrada no PR
#469 ainda não estavam selecionados no worker produtivo durante o incidente.

## Correção mínima do alerta

A autoridade temporal deve pertencer ao incidente de indisponibilidade
`tenant/account`, não à tentativa de socket. O mecanismo mínimo reutiliza o JSON
de lifecycle, os eventos de alerta, a configuração SMTP e o loop periódico já
existentes:

1. Acrescentar ao lifecycle Web Session um início durável do incidente, por
   exemplo `disconnectIncidentStartedAt`, gravado somente na primeira transição
   recuperável de um ciclo ainda aberto. Tentativas posteriores preservam o valor.
2. Separar `releaseActiveWebSessionConnectionIfCurrent` da autoridade do
   incidente: terminar uma tentativa libera socket/lock, mas não cancela o grace
   period account-scoped.
3. Em cada descoberta da conta, calcular o prazo restante a partir do início
   durável. Após restart, rearmar somente o restante; se vencido, avaliar e emitir.
4. Usar o fingerprint já existente `tenant/account` e os eventos persistidos de
   `sent`, `failed_*`, `skipped` e `closed` para deduplicação e retry SMTP.
5. Fechar e limpar o incidente somente após `CONNECTED` validado ou disconnect
   administrativo autenticado. Disconnect administrativo não envia alerta de
   indisponibilidade recuperável.
6. Preservar o caminho imediato e terminal de `QR_REQUIRED`; não transformá-lo em
   reconnect. Falhas terminais continuam com sua classificação nominal.
7. Toda leitura e escrita permanece filtrada por `clientId` e
   `channelAccountId`, impedindo interferência entre tenants ou contas.

O campo JSON não exige migration. Não é necessário novo serviço ou scheduler. O
`nextReconnectAt` do PR #467 continua autoridade da próxima tentativa; ele não
deve ser reutilizado como início do incidente porque evolui a cada falha.

### Regressões obrigatórias

- fluxo real `schedule → finishTerminal → onTerminal → várias tentativas → +3 min`
  em relógio controlado, com uma única entrega SMTP simulada;
- timer não cancelado pela liberação da tentativa e nenhuma entrega antes do
  prazo;
- restart entre a primeira falha e o prazo, com reidratação do início durável;
- recovery validado fecha o incidente e impede alerta tardio;
- disconnect administrativo fecha sem enviar;
- `QR_REQUIRED` mantém seu alerta terminal e não entra no reconnect;
- duas contas do mesmo tenant e contas de tenants distintos permanecem isoladas;
- falha SMTP retryable preserva as três tentativas existentes e dedupe; falha
  terminal não é repetida silenciosamente;
- callback de tentativa obsoleta não fecha incidente pertencente à tentativa
  sucessora.

## Confiabilidade do handshake

O PR #469 corrigiu a prioridade do resolvedor para
`fetchLatestWaWebVersion`, com `fetchLatestBaileysVersion` apenas como capacidade
legada. O delta ainda necessário é pequeno e local à factory:

- aceitar somente uma tupla de três inteiros finitos, não negativos e seguros;
- transportar `isLatest` como observação do resolvedor, nunca como autorização
  suficiente nem como promessa do WhatsApp;
- aplicar prazo finito à resolução usando a política operacional interna do
  worker, sem apresentá-lo como limite imposto pelo WhatsApp;
- declarar o fallback: primary ausente, timeout, exceção ou resultado inválido
  permite uma tentativa no resolvedor legado; ambos inválidos produzem a negativa
  nominal `wa_web_version_resolution_failed` antes de criar o socket;
- registrar somente fonte (`wa_web` ou `baileys`), versão validada, `isLatest`,
  duração e classe do resultado; nunca auth, URL privada, headers ou payload;
- classificar falha de handshake separadamente de resolução da versão e conservar
  apenas status/código sanitizado.

Regressões devem cobrir primary válido, `isLatest=false` válido e observável,
tuplas malformadas, timeout, exceção, fallback único, falha dupla, ausência dos
dois resolvedores e logs sem material sensível. Nenhuma atualização indiscriminada
de Baileys é necessária para qualificar esse contrato.

## Detecção individual e coletiva

Hoje há três planos distintos:

- infraestrutura: `/health`, banco, processo, memória, latência e erros;
- aplicação: worker/control endpoint e eventos de runtime;
- função: cada Web Session desejada como `CONNECTED` e observada fora de
  `CONNECTED` por tempo contínuo.

O `internalAlertManager` atual é em memória e só é avaliado quando endpoints de
ops são consultados; portanto, sozinho, não detecta a indisponibilidade funcional
nem sobrevive a restart. A menor evolução é uma avaliação periódica no processo
API já existente, lendo exclusivamente o lifecycle persistido das contas. Ela
reutiliza os eventos e o mailer canônico:

- alerta individual deriva do incidente durável descrito acima;
- alerta coletivo usa fingerprint global por janela e dispara quando mais de uma
  conta desejada `CONNECTED` permanece indisponível além do mesmo grace period;
- a avaliação é independente do lifecycle de um socket específico e não cria
  sockets, QR ou reconexões;
- recuperação resolve os fingerprints; dedupe permanece event-backed;
- métricas expõem apenas contagem, duração, classificação e hashes/referências
  sanitizadas, nunca tenant, telefone ou conteúdo.

Antes de implementação deve ser escolhido um único ponto de agendamento já
existente e ativo na API; se nenhum possuir lifecycle/ownership adequado, a
decisão deve voltar ao Owner. Não se justifica criar um serviço separado com as
evidências atuais.

## Artefatos reutilizáveis e candidatas

São reutilizáveis: cooldown tenant/account do PR #467; coordenador de tentativa;
lifecycle JSON; eventos persistidos e fingerprint de alertas; retry/dedupe SMTP;
factory e testes do PR #469; métricas e mailer canônicos; fake socket, relógio e
Prisma injetados; control plane worker-only e autoridades de retorno ED74.

A candidata anterior baseada em `236a527c` permanece instalada e inativa, mas é
**superseded para o incidente 405**, pois não contém a correção do resolvedor. A
candidata emergencial baseada no merge `02a31a98ba9126d50159cf841a070cf31daf13e4`
permanece instalada, inativa e disponível como contingência; não deve ser ativada
nem retirada por este RCA. ED74 continua selecionado enquanto a produção está
estável. Qualquer retirement futuro exige autoridade própria e não integra esta
proposta.

## Próxima ação suficiente

Abrir uma única frente versionada, sem deploy, que implemente conjuntamente a
autoridade durável do incidente, as regressões reais do alerta, o contrato de
resolução/fallback da versão e a avaliação coletiva reutilizando a API existente.
Antes de merge, executar as suítes dirigidas com SMTP simulado, socket falso,
restart/reidratação e isolamento tenant/account. Só depois decidir se a candidata
emergencial será sucedida por novo build worker-only ou preservada apenas como
contingência.

Este documento não autoriza build, instalação, preflight, activate, restart,
`pm2 save`, migration, QR, mensagem experimental ou retirement.

## Autoridades de evidência

As fontes privadas foram preservadas sob suas custódias originais. Para permitir
readback sem publicar conteúdo, este RCA vincula apenas os hashes já autenticados:

- histórico de execução Codex: SHA-256
  `e233b7bc01bdc789c2df252d26af28e6343a6f30a2e6d31e731253d8009e5f15`;
- log stdout preservado do worker: SHA-256
  `7b34bd45f23690b5b8df32adbe9b4e315e2dd71bd9d480c88af0d6c31022a052`;
- log stderr preservado do worker: SHA-256
  `9dac5a1bbbeb46d1b0d1f455b2cb8598f0453c3682e6b04250cadfc0fd5b6b35`;
- entrypoint compilado ED74 observado: SHA-256
  `796597dbfd629354f458db7b0176d6f93b238f1243cb20600d49ec180478b393`.

Os hashes autenticam os bytes, mas não ampliam a autoridade de acesso nem tornam
as evidências privadas parte deste repositório.
