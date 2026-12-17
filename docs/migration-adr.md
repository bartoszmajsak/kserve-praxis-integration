# Moving a MaaS tenant to standalone Praxis

Architecture decision / Proposed / 16 December 2026.

How can a MaaS tenant move from Envoy + ExtProc to standalone Praxis and safely roll back?

## Problem

In Red Hat OpenShift AI (RHOAI) 3.6, Envoy uses a model’s HTTPRoute to select a backend. MaaS attaches the model’s token limit to that same route. With standalone Praxis, the proxy selects the backend and enforces the limit.

Removing a model route can interrupt streams, discard the counter before final usage arrives and invalidate a subscription. Restoring the route can send requests to it before its limit takes effect.

## Migration goals

**Target experience.** The tenant admin selects the data plane. Controllers switch traffic in either direction without downtime or manual routing changes. Active requests finish on their original path. Each subscription retains its remaining tokens and expiry.

**Minimum guarantees.** Preserve the tenant URL, model IDs, scheduling priority, tenant isolation and authorization rules in both directions. Charge each billable request exactly once, including late usage. Any quota reset requires explicit product approval and documentation.

**Initial procedure.** Aim for live cutover. Require a verified maintenance window for retirement. Document the expected interruption and recovery steps for each operation.

**Non-goals.** Replacing Istio, changing ordinary ODH Gateways and supporting legacy per-model paths are outside this proposal.

**Client prerequisite.** Before cutover, identify clients using `/<namespace>/<name>/v1/...` and move them to the tenant URL with the model ID in the request body.

## Tenant data plane modes

Under the [approved integration ADR](decision.md), KServe reports backends, MaaS defines policy and the AI Gateway Controller (AGC) configures routing. This proposal keeps the customer’s Istio Gateway and HTTPS listener. The tenant admin selects one data plane for all publications.

For a [mixed tenant](external-models.md), every active publication must qualify. One unsupported provider or KServe service holds the tenant. Resolve it or withdraw it through the normal publication process before retrying.

| Proposed mode | Request path |
|---|---|
| `EnvoyExtProc` | In the RHOAI 3.6 data plane, Envoy routes requests and calls external processors. Kuadrant enforces MaaS policy. |
| `PraxisStandalone` | Praxis enforces policy through the Praxis Policy Engine (PPE), routes inference to workers and sends API calls to `maas-api`. |

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/requests-dark.svg"><img src="figs/requests.svg" alt="The RHOAI 3.6 and proposed MaaS data planes use the same Gateway, endpoint picker and workers."></picture>

For models with an endpoint picker (EPP), the caller changes from Envoy to Praxis.

### Model owner and KServe

- Keep the existing `MaaSModelRef`. KServe manages the workload and any configured pool and picker.

### Platform controllers

- MaaS writes the tenant `Policy`. AGC owns the `Proxy` configuration and forwarding route.

**New tenants** would default to `PraxisStandalone` on a verified unused Gateway. They can skip direct routes. Later authorized publications inherit the tenant mode.

**Existing tenants** keep `EnvoyExtProc` on upgrade. Moving to Praxis requires explicit opt-in. The same rule applies to new tenants claiming a Gateway that already serves traffic.

## When does the admin authorize retirement?

Both options start when the admin sets `AITenant.spec.dataPlane.mode` to `PraxisStandalone`. Cutover ends after verification. The original routes stay available for rollback.

| Option | Admin decision | Trade-off |
|---|---|---|
| A · One edit | The mode change authorizes both operations. The platform schedules retirement after the agreed rollback period. | Fits a platform-managed maintenance schedule. The admin commits before seeing Praxis in production. |
| B · Two edits | The mode change authorizes cutover only. The admin reviews errors, latency and charges, then sets `directRoutes: Retired` when ready. | The admin controls the observation period. Both paths must stay operational until the second edit, potentially for weeks. |

