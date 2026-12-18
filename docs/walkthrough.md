# Moving MaaS traffic to Praxis

Tenant migration / Proposed.

Clients keep their URL and model IDs. Once every tenant qualifies, the platform prepares Praxis while the 3.6 routes serve traffic. Each Gateway replica starts forwarding new requests to Praxis as it applies the route changes.

| Topic | Summary | Detail |
|---|---|---|
| Model owner | Publish once | Keep the existing [model and publication](api.md#the-model-owner). Move clients using legacy model paths to the tenant URL with the model ID in the request body. |
| Tenant admin | Review the impact | Check publications, shared budgets and any reset warning. Resolve the blockers reported for the tenant. |
| Platform operator | Test the upgrade | Rehearse the switch, including long streams and late charges. Confirm the recovery procedure with MaaS and AI Gateway. |

## Tenant migration

The tenant `acme` uses one Gateway listener. In 3.6, Envoy routes requests to each model and the public MaaS API. In 3.7, one forwarding `HTTPRoute` sends those requests to Praxis. `/maas-portal` stays on RHCL. [New tenants on 3.7](migration-adr.md#fresh-installs-and-upgrades) start on Praxis.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/tenant-handoff-dark.svg"><img src="figs/tenant-handoff.svg" alt="Who configures the tenant Proxy, switches traffic and removes direct routes."></picture>

Gateway replicas can apply the route change at different times. The switch must preserve requests already in progress on either path.

### Access and quota

- MaaS owns the subscription on both paths. A late charge for a 3.6 stream must count once, even when the next request already uses the Praxis Policy Engine (PPE).

### Routing

- The AI Gateway Controller (AGC) prepares the proxy and forwarding route. Once all tenants pass the [readiness checks](migration-adr.md#praxis-readiness-for-automatic-cutover), KServe, AGC and MaaS detach their respective direct routes.

## Upgrade and recovery

The RHOAI Operator starts the upgrade automatically once [every tenant qualifies](migration-adr.md#upgrade-eligibility). The first direct route removal can switch traffic immediately.

| Stage | New requests | Earlier requests | What permits progress |
|---|---|---|---|
| Prepare | 3.6 serves production traffic. AGC verifies Praxis separately. | Continue on 3.6. | Every serving process [confirms its routes and policy](migration-adr.md#praxis-readiness-for-automatic-cutover). All tenants pass accounting and [isolation](acceptance.md#shared-listener-qualification) checks. |
| Switch | Each replica forwards to Praxis when the direct match disappears. | Keep the 3.6 processors and counters available until streams finish and charges settle. | Verify the new path on all replicas. Account for every request accepted on 3.6. |
| Clean up | Praxis serves inference and the public API. | No outstanding requests or charges remain on 3.6. | Remove [obsolete resources](migration-adr.md#cleanup-of-obsolete-resources). Verify balances, access and portal protection again. |

**If preflight fails,** the RHOAI Operator [reports the blockers](migration.md#blocked-preflight). Other components, including KServe, can upgrade independently. Once migration starts, [recover only on Praxis](migration.md#recovery-on-praxis).

> [!WARNING]
> **Risks during the switch.** A listener change can [interrupt an active stream](cutover.md#longer-drain-on-one-listener). A completed stream can still lose its final charge. Verify [accounting](migration.md#token-limits-during-a-tenant-switch) separately. If neither a shared Gateway nor independent proxies preserve streams, evaluate a [planned pause](migration.md#planned-pause).

## Proposed API

Model owners keep their Gateway references. On `AITenant`, MaaS identifies the tenant’s Gateway and AGC [delegates routing](api.md#delegation-signal) once all tenants pass verification. ODH KServe reads both signals.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/bindings-dark.svg"><img src="figs/bindings.svg" alt="Tenant claim, 3.6 model routes and 3.7 forwarding on one Gateway listener."></picture>

Compare the original attachments with the forwarding route on the same listener. Only the delegated parents disappear.

### Tenant scope

- MaaS validates the Gateway claim and each publication. For mixed tenants, check each KServe publication and [external provider](external-models.md#provider-checks-before-delegation) before moving traffic.

### Route ownership

- KServe manages model routes, MaaS manages the API route and AGC manages the forwarding route. Each confirms its own changes.

### Follow the references

The example Gateway has one eligible listener, `serve`. The port and name belong to this example. The customer controls both.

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

### Requested Gateway

```yaml
kind: AITenant
metadata:
  name: acme
  namespace: ai-tenants
spec:
  gateway:
    name: acme-gw
```

The tenant admin requests `acme-gw`. The platform resolves its namespace. MaaS verifies the exclusive claim before any route changes.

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

### KServe model · Which Gateway does llama reference?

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
```

The service names the Gateway. Only `serve` is eligible here. With multiple listeners, check every effective attachment. Delegation keeps the Gateway reference, pool and picker.

### Tenant status · Which Gateway leaves the managed route?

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

MaaS reports `GatewayClaimed=True` for the current tenant generation. AGC sets `dataPlane.mode: Praxis` only when detachment is safe. ODH KServe removes the matching parent and preserves the others.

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

AGC resolves the provider’s Gateway and checks which listeners the direct route uses. KServe has no role in provider routing.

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

This example shows a provider route attached to `serve`. Verify provider access through Praxis before AGC removes this parent.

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

AGC targets the existing listener. `sectionName` selects that listener on the forwarding route. A wildcard or hostless listener can change route precedence. [Check the effective matches](migration.md#before-attaching-a-route) before exposing the route.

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

Two questions affect the sequence. How can AGC [verify the forwarding path](migration.md#verifying-the-candidate) before the switch? What evidence [confirms the last charge](migration.md#cleanup-criteria) before cleanup?

### [External models](external-models.md)

Provider credentials, request translation and accounting for external models.

### [Measurements](cutover.md)

Single listener fallback, drain measurements and alternative topologies.

### [API and status](api.md)

Existing claims, proposed delegation and the limits of rollout status.

### [Request and controller flows](flows.md)

Publication, reconciliation and revocation.

### [Upgrade and recovery](migration.md)

Listener configuration, quota and recovery.

### [Migration ADR](migration-adr.md)

Decision, goals, migration flow, alternatives and open questions.

[Short ADR without the YAML example](migration-edition.md)
