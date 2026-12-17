# Tenant migration and rollback

Operator guide / Proposed rollout.

The [proposal](migration-adr.md#migration-goals) keeps one HTTPS listener on the tenant Gateway. Rehearse cutover and recovery with the original routes in place. Determine whether traffic can continue during each change or must pause for maintenance.

| Topic | Summary | Detail |
|---|---|---|
| Rehearsal | Keep the client path direct | Use a test subscription to exercise each Praxis Pod from inside the cluster before creating the forwarding HTTPRoute. |
| Promotion | Retain direct routes | Test a separate forwarding match. Verify policy enforcement and one charge per billable request. |
| Retirement | Pause tenant traffic | Verify the maintenance window, settle both paths and transfer accounting to PPE before removing routes. |

## Cutover and rollback

Start with the [prerequisites](#prerequisites). Protect direct routes for as long as they can receive traffic. Use the [acceptance tests](acceptance.md) before promotion and again after rollback.

### Automatic cutover

The admin requests cutover through [`AITenant.spec.dataPlane.mode`](flows.md#automatic-cutover). AGC revalidates the tenant, Gateway, listener and affected publications. Missing or stale [runtime confirmation](migration-adr.md#praxis-readiness-for-automatic-cutover) blocks route changes. Acceptance tests run independently of AGC reconciliation.

### Supervised migration

An operator would verify the target configuration on every serving replica before switching traffic. Whether a [fresh rollout and per-replica tests](api.md#what-can-proceed-without-acknowledgement) provide enough evidence remains open.

If a change could interrupt active requests, schedule an agreed maintenance window. Pause new requests on every affected path, including reused connections. Confirm that all responses have finished and MaaS has recorded final usage before changing routes. Verify routing, authorization and charges on every replica before resuming traffic. If verification fails, keep traffic paused while restoring the previous configuration. After route retirement, follow the [recovery procedure](#recovery-after-retirement).

### Cutover stages

| Stage | Action and verification | Rollback |
|---|---|---|
| 1 · Establish baseline | The network operator checks `serve` and records endpoints, route parents and expected responses. The tenant admin confirms publications, policies and balances. | Keep the existing HTTPRoutes unchanged. Resolve discrepancies before creating the Praxis resources. |
| 2 · Rehearse | MaaS writes the `Policy` and AGC writes the `Proxy`. An in-cluster client tests each Praxis endpoint. Confirm existing model and API routes still serve clients. | Stop test traffic. Keep the existing routes and policies. Allow test requests to finish before deleting test resources. |
| 3 · Verify attachment | Run [pre-attachment checks](#before-attaching-a-route) in an equivalent isolated environment. Confirm the intended routes on all replicas before and after the change. | If attachment itself moves traffic, stop. Removing the route can also drain the listener. |
| 4 · Test the switch | Move new requests with a more specific forwarding match. Verify model, provider and API traffic independently. Keep original routes and policies current. | Verify direct enforcement, balances and drain before withdrawing the temporary match. Check new calls and let active responses finish. |
| 5 · Retire | After [retirement authorization](migration-adr.md#when-does-the-admin-authorize-retirement), follow the [maintenance procedure](#retirement-during-maintenance). Revalidate the full batch of attachments. | Once accounting or routes change, use [isolated recovery](#recovery-after-retirement). |

### Failure during the switch

On any disagreement, stop further changes and report `DataPlaneReady=Unknown` without `activeMode`. Reconstruct routing on restart. Preserve both protected paths. Resume only with fresh evidence for the entire operation. At the recorded deadline, keep cleanup blocked and escalate to the operator. Never infer rollback from a timeout. If a shared allowance cannot be enforced across a split, do not start the switch.

- Hold new publications and routing edits only during each active change. Release the hold after a verified switch or safe cancellation. During the rollback window, validate additions on both paths. Recheck the inventory before retirement. Apply stops and revocations immediately. If an operation stalls, escalate at its deadline and restore a verified state before releasing the hold.
- If a route is held by a finalizer, keep the handoff pending. If the Gateway or service UID changes, invalidate the old instruction. Never detach a replacement by name.
- For a streamed response, confirm completion and usage on the original path. Do not replay inference on the other path. Define drain and rollback limits with operators before cutover.

## Listener drain decision

**For a live listener update, the drain must cover the longest permitted request.** Verify the effective duration on every replica before each live batch and after any rollout or scaling event.

| Check | Required evidence |
|---|---|
| Bound the requests | Enforce a maximum request lifetime across affected paths, including queueing, delayed first bytes and streaming. Require an effective listener drain longer than that maximum plus a safety margin. Verify that the draining chain stops admitting new work. |
| Confirm platform support | Use a sufficient default or a supported configuration. The [managed OpenShift Gateway controller](#gateway-support-on-openshift) does not support tuning this value through Gateway infrastructure annotations. |
| Rehearse on the target platform | Remove and restore the route under load. Include streaming, delayed responses, reused HTTP/2 connections and unrelated models. Check full responses, usage and accounting on every replica. |
| If the bound is unavailable or the test fails | Use [independent proxies or a safe maintenance window](#deferred-cleanup-or-independent-proxies). If deletion is the switch, protect active requests before promotion. |

**Verify both directions.** Removing and restoring a route can each trigger a listener drain. The [migration spike](cutover.md#longer-drain-on-one-listener) illustrates the risk. Determine the required duration from the workload and verify the effective setting on every Gateway replica.

Check [Praxis readiness](api.md#readiness-and-acknowledgement) and [token accounting](#token-limits-during-a-tenant-switch) independently. The direct counter disappeared before final usage and restarted on rollback. This blocks using deletion as a live switch.

## Prerequisites

Existing tenants stay on [`EnvoyExtProc`](migration-adr.md#tenant-data-plane-modes) during preparation. Use a dedicated tenant hostname. Record every effective match. Identify clients using `/<namespace>/<name>/v1/...` and migrate them to the tenant URL with the model ID in the body before cutover. Upgrade KServe and install admission controls before AGC can request retirement. A separate HTTP edge is optional.

**Validation scope.** First test KServe services with and without an endpoint picker using API keys and `TokenReview`. Validate OIDC, weighted groups and LoRA before migrating tenants that use them. For mixed tenants, verify every [external provider](external-models.md) and KServe publication before moving the tenant.

Verify route retirement and rollback separately on connected OpenShift clusters, disconnected clusters using only mirrors and clusters that require FIPS. The proposal retains support for both Envoy + ExtProc and standalone Praxis throughout the migration release, subject to product and engineering agreement. Exercise rollback after route retirement on both fresh and upgraded installations.

**What remains to demonstrate.** Use the actual PPE build with at least two replicas and a shared Redis or Valkey balance. Confirm subscription selection, denial during a store outage, recovery without resetting spent balances, EPP certificate verification and per-replica acknowledgement of loaded routes and policy. None of these checks follows from the kind traffic tests.

| Owner | Prerequisite | Evidence required |
|---|---|---|
| KServe | Publish backend and scheduler details independently of the route. Honor [routing delegation](api.md#agc-and-kserve) across reconciles and restarts. | Verify removal and restoration per parent. Retain Gateway identity, pool and EPP. |
| Platform and ODH | Validate the Gateway claim. Restrict changes to the delegation signal and protect new attachments. | A model edit or restart cannot recreate a delegated route or introduce an anonymous exception. |
| MaaS | Scope the direct API route to `serve`. Supply API paths, rewrites, Service identity and access rules. Preserve model policies and budgets. | Verify model and API access independently. Move all publications and aliases that share a budget together. |
| AGC and Praxis | Confirm the active proxy and policy revisions. Validate every proposed forwarding route against the affected listener before attachment. | Test each serving replica, including after scale-up and policy-only reload. Verify the selected backend separately from route acceptance. |
| Extension · AGC and MaaS for external models | Prove [provider admission and parity](external-models.md) without the old per-model route. | Verify provider selection, conversion, credentials, grant withdrawal and accounting on every affected attachment. An unsupported publication holds the tenant. |
| Network operators | Validate TLS identity, route precedence and the [effective listener drain](#listener-drain-decision) on every serving replica. | Rehearse removal and restoration under load or verify a controlled pause and drain. Include streaming and delayed responses. |

### Listener attachment and filter changes

`sectionName` controls route attachment. A filter change can reach other listeners on the same Gateway. Identify which Envoy pods carry live traffic before changing the last pool attachment.

A parent without `sectionName` may attach to every compatible listener. Pin it at the source of desired state before adding a mixed listener, or use a separate Gateway for Praxis. Do not edit generated model routes by hand. If pinning would require author edits, use an isolated target or postpone the migration.

- On a shared listener, allow the required model, MaaS API and AGC route namespaces. Restrict competing matches and validate publication separately. A dedicated forwarding listener can limit `allowedRoutes` to AGC.
- Check the actual namespace, listener, hostname, protocol and permissions for each route. MaaS currently compares Gateway name and namespace.
- Inspect the rules loaded by every Envoy. AGC filters target Gateway workloads and Kuadrant derives predicates from request matches. If using two listeners, test the same host and path on both.

## The production switch

**Topology to validate.** One listener serves the tenant URL. Keep protected direct routes while testing a temporary forwarding match. The [catch-all](walkthrough.md#follow-the-references) is the target after retirement. No single match has yet demonstrated coverage of every model, provider and API path.

### Before attaching a route

- **AGC and networking.** Inventory exact paths with and without trailing slashes, header-only matches, aliases and API routes. Compare effective hostnames before path or header specificity. In an Istio configuration simulation, a tenant-specific catch-all took precedence over hostless direct routes on wildcard or hostless listeners. An exact tenant listener kept the direct match. Match the existing hostname scope only when the tenant owns that entire scope. Otherwise stop.
- **MaaS and AGC.** Verify which Gateway authorization, zero-token defaults and payload filters would apply. A port predicate cannot separate two routes on the same listener. Require a supported way to distinguish the paths or deliberately test a single accounting authority. Do not loosen Gateway defaults globally.
- **Network operator.** Verify the drain bound or pause and drain affected traffic before attachment. A rule change could drain active connections even when the route wins no requests. This effect on attachment still needs a live test.
- **Publication owners.** Check stopped, revoked and unknown models on the candidate before exposing it. A stopped service can lose its direct route at any time. The catch-all must not serve it.

**Pure fallback.** Within the same hostname scope, removing a winning route immediately switches new matching requests. Different services and replicas can switch at different times. Hold deletion until route-independent subscription health, late usage and protected restoration are available.

**During the rollback window, test Limitador as the sole counter.** A [temporary POST match](cutover.md#single-listener-fallback) preserved four streams while Limitador still charged Praxis traffic. Check every request shape. If any path selects a different counter or inherits the zero-token default, keep the original routes serving until the discrepancy is resolved.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/migration-stages-dark.svg"><img src="figs/migration-stages.svg" alt="Four stages of a reversible cutover using a stable upstream endpoint."></picture>

Alternative with an independent switch. The selector moves new requests before controllers retire the old routes. With only a catch-all, each removal immediately changes the matching requests.

### Who changes traffic

- The network operator checks listener drain and verifies where new requests go. Preserve the public hostname, TLS identity and request paths.
- AGC verifies the forwarding HTTPRoute and the revisions loaded by Praxis before requesting delegation. Retain direct routing for rollback when a separate switch permits it.

### Who changes resources

- MaaS owns the API route on `serve` and the access rules for both paths.
- KServe detaches parents on the [delegated Gateway](api.md#dedicated-gateway) and preserves other parents. AGC manages provider routes.

### Ingress choices

A second listener can serve test requests if the network operator restricts access to test clients. In the example below, `serve` and `trial` use distinct ports. A separate selector preserves the public URL. Both listeners can still share Envoy filters.

| Exposure | How clients reach the new path | When to use it |
|---|---|---|
| HTTP-aware selector | Switch between `serve` and `trial` per request. Verify host, identity, paths and upstream TLS. | Use when an existing HTTP edge can select the listener. Verify new requests on reused HTTP/2 connections. |
| Port or TCP pool switch | Change the target for new connections. Existing connections can continue sending new requests to the old listener. | Only with verified connection retirement. Do not remove a parent based on a successful probe from a new connection. |
| Existing OpenShift Route | Where a Route already fronts a multi-port Service, select the candidate Service port through [`spec.port.targetPort`](https://docs.redhat.com/en/documentation/openshift_container_platform/4.19/html/network_apis/route-route-openshift-io-v1). | Optional adapter. Verify termination, port mapping, route ownership, convergence and reused connections. Endpoint discovery in [MaaS #1936](https://github.com/opendatahub-io/models-as-a-service/pull/1936) does not perform the switch. |
| One Gateway and one listener | A tenant-scoped fallback sends unmatched requests to Praxis. An optional, more specific match can move new traffic before removal. | First choice to validate. Check effective drain, policy isolation and shared budgets. [Deleting one route](cutover.md#single-listener-fallback) affected both models. |

In the [two-listener experiment](cutover.md), 24 long responses finished across preparation, promotion and rollback. A separate early-retirement exercise returned 17 HTTP 404s on reused connections through the port switch. The separate HTTP edge Gateway moved reused connections to the new path before detachment and returned no errors in that exercise. Repeat the same checks on the installed ingress.

> [!WARNING]
> **Prevent a direct API bypass.** The current MaaS route names the Gateway without a listener. Limit it to `serve` before opening `trial`. A more specific API route on `trial` could take precedence over the shared forwarding route.

## What changes at the edge

**Two-listener alternative.** The client calls `https://tenant.test/v1/chat/completions` throughout. An HTTP edge can switch new requests on a reused HTTP/2 connection while the original response finishes.

The [retirement test](cutover.md#retirement-with-the-maas-api) sent all paths to Praxis through one edge rule. This example scopes the switch to explicit public paths.

### 1 · Select one backend for the tenant

One edge rule switches inference and the public MaaS API together. This example shows two paths. Include every supported public path and alias in the deployment. Send internal API calls directly to the `maas-api` Service.

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata: {name: public}
spec:
  parentRefs: [{name: edge, sectionName: public}]
  hostnames: [tenant.test]
  rules:
  - matches:
    - path: {type: Exact, value: /v1/chat/completions}
    - path: {type: Exact, value: /v1/models}
    backendRefs:
    - {name: acme-gw-istio, port: 9443}
```

| Stage | Tenant listener | What to verify |
|---|---|---|
| Rehearsal | Direct · 443 | Keep client traffic on `serve`. Send inference and API requests to `trial` using a test subscription. |
| Promotion | Praxis · 9443 | Verify both paths reach Praxis on fresh and reused connections. Let earlier calls finish and settle direct usage. |
| Rollback | Direct · 443 | Verify API access, direct model health and balances before switching back. Let Praxis finish admitted calls. |

**Roll out gradually across tenants.** Migrate one tenant, verify routing and accounting under load, then proceed to the next tenant. A [weighted transport experiment](cutover.md) showed that consecutive requests on one connection can reach different backends. In MaaS, that would let one caller draw from two token counters.

Edge replicas can switch at different times. Keep both paths protected until every new request reaches Praxis, including requests on reused connections. Track streams admitted before the switch separately.

### 2 · Keep the tenant listeners in place

Istio exposes `acme-gw-istio` on both ports. The 120-second override below illustrates the upstream experiment. **Omit it on managed OpenShift.** The two-listener AGC test used 45 seconds.

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata:
  name: acme-gw
  annotations:
    networking.istio.io/service-type: ClusterIP
spec:
  gatewayClassName: istio
  infrastructure:
    annotations:
      proxy.istio.io/config: '{"drainDuration":"120s"}'
  listeners:
  - name: serve
    hostname: tenant.test
    protocol: HTTPS
    port: 443
    tls: {mode: Terminate, certificateRefs: [{name: tenant}]}
    allowedRoutes:
      namespaces:
        from: Selector
        selector:
          matchExpressions:
          - key: kubernetes.io/metadata.name
            operator: In
            values: [default, models, providers]
  - name: trial
    hostname: tenant.test
    protocol: HTTPS
    port: 9443
    tls: {mode: Terminate, certificateRefs: [{name: tenant}]}
    allowedRoutes:
      namespaces: {from: Same}
```

Only AGC’s forwarding route attaches to `trial` for this hostname. The example puts it in the Gateway namespace. On `serve`, KServe manages model routes and MaaS manages the [direct API route](flows.md#maas-api-requests).

### Direct · KServe

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata: {name: llama, namespace: models}
spec:
  parentRefs: [{name: acme-gw, namespace: default, sectionName: serve}]
  hostnames: [tenant.test]
  rules:
  - matches:
    - path: {type: Exact, value: /v1/chat/completions}
      headers: [{type: Exact, name: x-gateway-model-name, value: llama}]
    backendRefs: [{group: inference.networking.k8s.io, kind: InferencePool, name: llama}]
```

### Forwarding · AGC

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata: {name: forward, namespace: default}
spec:
  parentRefs: [{name: acme-gw, sectionName: trial}]
  hostnames: [tenant.test]
  rules:
  - backendRefs: [{name: acme-proxy, port: 8080}]
```

The [forwarding rule](https://gateway-api.sigs.k8s.io/reference/api-types/httproute/) covers every path on the tenant hostname. Praxis selects the API or inference backend and rejects unknown paths. Verify the active configuration on each replica. Restrict access to internal ports and derive model identity from trusted inputs.

### 3 · Keep the public edge and upstream TLS stable

Both Gateway Services are internal in this lab. The client connects to the edge Service using the public hostname. The platform supplies the TLS Secret `tenant` and the CA ConfigMap `tenant-ca`. The [BackendTLSPolicy](https://gateway-api.sigs.k8s.io/guides/user-guides/tls/) makes the edge validate the tenant Gateway for both upstream ports.

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata:
  name: edge
  annotations:
    networking.istio.io/service-type: ClusterIP
spec:
  gatewayClassName: istio
  listeners:
  - name: public
    hostname: tenant.test
    protocol: HTTPS
    port: 443
    tls: {mode: Terminate, certificateRefs: [{name: tenant}]}
---
apiVersion: gateway.networking.k8s.io/v1
kind: BackendTLSPolicy
metadata: {name: acme-gw}
spec:
  targetRefs:
  - {group: "", kind: Service, name: acme-gw-istio}
  validation:
    caCertificateRefs:
    - {group: "", kind: ConfigMap, name: tenant-ca}
    hostname: tenant.test
```

### If the client already connects directly to the tenant Gateway

Keep the existing public listener. The [single-listener test](cutover.md) activated an exact `POST` match for promotion and withdrew it for rollback. A competing header match split the tenant. Require exclusive inference matches and route-level policy isolation.

## Policy continuity

The following checks cover the target path, where PPE owns standalone accounting. The [temporary Limitador experiment](#the-production-switch) must also prove how accounting moves to PPE before direct routes can retire.

Verify the authorization and limit rules that apply before the first forwarded request. The tenant [Gateway defaults](https://docs.kuadrant.io/latest/kuadrant-operator/doc/overviews/auth/) can reach new routes. A mandatory override can survive a more specific policy.

**Forwarding route policy to test.** Removing the model route may leave the forwarding route with the [Gateway’s zero-token default](cutover.md#policy-selection-on-one-listener). After verifying PPE enforcement during isolation, MaaS could attach a `TokenRateLimitPolicy` to each eligible forwarding route. The policy would contain one limit with no rates. MaaS uses this form for unlimited subscriptions. Its effect here remains unverified.

Keep the Gateway default and authorization policy in place. Verify the selected policy on every path before and after removal. Test the final catch-all with a controlled request before withdrawing the temporary match. If the forwarding route also handles traffic outside PPE’s scope, hold retirement until that traffic has separate protection.

| Traffic | Owner during the move | What must pass before cutover |
|---|---|---|
| Direct inference | MaaS through Kuadrant | Preserve direct authorization and subscription limits while the direct path is active. Settle usage for requests already admitted. |
| Forwarded inference | MaaS through PPE after transfer | Restrict both AGC payload processors and the legacy inference rules to direct traffic. Confirm that forwarding reaches PPE with its own protections. Deny unknown or revoked models. Demonstrate one authorization decision for model access and one usage charge. |
| MaaS API, catalog and API keys | MaaS defines access. Praxis enforces it on the forwarded path. | Verify authorized calls, denials and the health exception on both paths. API calls bypass the picker and inference accounting. |
| Portal and OAuth callbacks | Portal owner retains its existing policies | Verify sign-in, callbacks and protected pages. A portal session alone must never authorize inference. |
| Batch and file APIs | Batch owner and MaaS verify the deployed controls | Record intended anonymous access and identity propagation. Block the move until the installed endpoints and their owners are known. |
| External routes and custom policies | AGC and platform owners | Inventory effective overrides, filters, grants and non-model routes. Hold the switch if any affected path has no verified replacement. |

A [policy target](https://docs.kuadrant.io/latest/kuadrant-operator/doc/reference/tokenratelimitpolicy/) alone cannot establish isolation. A direct limit still charged forwarded requests in both the one and two listener tests. Check the actual predicates and counter deltas on the customer Gateway.

## Token limits during a tenant switch

The model HTTPRoute owns the subscription limit and is its policy target. With the current MaaS controller, removing the last applicable tenant parent can also remove the limit even if the route survives. The Gateway authorization policy and zero-token default remain. Check the effective rules for each request.

Direct traffic uses Kuadrant and Limitador. In the proposed design, Praxis Policy Engine (PPE) replicas share a balance per tenant, user, subscription, model and window. PPE rejects exhausted budgets with HTTP 429 before inference. It reserves nothing at admission and debits observed usage once at completion.

**Open question for MaaS Product and Engineering.** Do token limits guarantee a fixed allowance for the entire window, or may a planned migration start a fresh window? Decide for cutover and rollback before moving traffic. The Redis and Limitador investigation is ongoing. It must establish whether remaining balances, expiry and usage arriving after detachment can be carried across both changes. The [lab rollback](cutover.md#longer-drain-on-one-listener) restarted the direct counter before its original expiry.

> [!WARNING]
> **Verify isolation.** Use the same identity, subscription and model on both paths. Only the admitting path may charge usage. MaaS targets the model HTTPRoute without a default destination port. Check [effective policy](cutover.md#policy-isolation-on-two-listeners) on the customer’s listeners.

AGC places the direct picker after Kuadrant, immediately before the router. Verify this order and [full HTTP completion](cutover.md#direct-streams-and-filter-order) before promotion and after rollback.

### One subscription, one model, one user

Assume a limit of 1,000 tokens per hour, no concurrent requests and no window expiry during the example. The direct path has already charged 800 tokens. The Praxis counter starts empty.

| Event | Limitador usage | Praxis usage | Consequence |
|---|---|---|---|
| Before promotion | 800 | 0 | The direct path sees 200 tokens remaining. |
| Switch new requests to Praxis | 800 | 0 | Praxis sees the full 1,000 tokens available. The switch can expose 800 extra tokens. |
| Praxis serves 300 tokens | 800 | 300 | The caller has used 1,100 tokens in total. Neither system sees the combined usage. |
| Roll back with the original limit intact | 800 | 300 | Limitador can still see 200 remaining. Removing and recreating the limit can instead start a new counter. |

### Consequences of the decision

- **Preserve the window.** Keep the remaining balance and expiry across both paths. Verify a shared balance or transfer that includes late usage. The proposal does not yet define how to transfer balances.
- **Allow a reset.** Specify when it may happen, how much extra usage it permits and how to prevent repeated resets. Explain the effect to tenant admins before migration.

**In either case,** retain usage records and charge each billable request once. Keep accounting active until in-flight requests report their final usage.

**MaaS and QE** should test real subscriptions with partially spent and exhausted windows. Switch and roll back before expiry. Check the balance and expiry on both PPE replicas, including after disconnects and late usage.

## Retirement during maintenance

Both [authorization options](migration-adr.md#when-does-the-admin-authorize-retirement) require a verified maintenance window. For early migrations, a platform operator could coordinate the steps from a runbook. AGC would report progress and reconcile its own routes. This still requires a tested pause control and confirmation from MaaS that all usage is final.

| Step | Owner | Required outcome |
|---|---|---|
| Announce | Tenant admin | Confirm authorization and notify clients of the planned interruption. Agree on a drain deadline and recovery procedure with the operator. |
| Pause | Network operator and Praxis | Stop new production requests on every affected path. Verify [`TrafficIsolated`](api.md#operation-status) on every replica. Let queued work, streams and provider calls finish. |
| Settle | MaaS | Reconcile charges through the pause, including Praxis usage reported to Limitador. Preserve closing balances and expiry for recovery. Apply the [agreed quota rules](#token-limits-during-a-tenant-switch) to PPE. |
| Transfer accounting | MaaS and PPE | Verify opening balances and test PPE with allowed and exhausted subscriptions. Only then apply and test the proposed [forwarding route policy](#policy-continuity). Keep production paused. |
| Remove routes | KServe, AGC and MaaS | Recheck the entire batch before [delegation](api.md#dedicated-gateway). KServe detaches model parents, AGC removes provider routes and MaaS removes its API route on the [matching instruction](flows.md#tenant-reconciliation). |
| Verify | Operator or AGC | Test the final catch-all on every replica after the last model route disappears and again after withdrawing the temporary match. Check access, denials, catalog, limits and charges. |
| Reopen | Operator or AGC | Lift the pause after verification. Confirm production requests succeed and MaaS reports `directRoutes: Retired`. |

### Pausing new requests

**Proposed control.** AGC or an operator would ask Praxis to return HTTP 503 with `Retry-After` for new inference requests while admitted calls finish. A Praxis pause avoids adding a blocking Gateway route, which could change Kuadrant policy selection or drain the listener.

Praxis can pause only requests it receives. Verify coverage of new and reused connections, model and API paths, and every serving replica. If any affected request can still reach a direct backend, isolate it independently or defer retirement. Keep a controlled path for verification. Confirm that the pause persists across restarts and scaling.

**Duration.** Allow for the longest remaining request, final usage, accounting transfer, route reconciliation and verification. Without an enforced request lifetime there is no guaranteed upper bound. If the drain deadline expires before transfer, cancel the attempt and verify the retained path. A retry requires a new window. Terminating active streams would require a separate, explicit product decision.

**Failure.** If the original routes, policies and balances are intact, verify Kuadrant enforcement and resume traffic on Praxis with Limitador accounting. Once accounting or routing changes, keep traffic paused through [isolated recovery](#recovery-after-retirement). Expired evidence or a missed deadline never authorizes reopening.

**Future live retirement** would require one shared counter or a per-request accounting decision that reserves a common allowance across the transition and accepts late usage. Neither mechanism has been validated.

## Draining the old path

Routing and accounting drain separately. A direct route can be idle while Praxis requests still debit its counter. The following checks establish when direct traffic has stopped. They cannot authorize retirement.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/drain-dark.svg"><img src="figs/drain.svg" alt="One HTTP/2 connection carries an old stream and a new request to different listeners."></picture>

One HTTP/2 socket in the [Istio experiment](cutover.md) reached the new backend at 2.292 s while a 95-second stream was still arriving from the old one. The response ended at 95.033 s. These are sampled request times. Neither value sets a drain deadline.

### The network operator verifies the switch

- Observe the selected target at every edge replica. Probe fresh connections and reuse existing HTTP/1.1 and HTTP/2 connections. A TCP port change alone left old connections sending new requests to the previous listener.

### MaaS verifies completion

- Correlate outstanding requests and usage with the old tenant attachment. Include queued work, streaming and delayed responses, cancellations and provider calls. Keep the old policy effective through settlement.

### When is direct route retirement safe?

After a separate switch, keep direct routes through the rollback window and the [accounting transfer](#retirement-during-maintenance). With pure fallback, removal itself changes routing and requires the same protections before cutover.

| Observation | New calls on Praxis | Direct path drained | Operator decision |
|---|---|---|---|
| Old stream open | True | False | Let the old path finish its response and record usage. Never replay a request. |
| Old socket still routes | False | False | Keep both paths available. Fix the selector or gracefully retire old connections. A lull in requests proves nothing about the next HTTP/2 stream. |
| Usage pending | True | False | Wait for the old path to settle usage exactly once. Keep its accounting dependencies available. |
| Missing evidence | True | Unknown | Hold retirement. Recover the observation source. Missing samples cannot establish zero active work. |
| Direct requests finished | True | True | Keep the direct counter. Pause new admissions during maintenance and settle usage from both paths before transfer. |
| Unsafe listener update | True | True | Hold retirement. Divert new traffic away from the affected proxies and let active calls finish, or keep the protected route in place. |

### What counts as a completed drain

Count direct inference and API requests separately on each replica. Before retiring either route, check all traffic on affected listeners, including live Praxis streams. Repeat after any change to traffic, configuration or replicas.

Leave automatic retirement disabled until isolation, drain, accounting transfer and enforcement can all be verified. Treat revocation as an immediate access decision on both paths.

### Can cleanup reset live connections?

Yes. With stock Kuadrant, deleting the direct model route updated both listeners and cut four active Praxis streams short. An [experimental build](cutover.md#kuadrant-on-the-direct-listener-only) kept `trial` unchanged. All four finished. Rehearse every removal and restoration on the target build.

## Deferred cleanup or independent proxies?

If the supported listener drain cannot cover active responses, divert traffic to independent proxies or wait for a safe maintenance window. Deferral requires an independent switch. With only a fallback route, defer the switch as well.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/retirement-dark.svg"><img src="figs/retirement.svg" alt="After promotion the edge can reach Praxis through the old Gateway&#x27;s second listener or send requests straight to the Praxis Service on a path independent of the old Envoy pods."></picture>

Both examples start after the traffic switch. The same HTTP-aware edge owned the public URL in both [comparison runs](cutover.md). The tests used a stand-in Service for Praxis. Deferred cleanup also works with a route switch on the existing Gateway alone.

### 1 · Deferred cleanup

- Keep the original model and API routes protected on `serve` for rollback. Restrict access to approved probes, including through alternate ports or headers.
- MaaS keeps the direct policy and revocations current for rollback. Check whether the counter still receives charges from Praxis. AGC withholds the retirement instruction from KServe.
- To retire, the operator diverts or pauses new work on every affected path and waits for active calls and accounting to finish. A pause can cause downtime. A timer alone cannot create a safe window.

### 2 · Independent proxies

- The network operator keeps the public endpoint on an independent edge. After promotion it sends inference and public API requests directly to the Praxis Service.
- AGC and MaaS verify TLS identity, access, limits and accounting on the new path. Confirm that requests cannot bypass policy when the old Gateway leaves the path.
- After drain and the rollback window, check management activity and other tenants on the old proxies. Revalidate the affected attachments before retiring them.

### How to choose

**If the drain bound is unavailable, defer cleanup** when an independent switch lets both paths remain protected. Name an owner and a safe maintenance window for retirement.

**Use independent proxies if live traffic cannot pause and the shared listener cannot protect it.** Plan overlapping capacity, TLS, policy checks and a stable public address. The comparison assumed an existing edge. Introducing one requires a separate cutover.

### Recovery after retirement

MaaS creates the token limit only after the direct route exists on the tenant Gateway. Restoring a live route can immediately redirect requests before that limit takes effect. The Gateway default may deny valid requests during this interval.

Verify isolation on every affected path. Identify the last verified counter, drain both paths and settle outstanding usage, including any new PPE charges. Restore missing routes, reconcile their limits and balances, remove the temporary forwarding policy when direct protection is effective, then verify authorization, priority, catalog visibility and actual charges through each replica before reopening traffic. Route and policy status alone are insufficient. Keep traffic paused on any discrepancy.

In the earlier transport control without AGC, all 16 long calls failed at a 45-second drain when the edge still forwarded through the old Gateway’s second listener. All 16 completed when the edge bypassed those pods. A second listener can still help with rehearsal. Use `sectionName` to scope route attachment. Neither guarantees an independent request path.

## Who configures drain?

Envoy starts its drain timer when the listener changes. Waiting longer before cleanup leaves the timer unchanged. Check the deployed value on each replica.

| Change | Owner | What protects active calls? |
|---|---|---|
| Switch routes on a stable listener | Network operator and AGC | Keep both backends healthy. Verify new requests go to the selected path and previous calls and usage finish. The route-only switch needed no timed pause in the spike. |
| Change an Istio listener or its filters | Network operator | Verify the [effective listener drain](#listener-drain-decision) on every replica. If there is no safe bound, [isolate traffic or use a maintenance window](#deferred-cleanup-or-independent-proxies). |
| Roll back from Praxis or replace a replica | Platform operator and Praxis | Stop sending new work to the outgoing instance. Confirm active calls and usage have finished before terminating it. Keep other replicas available. |
| Migration exceeds its deadline | Platform operator · migration runbook or monitoring rule | Alert the operator and retain the protected path. A deadline cannot prove drain or authorize retirement. |

### What needs to drain on Praxis?

Supported route reloads preserve active requests. During restart, the reviewed Pingora runtime allows **at most five seconds** after graceful connection shutdown begins, regardless of the overall timeout. Drain before `SIGTERM`. Verify usage delivery and HTTP/2 reuse on the deployed build.

## Gateway support on OpenShift

Confirm the supported settings for the customer’s Gateway controller before planning a change. An effective default may already cover bounded requests.

| Gateway owner | Support status | What to verify |
|---|---|---|
| Mesh administrator · OpenShift Service Mesh 3.3 | Red Hat lists [Gateway API ingress and ProxyConfig](https://docs.redhat.com/en/documentation/red_hat_openshift_service_mesh/3.3/html/release_notes/ossm-release-notes-feature-support-tables) as generally available. The Red Hat Istio 1.28.10 implementation can pass the annotation to Envoy. | The [workload annotation](https://istio.io/latest/docs/reference/config/annotations/#ProxyConfig) and the [ProxyConfig resource](https://istio.io/latest/docs/reference/config/networking/proxy-config/) have different fields. Confirm support for the exact override and verify its effective value on each proxy. |
| Ingress Operator · OCP 4.22 `openshift-default` | The [OpenShift Gateway API guide](https://docs.redhat.com/en/documentation/openshift_container_platform/4.22/pdf/ingress_and_load_balancing/configuring-ingress-cluster-traffic) documents infrastructure annotations for load balancers. The Ingress Operator team confirmed that setting `proxy.istio.io/config` through Gateway infrastructure annotations to tune `drainDuration` is unsupported for `openshift.io/gateway-controller/v1`. | Measure the deployed default. Test cleanup with requests that outlast that window. If any live path would break, isolate it or defer cleanup. Leave managed resources under operator control. |

### Upstream Istio experiment

The same [Gateway infrastructure](https://istio.io/latest/docs/tasks/traffic-management/ingress/gateway-api/) annotation reached both Envoys in the Istio 1.30.5 transport test and the 1.32.1 integrated test. It required a rollout. The managed OpenShift controller does not support this override.

```yaml
spec:
  infrastructure:
    annotations:
      proxy.istio.io/config: '{"drainDuration":"120s"}'
```

**Where supported, configure listener drain before migration.** Changing [Istio proxy configuration](https://istio.io/latest/docs/reference/config/istio.mesh.v1alpha1/#ProxyConfig) requires a rollout. Verify the effective duration on every serving replica. Pod shutdown has a separate setting, `terminationDrainDuration`. Rehearse that rollout independently.

### Choosing a value

Derive the value from the enforced request lifetime plus operational margin. Include streamed responses and time before the first byte. A workload percentile or idle timeout cannot bound a request that keeps producing tokens.

A finite timer cannot guarantee completion for unbounded streams. A new stream can start just before a listener update. Isolate the change from live traffic or retain the protected attachments.

## Canary by published model

**Alternative outside the tenant-wide proposal.** Measure each service separately. Switch shared budgets together. The [single listener test](cutover.md#single-listener-fallback) moved one model at a time. A more specific match kept the direct counter active for Praxis traffic. Deletion removed that counter. Per-model rollout requires independent budgets or a shared balance across both paths.

> [!WARNING]
> **Per-model routing would require a separate control.** The proposed `AITenant` mode applies to the whole tenant. This example assumes [external provider support](external-models.md) and independent subscriptions for `llama` and `orca`. If they share a budget, move both together, including all aliases and endpoints.

Even with separate model budgets, switching one service or rolling it back can expose extra allowance before its rate limit window expires. Apply the [counter decision](#token-limits-during-a-tenant-switch) to each move.

| Decision | llama · KServe | orca · external | Evidence |
|---|---|---|---|
| Baseline | Envoy + ExtProc | Envoy + ExtProc | Record each model’s normal behavior by endpoint, request size and streaming mode. |
| Move llama | Standalone Praxis | Envoy + ExtProc | Compare llama with its own baseline. Watch orca for changes that affect both paths. |
| Roll back llama | Envoy + ExtProc | Envoy + ExtProc | Verify that Envoy routes new llama requests to KServe again. Let Praxis finish its admitted calls and account for their usage. |
| Move orca after validation | Standalone Praxis | Standalone Praxis | Repeat the checks for orca before moving it. This example requires an independent switch for each model. |

Bind the admin’s selection to the `MaaSModelRef` UID. Revalidate the model and Gateway. A trusted classifier must strip caller routing headers, resolve the model and reject unknown IDs. Prevent direct access to internal listeners. Verify routing and accounting on every replica.

### How to decide whether to expand

For each tenant, publication and observed path, compare error rates, incomplete streams, p95 time to first token, expected and unexpected 429s, and tokens charged against completed usage. Agree on thresholds and a minimum sample before promotion. Watch the switch itself for traffic reaching both paths while replicas converge. Pause on unexpected routing, double charging or missed denials.

**Keep shared budgets together.** An independent traffic switch can preserve direct routes for rollback. With a catch-all, move one service at a time only if it has an independent subscription. Hold retirement if policy isolation or billing remains uncertain.

## Migration acceptance tests

Run the [acceptance tests](acceptance.md) on the target platform in both directions. Before cutover, the tenant admin, security reviewer and network operator should agree on the expected results, rollback thresholds and recovery procedure.
