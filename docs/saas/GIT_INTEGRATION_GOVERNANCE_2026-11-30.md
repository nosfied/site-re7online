# Governança mínima de integração Git

Leitura não destrutiva em 30/11/2026 da branch canônica
`review/campaign-recovery-20260926`:

- HEAD `65e94dacfe808910876c3d7383955ef4d1eced30`, tree
  `4e630887809b3690dec997ffcb0d7a5fe89194d9`;
- autoria e committer correspondem à conta `nosfied`, mas o commit terminal está
  `unsigned`/`verified=false`;
- a API do GitHub informa `protected=false`, status checks sem enforcement;
- o workflow CI possui quatro jobs, porém essa branch não os exige por proteção;
- o merge terminal possui dois pais legítimos; isso não é defeito nem deve ser
  reescrito.

## Proposta mínima — não aplicada

1. Proteger a branch canônica e exigir pull request com revisão independente.
2. Exigir os quatro checks da CI no HEAD que será integrado e invalidar aprovação
   após novo push.
3. Exigir conversa resolvida e impedir force-push/deletion da branch canônica.
4. Para commits futuros, usar identidade de autoria vinculada à conta e assinatura
   verificável (SSH, GPG ou assinatura oferecida pelo GitHub). Não reescrever o
   histórico unsigned.
5. Registrar no relatório de integração PR, HEAD aprovado, tree, run da CI,
   decisão do Owner e SHA do merge; reabrir o merge e seus pais após a operação.

Alterações de ruleset, chaves, assinatura, permissões ou conta exigem autorização
específica. Este documento não as executa e não substitui revisão independente.
