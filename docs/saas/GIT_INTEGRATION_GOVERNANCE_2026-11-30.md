# Governança canônica de integração Git

**Status: PROTEÇÃO APLICADA / ASSINATURA SSH QUALIFICADA / VIGENTE EM 30/11/2026**

## Identidade e escopo

- Repositório: `nosfied/site-re7online`.
- Branch canônica: `review/campaign-recovery-20260926`.
- Baseline desta consolidação: HEAD
  `c3dbbf6aeca8045f4beee694ef12f3a3abf53e22`, tree
  `0c2883be5abf4e80b99278f5901b487430e92902`.
- A referência remota deve ser reaberta antes de toda integração; a baseline acima
  não congela o HEAD futuro.
- Esta governança não muda `main`, não identifica release produtiva e não autoriza
  deploy.

## Proteção efetiva

O readback público independente confirmou `protected=true`,
`enforcement_level=everyone` e os quatro checks obrigatórios, todos publicados
pelo GitHub Actions App `15368`:

1. `CSV recovery and tenant isolation`;
2. `Backend build`;
3. `Frontend build and lint`;
4. `Repository contracts`.

Vercel não é check obrigatório dessa branch. O Owner confirmou também exigência
de pull request e branch atualizada, resolução de conversas, enforcement para
administradores, proibição de force-push e exclusão, preservação de merge commit
e `Require signed commits`. O campo específico de assinatura não estava exposto
no readback público independente; por isso a confirmação administrativa do Owner
e a prova remota de assinatura são registradas separadamente.

A revisão arquitetural independente e a autorização expressa do Owner continuam
controles do processo Converta. Elas não devem ser descritas como aprovação formal
de uma segunda conta imposta pela plataforma quando essa identidade não existir.

## Procedimento de integração

1. partir da ref canônica remota autenticada em worktree isolada;
2. produzir somente o delta autorizado, sem alterar o checkout principal;
3. assinar todo commit de implementação/documentação;
4. publicar uma branch exclusiva e abrir um único PR;
5. exigir os quatro checks no HEAD exato e branch atualizada;
6. resolver conversas e registrar a revisão arquitetural independente;
7. obter decisão explícita do Owner;
8. integrar por merge commit canônico, sem squash, rebase ou force-push;
9. reabrir merge, pais, tree, assinatura e CI;
10. retirar referências/worktrees temporárias somente por procedimento autorizado.

Os checks do GitHub têm consistência eventual. Depois de publicar um HEAD, o
executor consulta execuções e check-runs vinculados ao SHA exato antes de tentar
novo evento. Ausência transitória não autoriza commit vazio, push sem mudança,
branch auxiliar ou repetição cega; somente uma transição legítima e fundamentada
do próprio PR ou `workflow_dispatch` único já autenticado pode ser usada quando
o evento automático realmente não ocorreu.

Exceção administrativa é fail-closed e delimitada: não pode desabilitar proteção,
checks ou assinatura para contornar um bloqueio. Recuperação autentica primeiro o
estado remoto e preserva evidências antes de qualquer efeito.

## Assinatura SSH dedicada

- Chave pública: `/home/deifson-oliveira/.ssh/id_ed25519_converta_signing.pub`.
- Fingerprint: `SHA256:pTf5ON498wOhh75RLahIc+uyZY+7R48U+zupUgbmerQ`.
- Configuração somente local do repositório:

```text
gpg.format=ssh
user.signingkey=/home/deifson-oliveira/.ssh/id_ed25519_converta_signing.pub
commit.gpgsign=true
```

A chave privada dedicada permanece `0600`, protegida por passphrase e separada da
deploy key `~/.ssh/id_ed25519`, que não foi alterada. O desbloqueio permitido é
interativo e local:

```bash
ssh-add /home/deifson-oliveira/.ssh/id_ed25519_converta_signing
```

Passphrase não pode entrar em argumento, log, arquivo ou automação. Se o agente
não possuir a chave desbloqueada, a operação para; não se desativa
`commit.gpgsign`.

## Prova remota

O commit vazio isolado
`102f16e35733b2a5d5ee3f19bcab8170e18b01ba`, sobre a mesma tree da baseline, foi
assinado pela chave dedicada. A API GitHub retornou `verification.verified=true`,
`verification.reason=valid` e autoria vinculada a `nosfied`. A branch e a worktree
temporárias foram retiradas por CAS sem alterar a branch canônica.

Custódia administrativa da prova:

- receipt terminal SHA-256
  `8fe68e599fd531278e603c9cfeada0ecaa346d521809b1c77f794308d5144c79`;
- journal SHA-256
  `ebd3ccea5fbdf887e6d9ef3bc05fa2d907645a76cf9615ddfe41be151ef43593`;
- evidência API SHA-256
  `9c5f2784d5d155eb91b19f3695cba37cc37c60b4810ef6300767573082d75f07`.

O receipt histórico
`c78f6aaf5f2cd13a55342a4ee64bff08ab67d535154ca6e64fe71f273cfb7c37`
fotografa a proposta anterior à aplicação das proteções e não prevalece sobre o
estado efetivo acima.

## Limites

Não reescrever commits históricos sem assinatura, não exportar chave privada, não
alterar configurações globais e não usar assinatura GitHub de merge como
substituto silencioso da assinatura dos commits de implementação. Toda mudança de
ruleset, permissões, checks, identidade ou chave exige qualificação e autorização
administrativa próprias.

## Continuidade após interrupção e CI remota

Depois de reboot, perda de worktree ou falha de rede, reconciliar branch, HEAD,
tree, assinatura, status remoto, checks e processos antes de retomar. Assinatura
SSH do commit e autenticação usada para publicá-lo são autoridades distintas.
Ausência transitória de checks não autoriza commit vazio, branch/PR redundante,
alteração de workflow ou transferência automática do disparo ao Owner. Consultar
primeiro os eventos e checks do HEAD vigente e reutilizar o mecanismo normal já
comprovado; `workflow_dispatch` é fallback autenticado, não procedimento padrão.
