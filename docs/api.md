# API for publication and routing

API reference / Proposed contract.

The tenant admin would request a migration through `AITenant`. AGC coordinates the move. When all attachments move together and the customer permits Gateway edits, AGC would set a delegation annotation. KServe would reconcile the affected route parents.

| Topic | Summary | Detail |
|---|---|---|
| Model owner | Existing publication | [MaaSModelRef](#the-model-owner) links the model to the tenant. |
| Tenant admin | Select the data plane | Request the switch and review the [retirement options](#retirement-authorization). |
| Network operator | Verify traffic | Check the effective listener drain and verify [which route parents changed](#agc-and-kserve). |

## Tenant decision

`AITenant.spec.gateway` identifies the Gateway today. The proposed [`spec.dataPlane.mode`](migration-adr.md#tenant-data-plane-modes) selects who routes inference and requests [automatic cutover](flows.md#automatic-cutover) once all prerequisites can be verified. Choosing an external processor for Envoy remains a separate setting. A future Gateway API implementation by Praxis could use `PraxisGateway`. Only `EnvoyExtProc` and `PraxisStandalone` are proposed here.

**Default only on creation.** Admission records whether the admin selected a mode or accepted the new-tenant default. AGC verifies Gateway use before applying that default. A new tenant can start on `PraxisStandalone` only on a verified unused Gateway. Any existing traffic requires explicit opt-in. Upgraded tenants with no mode keep `EnvoyExtProc`.

**Check the Gateway before acting.** After a restart or a new claim, reconstruct the serving path from the effective routes, policies and traffic. Missing status or a missing route cannot prove the Gateway is unused. If Praxis is serving, a request for `EnvoyExtProc` starts [rollback](migration.md#cutover-and-rollback).

| Who | Decision or action | Evidence |
|---|---|---|
| Tenant admin | Set `spec.dataPlane.mode` to request migration or rollback. | MaaS reports the active mode and whether the direct routes remain available. The network operator verifies the retirement window. |
| MaaS and AGC | MaaS validates the claim and access rules. AGC verifies Praxis and the forwarding route before requesting delegation. | Every serving replica has the intended configuration. Policy, quota and listener checks pass. |
| KServe | Reconcile the effective routing decision without interpreting tenant policy or Praxis configuration. | Report which direct attachments were removed or restored. Preserve unrelated parents. |

## Retirement authorization

The proposed fields are illustrative. Both alternatives start with the same `AITenant` edit. The API must define whether that edit also authorizes retirement.

### Switch to Praxis

```yaml
spec:
  dataPlane:
    mode: PraxisStandalone
```

AGC configures the Proxy, checks readiness and adds the temporary forwarding match. After verification, the cutover operation ends and MaaS reports the observed state.

```yaml
status:
  dataPlane:
    activeMode: PraxisStandalone
    directRoutes: Retained
```

Publication resumes. While both paths remain available, the admin can compare error rates, latency and token charges. Verify that Kuadrant and Limitador still account for every billable request exactly once.

### Option A · One edit

The original request also authorizes retirement. The platform can schedule maintenance after the agreed retention period. The tenant spec stays unchanged. See the [pending operation](flows.md#example-before-retirement).

### Option B · Two edits

The first edit leaves direct routes in place. Days or weeks later, the admin can authorize retirement with a second edit.

```yaml
spec:
  dataPlane:
    mode: PraxisStandalone
    directRoutes: Retired
```

Accept the second edit only after verified cutover. Its new spec generation authorizes a separate operation. It cannot start the pause outside the agreed maintenance window.

### Observed routes in either design

MaaS reports `status.dataPlane.directRoutes` as `Retained` while the routes are intact, `Unknown` during partial removal and `Retired` after verifying removal and the final traffic path.

### Rollback in either design

Set `mode: EnvoyExtProc`. In option B, clear the retirement request in the same edit. Reject `EnvoyExtProc` combined with `directRoutes: Retired`. AGC verifies retained routes and accounting before withdrawing the temporary match. If either has changed, follow [isolated recovery](migration.md#recovery-after-retirement).

## The model owner

The service pins its direct route to `serve`. Here `spec.router.scheduler` configures an endpoint picker to choose a worker for each request. Before adding a second listener, resolve any unqualified parents that could also attach there.

### Existing service fragment

```yaml
apiVersion: serving.kserve.io/v1alpha2
kind: LLMInferenceService
metadata:
  name: llama
  namespace: research
  labels:
    team: blue
spec:
  router:
    gateway:
      refs:
        - name: acme-gw
          namespace: openshift-ingress
          sectionName: serve
    route: {}
    scheduler: {}
```

### Existing publication

```yaml
apiVersion: maas.opendatahub.io/v1alpha1
kind: MaaSModelRef
metadata:
  name: llama
  namespace: research
spec:
  tenantRef: acme
  modelRef:
    kind: LLMInferenceService
    name: llama
```

MaaS validates `tenantRef` against the effective Gateway claim. If omitted, require a unique tenant match. Read the served model ID from status.

A publication alone grants no access. Reject mixed ODH and MaaS Gateway references.

### Existing claim

```yaml
apiVersion: maas.opendatahub.io/v1alpha1
kind: AITenant
metadata:
  name: acme
  namespace: ai-tenants
spec:
  gateway:
    name: acme-gw
```

### Existing Gateway

The platform resolves the Gateway namespace. The customer chooses the listener name and port. These excerpts omit TLS and other required fields.

```yaml
kind: Gateway
metadata:
  name: acme-gw
  namespace: openshift-ingress
spec:
  gatewayClassName: istio
  listeners:
    - name: serve
      protocol: HTTPS
      port: 443
      hostname: tenant.test
```

## Operation status

**Proposed on `AITenant`.** AGC owns `operation` and `rollbackUntil` under `status.dataPlane`. MaaS owns `activeMode`, `directRoutes`, accounting status and tenant conditions. MaaS currently replaces status from an earlier read while preserving selected fields. Both controllers must patch only their own fields and retry conflicts against a fresh read.

AGC assigns a new ID for each cutover, retirement or reversal. Bind it to the action, tenant UID, requested mode, Gateway UID and listener. In option A, AGC records `rollbackUntil` from the agreed retention period. In option B, AGC waits for the explicit retirement request. The operation deadline triggers escalation. Neither a deadline nor a spec edit proves that traffic is isolated.

Track `observedGeneration` and a separate `publicationDigest` over publication UIDs, served IDs and desired attachments. An unrelated tenant edit preserves the ID. Changes to identity, policy, guardrails or publications invalidate affected checks. Apply stops and revocations immediately. Recompute the digest, inventory actual parents and resume only unfinished work under the same ID. A different Gateway or listener requires a new operation.

| Proposed condition | Who supplies the evidence |
|---|---|
| `ControllersReady` | MaaS and KServe report installed capabilities for subscriptions without direct routes and for route delegation. AGC checks both deployments, including after upgrades. An absent or outdated report blocks the operation. |
| `AttachmentsReady` | AGC compares actual parents with the expected set. After delegation, require acknowledgements for the operation ID, direction and target UIDs. Revalidate unchanged attachments after a publication change. |
| `RuntimeConfirmed` | AGC checks the proposed [Proxy condition](#where-the-revisions-come-from) against the current routing and policy inputs. A restart or scale event invalidates earlier reports. |
| `ListenerSafe` | For live changes, the network operator verifies the effective drain per replica against an enforced maximum lifetime plus margin. Automation needs a supported source for both values. During maintenance, require isolation and completed drain instead. |
| `TrafficIsolated` | The network operator verifies the [pause](migration.md#pausing-new-requests) on every affected path and replica, including reused connections. Bind the report to the operation ID, scope, replica set and window expiry. Require it throughout retirement and isolated recovery. |
| `TrafficVerified` | A platform test client probes every Gateway replica, model and API path with a dedicated test subscription. Record the selected backend, allow and deny results, and charges to the test budget. Verify that tenant balances stay unchanged. |
| `AccountingReady` | At cutover, MaaS identifies one counter per subscription. At retirement, it also confirms settlement through the admission cutoff and verifies opening balances and expiry. AGC reads the operation ID and aggregate result from `status.dataPlane.accounting`. Keep individual balances in the accounting system. |
| `RoutesReadyForRemoval` | Only during `Retire`, AGC verifies the maintenance window, current isolation, drain, PPE enforcement and accounting transfer for the whole batch. MaaS checks this condition, operation ID and scope before removing its API route. |

AGC records the results on the operation with reason, transition time and `observedGeneration`. These reports and the interfaces for networking and probes are proposed. Missing, stale or conflicting evidence yields `Unknown`. Recheck before each action. MaaS reports `CutoverReady` from current prerequisites and updates `activeMode` only after traffic verification. See the examples for [cutover](flows.md#example-while-agc-waits-for-praxis) and [retirement](flows.md#example-before-retirement).

## AGC and KServe

Verify [attachment safety](migration.md#before-attaching-a-route) before any forwarding change. With a separate switch, keep direct routes through final accounting and the rollback window. With pure fallback, detachment itself switches traffic. Hold that approach until both charging after detachment and protected recovery work.

**KServe owns direct model routing.** A one-time deletion leaves the desired route in place. KServe must honor delegation on every reconcile, including after a restart. MaaS handles the [API route](flows.md#maas-api-requests). AGC handles [external models](external-models.md).

| Rule | Controller behavior |
|---|---|
| Scope | AGC matches authorized publications to the claimed Gateway and inventories every affected attachment. A Gateway-wide signal requires all current and future KServe attachments to qualify. |
| Changes | Revalidate when the tenant, Gateway, service or effective parent changes. A replacement UID invalidates earlier observations. Hold new attachments until authorized and ready. |
| Effective parent | Resolve defaults, `baseRefs`, inline route parents and Gateway namespace. Match the Gateway UID and exact listener in the resolved service configuration. A broad parent cannot be partially suppressed. Keep the match after detachment so KServe does not recreate the route. |
| Conflict | Reject overlapping instructions, stale identities, unresolved refs, partial shared groups and user-owned routes in the retirement set. Report the affected target. Do not silently choose a winner. |
| Reconciliation | Suppress only the authorized KServe-managed parents. Remove a route only when it has no remaining parents. Preserve the declared Gateway reference, workload and any configured pool and picker. |
| Rollback | Verify the retained direct path before switching back. If a route is missing, first isolate traffic, restore its parents, let MaaS recreate its limit and verify enforcement before readmitting traffic. |

## Delegation options

Prefer a Gateway annotation for a dedicated Gateway where all attachments move together and AGC has write permission. A partial migration or a read-only Gateway requires another mechanism. The [kind experiment](cutover.md#longer-drain-on-one-listener) changed routes manually and did not test any of these integrations.

### Dedicated Gateway

For a dedicated Gateway, AGC would request route retirement with two annotations in one patch. The customer must grant write access. All current and future attachments must qualify. These keys are illustrative and require KServe changes.

```yaml
metadata:
  annotations:
    serving.kserve.io/inference-routing: delegated
    serving.kserve.io/inference-routing-operation: "acme-8-02"
```

Use `delegated` to suppress managed parents or `direct` to restore them. KServe can reconcile many services concurrently. Validate the entire batch before patching the Gateway. Each service acknowledges the operation ID, direction and effective parent after observing the actual route. Ordered removal needs [per-target selection](#mixed-scope).

**Recovering enrollment.** AGC must retain the Gateway UID, direction and operation ID independently of the annotation and service status. A proposed platform integration would expose that record to KServe on every reconcile, including new and recreated services. Hold route changes when enrollment is unknown or an enrolled Gateway has a missing annotation or conflicting ID. Allow normal routing only when the lookup confirms no enrollment.

KServe must recheck the effective parent on both Gateway and enrollment changes. A write through `v1alpha1` can discard newer status fields. Service acknowledgements are therefore observations. The durable enrollment store, lookup and protection against stale writes remain open. Defer delegation unless the platform can recover enrollment. The prototype restores direct routing when the annotation disappears.

### ODH integration

An ODH reconciliation hook could resolve the authorized tenant decision for each effective parent without changing the customer Gateway. It must wait for AGC to verify the requested mode and readiness, notify KServe of changes and report the applied state. The integration point remains open.

### Mixed scope

Use a [namespaced policy](#optional-routing-policy) if services need independent selection, listener-specific delegation or per-target conditions. This option would add a KServe CRD.

## Readiness and acknowledgement

Backend health, publication enforcement and migration completion are independent observations. They can become true at different times.

| Writer and signal | What the reader may conclude | What still needs checking |
|---|---|---|
| KServe · `status.router` | The service exposes observed Gateway and scheduler information. | Retain the declared Gateway identity without inventing accepted listeners or routes. Check workload and EPP health. Keep the declared Gateway separate from observed route bindings and let MaaS publish the verified client URL. A remaining direct parent still needs pool acceptance. |
| MaaS · proposed `MaaSModelRef.status.routing` | Authorized input identifies tenant, model kind and UID, Gateway UID, served IDs and paths. For KServe, report the workload Service or the configured pool and picker, plus TLS identity, grouping and weight as applicable. AGC resolves external provider details separately. | Resolve from backend status. Avoid waiting for aggregate readiness that is blocked on the parent being retired. |
| AGC · forwarding route and external attachments | Check `Accepted` and `ResolvedRefs` for the intended route parent. Keep provider admission independent of per-model routes in standalone mode. | Read the Praxis runtime condition before confirming that the required revision is serving. |
| MaaS · proposed `CutoverReady` on `AITenant` | Summarize AGC’s pre-cutover checks for the requested mode. Report the first unmet prerequisite, including its reason and the tenant generation. | AGC revalidates the underlying resources before acting. A [tenant condition](flows.md#automatic-cutover) can become stale even when the tenant spec stays unchanged. |
| MaaS · proposed `AITenant.status.dataPlane.activeMode` | Report where new requests go after AGC verifies all in-scope models and the API on every Gateway replica. In-flight requests can still finish on the previous path. | For mixed or stale observations, omit the mode and report `DataPlaneReady=Unknown` with the current `observedGeneration`. Recheck before proceeding. |
| MaaS · publication and subscription status | Report the policy observed on the active path. A loaded policy alone cannot prove isolation or continuity of the remaining balance. Verify denials and counter changes on both paths. | A route policy may disappear during cleanup. Keep the old path's evidence separate until streams drain. |
| KServe · effective routing | Report the operation ID and applied direction for each effective parent. Distinguish a request from observed removal or restoration. | Ignore earlier acknowledgements. A pending deletion still counts as present. Verify traffic separately. |

### How a blocker reaches the operator

For a managed pool with Gateway refs and no accepted parent, KServe reports `InferencePoolReady=False` and `WaitingForGateway`. `RouterReady` inherits that reason if it is the first failure. A populated `status.router` alone cannot establish acceptance.

Under the proposed delegation contract, with no remaining direct pool consumer, leave `InferencePoolReady` unset and keep checking the pool object, scheduler and workload. Without valid delegation, retain current readiness checks. No KServe condition waits for Praxis to call back.

## Where the revisions come from

[Praxis enhancements #46](https://github.com/praxis-proxy/enhancements/issues/46) proposes two checks. Before publication, discover which filters the target build supports. After publication, identify the active filter and policy configuration on each serving instance, including policies reloaded from files.

**Proposed status on `Proxy`.** The Praxis Gateway Controller would aggregate instance reports into `ConfigurationApplied`. AGC would check this condition and compare the confirmed revision with the expected one. The reporting protocol and status fields remain [open](migration-adr.md#open-questions).

| Evidence | Source | How to use it |
|---|---|---|
| Tenant and Gateway | MaaS resolves the publication to `AITenant.metadata` and reads the actual `Gateway.metadata` via its validated claim. | Use the tenant’s own name, UID and generation. Record the observed Gateway UID and generation next to the listener. Reject replacement or a listener edit. Each condition records its own `observedGeneration`. |
| Published proxy | Praxis computes `Proxy.status.desiredRevision` and sets `publishedRevision` after writing the main config and workload. | Compare these for publication drift. The hashes exclude mounted file contents and generated policy documents. AGC supplies routes and provider bindings as desired inputs. |
| Policy | MaaS writes `Policy.spec`. The policy controller exposes `status.effectiveRevision` for that policy spec. | Match UID, spec digest and generation consumed by `Programmed`. A policy-only edit can leave the main proxy hash unchanged. Include referenced files in the comparison. |
| Expected configuration · proposed | Praxis builds a versioned manifest of the rendered main configuration, ordered routes, provider bindings, policy documents and referenced file versions. | The revision must change when routing order, policy or credentials change. A rotation requires a fresh acknowledgement. Record secret versions without exposing their contents. |
| Serving members · proposed | Praxis watches the Service, associated EndpointSlices and Pods. Resolve actual eligibility, port, Pod UID and process identity, including a restart in the same Pod. | Correlate reports against the current member set. Exclude stale processes from service or hold. No public membership counter is necessary. Check draining connections separately. |
| Applied configuration · proposed | Each eligible process identifies the configuration currently serving requests. If a reload fails, report the failure and the revision still in effect. The proxy controller checks fresh reports and rechecks the input snapshot and members before publishing status. | Expose expected and confirmed digests together under `status.configuration`. Only confirm a nonempty, unchanged set with matching reports. Clear confirmation on invalidation. A count or startup annotation alone cannot prove reload. |

### Example at the proxy

The expected digest below is illustrative. No common confirmed digest exists yet. The proxy generation is independent of the tenant generation.

```yaml
kind: Proxy
metadata:
  name: acme-proxy
  generation: 12
status:
  configuration:                         # proposed
    expected:
      digest: "sha256:ac13…"
    members:
      eligible: 2
      confirmed: 1
  conditions:
    - type: ConfigurationApplied
      status: "Unknown"
      reason: AwaitingRuntimeReports
      observedGeneration: 12
      lastTransitionTime: "2026-12-14T10:00:00Z"
      message: "One serving process has no current load report."
```

### Proposed condition semantics

Use the Proxy generation in `observedGeneration`. A policy-only edit can change the expected digest without changing the Proxy generation.

| ConfigurationApplied | Evidence | AGC action |
|---|---|---|
| `True` · `AllReplicasConfirmed` | At least one process is serving and every eligible process reports the exact expected revision. `confirmed.digest` matches `expected.digest`. | Validate the current inputs and proceed with the remaining cutover checks. |
| `False` · `ConfigurationRejected` or `RevisionMismatch` | A process rejected the configuration or confirmed a different revision. | Keep the existing routes and surface the failure on the tenant. |
| `Unknown` · `AwaitingRuntimeReports` | The serving set is empty, has changed or lacks fresh reports. | Wait for current reports before advancing. |

Invalidate confirmation on changes to policy, referenced files, serving membership or process identity, and when reports expire. Recheck after a restart within the same Pod. Define report authentication, expiry and how new replicas are kept out of traffic until confirmed.

### What can proceed without acknowledgement?

Rehearsal can proceed with fixed inputs. Automatic cutover requires confirmation of the active revision on every serving process. Neither the [current rollout status](https://github.com/praxis-proxy/gateway-controller/issues/87#issuecomment-7314139082) nor the successful reload metric provides that evidence. AGC would read the aggregate Proxy status without issuing inference requests or scraping individual Pods.

**Candidate for the first migration.** Test a fresh rollout with fixed inputs and a versioned policy name. An in-cluster test client would read the Service’s `EndpointSlices` and test routing, allowed requests and denials against each ready, non-terminating endpoint. Repeat after a configuration, policy or membership change. Requests to the Service IP can reach the same Pod repeatedly.

Whether this is sufficient for the first production migration remains [open](migration-adr.md#open-questions). A successful rehearsal cannot confirm later policy reloads. Hold automatic cutover until the required runtime evidence is available.

> [!WARNING]
> In the [scale-up test](cutover.md#controller-rehearsal), four ready replicas enforced two different decisions. A successful probe only covers the process and policy exercised at that moment.

## ODH authorization ownership

The platform identifies who owns inference authorization for each Gateway. MaaS retains that responsibility in both modes.

### Proposed Gateway metadata for a MaaS tenant

```yaml
metadata:
  annotations:
    opendatahub.io/managed: "false"
    security.opendatahub.io/authorino-tls-bootstrap: "true"
    security.opendatahub.io/inference-auth-owner: "MaaS"  # proposed
```

The first two annotations already appear on the default MaaS Gateway. The platform that provisions the Gateway would set the third after validating the tenant claim. The value stays constant during a routing switch. Keep the existing behavior for unrelated unmanaged Gateways. Only the trusted platform provisioner may change these annotations. A custom tenant Gateway with inconsistent metadata cannot start migration.

- Use existing Gateway settings for the Gateway-wide `AuthPolicy`. Use the explicit owner before creating an anonymous policy for an individual model. Never propagate `enable-auth: "false"` to the shared proxy route.
- Retain the Authorino TLS bootstrap while any protected route needs it. Decide monitoring and Grid publication independently. Validate the advertised endpoint for Grid before cutover.
- If an existing platform-owned field already identifies external ownership unambiguously, reuse it and omit the new annotation. Avoid a second policy API in ODH.

## Optional routing policy

A namespaced `LLMInferenceServiceRoutingPolicy` would support independent model selection, mixed listeners or per-target conditions. AGC would write the spec after retirement checks pass. KServe would reconcile it and report status.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/scopes-dark.svg"><img src="figs/scopes.svg" alt="Optional policy with service selection, one Gateway section and a result per target."></picture>

In this alternative, KServe reports one result per selected service. With pure fallback, detachment also switches traffic.

### Ownership

- AGC writes the policy when the selected attachments can be retired safely. KServe owns its status.
- MaaS owns access and quota throughout the move. ODH retains its existing authorization boundary.

### What the scope costs

- Explicit references pin identities. Live selection requires protected labels and admission checks for future services.
- Multiple namespaces can reconcile at different times. Partial completion blocks cleanup.

Compare the selection methods for the same direct parent on `acme-gw/serve`.

| Service in research | By name | By label | Whole namespace |
|---|---|---|---|
| `llama` · `team: blue` | Remove | Remove | Remove |
| `granite` · `team: amber` | Keep | Keep | Remove |
| `mistral` · `team: blue` | Keep | Remove | Remove |

### By name · fixed membership

The example selects `research/llama`. `routing: Delegated` suppresses the specified managed parent. `Direct` restores it. Both values describe the KServe attachment independently of the tenant mode.

```yaml
apiVersion: serving.kserve.io/v1alpha2
kind: LLMInferenceServiceRoutingPolicy
metadata:
  name: acme-serve
  namespace: research
spec:
  targetRefs:
    - group: serving.kserve.io
      kind: LLMInferenceService
      name: llama
      uid: "4c942e58-39ef-41b2-b865-2dc489838206"
  gatewayRef:
    namespace: openshift-ingress
    name: acme-gw
    uid: "33bf469a-f527-4b5d-b447-aef961365755"
    sectionName: serve
  routing: Delegated
```

The [Gateway API policy pattern](https://gateway-api.sigs.k8s.io/geps/gep-713/) informs `targetRefs`. UIDs guard against replacement. `gatewayRef` limits the operation to `serve`. With pure fallback, applying this instruction can immediately redirect traffic.

### By label · live membership

Replace `targetRefs` with this selector to include services labelled `team: blue`. Match labels on the `LLMInferenceService` itself.

```yaml
spec:
  targetSelector:
    matchLabels:
      team: blue
```

### Whole namespace · live membership

Once all services in `research` using `acme-gw/serve` can delegate, one policy can cover them and future matches. Replace the selection field and keep the same `gatewayRef` and `routing`.

```yaml
spec:
  allInNamespace: true
```

Require exactly one selection method. Reject empty lists, empty selectors and omitted selection. A service using another section stays untouched. An explicit reference to a service without the requested attachment fails validation.

Protect labels and future attachments before enabling live membership. A match grants no publication rights. A [prototype](cutover.md#controller-rehearsal) rejected seven invalid inputs. A label edit changed membership without changing the service generation.

Keep the validated target set stable during retirement. Recheck both old and new matches when labels or parents change. A policy edit or deletion must never restore a direct route before its protections are ready.

## Policy status example

In the policy alternative, KServe would set `Accepted` from the effective service configuration and `Reconciled` from live routes. This example covers one named target at policy generation 3.

```yaml
status:
  observedGeneration: 3
  conditions:
    - type: Reconciled
      status: "True"
      observedGeneration: 3
      reason: AllTargetsReconciled
      lastTransitionTime: "2026-12-14T10:00:04Z"
      message: "All requested direct parents have been removed."
  targets:
    - name: llama
      uid: "4c942e58-39ef-41b2-b865-2dc489838206"
      serviceGeneration: 7
      conditions:
        - type: Accepted
          status: "True"
          observedGeneration: 3
          reason: AttachmentMatched
          lastTransitionTime: "2026-12-14T10:00:00Z"
          message: "The service and Gateway identities match."
        - type: Reconciled
          status: "True"
          observedGeneration: 3
          reason: DirectParentDetached
          lastTransitionTime: "2026-12-14T10:00:04Z"
          message: "The direct parent on serve is absent."
```

Aggregate `Reconciled=True` requires a nonempty, fully reconciled set. A pending deletion still counts as present. Invalidate the result when membership changes. Report `NoMatchingTargets` for an empty set and identify conflicts per target.

AGC checks the current policy generation, service UIDs and generations, Gateway identity and complete membership across namespaces. Stale results block cleanup. Traffic and drain require separate [operator checks](migration.md).

Continue with [request and controller flows](flows.md) for the reconciliation sequence, watch scope and recovery when a revision is stale.
