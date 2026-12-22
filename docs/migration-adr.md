# Upgrading MaaS to standalone Praxis

Architecture decision / Proposed / 18 December 2026.

The upgrade to standalone Praxis is forward-only. All MaaS tenants on a cluster move together. If any tenant cannot migrate, MaaS and AI Gateway stay on 3.6 while other components can upgrade independently.

## Problem

Red Hat OpenShift AI (RHOAI) 3.6 uses Envoy external processors and Red Hat Connectivity Link (RHCL) for inference. Model limits attach to individual routes. Replacing those routes with a single forwarding route requires another way to enforce each model’s access rules and quota.

RHOAI 3.7 excludes both the legacy Inference Payload Processor (IPP) and [Praxis as an Envoy external processor](context.md#why-standalone-praxis). Restoring the 3.6 routes alone cannot restore the previous data plane.

## Decision

The RHOAI Operator runs preflight against every `AITenant`, including the default tenant. A failed or incomplete check keeps MaaS and AI Gateway on 3.6. When all tenants pass preflight, the Operator upgrades both components automatically. Once the upgrade starts, recovery proceeds on Praxis. There is no per-tenant opt-in or rollback.

Each tenant has one standalone Praxis deployment. The **Praxis Policy Engine (PPE)** runs inside the proxy and enforces access and quota for the requested model. The Istio Gateway keeps the public URL and forwards inference and the public MaaS API to Praxis. The API retains its own permissions and incurs no inference charge.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/upgrade-preflight-dark.svg"><img src="figs/upgrade-preflight.svg" alt="One blocked tenant keeps MaaS and AI Gateway on 3.6. Once all tenants qualify, they move together. KServe upgrades independently."></picture>

The proposed hold keeps both 3.6 controllers reconciling while KServe upgrades. The Operator’s ability to hold both components and their compatibility with KServe 3.7 still need verification.

### Fresh installs and upgrades

New tenants on the 3.7 stack start on Praxis. For upgrades, the Operator checks every existing tenant while 3.6 still serves requests.

## Upgrade eligibility

Preflight checks whether 3.7 can serve each tenant’s models with the same access rules and configured limits. The RHOAI Operator compares the installation and tenant configuration with the [configurations qualified for the release](acceptance.md#release-qualification).

MaaS skips reconciliation for resources marked `opendatahub.io/managed=false`. Check the live filters and policies as well. Some resources carry this annotation by default, and administrators can create policies without it.

| Preflight finding | Effect on the upgrade |
|---|---|
| Known blocker | A custom or locally modified `EnvoyFilter` on a tenant Gateway blocks migration for all tenants. Remove the custom filter or restore the platform filter to its expected 3.6 configuration before retrying. |
| Policy customizations (under review) | Check custom or locally modified Kuadrant `AuthPolicy`, `TokenRateLimitPolicy` and `RateLimitPolicy` resources that affect tenant inference. Can 3.7 preserve the access rules and limits they enforce? |
| Other candidates | [Examples](migration.md#candidate-checks) include resources excluded from reconciliation, tenants still using IPP, network policies that exclude the proxy and manually installed Batch policies. Which of these should block the upgrade remains open. |
| Dashboard compatibility (under review) | The legacy usage dashboard and custom Prometheus queries may lose data if the `subscription` label disappears. The default MaaS dashboards read Loki usage logs. Should preflight warn administrators and provide migration guidance, or block the upgrade? |
| Advance notice | If a [one-time usage reset](migration.md#when-balances-cannot-transfer) is necessary, preflight warns admins which subscriptions could receive extra tokens in the current window. |

The Operator reports all blockers together. Each entry names the tenant and resource, explains the incompatibility and gives the [corrective action](migration.md#blocked-preflight).

Until traffic moves, the platform must recheck affected configurations or prevent conflicting changes. Stops and access revocations take effect immediately. Once the upgrade starts, resolve new blockers on 3.7 and repeat the affected [readiness checks](#praxis-readiness-for-automatic-cutover) before delegating routing.

AGC configures provider routing for external models in the tenant `Proxy`, as the [external model ADR](https://github.com/opendatahub-io/architecture-decision-records/pull/191) proposes. MaaS reads the readiness of an external model from `ExternalModel` status once its direct route is gone. [External models](external-models.md#provider-checks-before-delegation) lists the provider checks that precede delegation.

## Policy enforcement

KServe publishes backend and scheduler details. `maas-controller` writes the tenant `Policy` from MaaS access rules and subscriptions. The AI Gateway Controller (AGC) writes the tenant `Proxy` that references the policy. The Praxis Gateway Controller (embedded in AIGW for 3.7) renders both into the [runtime configuration](policy-parity.md#policy-ownership).

Praxis resolves the requested model, verifies identity and applies the subscription rules before contacting a backend. `maas-api` continues to issue keys and select subscriptions. Only trusted callers may use its [internal endpoints](policy-parity.md#identity-and-trust). Praxis rejects the request if authentication, authorization or the quota check fails.

Keep the 3.6 policies and counters until every billable request admitted on that path has a confirmed final charge.

### Policy requirements

- **Identity.** Honor the scope and revocation of existing MaaS API keys. Enforce OpenID Connect client binding and validate Kubernetes tokens.
- **Quota.** PPE must enforce each subscription’s model limits across all replicas using shared Redis counters. Charge final usage once per billable request, including streamed responses.
- **Policy reloads.** Every serving replica must apply access revocations and limit changes without a Pod restart.
- **Shared listener.** MaaS and AI Gateway must [verify isolation](acceptance.md#shared-listener-qualification) before sharing a listener. Requests to Praxis must bypass Authorino and the Limitador service. The portal and other protected routes must retain enforcement.

See the [detailed assessment](policy-parity.md) of PPE capabilities and the remaining verification steps.

## Migration goals

Preserve the tenant URL, model IDs, credentials, permissions, scheduling priority and configured limits. Finish admitted requests and charge each billable request once.

Preserve each subscription’s remaining token allowance and original expiry where possible. [Reusing Limitador’s Redis counters](policy-parity.md#reusing-limitador-counters) is under investigation. If balances cannot carry over, a one-time usage reset on upgrade is acceptable with [advance notice](#upgrade-eligibility).

Move clients using `/<namespace>/<name>/v1/...` to the tenant URL with the model ID in the request body before migration.

## Non-goals

- MaaS Gateways do not currently support Batch. Batch workloads stay on their existing Gateway API path.
- `/maas-portal` stays on RHCL. AGC retains its routes and authentication policies. Migration leaves RHCL installed for any remaining consumers.
- Non-MaaS Gateways, including the default ODH Gateway `openshift-ai-inference`, keep their existing routes.

## Upgrade and recovery

Once every tenant passes preflight, the RHOAI Operator automatically upgrades MaaS and AI Gateway to 3.7. The existing routes continue serving requests while the controllers prepare Praxis. Traffic moves only after all tenants pass the [readiness checks](#praxis-readiness-for-automatic-cutover).

Before AGC attaches the forwarding route under load, the platform team must verify that the [effective listener drain](migration.md#listener-drain-decision) exceeds the enforced maximum request lifetime by a safety margin or that active requests are isolated from the listener change.

| Stage | Required action | If a check fails |
|---|---|---|
| Preflight | Confirm [eligibility](migration.md#final-preflight) for every tenant against the current inventory. | Keep MaaS and AI Gateway on 3.6. Report all blockers together. |
| Prepare Praxis | `maas-controller` creates the tenant’s `Policy`. AGC creates the `Proxy` that references it. The Praxis Gateway Controller creates the proxy `Deployment` and `Service`. AGC creates the forwarding `HTTPRoute` to that Service. Each `NetworkPolicy` owner allows the proxy to reach the required services. Verify routing, access, endpoint selection, charges and portal isolation on every serving replica. | Keep the direct routes in place. Correct the 3.7 configuration and repeat the checks. |
| Delegate routing | AGC records delegation in each tenant’s status. ODH KServe detaches the matching Gateway parent from each managed model route. AGC removes direct provider routes and MaaS removes its direct API route. | Retry incomplete changes on 3.7. Preserve completed assignments and never repeat a quota reset. |
| Switch and drain | Each Gateway replica sends new requests to Praxis as it applies the change. Monitor active requests on every route that shares the listener. | Identify replicas still using direct routes. Reconcile the affected routes and keep the 3.6 processors and counters available. |
| Verify completion | Verify that every Gateway replica sends new requests to Praxis, all 3.6 requests have finished and each billable request has exactly one final charge. | Retain the resources needed to finish requests and record usage. Retry verification on 3.7. |

## Cleanup of obsolete resources

The tenant and Gateway remain in place, so replacing the controllers can leave [orphaned 3.6 resources](migration.md#orphaned-resources). After [verifying forwarding, request completion and final charges](migration.md#cleanup-criteria), each 3.7 controller removes the obsolete resources it owns. They must stay absent on subsequent reconciliations.

Examples include the payload processors’ `EnvoyFilter` and `DestinationRule` resources and the Gateway’s `Telemetry` for [per-subscription latency metrics](policy-parity.md#usage-metrics-and-logs). Retain resources used by `/maas-portal` or other consumers. Report objects with uncertain ownership for review and leave them in place.

## Tenant status and route delegation

The Open Data Hub (ODH) build of KServe watches `AITenant` status to determine which direct routes to manage. Model owners and Gateway administrators keep their existing configuration. Upstream KServe stays independent of MaaS.

### Route delegation

1. **Verify the claim.** `maas-controller` reports which tenant holds the exclusive claim on a Gateway. ODH KServe matches the Gateway namespace and name and checks `GatewayClaimed=True` for the current tenant generation. The claim alone never authorizes detachment.
2. **Delegate routing.** After all tenants pass the [readiness checks](#praxis-readiness-for-automatic-cutover), AGC verifies forwarding and sets [`AITenant.status.dataPlane.mode: Praxis`](api.md#delegation-signal). This authorizes detachment. Gateway replicas can still be serving 3.6 traffic.
3. **Detach and verify.** ODH KServe reads tenant status and omits the matching parent on every reconciliation. AGC verifies the live routes and traffic on each Gateway replica.

KServe keeps the other parents and deletes its route only when none remain. It retains the pool and endpoint picker. Only Gateways that still use the pool directly must [accept it](api.md#readiness-and-acknowledgement).

### Models from another namespace

On 3.6 a model in one namespace can be published on the Gateway of a tenant in another. The Gateway consents by accepting the model’s direct route under the listener’s `allowedRoutes`. Once direct routes are detached, that check has no route to act on, for KServe models and for external models, and the forwarding route cannot consent for every model namespace.

The tenant consents on the `AITenant` instead. A proposed field, `spec.allowedNamespaces`, names the namespaces whose models the tenant accepts and has the shape of `allowedRoutes.namespaces`. When the field is unset, AGC evaluates the listener’s `allowedRoutes` as the Gateway does on 3.6, so the upgrade changes no behavior and needs no preparation. AGC checks consent before it writes a model’s routing entry into the tenant `Proxy` or copies a provider credential, and withdraws both when consent ends. [External models](external-models.md#consent-to-a-model-from-another-namespace) covers provider credentials and the alternatives.

### Proposed tenant status

MaaS reports the Gateway claim. AGC sets `status.dataPlane.mode` to `Praxis` when route owners can detach. Tenant status should also show which checks are pending, why a check failed and whether every serving Envoy replica forwards new tenant inference requests to Praxis.

```yaml
kind: AITenant
metadata:
  name: acme
  namespace: ai-tenants
  generation: 8
status:
  gatewayRef:
    name: acme-gw
    namespace: openshift-ingress
  conditions:
    - type: GatewayClaimed
      status: "True"
      observedGeneration: 8
  dataPlane:
    mode: Praxis
```

### Missing status and recovery

**Missing tenant status must never cause ODH KServe to recreate a direct route.** If KServe cannot verify the Gateway claim or determine whether the upgrade has started, it leaves the route’s Gateway parent unchanged.

After a restore, keep routes isolated until the platform verifies the upgrade state and live attachments. A replacement Gateway requires [fresh verification](api.md#dedicated-gateway) even under the same name.

### Delegation options

| Delegation signal | Trade-off |
|---|---|
| Tenant status **(proposed)** | Reuses the exclusive claim. ODH KServe needs a read-only watch and a way to verify whether the 3.6 controllers still govern MaaS. |
| Gateway annotation | AGC would need permission to patch customer Gateways. If an editor removes the annotation, KServe could mistake its absence for a 3.6 hold and restore a direct route before AGC reapplies the annotation. |
| Annotation with admission checks | An admission policy can prevent removal on update. A replacement Gateway can still be created without the annotation. The platform would also need to check creation against a separate record of delegation before KServe attaches any routes. |
| Operator-managed Gateway list | Duplicates tenant claims. Every new or moved tenant would require a synchronized KServe configuration change. |
| Dedicated delegation object | Supports [finer selection](api.md#optional-routing-policy) but introduces another API and lifecycle for a decision that covers the whole Gateway. |
| Restrict routes on the listener with `allowedRoutes` | KServe still creates a direct `HTTPRoute` for the model. The Gateway accepts the forwarding route to Praxis and rejects the direct route. Model owners see a rejected route even when inference succeeds through Praxis. |

## Praxis readiness for automatic cutover

**Production cutover requires a current report from every serving Praxis process confirming the intended routes and policy.** A stale or missing report blocks delegation. Use probes for rehearsal only. Neither probes nor [rollout conditions](https://github.com/praxis-proxy/gateway-controller/blob/df4addc0bca48315155f53c073038506854eb5b6/docs/status-reference.md#non-claims) establish what every process has loaded.

[Praxis enhancements #46](https://github.com/praxis-proxy/enhancements/issues/46) proposes per-instance reports. AGC would verify [current revisions](api.md#where-the-revisions-come-from) alongside routing, access and accounting. Ordinary policy changes must take effect [without restarting Pods](acceptance.md#preflight-and-deployment-checks). Recheck after edits, restarts and scaling.

## Trade-offs

Using PPE for MaaS inference avoids maintaining two implementations of access and quota enforcement in 3.7. The portal and Batch keep their Kuadrant policies. One incompatible tenant keeps MaaS and AI Gateway on 3.6 for the whole cluster.

On a MaaS Gateway, attaching the forwarding route or detaching a model route changes the Kuadrant filter configuration. Envoy drains the listener’s old filter chain. With [Gateway-level Kuadrant policies](cutover.md#gateway-level-kuadrant-policies) and the default 45-second drain, each change interrupted all four 65-second streams.

In a [separate test without Gateway authorization](cutover.md#longer-drain-on-one-listener), an experimental 120-second drain let all four 95-second streams finish after route removal. The direct counter still disappeared before final usage arrived.

## Alternatives considered

| Alternative | Why it was considered | Limitation |
|---|---|---|
| Per-tenant migration with rollback | Let eligible tenants move independently. | RHOAI 3.7 omits the old processors. Both stacks would need to apply every access revocation and preserve the same subscription balance throughout a rollback. |
| Second listener or independent proxies | Rehearse or isolate traffic while keeping the client URL. | Listeners can share filters. [Independent proxies](migration.md#deferred-cleanup-or-independent-proxies) require capacity and a stable entry point. |
| [Planned pause](migration.md#planned-pause) | Consider an interruption if neither live approach preserves active requests. | The platform needs a tested way to stop new admissions, finish outstanding calls and confirm charges before making disruptive changes. The duration depends on the last active request. |

## Open questions

| Area | Decision needed |
|---|---|
| Eligibility | Which [candidate findings](migration.md#candidate-checks) can the Operator detect? Which should block the upgrade, and what can an administrator do about each? |
| Upgrade start | Can the Operator keep MaaS and AI Gateway on 3.6 while other components upgrade? How can it recheck or prevent conflicting changes between the final scan and upgrade start? |
| Forwarding | How can AGC [verify forwarding through Envoy](migration.md#verifying-the-candidate) while direct routes take precedence? |
| Runtime confirmation | How will Praxis identify each serving process and expire reports after configuration or replica changes? |
| Drain and cleanup | How will the platform retain the 3.6 processors and counters? Who verifies that all serving Envoy replicas forward to Praxis, earlier requests have finished and final usage is recorded? |
| Recovery | After a restart or restore, how can ODH KServe distinguish a 3.6 hold from an upgrade in progress if tenant status is missing? |

## References

- [Approved KServe integration](decision.md)
- [Migration walkthrough](walkthrough.md)
- [Controller responsibilities](flows.md#controller-responsibilities)
- [Acceptance tests](acceptance.md)
