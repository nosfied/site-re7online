# WhatsApp Transport Policy

This document defines the Converta product policy for WhatsApp routing across Meta Cloud API, Web Session and hybrid tenants.

## Product Principles

End users work with product actions:

- Responder
- Iniciar conversa
- Enviar modelo
- Campanha

They should not need to understand provider names, phone number ids, primary transport or channel account internals. Provider diagnostics and transport switching belong to the internal admin console.

Routing follows this precedence:

1. Hard operation requirement.
2. Tenant intent policy.
3. Allowed operational override.
4. Real provider capability and readiness.

The platform must never silently fail over after a send failure. If the selected valid provider fails, the operation fails with a typed error and an auditable provider result.

## Tenant Modes

Tenant mode is derived from durable configured capability plus explicit routing enablement, not from transient runtime readiness and not from tenant hardcode.

Configured capability answers which transports are intentionally enabled for the tenant:

- Meta Cloud: tenant has an active Meta configuration or provider-confirmed legacy Meta phone mapping.
- Web Session: tenant has an enabled Web Session `ChannelAccount` and the `whatsappWebSession` feature enabled.

Routing enablement answers whether a configured transport is allowed to participate in product routing:

`TenantOperationalConfig.config.whatsappTransports = { meta: { enabledForRouting }, webSession: { enabledForRouting } }`

Tenants without this explicit policy keep backward-compatible defaults:

- Meta defaults to enabled for routing when Meta is durably configured and not administratively removed.
- Web Session defaults to enabled for routing only under the previous safe durable semantics, including `runtimeEnabled=true`.

After an internal admin explicitly changes a transport policy, that value is authoritative. A transport may remain technically configured and runtime-ready while disabled for routing.

Runtime readiness answers whether each configured transport is currently usable:

- Meta Cloud readiness depends on current Meta configuration/readiness evidence.
- Web Session readiness depends on connected lifecycle, auth, status, `outboundEnabled`, and worker/runtime state.

Modes:

- `WEB_ONLY`: Web Session is intentionally configured and Meta Cloud is absent or intentionally removed.
- `CLOUD_ONLY`: Meta Cloud is intentionally configured and Web Session is absent or intentionally disabled/removed.
- `HYBRID`: Meta Cloud and Web Session are both intentionally configured.
- `NONE`: no WhatsApp transport is enabled for routing.

Runtime failure does not change mode. A `HYBRID` tenant with Web Session temporarily unable to send remains `HYBRID`. The local reactive contingency below distinguishes a persisted, pre-submission inability (`DISCONNECTED`, `QR_REQUIRED`, `CONNECTING`, `RECONNECTING` or `ERROR`) from unknown readiness or policy denial; it does not change configured mode.

Mode transitions are explicit administrative decisions. A tenant may move between `WEB_ONLY`, `CLOUD_ONLY` and `HYBRID` by enabling or disabling configured transports for routing, without tenant recreation, contact recreation, conversation migration, history loss, Meta re-onboarding or Web Session re-pairing when the underlying configuration remains valid.

CRA-PR may start in `HYBRID` to accelerate rollout with customer authorization and later move to `CLOUD_ONLY`. SECULT-PE must remain compatible with future `WEB_ONLY`, `HYBRID` or `CLOUD_ONLY` operation. These are operating examples, not code rules.

CRA-PR is also the current validated example of a DB-backed tenant that must not
require a legacy `.data/tenants.json` entry for admin tenant operations. This is
a configuration-source rule, not a transport-routing rule: transport mode still
comes from durable DB/tenant capability and explicit routing policy, while
`tenants.json` remains compatibility fallback only.

## Routing Intents

Canonical routing decisions should be made by intent rather than scattered provider checks. Current product intents include:

- `INTERACTIVE_REPLY`
- `CONTACT_START_FREEFORM`
- `TEMPLATE`
- `CAMPAIGN`
- `SCHEDULED_TEMPLATE`
- `FLOW_INTERACTIVE`
- `ADMIN_TEST`

