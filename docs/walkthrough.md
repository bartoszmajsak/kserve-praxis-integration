# Moving MaaS traffic to Praxis

Tenant migration / Proposed.

The tenant keeps its Gateway and URL. The [goal](migration-adr.md#migration-goals) is to move new requests to Praxis while active requests finish and the original routes remain available for rollback.

| Topic | Summary | Detail |
|---|---|---|
| Model owner | Publish once | Keep the existing [model and publication](api.md#the-model-owner). Move clients using legacy model paths to the tenant URL with the model ID in the request body. |
| Tenant admin | Select the data plane | Review publications and shared budgets, then request `PraxisStandalone` on `AITenant`. |
| Network operator | Verify the switch | Verify the [effective listener drain](migration.md#listener-drain-decision) on every Gateway replica. Check new requests and active streams during removal and rollback. |

## Tenant migration

**Switch first, retire later.** Test a temporary forwarding match on `acme-gw/serve`. Keep the direct routes available for rollback. Retire them in a separately verified maintenance window. Removing a route can change [which quota applies](cutover.md#policy-selection-on-one-listener) even when Praxis already serves the request.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/tenant-handoff-dark.svg"><img src="figs/tenant-handoff.svg" alt="Who configures the tenant Proxy, switches traffic and removes direct routes."></picture>

The temporary match and the final catch-all both point to Praxis. Check which route wins on every replica. A match for chat requests alone cannot switch the whole tenant.

### Access and quota

- MaaS defines access and quota. The target uses PPE for standalone inference. During the transition, prove that each request uses one [accounting authority](migration.md#the-production-switch).

### Routing

- The AI Gateway Controller (AGC) writes the `Proxy`. Check [attachment safety](migration.md#before-attaching-a-route) before changing routes. Automatic cutover also requires [runtime confirmation](migration-adr.md#praxis-readiness-for-automatic-cutover).

## Cutover and rollback

A live cutover is the goal. The proposed [retirement procedure](migration.md#retirement-during-maintenance) pauses tenant traffic to transfer accounting. The admin authorizes retirement [at cutover or in a later edit](migration-adr.md#when-does-the-admin-authorize-retirement).

| Stage | Tenant admin | Network operator | What to verify |
|---|---|---|---|
| Validation | Confirm publications and shared budgets, then request `PraxisStandalone`. | Keep direct HTTPRoutes attached. Test each Praxis Pod from inside the cluster. | Verify the loaded policy, quota, model selection and full responses on every replica. |
| Cutover | Review errors, latency and charges while the original routes remain available. | Verify every model and API path with the original routes retained. | Test Limitador as the only counter for both paths. Verify access and stream completion. Resume publication after a verified switch. |
| Retirement | Announce the window. Option B requires a [second edit](api.md#retirement-authorization) to authorize retirement. | Verify isolation and drain both paths during maintenance. Keep traffic paused through verification. | MaaS settles usage and transfers balances to PPE. AGC coordinates batch removal. Verify the final catch-all, access and charges before reopening. |

**Rollback.** The admin requests `EnvoyExtProc`. Verify retained routes, enforcement and balances before reversing the switch. Once accounting or routing changes during retirement, [isolate traffic during recovery](migration.md#recovery-after-retirement). MaaS needs the route before it can create its limit.

> [!WARNING]
> **Open question for MaaS.** Must a subscription keep its remaining tokens and original expiry when traffic moves to Praxis or rolls back? A [fresh window](migration.md#token-limits-during-a-tenant-switch) can give even an exhausted subscription another full allowance. MaaS must decide the window behavior before cutover. The Redis and Limitador investigation is ongoing.

**Protect active streams.** A route change can [interrupt requests for other models](cutover.md#longer-drain-on-one-listener) on the same listener. Require a supported drain longer than the maximum request lifetime plus a safety margin. Otherwise isolate traffic or drain all affected paths during maintenance.

## Proposed API

The tenant admin requests [`PraxisStandalone`](migration-adr.md#tenant-data-plane-modes) on `AITenant.spec.dataPlane.mode`. AGC coordinates [automatic cutover](flows.md#automatic-cutover) once runtime, routing, policy, accounting and listener checks pass. During retirement, if all attachments move together and AGC has write permission, AGC sets a [Gateway annotation](api.md#dedicated-gateway) for KServe.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/bindings-dark.svg"><img src="figs/bindings.svg" alt="Tenant claim, direct routes and Praxis fallback on one Gateway listener."></picture>

The model and the Praxis catch-all reference the same listener. Removing a more specific model route lets the catch-all serve new requests.

### Tenant scope

- MaaS validates the Gateway claim and each publication. For mixed tenants, AGC must verify each KServe publication and external provider before moving traffic.

### Route ownership

- KServe manages model routes, MaaS manages the API route and AGC manages the forwarding route. Each confirms its own changes.

### Follow the references

Follow the existing references from `acme` to `acme-gw/serve`. These excerpts omit UIDs and other required fields.

### Network operator · existing Gateway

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

The example uses `serve` on 443. Discover the customer’s actual listener and port. A [second listener](migration.md#what-changes-at-the-edge) can serve test requests if the network operator restricts access to test clients.

### Tenant admin · proposed migration request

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
```

`spec.gateway` identifies the claim. The platform supplies the namespace. The proposed [mode field](api.md#tenant-decision) requests cutover. MaaS reports the active mode in status.

### Publication · Which tenant publishes llama?

```yaml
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

`tenantRef` selects `ai-tenants/acme`. `modelRef` selects `research/llama` in the publication namespace.

### KServe model · Which listener serves llama before cutover?

```yaml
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
```

KServe keeps the Gateway reference and any configured pool and picker after delegation.

### AGC · proposed Gateway annotation

```yaml
kind: Gateway
metadata:
  name: acme-gw
  namespace: openshift-ingress
  annotations:
    serving.kserve.io/inference-routing: delegated
    serving.kserve.io/inference-routing-operation: "acme-8-02"
```

AGC applies the [retirement operation ID](flows.md#example-before-retirement) to the full Gateway only after isolation and accounting checks. KServe acknowledges the operation ID and applied direction per parent. Restoring parents requires an explicit `direct` instruction and a fresh ID. See [delegation options](api.md#dedicated-gateway).

### External model · How does orca attach?

```yaml
kind: ExternalModel
metadata:
  name: orca
  namespace: research
spec:
  gatewayRefs:
    - name: acme-gw
      namespace: openshift-ingress
```

AGC validates the provider’s Gateway and pins the direct route to `serve`. KServe has no role in provider routing.

### Provider route · Which listener does AGC select?

```yaml
kind: HTTPRoute
metadata:
  name: orca-direct
  namespace: research
spec:
  parentRefs:
    - name: acme-gw
      namespace: openshift-ingress
      sectionName: serve
```

AGC must verify the direct listener before creating the provider route.

### Forwarding route · What sends traffic to Praxis?

```yaml
kind: HTTPRoute
metadata:
  name: acme-forward
  namespace: acme-proxy
spec:
  parentRefs:
    - name: acme-gw
      namespace: openshift-ingress
      sectionName: serve
  hostnames: [tenant.test]
  rules:
    - matches:
        - path:
            type: PathPrefix
            value: /
      backendRefs:
        - name: acme-proxy
          port: 8080
```

This is the final fallback for the exact `tenant.test` listener. The temporary match is a separate experiment. On a wildcard or hostless listener, this hostname can capture model and API traffic on attachment. [Verify hostname scope first](migration.md#before-attaching-a-route).

### Proxy Service · Where does the route send requests?

```yaml
kind: Service
metadata:
  name: acme-proxy
  namespace: acme-proxy
spec:
  ports:
    - port: 8080
```

The Praxis Gateway Controller creates the ClusterIP Service. The HTTPRoute references its Service port in the same namespace.

## Design details

**Open question.** How will the platform prove which path serves new requests and when all earlier usage has settled? Until then, AGC must report missing evidence as `Unknown`.

### [External models](external-models.md)

Provider credentials, request translation and accounting for external models.

### [Measurements](cutover.md)

Single listener fallback, drain measurements and alternative topologies.

### [API contract](api.md)

Ownership, attachment validation and status conditions.

### [Request and controller flows](flows.md)

Publication, reconciliation and revocation.

### [Migration and rollback](migration.md)

Listener configuration, quota and recovery.

### [Migration ADR](migration-adr.md)

Decision, goals, migration flow, alternatives and open questions.

[Short ADR without the YAML example](migration-edition.md)
