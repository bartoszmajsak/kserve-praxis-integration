# Request routing and reconciliation

Worked example / Proposed behavior.

Tenant `acme` publishes `research/llama`. The client keeps the same URL and model ID. In this example, `llama` uses an endpoint picker (EPP).

## One inference request

A client sends `POST /v1/chat/completions` with `model: llama`. Both paths use the tenant Gateway.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/standalone-dark.svg"><img src="figs/standalone.svg" alt="Praxis checks model access, consults the picker and sends the request to a worker."></picture>

The picker returns a worker address. The response streams through Praxis and Envoy.

### What moves to Praxis

- Praxis enforces MaaS policy and calls the picker. The AI Gateway Controller (AGC) configures the proxy and forwarding route.

### What stays in KServe

- KServe manages the workload, `InferencePool` and EPP.

| Step | RHOAI 3.6 · Envoy + ExtProc | Proposed · Standalone Praxis |
|---|---|---|
| 1 · Ingress | Envoy selects a direct model route on `serve`. | The fallback on `serve` forwards inference to Praxis. |
| 2 · Access | Kuadrant enforces MaaS authorization and limits. | The Praxis Policy Engine (PPE) checks model access and the subscription balance. |
| 3 · Worker selection | Envoy calls the EPP. | Praxis authenticates the same EPP and requests a worker. |
| 4 · Serving | Envoy connects to the worker. | Praxis verifies the worker identity and relays the response to Envoy. |
| 5 · Completion | The direct counter must survive until final usage arrives. Removing the model route can remove it. | PPE must settle each admitted request once, even after rollback. |

For services without a picker, the proxy sends requests to the workload Service. An ordinary ODH model uses a separate Gateway. The two publication paths are mutually exclusive.

## MaaS API requests

For `GET /v1/models`, the same tenant API Service returns the catalog on both paths. The routing decision moves to Praxis.

| Step | Direct route | Praxis fallback |
|---|---|---|
| Gateway | Envoy matches the MaaS API `HTTPRoute`. | One AGC route forwards both API and inference requests to Praxis. |
| API access | Kuadrant enforces the MaaS API rules. | Praxis identifies the public API path and enforces its access rules before rewriting the path. |
| Destination | Envoy calls the tenant’s `maas-api` Service. | Praxis calls the same Service over verified TLS. API requests skip model selection, the EPP and token accounting. |

**MaaS** defines the public paths, rewrites, permissions and Service identity. **AGC** configures these in the tenant proxy. **KServe** has no role in API routing.

Preserve the public `GET /maas-api/health` exception and the `/maas-api/v1` rewrite to `/v1`. Reject unknown paths and client-supplied identity headers. Send internal validation requests to the `maas-api` Service without traversing the Gateway.