## Hard Routing Rules

The following operations are Meta Cloud only:

- `TEMPLATE`
- `CAMPAIGN`
- `SCHEDULED_TEMPLATE`
- Mass or bulk send

Campaigns must never route through Web Session. A Meta campaign/template failure must never fall back to Web Session.

If Meta Cloud is disabled for routing, templates, scheduled templates, campaigns and mass sends are unavailable even when Meta credentials still exist. The platform must return an explicit disabled or unavailable result and must not route those operations through Web Session.

## Template Category Policy

Template category authorization is tenant-scoped and independent from transport routing.

The canonical storage is:

`TenantOperationalConfig.config.whatsappTemplatePolicy = { allowedCategories: ["UTILITY", "MARKETING", "AUTHENTICATION"] }`

When `whatsappTemplatePolicy` is absent, the tenant keeps the previous unrestricted behavior for backward compatibility. When it is present, the allowlist is authoritative. An explicit empty allowlist means no template categories are enabled for sending.

The category used for authorization is the current provider-confirmed Meta category:

- `Template.category`: effective/current Meta category.
- `Template.submittedCategory`: category requested by the tenant or operator when submitted.
- `Template.wasRecategorized`: audit signal that Meta changed the category.

If Meta reclassifies a template from `UTILITY` to `MARKETING`, and the tenant only allows `UTILITY`, the template can remain approved and visible but must be disabled for use. The platform must block direct template send, campaign send, campaign test-send, scheduled campaign send and any other approved-template send path with `template_category_not_allowed`. It must not automatically expand the tenant allowlist and must not fall back to Web Session.

The internal admin console may edit the allowlist and must audit updates through `whatsapp.template_category_policy.updated`. Normal tenant users only see allowed categories for new template requests. Existing templates outside the allowlist remain visible with a user-facing blocked reason.

Category authorization is not the same as component-format support in the current editor. The generic tenant template editor supports freeform text templates for `UTILITY` and `MARKETING`. `AUTHENTICATION` remains a valid tenant policy category, but Meta authentication templates require the specialized OTP component model (`BODY` security recommendation, optional expiration footer and OTP buttons) and must not be faked as a freeform body with `{{1}}`.

Before submitting a generic text template to Meta, the platform validates common format failures locally: malformed placeholders, non-sequential variables, missing examples and dangling variables at the beginning or effective end of the body. A trailing variable followed only by punctuation or whitespace is treated as dangling. When Meta still rejects a submission, the platform stores only safe provider diagnostics, such as code, subcode, user message, details and trace id. Tokens, secrets and raw Authorization data must never be persisted.

## Hybrid Default

For `HYBRID` tenants:

- Inbound may arrive through Meta Cloud and/or Web Session and must converge to the canonical Conversation.
- Interactive replies prefer Web Session when policy and readiness allow it.
- Reactive freeform replies prefer Web Session when policy and readiness allow it.
- Flow/chatbot reactive replies use Web Session when technically compatible with the intent.
- Templates, campaigns and scheduled templates use Meta Cloud.
- Contact-start freeform is blocked by default.

### Real-World Hybrid Homologation

Status: CLOSED / REAL VALIDATED.

Current audit note, 2026-09-13: this contract remains closed at production HEAD
`ca34e123c72de2e96f0dcff27b4e17f29e5b630b`. No active backlog item should
reopen passive HYBRID routing, fresh-flow E2E, Meta duplicate dedupe,
Lead/P2002 reconciliation, claim-before-downstream recovery or exactly-once
coexistence without new production evidence.

Demo continuity update, 2026-09-15: transport health must remain independent.
The prior Demo Meta Cloud restriction evidence from 2026-09-14 is preserved as
external-provider history, but current `meta:readiness` for `demo-converta`
returns `WARN` without `FAIL`/`WAITING_EXTERNAL`. Demo Web Session had a separate
historical `QR_REQUIRED` event at 2026-09-13T22:40:23Z with
`action=auth_clear`; after re-pairing on 2026-09-14 it is currently
`CONNECTED` for `****5328`. No runtime should infer Meta recovery/failure from
Web Session state or infer Web Session health from Meta state.

