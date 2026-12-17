# Migration acceptance tests

Testing, Proposed criteria.

Rehearse [cutover and rollback](migration.md#cutover-and-rollback) through the deployed tenant Gateway. Verify which backend served each request, whether the client received the full response and what the subscription was charged.

## Before cutover

Check every publication against the [minimum guarantees](migration-adr.md#migration-goals) for cutover and recovery. Rehearse the procedure on the target platform before moving tenant traffic.

| Exercise | Pass criterion |
|---|---|
| Routing | The tenant URL accepts the same model IDs and aliases in the request body. Requests retain their priority. Ambiguous names and unpublished models cannot select a backend. All legacy per-model clients have moved to the tenant URL. |
| Access | Authorized calls succeed. Reject missing credentials, unknown keys and unauthorized requests before inference. Test revocation and access across tenant boundaries. |
| Praxis replicas | Every serving replica applies the expected routing and policy after a rollout, policy change or scale-up. Missing or stale [runtime confirmation](migration-adr.md#praxis-readiness-for-automatic-cutover) blocks automatic cutover. |
| Endpoint picker and TLS | Praxis uses the same pool and endpoint picker. Verify worker identity separately. Certificate rotation succeeds. An untrusted issuer, wrong server name or unavailable picker cannot trigger unintended fallback. |
| External models | Each provider passes the [provider checks](external-models.md#provider-checks-before-promotion) for credentials, TLS, request translation, streaming and revocation. |

## Cutover and recovery

Test both directions with new and reused connections. Rehearse a live switch where supported. Test retirement in a verified maintenance window. Recovery, authorization, stream completion and accounting apply to both.

| Exercise | Pass criterion |
|---|---|
| Live switch | Remove and restore model and API attachments under load. Authorized requests within quota continue to succeed. With a [supported listener drain](migration.md#listener-drain-decision), the longest permitted streams and delayed responses finish on their original path, including for other models on the listener. |
| Retirement authorization | Test the selected [API design](api.md#retirement-authorization). Option A needs no further tenant edit. For option B, wait for a second edit and verify its generation. In both, keep routes intact outside a verified window. Confirm that rollback cancels a pending retirement. |
| Maintenance window | Pause new requests on every affected path. Show that existing connections admit no new work and all responses and final charges complete before route changes. Verify access, routing and accounting before reopening. Measure the interruption against the agreed limit. |
| Praxis pause | For the [proposed pause](migration.md#pausing-new-requests), new inference requests receive HTTP 503 with `Retry-After` and incur no charge. Admitted requests finish. Verify that no production request reaches a direct backend during route changes, including after a restart or scale-up. |
| Drain deadline | Keep a stream active past the agreed cutoff. Cancel retirement before transfer, verify original limits and resume traffic without replaying or terminating the stream. Verify that the controller waits for a new maintenance window before retrying. |
| Recovery | Simulate failures before transfer, after accounting changes and after removal. Follow the documented recovery steps. Confirm routing, subscription limits and access on every Gateway replica before returning traffic. No inference request is replayed. |
| Stream completion | Verify the full response, final usage, the stream terminator where applicable and HTTP completion. An HTTP 200 alone is insufficient. |
| Token accounting | Each billable request incurs one charge, including late usage. Compare balances and expiry with the [agreed quota rules](migration.md#token-limits-during-a-tenant-switch). Any unapproved reset fails the test. |
| Unrelated traffic | The direct API route stays on the intended listener when present. Other tenants and ordinary ODH traffic remain unaffected. |
| Controller restart | Preserve the effective parent set, including unrelated Gateway parents. Losing or replaying an annotation cannot reverse the switch. Check repeated reversals with a new operation ID, a workload failure and a failed scheduler reconcile. |

Record model and Gateway UIDs, listener, backend mapping, routing and policy revisions, enforcement results, usage, latency and drain times. Exclude credentials and payloads.

## Single listener rehearsal

Run with the shipped AGC filters, MaaS Gateway authorization, zero-token default, model limits, KServe, Kuadrant and Praxis with PPE. Use real subscriptions. These are proposed tests.

1. Repeat with an exact, wildcard and hostless listener. Compare hostless direct routes with a host-specific and a hostless catch-all. Probe both model and API paths before, during and after attachment. Check unrelated hosts, stopped publications and active streams. Record listener updates and enforcement on each replica.
2. Compare deletion with temporary POST matches. Exercise paths with and without a trailing slash, header-only matches and the API. Check the selected backend and Kuadrant policy separately. Share one allowance across two models and exhaust it.
3. Keep sending requests during the maintenance pause. Verify that new production calls stop on reused and fresh connections. Reconcile every admitted request on both paths against final usage, including delayed reports to Limitador. Verify opening balances and expiry in PPE.
4. After the last model route disappears, keep the Gateway default in place. Test inference before and after removing the temporary match. Valid calls within quota must succeed. Exhausted and revoked subscriptions must remain denied. Compare charges on both systems, including the test subscription.
5. In a separate isolated experiment, retire the route under continuous load without a pause. Compare completed usage with both counters. Record every missing or duplicate charge and unexpected denial. This experiment evaluates future live retirement.
6. Remove one tenant parent from a multi-parent route, including the trailing entry. Then remove the last tenant route. Verify subscription selection, key issuance, catalog visibility and request priority. Check provider and API traffic independently.
7. Restart controllers during partial retirement. Edit an unrelated tenant field, revoke access and retry a concurrent status update. Confirm the operation ID survives, subsequent checks use current inputs and a partial switch reports no single active mode. Keep completed work and recheck actual parents. With a missing annotation, a new or recreated service must respect enrollment, including after a write through `v1alpha1`.
8. Withhold capability reports, expire isolation evidence and simulate stale policy replicas. Confirm that removal stops and restrictions still apply. Verify that the publication hold ends after cutover and that expiry of the rollback window alone changes no routes.

## Comparing the two paths

Use the same workers, Gateway, policy, resource budget and request mix. Include models with and without a picker. Verify identical routing, charges and stream completion before comparing performance.

- **Request overhead.** Trace forwarding hops and external calls separately. Compare median, p95 and p99 time to first token, inter-token latency and throughput under the same load.
- **Operational cost.** Add a model and change its quota. Record which routes, filters and policies change. Count components and resource use during coexistence and after retirement, including the tenant proxy and shared counters.

The [PPE benchmarks](https://praxis.fast/policy/v0.4.0/benchmarks/) measure policy evaluation. The end-to-end effect of retaining Envoy and forwarding to Praxis still needs a matched comparison.

## Available evidence

The [spike on kind](cutover.md#longer-drain-on-one-listener) showed why completion and accounting need separate checks. All four streams finished with a longer drain, yet the original counter disappeared before final usage arrived.

The [coverage audit](testing.md) maps scenarios to existing tests at the revisions reviewed. The [migration ADR](migration-adr.md#open-questions) tracks unresolved requirements, including subscription balances and expiry.