> [!WARNING]
> **Check anonymous requests.** In the [API rehearsal](cutover.md#retirement-with-the-maas-api), the direct catalog returned HTTP 401. The test proxy lacked MaaS authorization and returned HTTP 200 with an empty list. Verify permissions on each public path before the switch.

## Model publication

KServe can report a Gateway while waiting for pool acceptance. Evaluate backend readiness and publication readiness separately.

1. **KServe** reports the service identity, pool, picker and workload.
2. **MaaS** validates the Gateway claim and served IDs, then writes access and quota policy.
3. **AGC** binds the policy to the proxy, configures routing and checks the serving replicas.
4. **MaaS** verifies the active path and policy before reporting availability.

### Policy updates

A budget change replaces policy digest P with Q. The [routing digest](api.md) stays at R.

| Observation | Routing | Policy | Controller response |
|---|---|---|---|
| Verified baseline | `R` | `P` | All eligible replicas report both revisions. |
| Budget changes | R | Q | Invalidate proof of enforcement for the old budget. |
| One replica still serves P | R | P and Q | Hold cutover. For a compatible change, retain the last verified configuration. For restrictions, the platform must [stop affected traffic independently](#withdrawal-and-recovery). |
| All replicas agree | R | Q | Praxis confirms the loaded policy. AGC verifies the binding. MaaS confirms the new budget after probes pass. |

The proposed [Proxy revision](api.md#where-the-revisions-come-from) covers both routing and policy. A newly started process must confirm that revision before receiving tenant traffic.

## Automatic cutover

**Proposed, blocked on evidence.** The admin requests `PraxisStandalone` on `AITenant`. AGC records the [operation and its evidence](api.md#operation-status). Missing inputs stop the first live routing change. Rehearsal can use the candidate Service.

### Example while AGC waits for Praxis

MaaS reports the observed data plane and the first unmet prerequisite on `AITenant`. The proposed `CutoverReady` condition refers to the tenant generation. The [Proxy condition](api.md#where-the-revisions-come-from) refers to the Proxy generation.

```yaml
kind: AITenant
metadata:
  name: acme
  namespace: ai-tenants
  generation: 8
spec:
  gateway:
    name: acme-gw
  dataPlane:
    mode: PraxisStandalone
status:
  dataPlane:
    activeMode: EnvoyExtProc
    operation:
      id: acme-8-01
      action: Cutover
      tenantUID: "190f8935-8035-4341-877c-7cde00d08d5d"
      observedGeneration: 8
      targetMode: PraxisStandalone
      gatewayUID: "33bf469a-f527-4b5d-b447-aef961365755"
      sectionName: serve
      publicationDigest: "sha256:…"
      deadline: "2026-12-15T11:00:00Z"
      conditions:
        - type: RuntimeConfirmed
          status: "Unknown"
          reason: AwaitingRuntimeReports
          observedGeneration: 8
          lastTransitionTime: "2026-12-15T10:00:00Z"
        - type: ListenerSafe
          status: "Unknown"
          reason: RequestLifetimeUnverified
          observedGeneration: 8
          lastTransitionTime: "2026-12-15T10:00:00Z"
  conditions:
    - type: CutoverReady
      status: "Unknown"
      reason: AwaitingRuntimeReports
      observedGeneration: 8
      lastTransitionTime: "2026-12-15T10:00:00Z"
      message: "One Praxis replica has not confirmed the current policy."
```

AGC computes the digest from publications, served IDs and desired attachments. It watches the Proxy, policies, Gateway and attachments. MaaS reports the first unmet prerequisite. Updating the tenant generation alone does not start a new operation.

During a partial switch, report `DataPlaneReady=Unknown` and omit `activeMode` until the observed routes agree. Reconstruct the effective state after a controller restart. A stale report alone must never trigger rollback.

## Tenant reconciliation

For a tenant already on `EnvoyExtProc`, requesting [`PraxisStandalone`](migration-adr.md#tenant-data-plane-modes) starts the following reconciliation sequence for a single listener.

| Observed event | Controller response | Evidence for the next action |
|---|---|---|
| Tenant admin requests Praxis | MaaS reconciles the tenant `Policy`. AGC reconciles a `Proxy` that references the policy. The Praxis Gateway Controller reconciles ConfigMaps, a Deployment and a ClusterIP Service. | KServe and MaaS retain their existing HTTPRoutes. AGC has not created the forwarding HTTPRoute. Verify no other route forwards client traffic to the new Service. |
| Deployment completes its rollout | The Praxis Gateway Controller compares the expected revision with fresh reports from every serving process. | AGC waits for current [runtime confirmation](migration-adr.md#praxis-readiness-for-automatic-cutover). A platform client checks each Praxis replica with a test subscription. |
| Before the first forwarding change | AGC verifies [effective hostnames, route matches and listener safety](migration.md#before-attaching-a-route). MaaS verifies policy scope, accounting and publication readiness without direct routes. | Check every affected tenant endpoint, including the API and stopped models. Keep current routes if any prerequisite lacks evidence. |
| Cutover checks pass | AGC applies the temporary forwarding match and retains the original routes. Check all model and API paths on every replica. | Keep traffic on the previous path if accounting cannot cover both paths during convergence. |
| Switch verified | AGC completes cutover. MaaS reports `activeMode: PraxisStandalone` and `directRoutes: Retained`. Resume publication for models supported on both paths. | Monitor errors, latency and token charges. Keep both paths ready for rollback. |
| Retirement requested | Under [option A](api.md#retirement-authorization), the original edit covers retirement after the rollback period. Under option B, wait for `directRoutes: Retired`. AGC records a separate operation and revalidates the scope. | Verify the maintenance window, isolation, settlement and transfer to PPE before delegation. |
| Removal checks pass | AGC marks `RoutesReadyForRemoval=True` on the `Retire` operation. MaaS verifies the operation and detaches its API route. It keeps the route detached until verified restoration. KServe receives the Gateway instruction. AGC removes provider routes. | Verify actual parents, controller acknowledgements and charges on the final catch-all before resuming traffic. |
| Admin requests `EnvoyExtProc` | Before transfer, verify the retained routes and quota before reversing the switch. From the start of transfer, verify isolation and restore routes, limits and balances together. | Verify enforcement and pool acceptance before resuming traffic. Let in-flight Praxis requests finish and settle. |

### Example before retirement

In option A, the tenant spec is unchanged and the rollback window has elapsed. AGC has started a new operation, but the network operator has yet to confirm isolation. The original routes and counters remain in place.

```yaml
status:
  dataPlane:
    activeMode: PraxisStandalone
    directRoutes: Retained
    rollbackUntil: "2026-12-16T10:00:00Z"
    operation:
      id: acme-8-02
      action: Retire
      observedGeneration: 8
      conditions:
        - type: TrafficIsolated
          status: "Unknown"
          reason: AwaitingIsolationReport
          observedGeneration: 8
          lastTransitionTime: "2026-12-16T10:15:00Z"
        - type: RoutesReadyForRemoval
          status: "False"
          reason: IsolationUnconfirmed
          observedGeneration: 8
          lastTransitionTime: "2026-12-16T10:15:00Z"
```

With option B, the [second edit](api.md#retirement-authorization) advances the tenant generation. The operation and conditions must reflect that generation. Both options keep the routes until the same checks pass. The timestamps are illustrative.

## Watches and fan-out

Index effective Gateway references, including unresolved parents and services without status.

| Event | Who reacts | Bound on work |
|---|---|---|
| Tenant mode or Gateway claim changes | MaaS validates the claim. AGC resolves both publication sets and checks readiness. | Recheck affected Gateways and subscriptions. The requested mode alone cannot establish readiness. |
| Enrollment, delegation or service changes | KServe indexes effective Gateway references and resolves both previous and current attachments. | Reconcile affected services and shared groups. With the optional selector policy, include label changes even when generation is unchanged. |
| Gateway, listener or UID changes | AGC revalidates the claim, active path and authorized set. KServe indexes effective Gateway references. | Enqueue publications and services on the old and new attachments. Discard observations tied to the previous UID. |
| Ownership metadata changes | ODH reconciles the Gateway and its affected services. | Recheck services on both the previous and current Gateway when the authorization owner changes, even if no model changed. |
| Preset, default or namespace admission changes | Recompute the effective parent and the tenant's authority. | Require admission on the selected listener. Permission on a sibling listener is insufficient. |
| Publication revoked, stopped or deleted | MaaS denies further access. AGC withdraws the entry and confirms the new revision. | Recompute affected aliases and groups. Block stale access even if cleanup is delayed. A replacement object must qualify again. |
| Extension · External provider, grant, credential or trust change | AGC maps the affected bindings to their Gateway attachments. MaaS refreshes the corresponding publications. | Follow affected provider and Secret references, tenant claims and grants. Invalidate only affected acknowledgements. KServe receives no event for provider changes. |
| Worker endpoint changes | The EPP updates worker eligibility. | A worker Pod change alone does not rewrite tenant policy. |
| Proxy, Policy or serving process changes | The Praxis Gateway Controller rechecks loaded revisions and updates `ConfigurationApplied`. AGC requeues tenants that reference the affected Proxy. | Recheck eligibility on restart, scaling and report expiry. Keep worker endpoint changes separate from Praxis membership changes. |

### What happens on a fresh publication

A pinned UID excludes a replacement service. A live selector can include it immediately. Guard the listener at admission. MaaS must authorize the publication and AGC must verify its configuration before exposure.

## Withdrawal and recovery

Revocations and tighter limits must take effect on both paths. A replica with an old policy cannot enforce the new rule. The platform needs an independent way to pause affected requests at ingress until every serving replica confirms the update. If the control cannot isolate one model, pause the tenant. No propagation delay is assumed acceptable.

The enforcement mechanism remains open. A successful rollout or a status condition alone cannot stop traffic to a stale process.

| Event | Required reaction | Completion signal |
|---|---|---|
| A publication is withdrawn. | MaaS denies new access. AGC removes the affected entry, including aliases, and checks replicas. Preserve intentional routing for other group members. | The serving set confirms removal and a new request cannot reach a worker. |
| A model or Gateway is recreated under the old name. | Reject the stale UID. Resolve ownership and revalidate the publication. Never detach the replacement on the old instruction. | Current identities and generations match the new observation. |
| A controller restarts during cutover. | Read the actual ingress target, active revisions, route and policy status. Resume the first incomplete action. Hold destructive cleanup on disagreement. | A repeated reconcile makes no further changes once the intended state is observed. |

See the [API and status fields](api.md) for the objects involved and the [migration plan](migration.md) for rollback after retirement.

## Controller responsibilities

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/ownership-dark.svg"><img src="figs/ownership.svg" alt="Who owns the service, publication, tenant policy and retirement instructions."></picture>

Each controller reports its own observations. Runtime confirmation must cover both routes and policy.

### Publication and scheduling

- The model owner publishes the service. The tenant admin requests the data plane mode. The network operator verifies listener safety and traffic during the switch.
- KServe reports the actual backend and reconciles only the managed attachments covered by delegated routing.
- MaaS validates the tenant claim and publishes routing inputs. It owns authorization and subscription status.

### Ingress and enforcement

- AGC writes the proxy configuration and forwarding route. It coordinates the switch once all checks pass.
- The ODH model controller skips tenant inference auth while preserving separately requested Authorino connectivity.
- Istiod continues to program the Gateway. Praxis applies tenant policy and returns usage for accounting.

### Benefits

- **Model configuration survives rollback.** The same Gateway ref identifies the tenant and the route spec retains grouping and weights.
- **KServe stays independent of Praxis.** AGC maps the requested mode and verified prerequisites to a generic routing decision. KServe verifies its own route attachments.
- **ODH ownership stays constant.** Both MaaS modes use the same opt-out. A proxy rollout does not require each ODH controller to identify the proxy.

### Why keep the pool

For services with a picker, the `InferencePool` remains the source for endpoint discovery, scheduling priority and rollback. The llm-d picker can discover pods from a selector, but that mode skips the controllers that read `InferenceObjective` and model rewrites. MaaS uses a pool for priority. Consider selector discovery only for deployments that can replace or explicitly forgo those features.

### Changes in KServe

Reconcile the requested parent set independently of workload or scheduler failures. Today those errors can stop reconciliation before route handling. Preserve unrelated parents and report a blocked operation if the desired set cannot be resolved safely. Compare the complete normalized parent list, including removal of a trailing entry.

| Change | Today | Scope |
|---|---|---|
| Check each effective parent before generating the route. Preserve parents on other Gateways. | KServe copies `sectionName` into a parent reference. | Controller logic and delegation signal |
| Report actual detachment separately from acceptance. | For a readable pool without a route, KServe leaves the pool condition unset without Gateway refs. With refs it waits for pool acceptance. | Readiness and status |

### Changes in MaaS

**Required before live migration.** Demonstrate on the installed version that removing a route or its tenant parent preserves the publication, subscription and priority.

- `MaaSModelRef` can become pending and the catalog can omit the model.
- A missing route can yield `BackendNotReady`. If every model is unavailable the subscription becomes `Failed`. `maas-api` then rejects subscription selection and new API keys.
- Where priority is configured, MaaS can delete the `InferenceObjective` even though the pool and picker remain.

In the proposed path, PPE would use `maas-api` for subscription selection. MaaS must resolve the tenant, model and eligibility from validated publication and backend status, preserve the priority mapping and track enforcement on the active path. Test each outcome with actual requests. Verify [late charges and expiry](migration.md#token-limits-during-a-tenant-switch) for shared budgets.

| Change | Today | Scope |
|---|---|---|
| Validate tenant ownership and publish versioned backend inputs independently of the model route. | The tenant claims the Gateway and the provider reads a route. | Provider and status |
| Report enforcement for the active path and preserve priority. | Subscription health checks the route. A missing pool alone cannot establish whether the service uses an endpoint picker. | Policy lifecycle |

### Changes in AGC

Reconcile each tenant’s `Proxy` and forwarding HTTPRoute independently. Coordinate removal of that tenant’s direct routes.

| Change | Today | Scope |
|---|---|---|
| Render and verify the tenant proxy, forwarding route and applied revision. | The current selection controls the payload processor. | New reconciliation |
| Verify every affected publication before setting the Gateway annotation. | Gateway access is read-only. | Authorized Gateway writes or a [different mechanism](api.md#delegation-options) |

### Changes in the ODH model controller

Respect the authorization owner for each Gateway, even when routing changes without a model edit.

| Change | Today | Scope |
|---|---|---|
| Skip ODH anonymous policies on MaaS attachments and reconcile stale owned exceptions. | Gateway auth and TLS bootstrap are separate. The anonymous path still fetches a route. | Ownership check |
| Requeue affected services when effective authorization ownership changes. | A Gateway owner can change without a service edit. | Ownership changes |

### Dependencies

Rollout depends on controller contracts and runtime checks. The [migration prerequisites](migration.md#prerequisites) cover PPE, TLS, the shared store and revision reporting.

- [`kserve#6694`](https://github.com/kserve/kserve/issues/6694) covers standalone readiness. The referenced forwarding Gateway still needs an explicit contract.
- [`architecture-decision-records#195`](https://github.com/opendatahub-io/architecture-decision-records/pull/195) and [`architecture-decision-records#191`](https://github.com/opendatahub-io/architecture-decision-records/pull/191) need the same tenant switch and a single proxy writer.
- [`ai#2015`](https://github.com/praxis-proxy/ai/issues/2015#issuecomment-7103003997) and [`ai#2468`](https://github.com/praxis-proxy/ai/pull/2468) are relevant to picker connectivity and failure recovery. Verify private CA support, server identity and certificate rotation with the real picker.

## Controller dependencies

Publication, authorization and readiness must remain observable after direct routes disappear.

| Current dependency | Consequence | Required change |
|---|---|---|
| KServe checks pool parents when Gateway refs remain. | The service can stay in `WaitingForGateway` behind a forwarding Gateway. | KServe skips that check only for verified delegation. |
| MaaS looks up the first labeled route. | Publication stalls when that route disappears. | MaaS resolves the tenant from effective references and the backend from service status. |
| A model route owns its token policy. | Removing a route can remove the budget. A new route can inherit a zero-token limit. | MaaS verifies equivalent enforcement before retiring either policy. |
| ODH derives a model route name for anonymous access. | A missing route can cause retries. An exception on a shared route could affect the whole tenant. | ODH checks authorization ownership before deriving a route name. |

## Security and privacy considerations

PPE enforces model access and accounts for inference. The API path preserves endpoint permissions and rejects untrusted identity headers. Keep internal authorization calls off the public route.

- Restrict changes to the delegation signal and ownership metadata to trusted controllers. Validate tenant, model and Gateway identities independently of labels.
- Discard client-supplied identity headers. Authorize the requested model before calling the EPP. Reject unknown models and unauthorized worker targets.
- Verify TLS to the picker and worker independently. Restrict worker ingress and distribute trusted certificates without copying private keys into status. Never place credentials, prompts or completions in routing metadata.

## References

The [integration decision](decision.md), [API contract](api.md), [request and controller flows](flows.md) and [migration plan](migration.md) cover the topology, proposed interfaces, controller behavior and operator actions.

- The [Gateway API policy attachment pattern](https://gateway-api.sigs.k8s.io/geps/gep-713/) and [Kuadrant policy inheritance](https://docs.kuadrant.io/latest/kuadrant-operator/doc/overviews/auth/) distinguish a policy target from a Gateway listener.
- The [llm-d standalone architecture](https://llm-d.ai/docs/architecture/router/proxy#standalone-mode) explains the separation between a proxy and a picker.