Validation baseline:

- production HEAD: `08598293c1cc15360b5cfe02a21a779c8a040dec`;
- controlled tenant: `demo-converta`;
- mode: `HYBRID`;
- primary override: `AUTO` / null;
- approved Meta template: `data_exame`.

The validated real sequence was:

1. Inbox template outbound used Meta Cloud.
2. Recipient reply was delivered by both Meta Cloud and Web Session.
3. Hybrid inbound dedupe produced exactly one canonical inbound message.
4. Post-reply Inbox freeform used Web Session.

Validated matrix:

```text
HYBRID + template
-> META_CLOUD

recipient reply
-> Meta Cloud and Web Session may both deliver
-> logical dedupe = 1

HYBRID + post-reply freeform
-> WEB_SESSION

Meta usage:
template = 1 logical Meta usage event stream
Web Session freeform = 0 Meta usage
```

Observed controls:

- canonical template outbound count: 1;
- template timeline entries: 1;
- Meta status reached `read`;
- Web Session template outbound: no;
- Web Session echo observed for the Meta template: yes;
- Web Session echo duplicate: no;
- recipient reply canonical inbound count: 1;
- recipient reply timeline entries: 1;
- duplicate flow/bot effect after reply: no;
- freeform canonical outbound count: 1;
- freeform timeline entries: 1;
- freeform duplicate outbound: no;
- freeform Meta echo: no;
- freeform recipient receipt observed through Web Session;
- conversation continuity: pass;
- service cycle/protocol continuity: pass;
- multitenant isolation: pass.

The literal freeform body used in the real validation is not a product requirement. The requirement closed by this validation is provider selection: post-reply freeform in `HYBRID` / `AUTO` used Web Session.

### Hybrid Claim Recovery Semantics

Status: SUPERSEDED ON 2026-12-15 BY THE ELIGIBILITY-BEFORE-OWNERSHIP CORRECTION BELOW.

Hybrid inbound exactly-once uses a tenant/sender/stanza logical claim before provider-specific
downstream processing. The claim means "this logical WhatsApp message has an elected provider",
not "all downstream effects are complete".

Resilience rule:

- successful canonical processing records a durable logical-message completed marker;
- downstream failure after a claim records a retryable failure marker;
- only the same winning provider may retry when retryable failure exists and no completed
  marker exists;
- the losing provider remains suppressed and is never promoted as implicit fallback;
- once completed exists, same-provider replay and cross-provider duplicate are suppressed.

This preserves Hybrid exactly-once while closing the claim-before-downstream failure window
where a transient storage/runtime failure could otherwise leave a logical inbound permanently
claimed but not fully processed.

Production validation on 2026-09-10, using `demo-converta` as the controlled
Hybrid mirror, confirmed the normal lifecycle for a real inbound from `****9614`:

- Web Session won the logical claim;
- the same logical fingerprint received a completed marker;
- the later Meta delivery was suppressed as the losing provider;
- canonical inbound count remained one;
- canonical outbound count remained one;
- passive bot/customer response used Web Session;
- no cross-provider fallback, P2002, duplicate Lead or identity corruption was observed.

### Hybrid inbound automation ownership — PR #511 deployed with CA636

The 4E release validation proved the outbound preference policy, but did not exercise a
same-stanza race where the first provider was administratively ineligible. A later Demo
incident showed that persistence and automation ownership were coupled: disabled Meta could
win the logical claim before its policy denial, preventing an operational Web copy from
running. This is a functional regression discovered after the terminal 4E homologation; it
does not rewrite that release's authenticated deployment history.

