# Publication and route delegation

Migration proposal.

Model owners keep their existing publications. The proposed change lets ODH KServe determine when to stop attaching model routes to a tenant Gateway. The Gateway claim identifies the tenant. A separate decision delegates routing.

| Topic | Summary | Detail |
|---|---|---|
| Model owner | Existing publication | [MaaSModelRef](#the-model-owner) links the model to the tenant. |
| Tenant admin | Check the scope | Review affected publications, subscriptions and [upgrade blockers](#operation-status). |
| Network operator | Verify traffic | Check the effective listener drain and verify [which route parents changed](#agc-and-kserve). |

## Tenant decision

`AITenant.spec.gateway` identifies the requested Gateway. The [cluster upgrade](migration-adr.md#decision) drives migration. Administrators keep the existing tenant spec and Gateway annotations.

During a 3.6 hold, direct routes keep serving even if KServe upgrades. On a fresh 3.7 installation, tenants start on Praxis. Missing prerequisites block provisioning. There is no 3.6 fallback.

## The model owner

The service references its existing Gateway. The scheduler selects a worker for each request. Delegation changes which parents KServe includes on the managed `HTTPRoute`. The model owner keeps the Gateway reference and scheduler.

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

The publication names the model and tenant. If `tenantRef` is absent, MaaS must resolve the tenant unambiguously. MaaS access rules and subscriptions determine who can use the model.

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

The [upgrade](migration-adr.md#upgrade-and-recovery) needs three observations at different times. Only delegation changes how KServe reconciles routes. The proposal leaves the format of runtime and accounting reports open.

| Decision | Evidence | If evidence is missing |
|---|---|---|
| Can traffic move? | All tenants qualify. MaaS and the AI Gateway Controller (AGC) verify serving configuration, access, quotas and the forwarding path. | Keep existing direct routes. Identify the tenant and failed check. |
| Which parents should KServe detach? | The current claim and an explicit [assignment](#delegation-signal) identify a tenant Gateway. | Preserve the last verified routing decision. Resolve conflicting ownership before changing parents. |
| Can 3.6 resources be removed? | Every Gateway replica uses the new route. Earlier requests have finished and each final charge has been confirmed. | Keep the resources that outstanding requests and charges still need. [Recover on Praxis](migration.md#recovery-on-praxis). |

## AGC and KServe

AGC checks the effective attachments, including defaults, presets and shared routes. A user-managed route can continue to win over the forwarding route. Report its owner and affected Gateway before switching.

### Dedicated Gateway

Read tenants only from the platform’s tenant namespace. The existing [`status.gatewayRef`](https://github.com/opendatahub-io/models-as-a-service/blob/129dd820801f130fa8ee22656f2e2c634d232b6a/maas-controller/api/maas/v1alpha1/aitenant_types.go#L178-L184) names the requested Gateway. Require one holder with [`GatewayClaimed=True`](https://github.com/opendatahub-io/models-as-a-service/blob/129dd820801f130fa8ee22656f2e2c634d232b6a/maas-controller/api/maas/v1alpha1/aitenant_types.go#L30-L36) for the current generation. Only the current holder can delegate routing. The customer retains control of the Gateway.

Match the resolved namespace and name to the service’s effective parent. The [reference](https://github.com/opendatahub-io/models-as-a-service/blob/129dd820801f130fa8ee22656f2e2c634d232b6a/maas-controller/api/maas/v1alpha1/tenant_types.go#L317-L328) carries no UID. MaaS and AGC must check the live tenant and Gateway UIDs against the operation and revalidate each listener before using a replacement. A matching generation alone cannot detect a recreated Gateway.

### Delegation signal

The [existing status](https://github.com/opendatahub-io/models-as-a-service/blob/129dd820801f130fa8ee22656f2e2c634d232b6a/maas-controller/api/maas/v1alpha1/aitenant_types.go#L167-L194) records the claim. The proposal adds one field to `AITenant`. ODH KServe has read-only access.

| Evidence | Writer | What ODH KServe can infer |
|---|---|---|
| Upgrade state · verification open | RHOAI Operator | A confirmed 3.6 hold permits normal reconciliation of direct routes. How ODH KServe verifies the hold after a restart or restore remains open. |
| `GatewayClaimed=True` · existing | `maas-controller` | This tenant holds the exclusive claim for the named Gateway. A claim alone cannot trigger detachment. |
| `status.dataPlane.mode: Praxis` · proposed | AGC | After all tenants pass verification, detach managed parents for the claimed Gateway. Traffic can still be converging across replicas. |

In the [YAML example](walkthrough.md#proposed-api), MaaS and AGC update separate fields on the same object. AGC already [patches portal status](https://github.com/opendatahub-io/ai-gateway-controller/blob/ebf050d1f277250b654f56a41011de5a8227ceed/pkg/consumerportal/portalstatus.go#L90-L129). MaaS would need to preserve the latest `dataPlane` value during its own updates, as it [preserves portal status](https://github.com/opendatahub-io/models-as-a-service/blob/129dd820801f130fa8ee22656f2e2c634d232b6a/maas-controller/pkg/controller/maas/aitenant_controller.go#L2165-L2189) today.

### How KServe resolves each parent

Check whether the upgrade has started and read the current tenant status. A release version alone cannot distinguish a 3.6 hold from a partially completed upgrade.

| Observed state | ODH KServe action | What permits progress |
|---|---|---|
| Gateway outside MaaS | Use existing routing and pool checks. | Confirm independent ownership. On a KServe-only installation, no tenant API is required. |
| Confirmed 3.6 operation or hold | Reconcile direct routes normally, even after a KServe upgrade. | The Operator confirms migration has not started. A conflicting Praxis assignment blocks changes. |
| Upgrade in progress or new 3.7 claim pending | Preserve existing parents. Do not add a direct parent for a new publication. | Wait for the current claim and assignment. Continue publishing backend status so AGC can prepare Praxis. |
| Current claim and explicit delegation on 3.7 | Omit this Gateway from every managed route. Delete the route only when its last parent is removed. | AGC verifies the actual parent set, the forwarding route and the selected backend. A pending deletion still counts as present. |
| Missing, stale or contradictory evidence | Leave the affected attachment unchanged. Do not recreate a previously removed parent. Report the blocker. | Recover the operation and revalidate ownership. Restore the recorded assignment before resuming. |

### Recovery

A controller restart must preserve the assignment. A write begun before delegation must never restore the old parent. Test concurrent writes to tenant status and managed routes, including a restore with an older Gateway claim.

### Mixed scope

Delegation covers every managed inference parent on the claimed Gateway, including future publications. A route can keep parents on other Gateways. A tenant that needs different decisions per listener or model requires a different design, such as the [optional routing policy](#optional-routing-policy).

## Readiness and acknowledgement

KServe reports backend health independently of Praxis. MaaS needs that information to publish the model. Waiting for the tenant proxy to serve the model before reporting the backend would create a circular dependency.

### Backend readiness

For a service with an endpoint picker, KServe checks the workload, pool and picker. A Gateway using the pool directly must still accept it. A Gateway forwarding to Praxis has no pool backend, so requiring its acceptance can leave the service in `WaitingForGateway`.

The proposal excludes only delegated parents from this check. A missing pool or failed picker still blocks readiness. Whether KServe represents a fully delegated pool check as unset or reports it another way remains an implementation choice.

### Where the revisions come from

Praxis reports publication and rollout. The [status contract](https://github.com/praxis-proxy/gateway-controller/blob/4a6b61a9c28da56ba509cd35636fe24253779425/docs/status-reference.md#non-claims) leaves runtime confirmation to a separate mechanism.

| Existing signal | What it establishes | What remains unknown |
|---|---|---|
| `Proxy.status.desiredRevision` and `publishedRevision` | The controller rendered and published the main configuration when the revisions match and publication succeeded. | A policy document or mounted file can change without changing these hashes. |
| `Proxy` with `Ready=True` | The Deployment rolled out its startup revision. | Which configuration each process uses after a reload. |
| `Policy.status.effectiveRevision` and `Programmed` | The revision identifies policy content. Programming reports publication by a referencing proxy. | Whether every process serving this tenant enforces that policy. |

### Evidence for automatic cutover

The [proposal](migration-adr.md#praxis-readiness-for-automatic-cutover) requires confirmation that every serving process uses the intended routes and policy before delegation. Recheck after policy changes, reloads, restarts or scaling. A replacement process can run in the same Pod.

[Praxis enhancements #46](https://github.com/praxis-proxy/enhancements/issues/46) discusses per-instance reporting. The report format, freshness rules and aggregation remain open.

Use probes during rehearsal to test allowed and denied requests and their charges. A Service request can miss a [replica running a different policy](cutover.md#controller-rehearsal). Even successful probes of every replica cannot replace current runtime reports for production.

## ODH authorization ownership

Use the validated tenant claim to determine who owns authorization, even while route removal is pending. MaaS owns inference authorization on both versions. During a hold, the 3.6 controllers continue to reconcile the existing policies. After migration, PPE enforces MaaS policies.

Keep ODH authorization behavior on unrelated Gateways. AGC retains the RHCL portal policies and required Authorino TLS configuration. Verify portal access and the portal’s calls to the public MaaS API separately.

## Optional routing policy

**Alternative for finer selection.** The migration proposal covers the entire tenant Gateway. A namespaced `LLMInferenceServiceRoutingPolicy` could select individual services or listeners if that requirement arises. It would require a new KServe API and reconciliation rules.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/scopes-dark.svg"><img src="figs/scopes.svg" alt="Optional policy with service selection, one Gateway section and a result per target."></picture>

These examples compare three ways to select services on a single listener. The tenant migration uses none of these selectors.

### Ownership

- AGC could request detachment for a subset of services. KServe would report which requests it applied.
- MaaS would retain responsibility for access and quota.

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

The example selects `research/llama`. `routing: Delegated` suppresses the specified managed parent. The policy describes a KServe attachment independently of the tenant upgrade.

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

The [Gateway API policy pattern](https://gateway-api.sigs.k8s.io/geps/gep-713/) informs `targetRefs`. UIDs guard against replacement. `gatewayRef` limits the operation to `serve`. Applying this instruction can immediately change the matching route.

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

Keep the validated target set stable during retirement. Recheck both old and new matches when labels or parents change. A missing or edited policy cannot authorize recreating a retired route.

### Checks for the policy alternative

In this alternative, KServe could report which services match and which parents it has removed. AGC would still need to verify the live forwarding path. Neither observation proves that earlier requests have finished.

See [controller responsibilities](flows.md) for publication, cutover and recovery.
