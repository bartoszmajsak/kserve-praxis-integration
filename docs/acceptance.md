# Migration acceptance tests

Testing, Proposed criteria.

Verify that [one blocker](migration.md#blocked-preflight) holds MaaS and AI Gateway on 3.6 while KServe upgrades. Then verify automatic migration for all tenants and [recovery on Praxis](migration.md#recovery-on-praxis) under load.

## Release qualification

Exercise the shipped builds on connected, disconnected and FIPS-enabled OpenShift. Run fresh provisioning, the 3.6 hold, upgrade and forward recovery in each environment. The proposed general availability criterion requires all three configurations to pass. Record the result for each.

For each deployment, require the complete [PPE configuration](policy-parity.md#release-qualification). Exercise authentication, authorization, request limits, token debits and shared counters together. An unqualified build blocks that deployment. Report tenant-specific incompatibilities separately during [preflight](migration.md#final-preflight).

- **Fresh 3.7 install.** Verify [Praxis provisioning](migration-adr.md#fresh-installs-and-upgrades) with shared Redis and no direct model routes. A missing prerequisite keeps the tenant unavailable and produces an actionable condition. No V2 path is provisioned.
- **Upgrade from 3.6.** Include the default tenant, a KServe tenant and a mixed tenant with an external provider. Verify the 3.6 hold, the mixed-version deployment and automatic migration. Run the 3.7 path without relying on an Envoy payload processor.
- **FIPS.** Verify PPE authorization, shared Redis counters and TLS to a real endpoint picker with the same image digest and `PRAXIS_REQUIRE_FIPS` enabled.
- **RHCL dependencies.** Check a held cluster, a migrated cluster with the portal and a migrated cluster with no RHCL consumers. Verify Operator prerequisites and warnings for each. Preserve portal sign-in and other consumers through reconciliation.
- **End-to-end tests.** Compare decisions, response headers and charges across releases. Assert RHCL resource creation only for paths that still use RHCL.

## Shared listener qualification

MaaS and AI Gateway must establish [policy isolation](migration.md#policy-continuity) before choosing a shared listener. Use the supported Red Hat Connectivity Link (RHCL) build, shipped Gateway and AGC configuration, real subscriptions and multiple replicas. Record the exact builds. Repeat for each supported combination.

| State | Required evidence on every serving replica | Failure response |
|---|---|---|
| 3.6 baseline | Correlate each billable inference response with one debit against Limitador. Capture late usage, balances and expiry. Confirm tracing detects expected external calls. | Resolve discrepancies before starting the upgrade. |
| Overlap | Hold a 3.6 stream open. Send a new inference through Praxis for the same subscription. Trace each debit to its original request. Confirm no 3.6 processor, Authorino or Limitador service handles the Praxis request. | Reject the configuration if either request loses its charge or incurs a second one. |
| 3.7 tenant | Verify one PPE debit per billable inference, no inference charge for the public API and no calls from either path to the 3.6 inference processors or RHCL services. | Block this topology before deployment. After the upgrade starts, repair the affected path on Praxis. |
| Portal and other routes | Confirm RHCL protects `/maas-portal` throughout the switch. Check newly added, edited and overlapping routes from the first request, including after a restart. | Reject any topology that weakens protection for other routes. |

## Preflight and deployment checks

Engineering and QE exercise the following cases on the target builds. The Operator checks the installed inventory against the qualified configurations. MaaS and AI Gateway still need to define the supported combinations and remedies. Before delegation, repeat the runtime checks on the deployed replicas.

| Exercise | Pass criterion |
|---|---|
| Routing | The tenant URL accepts the same model IDs and aliases in the request body. Requests retain their priority. Ambiguous names and unpublished models cannot select a backend. All legacy per-model clients have moved to the tenant URL. |
| Credentials and permissions | Run [all supported methods](policy-parity.md#authentication-and-authorization) together. Verify pre-upgrade keys, new issuance, revocation, client binding, group restrictions, audience and tenant isolation. A rejected credential cannot select another identity. |
| Internal MaaS API | Verify authenticated calls from the intended tenant proxy. Public routing must exclude internal key validation and subscription selection. Confirm trusted identity metadata and removal of caller credentials before backend access. |
| Policy updates | Change a limit and revoke a grant under load. Confirm the new policy on every process even if the published proxy revision stays unchanged. Verify ordinary policy and filter updates without Pod or container restarts. Preserve unrelated counters and in-flight responses. A failed reload must block affected requests when a restriction is pending. |
| Praxis replicas | During rehearsal, probe each replica after a policy edit, restart and scale-up. Let every probe succeed, then withhold or expire one process report. [Production delegation](migration-adr.md#praxis-readiness-for-automatic-cutover) must remain blocked. |
| Endpoint picker and TLS | Verify the deployed trust chain from the Gateway to Praxis, and independently from Praxis to the picker and worker. Exercise rotation, scheduler priority and failure without unintended fallback. |
| External models | Each provider passes the [provider checks](external-models.md#provider-checks-before-delegation) for credentials, TLS, request translation, streaming and revocation. |

## Upgrade and recovery

Keep requests running across the [upgrade boundary](migration.md#upgrade-boundary). Record which replica and path handled each one. Inspect complete responses, charges and policy decisions during convergence as well as after cleanup.

| Exercise | Pass criterion |
|---|---|
| Blocked preflight | Apply a custom `EnvoyFilter` to one tenant Gateway and leave another tenant unverified. Repeat with a locally modified platform filter. The Operator reports both blockers and remedies in each run and excludes unchanged platform filters. All tenants retain their existing allowances on 3.6. |
| Independent upgrade | Run KServe 3.7 with MaaS and AI Gateway 3.6. Restart the Operator and controllers. Verify that publications and direct routes still reconcile on 3.6 and pool acceptance remains required. Confirm that the Operator keeps both controllers on 3.6 and reports a hold even when `dataPlane` is absent. |
| Concurrent changes | After the final scan, attempt to add a tenant and change another tenant’s subscription. Delay watch events and restart the Operator. Each change must be rechecked before upgrade start or refused. Revocations still take effect immediately. |
| Automatic start | Correct the last blocker. Once the updated inventory qualifies, the upgrade starts automatically without a tenant opt-in. |
| Preparation | Introduce a new blocker during preparation. Verify that the platform rejects the change or detects it before delegation. No direct route may detach while the blocker remains. Correct the issue on 3.7 and repeat the affected checks. |
| Delegation | Verify that MaaS reports the [claim](#tenant-routing-tests) and AGC sets `status.dataPlane.mode: Praxis` only after all tenants pass verification. Delay one Gateway replica and observe requests on both paths. Check the final target on fresh and reused connections. |
| Active streams | Change the last model route under load. Include streams on sibling routes and on Praxis. Verify the complete body, stream terminator where applicable, HTTP completion and final usage. Test the longest supported requests and report interruptions separately. |
| [Planned pause](migration.md#planned-pause) · alternative to test | Stop new admissions on all affected paths. Verify active requests finish and their charges settle before any disruptive change. Test a failed check before upgrade start and recovery on Praxis after start. |
| Late usage | Delay a final 3.6 charge until after the first PPE debit. Removing the direct parent must preserve the original request’s accounting. Defer cleanup until all earlier usage is confirmed. |
| Counter reuse | Start with 150 tokens remaining. Debit 30 on Praxis and 20 from the earlier stream. After cleanup and restart, [100 tokens must remain](migration.md#token-limits-during-a-tenant-switch) until the original expiry. Repeat with exhausted and expiring budgets. |
| Operator restart | Restart during a 3.6 hold and again during controller replacement. Preserve assignments and the resources required by outstanding 3.6 requests. |
| Recovery | Interrupt route removal or cleanup. Verify that retry completes outstanding actions without restoring detached parents, replaying inference or resetting charges. |
| Planned reset | Verify a preflight warning names affected allowances. Reset usage once while preserving configured limits and prior charges. Spend tokens, restart and retry. No second reset occurs. An unexpected store failure cannot trigger a reset. Test late usage against the rule agreed by Product and MaaS before allowing a reset. |
| Redis or authorization outage | After PPE takes over, new inference stops before backend contact. No automatic return to 3.6 occurs. Recovery preserves usage and grants no extra allowance. |
| Usage and dashboards | Where enabled, each billable JSON or streaming response produces one attributable usage record and the expected dashboard change. Check timeouts, cancellation, resets and missing final usage against the 3.6 outcome and charge. |
| Portal and other traffic | Verify portal sign-in, OAuth callbacks and portal access to the migrated public API. Preserve unrelated Gateway attachments, shared providers and ordinary ODH traffic. Batch is outside the supported MaaS Gateway scope. |
| Resource cleanup | Leave obsolete 3.6 filters, destination rules and subscription telemetry on a retained Gateway. Verify that [cleanup](migration.md#orphaned-resources) removes them only after requests and charges complete. Reconcile again. Retired objects stay absent. Portal dependencies and customer-managed resources remain intact. Check proxy connectivity and unchanged access for unrelated workloads. |
| Controller restart | Repeat after a policy edit and a new publication. The 3.7 controllers never recreate retired RHCL policies, direct model attachments or the 3.6 API route. Preserve the portal policies and other parents. A missing tenant status cannot reverse the switch. |

Record model and Gateway UIDs, listener, backend mapping, routing and policy revisions, enforcement results, usage, latency and drain times. Exclude credentials and payloads.

### Tenant routing tests

Watch `HTTPRoute` writes throughout each test. A final snapshot cannot show whether a direct parent briefly returned. Run with read-only Gateway access and capture the active [claim and assignment](api.md#dedicated-gateway).

| Exercise | Expected result |
|---|---|
| Competing claims | Two tenants request the same Gateway. A rejected tenant reporting Praxis has no effect. Stale, unknown or conflicting claims block changes. Only the current holder’s assignment can trigger detachment. |
| Concurrent status updates | Delay a MaaS status update across AGC’s assignment. Retry both writes after a conflict. Preserve the current claim and `dataPlane`. Replace the tenant under the same name and reject writes for its old UID. |
| Fresh tenant | Publish before the first status update, then finish provisioning. No direct parent is created. An unrelated ODH Gateway keeps its normal routes. |
| In-flight reconciliation | Delay a 3.6 route write across delegation. Restart AGC. Verify that stale work never restores a detached parent and the recorded decision survives. |
| Gateway replacement | Replace the Gateway under the same name. Reject checks for the old UID. Verify the claim, listeners and forwarding path again. A replacement tenant cannot inherit its predecessor’s assignment. |
| Partial detachment | Keep an unrelated Istio parent. Verify its `DestinationRule` resources and traffic after detachment. Remove that last dependency and verify cleanup. |
| After delegation | Restart a Praxis process with a stale policy. Verify that affected calls cannot use the stale policy and that direct routes stay absent. Verify the replacement and publish a model through the existing forwarding route. |

## Single listener rehearsal

Use the shipped Gateway, AGC and Kuadrant configuration for the 3.6 baseline and the target 3.7 build with real Praxis, PPE, Redis, KServe and external providers.

1. Repeat with an exact, wildcard and hostless listener. Compare hostless direct routes with a host-specific and a hostless catch-all. Probe both model and API paths before, during and after attachment. Check unrelated hosts, stopped publications and active streams. Record listener updates and enforcement on each replica.
2. Check paths with and without a trailing slash, header-only matches, aliases and the public API. Verify one allowance shared across two models. Separate tenant, user, subscription, model and window as configured.
3. Keep sending requests over fresh and reused connections. Start long responses before and during route removal. Check that each request completes on its original path and that every billable request has one charge.
4. Verify the allowance and expiry at detachment, after late usage and after cleanup. Check denied requests against exhausted budgets and revoked grants on both paths.
5. Remove one tenant parent from a multi-parent route, including the trailing entry. Then remove the last tenant route. Verify subscription selection, key issuance, catalog visibility and request priority. Check provider and API traffic independently.
6. Restart controllers during partial removal. Edit an unrelated tenant field, revoke access and retry a concurrent status update. Check that the restriction applies while unfinished changes converge.
7. Restore an assigned tenant without status. Restart ODH KServe before AGC. Withhold the Operator record, then restore it. No direct parent may return, even briefly. Repeat with a backup containing the old model route. Keep traffic isolated until the Operator revalidates the decision and AGC restores the assignment and verifies detachment.
8. Use one delegated Gateway and one direct pool consumer. Withhold acceptance on the direct Gateway and verify that readiness remains blocked. Restore acceptance, then delegate the last direct parent. Verify that the declared Gateways remain visible and that missing pool parents alone no longer cause `WaitingForGateway`. A missing pool or failed picker must still block readiness.
9. Withhold runtime confirmation, then introduce a new replica after the switch. Verify that stale observations cannot trigger delegation or authorize cleanup.

## Comparing the two paths

Compare standalone Praxis against 3.6 at peak load. Keep workers, Gateway, policy, resource budget and request mix constant. Include models with and without a picker. Verify routing, charges and stream completion before comparing performance.

- **Request overhead.** Trace forwarding hops and external calls separately. Compare median, p95 and p99 time to first token, inter-token latency and throughput under the same load.
- **Operational cost.** Add a model and change its quota. Record which routes, filters and policies change. Count components and resource use on each release, including the tenant proxy and shared counters.

Performance and QE agree on the workload, repetitions and variation bounds before testing. A repeated regression outside those bounds blocks acceptance until corrected or explicitly accepted by Product. [PPE benchmarks](https://praxis.fast/policy/v0.4.0/benchmarks/) measure policy evaluation alone.

## Available evidence

The [spike on kind](cutover.md#longer-drain-on-one-listener) showed why completion and accounting need separate checks. All four streams finished with a longer drain, yet the original counter disappeared before final usage arrived.

The [coverage audit](testing.md) maps scenarios to existing tests at the revisions reviewed. The [migration ADR](migration-adr.md#open-questions) tracks unresolved requirements, including subscription balances and expiry.