Inbound observation/persistence and automation ownership are now distinct decisions. A
provider may persist an inbound only when `inboundPersistenceEnabled` permits it, but it must
also prove tenant, account, runtime, automation, outbound/readiness and identity eligibility
before acquiring automation ownership. An ineligible provider cannot create, clear or mutate
runtime, run a flow, submit outbound or publish logical automation completion.

The existing tenant/sender/stanza Event ledger remains the single arbitration authority.
PostgreSQL transaction advisory locking serializes election. Cross-provider takeover is
limited to one proven pre-effect failure with no completion, runtime-effect fence or provider
I/O fence. Runtime mutation, outbound admission/provider I/O and ambiguous outcomes are
fail-closed. Outbound transport preference remains governed independently by the reactive
policy below; campaigns, templates and schedules remain Meta-only.

## Contact Start Via Web Session

An operational Web Session does not automatically allow `Contact -> Iniciar conversa` from CRM/Contacts.

This action is controlled by:

`TenantOperationalConfig.config.allowInteractiveContactStartViaWebSession`

Default:

`false`

When false:

- freeform Contact Start via Web Session is blocked;
- if Meta Cloud is operational, the product should guide the user to a permitted template/model flow;
- no Contact, Lead, CCI or historical Conversation data is changed.

When true:

- Contact Start may use canonical identity resolution;
- it may create or continue the canonical Conversation;
- it may send freeform through Web Session when Web Session is the selected valid transport.

Only the internal admin console should change this flag. Changes must be audited with previous value, new value, actor and timestamp.

## Mode Policies

### WEB_ONLY

- Interactive reply: Web Session.
- Contact-start freeform: Web Session only if `allowInteractiveContactStartViaWebSession=true`.
- Template: unavailable.
- Campaign: unavailable.
- Mass send: unavailable.

### CLOUD_ONLY

- Inbound: Meta Cloud.
- Interactive reply: Meta Cloud under Meta rules.
- Freeform inside the customer-service window: allowed only when Meta permits it.
- Freeform outside the window: template required.
- Contact Start: Meta/template policy.
- Template and campaign: Meta Cloud.

### HYBRID

- Interactive reply: Web Session by default where allowed.
- Unknown availability, policy denial and ambiguous submitted results fail explicitly. The local reactive contingency below permits pre-submission Meta selection only for a persisted Web inability, compatible identity and a legitimate open window; the tenant remains `HYBRID`.
- Contact-start freeform: blocked unless explicitly enabled.
- Template and campaign: Meta Cloud.
- Explicit primary transport may influence only intents where policy allows provider choice.

Configured mode template matrix:

- `META_ONLY` / `CLOUD_ONLY` + template -> Meta Cloud.
- `WEB_ONLY` + template -> blocked.
- `HYBRID` + template -> Meta Cloud.
- `NONE` + template -> blocked.

There is no Meta-to-Web fallback for template sends.

## Primary Transport

`TenantOperationalConfig.config.whatsappPrimaryTransport` remains supported. Prospectively from the PR #509 Owner decision, it is a preferred transport for reactive intents that permit provider choice, not a universal routing law or an exclusive transport selector.

It is used for diagnostics, contingency, controlled preference and temporary Cloud-first/Web-first operation. The persisted key is unchanged.

The override values are:

- `AUTO`: no `whatsappPrimaryTransport` value. Interactive routing follows the configured tenant mode without an explicit preference.
- `META_CLOUD`: stored as `whatsappPrimaryTransport="meta"`.
- `WEB_SESSION`: stored as `whatsappPrimaryTransport="web_session"`.

Selecting an explicit preference is allowed only when that transport is enabled for routing. Returning to automatic selection must be available from the internal admin console without manual backend intervention.

For `INTERACTIVE_REPLY`, `PROTOCOL_NOTICE` and `REACTIVE_AUTOMATION` in a genuinely `HYBRID` tenant, the preferred transport is used while ready. Before any provider I/O, an operationally unavailable preferred transport may yield to the configured, ready and identity-compatible alternative. Routing disablement, policy blocks, unknown/stale evidence and identity conflict are denials, not contingency authority. Recovery of the preferred transport restores it automatically without configuration mutation.