Both options require a [verified maintenance window](migration.md#retirement-during-maintenance). The [API sketches](api.md#retirement-authorization) show how the same first edit would work under each design.

### Requested and active modes

In this [proposed API](api.md#tenant-decision), the admin requests Praxis while Envoy is still serving. MaaS reports the active mode after verification.

```yaml
kind: AITenant
metadata:
  name: acme
  namespace: ai-tenants
spec:
  gateway:
    name: acme-gw
  dataPlane:
    mode: PraxisStandalone
status:
  dataPlane:
    activeMode: EnvoyExtProc
```

After cutover, MaaS reports `activeMode: PraxisStandalone` and `directRoutes: Retained`. The admin can still request `EnvoyExtProc` to reverse the switch.

## Praxis readiness for automatic cutover

**Before automatic cutover, every serving Praxis process must confirm that the intended routing and policy revisions are active.** A replica running an older configuration could still serve a withdrawn model or allow access that MaaS has revoked.

The [reviewed conditions](https://github.com/praxis-proxy/gateway-controller/blob/df4addc0bca48315155f53c073038506854eb5b6/docs/status-reference.md#non-claims) report rollout and publication. Ready replicas can enforce different rules during a [policy update](cutover.md#policy-changes-during-scale-up).

[Praxis enhancements #46](https://github.com/praxis-proxy/enhancements/issues/46) proposes reporting the active configuration revision of each instance, including referenced policies. This ADR proposes how to combine those reports on the `Proxy`.

| Scope | Proposed requirement |
|---|---|
| Acceptance tests | Test each Praxis Pod after a fresh rollout with fixed inputs. Repeat after any policy, configuration or membership change. |
| Automatic cutover | AGC waits for the proposed [`ConfigurationApplied=True`](api.md#where-the-revisions-come-from) condition on the Proxy. The Praxis Gateway Controller aggregates fresh reports from all serving processes. |
| After cutover | Recheck after edits, restarts and scaling. Compatible updates can use the last verified configuration. For restrictions, the platform must independently [stop affected traffic](flows.md#withdrawal-and-recovery) until every serving replica enforces the change. |

Missing, stale or conflicting reports block automatic cutover. AGC checks Gateway routing, accounting and listener drain separately.

## Migration and rollback

The target is one Gateway listener with a forwarding HTTPRoute to Praxis. **Test switching traffic before removing any direct routes.** A temporary forwarding match could preserve the original routes and counters for rollback. [Kuadrant still charged forwarded traffic](cutover.md#single-listener-fallback) in the experiment. The test must establish which system enforces each limit.

The [catch-all alone](walkthrough.md#tenant-migration) makes each detachment a switch when direct matches take precedence. It cannot preserve the direct counter for late usage today. More specific matches win only within the applicable hostname scope.

AGC records [separate operation IDs](api.md#operation-status) for cutover and retirement. After a verified switch, publication resumes for models supported on both paths. Elapsed time alone never triggers removal.

| Stage | Action and reason |
|---|---|
| Rehearse | Before moving production traffic, simulate a failed switch in an isolated deployment. Reverse the temporary match. Then test recovery after retirement by restoring routes, limits and balances. Verify access, stream completion and charges before reopening traffic. |
| Before attachment | Treat the first forwarding route as a traffic change. Verify [hostname scope, policy isolation, listener drain and rollback](migration.md#before-attaching-a-route) before applying it. Confirm that [subscriptions, keys and scheduling](flows.md#changes-in-maas) work without direct routes. Stopped and revoked models must stay unavailable. |
| Switch | Move new requests to Praxis. Retain the original routes and test Limitador as the only counter for both paths. Verify every model and API path on every Gateway replica. A [partial switch](migration.md#failure-during-the-switch) blocks retirement. |
| Retire | In a verified [maintenance window](migration.md#retirement-during-maintenance), pause new requests, drain both paths and settle all usage. Transfer balances and verify PPE enforcement. Retire the direct routes as a batch. Test the catch-all with the Gateway default in place before resuming traffic. |
| Roll back | The admin requests `EnvoyExtProc`. While the original routes and accounting remain intact, verify both and withdraw the temporary match. Once either changes, [isolate traffic](migration.md#recovery-after-retirement) and restore accounting and routes together. |

**Why retirement needs a pause.** Praxis requests can still debit Limitador after the last direct request finishes. Removing the route can erase that counter and expose forwarded requests to the [Gateway’s zero-token default](cutover.md#policy-selection-on-one-listener). Keep automatic retirement disabled. The platform must verify isolation, settlement and enforcement for each maintenance window.

## Trade-offs

Keeping both stacks for the migration release would allow operators to retain a tested rollback path. Supporting both requires product approval and testing for the full release. Recreating a deleted route still requires a safe recovery procedure.

Changing one model’s route can interrupt streams for other models on the same listener. Live listener updates require a [supported drain](migration.md#listener-drain-decision) longer than the maximum enforced request lifetime plus a safety margin. Otherwise isolate live traffic or use a maintenance window.

In the [longer drain test](cutover.md#longer-drain-on-one-listener), all four streams finished but the direct counter disappeared before final usage arrived. The token policy requires the model route as its target. Removing the owner reference alone cannot preserve that policy.

## Alternatives considered

| Alternative | When it helps | Cost or limitation |
|---|---|---|
| Catch-all with route removal | Use the final forwarding route for the switch itself. | Each removal can split the tenant and discard the direct counter. Requires route-independent accounting and a protected way to restore routes. |
| Second listener | Rehearse on the same Gateway. | Shared filters can [drain both listeners](cutover.md#kuadrant-on-the-direct-listener-only). Keeping the URL requires a separate switch. |
| Independent proxies | Isolate live traffic during retirement. | Requires extra capacity and a [stable entry point](migration.md#deferred-cleanup-or-independent-proxies) to switch backends. |
| Weighted requests | Limit initial traffic through Praxis. | Splitting a subscription across independent counters can increase the caller’s allowance. |

## Open questions

Validate the chosen procedure and its recovery steps on the target platform against the [acceptance tests](acceptance.md).

| Owner | Decision needed |
|---|---|
| Product and platform operations | Can the platform schedule retirement under the original request, or must the admin opt in again? What retention period, notice and maximum interruption are acceptable? |
| Praxis and networking | Can a [Praxis pause](migration.md#pausing-new-requests) cover every affected request during route changes? What protects paths that still reach Envoy directly? |
| Praxis and AGC | How should the Praxis Gateway Controller aggregate the instance reports proposed in [Praxis enhancements #46](https://github.com/praxis-proxy/enhancements/issues/46)? When do reports expire? How will the platform enforce revocations and tighter limits while replicas disagree? |
| Praxis, AGC and MaaS | Are a fresh rollout and per-replica tests sufficient for supervised cutover while [runtime confirmation](#praxis-readiness-for-automatic-cutover) is unavailable? |
| MaaS and AGC | Can Limitador charge every path exactly once during coexistence? Can a [policy on the forwarding route](migration.md#policy-continuity) preserve valid traffic once PPE takes over? |
| MaaS product and engineering | Can the Redis and Limitador migration preserve [remaining tokens and expiry](migration.md#token-limits-during-a-tenant-switch) in both directions? The investigation is ongoing. If it cannot, would a documented reset be acceptable? |
| Networking | What enforces an absolute request lifetime? How can AGC verify that bound, effective drain and active routes on every Gateway replica? The managed OpenShift controller does not support drain tuning through Gateway annotations. |
| KServe and AGC | How can KServe recover [Gateway enrollment](api.md#dedicated-gateway) if annotations disappear, report applied delegation and avoid `WaitingForGateway` for delegated parents? Which [alternative](api.md#delegation-options) covers a Gateway AGC cannot modify? |
| MaaS and platform | Who owns [migration and rollback](migration.md#cutover-and-rollback)? Can product and engineering commit to supporting both stacks for the entire migration release? |

See the [proposed API](api.md), [controller responsibilities](flows.md#controller-responsibilities), [migration procedure](migration.md) and [test results](cutover.md).