Web-to-Meta contingency uses the persisted Web lifecycle authority and all existing routing, identity and window gates. Meta-to-Web remains fail-closed until the persisted Meta readiness authority defines a reviewed freshness contract; configured identity alone is not health evidence, and routing never performs a Graph probe merely to choose a provider.

The Owner confirmed [the Demo scenarios exercised on 2026-12-26](../whatsapp/HYBRID_DEMO_HUMAN_ACCEPTANCE_2026-12-26.md),
including Web-to-Meta contingency at `QR_REQUIRED` and automatic return to the
preferred Web transport after reconnection.

Hard operation requirements have precedence. For example:

- `primary=WEB_SESSION` and `CAMPAIGN` still routes to Meta Cloud.
- `primary=WEB_SESSION` and `TEMPLATE` still routes to Meta Cloud.
- A Meta failure or ambiguous result after provider I/O never permits Web fallback.
- Contact Start without a reactive intent retains strict primary behavior.

## User-Facing Transparency

Normal `/app` UI should speak in product terms:

- Responder
- Iniciar conversa
- Enviar modelo
- Campanha

It should not expose provider pickers, phone number ids, WABA ids, ChannelAccount ids, `waId`, transport names or readiness internals.

The internal `/admin` console may display:

- mode: `WEB_ONLY`, `CLOUD_ONLY`, `HYBRID`;
- technical configuration: whether assets or sessions exist;
- enabled for routing: explicit policy toggles;
- WhatsApp Business App state where relevant;
- Meta Cloud readiness;
- Web Session state;
- interactive routing;
- template/campaign routing;
- Contact Start via Web policy;
- operational primary override.

The admin console should group actions by intent:

- Policy, non-destructive: transport routing toggles, primary override and Contact Start via Web policy.
- Technical: Meta onboarding/reconfigure and Web Session pair/reconnect.
- Destructive: Meta binding removal, Web identity release and channel account removal.

## Meta Billing Readiness

Meta Cloud billing evidence is separate from operational messages and from RE7 customer selling price.

The current implementation records sanitized, tenant-scoped usage evidence in `Event` through:

- `meta.usage.estimated`
- `meta.usage.updated`
- active-message delivery billing events
- receptive session events

Provider status/pricing metadata is authoritative when available. Repeated `sent`, `delivered` and `read` webhooks must not charge the same provider message more than once.

Web Session outbound must not create Meta cost events.

## October 1, 2026 Pricing Readiness

Starting October 1, 2026, the working product assumption is that Meta Cloud outbound service messages may become billable per message even inside the 24-hour customer-service window.

The 24-hour window remains important for eligibility and freeform policy, but it must not be used as a blanket suppression for Meta outbound billing evidence after the effective date.

The system must be able to report, by tenant and period:

- outbound Meta service messages;
- utility, marketing and authentication messages;
- non-billable/free messages;
- estimated Meta cost where known;
- unknown cost counts where rates are not available;
- cost by Conversation, department and tenant where data is available.

## Rate Card

Rates must be versioned by:

- market;
- category;
- currency;
- effective date range;
- source;
- version.

Do not hardcode unofficial October 2026 rates. If a financially authoritative cost ledger requires rate version tables, implement it as an additive schema migration in a separate gated change.

## First Utility Template

Do not submit a template as part of this policy work.

Prepared future template:

- name: `retomar_atendimento`
- category: `UTILITY`
- language: `pt_BR`
- body: `Olá, {{1}}. Estamos entrando em contato para dar continuidade ao seu atendimento referente a {{2}}. Para continuar, responda a esta mensagem.`


## Reactive contingency — 05/10/2026, LOCAL VALIDATED / NOT DEPLOYED

[Implementation, exact artifacts, tests and limits](../reviews/automation-freeform-window-release-af26/REACTIVE_TRANSPORT_CONTINGENCY_LOCAL_2026-10-05.md).
This dated delta supersedes only the unconditional reactive-unavailability rule above; the historical homologation remains evidence of its original version.

`resolveEffectiveWhatsappOutboundTransport` now receives the intent `INTERACTIVE_REPLY`, `PROTOCOL_NOTICE` or `REACTIVE_AUTOMATION`. Inbox text/canned/media, protocol and DB-backed reactive chatbot/IA share this policy. The inbound winner remains identity/history evidence and is not alone the outbound selector.

| Selection | Reactive submission |
| --- | --- |
| Explicit Web preference, Web ready | Use Web. |
| Explicit Web preference, Web operationally unavailable before I/O | Meta may be selected for an allowed reactive intent when every routing, identity and window gate passes. |
| Explicit Meta preference | Use Meta while ready; Meta-to-Web remains fail-closed until a fresh semantic Meta-unavailability authority is approved. |
| HYBRID/AUTO, Web ready | Web remains the existing preference. |
| HYBRID/AUTO, Web persistently unable before submission (`DISCONNECTED`, `QR_REQUIRED`, `CONNECTING`, `RECONNECTING` or `ERROR`) | Meta may be selected before submission, only when routing is enabled and the existing hybrid resolver proves the same authorized public identity, without conflict/replacement. |
| Unknown/inconsistent availability, disabled account/feature/transport, or missing identity | Deny; these are not evidence authorizing contingency. |
| Timeout, rejection or uncertain result after submission | Preserve the single attempt; no alternate send or automatic retry. |
| Closed/expired/unproven window | Deny both transports for this reactive path. |

The inability authority is the selected account's persisted lifecycle, not a connectivity probe, HTTP timeout or missing flag. `outboundEnabled=false`, disabled account/feature/runtime and inconsistent state remain policy/authority denials rather than fallback triggers. Immediately before provider I/O, reread the same tenant/client identity, routing decision, the exact prepared Web account or Meta credentials, and runtime window. A disabled/replaced prepared account or changed credential denies submission, even if another account on that provider is ready. Require a real `lastInboundAt`, an open, unexpired window and inbound within 24 hours. A changed decision denies this attempt instead of selecting another provider. Automation also revalidates its existing runtime fence. No lock spans provider I/O; intervention after submission cannot cancel a provider call already accepted. When Web returns to `CONNECTED`, AUTO selects it again without administrative mutation.

Campaigns **Manual/avulsa**, **Audiência CRM** and **Importação CSV**, including internal recipient variants, immediate/grouped/scheduled execution, remain Meta-only. Approved-template policy, category gates and the separately approved contact-start Web exception are unchanged. This delta neither grants that exception nor creates inbound/window/configuration.

Meta's [official messaging policy](https://whatsappbusiness.com/policy/) ties free-form replies to the 24-hour window opened/reset by user messages and requires approved templates outside it. This project additionally imposes the same legitimate-window gate on its reactive Web path; that is a project contract, not a claim that Meta specifies this routing implementation. Baileys' [maintainer documentation](https://github.com/WhiskeySockets/Baileys/blob/master/README.md) describes connection lifecycle; the conservative persisted-observation criterion and no-retry policy above are project choices. Provider acceptance, SENT, DELIVERED and READ remain distinct.

Audit addendum (review of b8365780, LOCAL VALIDATED / NOT DEPLOYED): existing outbound payloads and send/failure events retain `routingDecision` with only intent, effective provider, configured mode and resolver reason. Protocol notice events retain the same decision; Inbox text/canned/media records use the selected decision. Reactive Meta failures are reported as `meta_send_failed`, Web failures as `web_session_send_failed`, from the submitted provider, without a second submission. These fields contain no credentials, account identifiers or message content. This does not change routing, eligibility, retries or SENT/DELIVERED/READ semantics.
