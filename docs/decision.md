# Routing MaaS-published KServe models through Praxis

Decision record, MaaSModelRef only, ModelProvider later.

Model owners keep publishing through `MaaSModelRef`. KServe reports the backend in `LLMInferenceService` status. The AI Gateway Controller (AGC) writes routing into the tenant’s `Proxy`. The Open Data Hub (ODH) build of KServe reads `AITenant` status to decide which Gateway parents to omit from managed routes. MaaS can adopt `ModelProvider` later without changing what model owners write.

| Topic | Summary | Detail |
|---|---|---|
| Status | Approved | The preferred option was discussed as option 3. Options 1 and 2 are described in [Alternatives](alternatives.md). |
| Decision | AGC configures the tenant’s Proxy | KServe publishes the backend, the port, the model names and `Ready` in the service status, and MaaS reads it for each `MaaSModelRef`. MaaS writes the tenant `Policy`. This design requires no `ModelProvider`. |
| Next step | ModelProvider when its API is defined | MaaS then creates one provider per `MaaSModelRef`. Users and KServe change nothing. |

## Context

Praxis routes on the model name in the request body, and no per-model HTTPRoute is written. Today MaaS looks up that route, attaches its policies to it and derives the tenant from it, and KServe publishes the status MaaS needs while the route exists. In the Praxis design the object that replaces the route is the `ModelProvider`, and its API is still open ([`#40`](https://github.com/praxis-proxy/gateway-controller/issues/40), [`#42`](https://github.com/praxis-proxy/gateway-controller/issues/42)). The request path, the shortcomings the move exposes and the state of Praxis are described in [Context](context.md).

## Goals and non-goals

The scope is kept small on purpose, given the timelines. The non-goals list what is left out of this step.

### Goals

- A model published through MaaS is served through Praxis.
- Users and the dashboard keep writing the same objects. Clients keep the hostname, the request URL with the model in the body, and the model ID.
- MaaS discovers each backend through `LLMInferenceService` status, even when the service has no managed route.
- Upstream KServe needs no Praxis types and no tenant concept.
- The first step does not wait for APIs that are still open in Praxis, and the `ModelProvider` can be adopted later without a user-facing change.
- Delegating one Gateway preserves the service’s other route parents.

### Non-goals

- The move to Praxis itself. It is the starting point and is not decided here.
- Services that are not published through MaaS. How they are served is open and is not decided here.
- The routing of external models. It is a MaaS concern, described in [External models](external-models.md).
- Gateway API support in Praxis, or a translation of the HTTPRoute that KServe generates.
- Replacing `MaaSModelRef` as the object users write, or defining the `ModelProvider` API.
- Weighted routing between services in the first step. The weights stay on the service and KServe publishes them in status, so they are available when Praxis routes by weight.
- An ingress without Gateway API. The tenant Gateway stays in front of the proxy.
- Per-model path URLs of the form `/<namespace>/<name>/v1/...` through Praxis.
- The upgrade sequence and recovery procedure belong to the separate [migration proposal](migration-adr.md).

## Decision

The proposal keeps `MaaSModelRef` as the only object a user writes to publish a model. KServe publishes what it already knows about the service in its status: the backend, the port, the served model names and `Ready`, with or without a route. MaaS reads that status and writes the routing of each published model into the `Proxy` of the tenant, next to the policy slot, and `gateway-controller` renders it. No `ModelProvider` is created.

The status also has to say which request paths go through the EPP and which go to the workload Service directly. That split is only defined in the HTTPRoute today, and the routing needs both kinds of entries.

MaaS is two controllers, `maas-controller` and `ai-gateway-controller`. The `Proxy` of a tenant is written by `ai-gateway-controller`, and `maas-controller` writes the `Policy`. The split is described below the figure.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/relationships-option-3-dark.svg"><img src="figs/relationships-option-3.svg" alt="Custom resources in the preferred option, where MaaS writes the routing and no ModelProvider exists"></picture>

No object represents the routing of a single model. It is part of the `Proxy`, which `ai-gateway-controller` (AGC) writes. The marks are explained in [Alternatives](alternatives.md).

### Who does what, and why

- The user writes the same `MaaSModelRef` as today. Its spec needs no new field, because the backend, the port and the model names come from the service status. Its `httpRoute*` status fields have no source without a route.
- KServe creates the pool, the EPP and the workload, and publishes the backend, the port, the served model names and `Ready` in status. It writes only in the model namespace.
- `maas-controller` reads that status for each `MaaSModelRef` and publishes the backend, the request paths and the model ID in the status of the `MaaSModelRef`. It creates the `Policy` from the subscriptions and the auth policies.
- `ai-gateway-controller` writes the routing of every published model of a tenant into the tenant's `Proxy`, next to the policy slot, and removes it when the service stops. The proposal allows this: when the routing slot is not delegated, "routing stays MaaS-defined".
- `gateway-controller` renders the `Proxy` and the `Policy`. It does not need the `ModelProvider` type, which is not implemented yet ([`#40`](https://github.com/praxis-proxy/gateway-controller/issues/40), [`#42`](https://github.com/praxis-proxy/gateway-controller/issues/42)).

### Route delegation in ODH KServe

Model owners keep `spec.router.gateway.refs` and `spec.router.route`, including any `group` and `weight`. In the proposed midstream implementation, ODH KServe evaluates each parent of the managed `HTTPRoute` separately. The customer’s Gateway stays unchanged.

1. **Match the claim.** `maas-controller` reports the tenant’s Gateway claim. ODH KServe matches the Gateway namespace and name against `AITenant.status.gatewayRef` and checks `GatewayClaimed=True` for the current tenant generation.
2. **Confirm delegation.** After all tenants pass the readiness checks, AGC verifies forwarding and records delegation for the current claim in the proposed `AITenant.status.dataPlane` field. The claim alone never authorizes detachment.
3. **Reconcile the route.** ODH KServe omits only the delegated parent on every reconciliation, including for new publications. It deletes the managed route only when no parents remain. AGC checks the live routes to confirm detachment.

During a [confirmed upgrade hold](migration-adr.md#missing-status-and-recovery), ODH KServe keeps managing direct routes. If the claim, delegation or upgrade state is uncertain, it leaves the affected parent unchanged. Missing status never authorizes restoring a detached parent. A replacement Gateway requires fresh verification.

### The controllers of MaaS

MaaS is deployed as two controllers. `ai-gateway-controller` installs the data plane of a tenant and reconciles external models, and `maas-controller` handles authentication, rate limits, API keys, model references and subscriptions ([`DESIGN.md:260-262`](https://github.com/opendatahub-io/ai-gateway-controller/blob/0f2426f2677a11be01e0ea373daebec9353fe4b4/DESIGN.md?plain=1#L260-L262), [`:271-273`](https://github.com/opendatahub-io/ai-gateway-controller/blob/0f2426f2677a11be01e0ea373daebec9353fe4b4/DESIGN.md?plain=1#L271-L273)). The `Proxy` of a tenant needs a single writer, because the filters of a chain and the list of chains of a listener are lists that a second writer would replace as a whole ([`proxy_types.go:78-83`](https://github.com/praxis-proxy/gateway-controller/blob/4daff46f4bc7400aaffcad357048fd98f4ceb2f8/api/proxy/v1alpha1/proxy_types.go#L78-L83), [`:152-154`](https://github.com/praxis-proxy/gateway-controller/blob/4daff46f4bc7400aaffcad357048fd98f4ceb2f8/api/proxy/v1alpha1/proxy_types.go#L152-L154)). That writer is `ai-gateway-controller`.

- `ai-gateway-controller` already owns the data plane of a tenant. It installs the Praxis `ext_proc` deployment next to the tenant Gateway and removes it when the tenant switches away ([`DESIGN.md:14-21`](https://github.com/opendatahub-io/ai-gateway-controller/blob/0f2426f2677a11be01e0ea373daebec9353fe4b4/DESIGN.md?plain=1#L14-L21)).
- The order of a filter chain is one decision for the whole listener. The payload filters, the guardrails and the routing of external models belong to `ai-gateway-controller`, so it is the component that knows the order.
- `maas-controller` owns the `Policy` and reports the Gateway claim. Its status updates preserve the delegation recorded by AGC.
- The two controllers need a contract. `maas-controller` publishes what a routing entry needs in the status of the `MaaSModelRef`, and `ai-gateway-controller` reports when the entry is applied. The contract is an open question.

## Benefits

- **Backend discovery is independent of routing.** MaaS reads `LLMInferenceService` status even when the model has no direct `HTTPRoute`.
- **Each Praxis resource has one writer.** AGC writes the `Proxy` and `maas-controller` writes the `Policy`.
- **Upstream KServe stays independent of MaaS.** Only the ODH build reads `AITenant` status. Neither build needs Praxis types.
- **No dependency on the `ModelProvider` API.** It is open with no milestone, and this option needs the `Proxy` and the `Policy` only.
- **Nothing changes in what users and the dashboard write.** `MaaSModelRef` needs no new spec field.
- **Several tenants per service need no extra API.** One service can be published to several tenants today, with one `MaaSModelRef` each.
- **Adopting the `ModelProvider` later needs no change for users or for KServe.** The contract with KServe and the user-facing objects stay the same.

## Costs and limits

- A published configuration can differ from the one a serving process has loaded. The controller’s [status guarantees](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/docs/status-reference.md#non-claims) distinguish publication from runtime confirmation. A policy-only edit can leave the proxy revision unchanged. As the controller README explains, `publishedRevision` ["does not confirm that each pod has reloaded the configuration"](https://github.com/praxis-proxy/gateway-controller/blob/4daff46f4bc7400aaffcad357048fd98f4ceb2f8/README.md?plain=1#L13-L15).
- All models of a tenant are in one object, so every publish and unpublish is a write to the same `Proxy`.
- A service without a `MaaSModelRef` has no routing entry. How services that are not published through MaaS are served is open.
- When an `LLMInferenceService` is stopped or deleted, KServe removes the pool and the Service immediately, but the routing entry stays in the Praxis configuration until `ai-gateway-controller` removes it. Until then Praxis routes requests to a backend that no longer exists, so the entry has to be removed as soon as the service stops.
- Canary weights stay on the service, in `spec.router.route`, and MaaS reads them from the service status. A weight field is not added to `MaaSModelRef`, because it would compete with the weight of a `ModelProvider` later.

## Open questions

- **Transport security between the proxy and the EPP.** KServe enables TLS on the EPP through a cluster-wide setting. At the time of writing, the EPP client in Praxis exposes no TLS configuration. The options are to add TLS support to the client or to run the EPP without TLS for traffic from Praxis, and the choice has not been made.
- **What feeds the MaaS status that Kuadrant and Istio objects feed today.** For a `Degraded` subscription, `maas-api` rejects a request to a model with a token budget unless `status.tokenRateLimitStatuses` reports its rate limit policy as ready ([`selector.go:1310-1356`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-api/internal/subscription/selector.go#L1310-L1356)). A `MaaSAuthPolicy` is `Degraded` unless every `AuthPolicy` generated from it is `Accepted` and `Enforced` ([`maasauthpolicy_controller.go:757-792`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-controller/pkg/controller/maas/maasauthpolicy_controller.go#L757-L792), [`:2245-2285`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-controller/pkg/controller/maas/maasauthpolicy_controller.go#L2245-L2285)). A tenant is `Ready` only when the payload-processing `EnvoyFilter` is in place ([`pipeline.go:207-217`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-controller/pkg/platform/tenantreconcile/pipeline.go#L207-L217)). With Praxis the source would be the status of the `Policy` and the `Proxy`. The [`Policy` status](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/docs/status-reference.md#policy-status) reports which proxies reference the policy (`usedBy`) and which have published it (`programmedBy`). `Programmed=True` covers the rendered generation. How should MaaS report whether every serving process enforces that generation?
- **How MaaS reports that the routing of a model is in effect, and that it has been removed.** Today a `MaaSModelRef` is `Pending` until its HTTPRoute exists. With Praxis `ai-gateway-controller` writes the routing entry, and removes it when the service stops or is deleted. Which condition reports that the entry is written or removed is not decided, and the status of the `Proxy` does not report when its pods have loaded a change.
- **The contract between `maas-controller` and `ai-gateway-controller`.** Which fields of the `MaaSModelRef` status carry the backend, the request paths and the model ID, how a revision identifies them, and where `ai-gateway-controller` reports the revision it has applied are not defined.
- **The writer of the `Proxy` in the draft decision for external models.** The draft assigns the `Proxy` to `maas-controller` and has `ai-gateway-controller` publish the routing of an external model in the status of the `ExternalModel` ([`architecture-decision-records#191`](https://github.com/opendatahub-io/architecture-decision-records/pull/191), read at `dfad00fe57`). With `ai-gateway-controller` as the writer it writes those entries directly. The two documents have to name the same writer.

## Dependencies

The assessment below reflects the pinned revisions. In a [migration spike](cutover.md#controller-rehearsal), ready replicas disagreed after a policy change. The [migration prerequisites](migration.md#prerequisites) therefore include runtime confirmation.

- `gateway-controller` deploys the proxy ([`gateway-controller#82`](https://github.com/praxis-proxy/gateway-controller/pull/82)), [mounts referenced policy documents](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/pkg/controller/praxis/proxy_config.go#L381-L396) and watches for changes ([`gateway-controller#20`](https://github.com/praxis-proxy/gateway-controller/issues/20)). When only the policy content changes, the controller [updates the documents `ConfigMap` in place](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/docs/operations.md?plain=1#L58-L69). Verify that every serving process reloads it.
- For models with a scheduler, verify that Praxis selects the correct endpoint picker for each model. Open dependencies include the response phase of the EPP protocol ([`ai#2111`](https://github.com/praxis-proxy/ai/issues/2111)), support for fallback endpoints ([`praxis#1588`](https://github.com/praxis-proxy/praxis/issues/1588)) and a published build tested against the real EPP ([`ai#2112`](https://github.com/praxis-proxy/ai/issues/2112)).
- PPE supports Kubernetes authentication and authorization ([`policy#213`](https://github.com/praxis-proxy/policy/issues/213), [`policy#214`](https://github.com/praxis-proxy/policy/issues/214)), header matching ([`policy#352`](https://github.com/praxis-proxy/policy/issues/352)) and token accounting ([`policy#308`](https://github.com/praxis-proxy/policy/issues/308)). Sharing counters across replicas requires the [experimental Redis feature](https://github.com/praxis-proxy/policy/pull/435) and a host-provided connection ([`policy#127`](https://github.com/praxis-proxy/policy/issues/127)). Verify final charges for [streaming responses](https://github.com/praxis-proxy/praxis/issues/1854) and [early termination](https://github.com/praxis-proxy/praxis/issues/1856).

## Security and privacy

- Authentication and authorization move from Kuadrant policies on the Gateway to a Praxis `Policy`, which MaaS generates from the same `MaaSAuthPolicy` and `MaaSSubscription` objects. PPE supports [`TokenReview`](https://github.com/praxis-proxy/policy/issues/213) for authentication and [`SubjectAccessReview`](https://github.com/praxis-proxy/policy/issues/214) for authorization. Before cutover, verify that the tenant’s Kubernetes callers retain the same access.
- ODH KServe needs `get`, `list` and `watch` on `AITenant` objects in the platform namespace. Delegation requires no write access to the tenant or Gateway. Upstream KServe needs no additional permissions.
- MaaS needs permissions for the Praxis types in the tenant namespace, and it keeps writing the `InferenceObjective` into the model namespace.
- The proxy of a tenant sends requests to pods in the model namespaces. The Praxis design leaves that access to NetworkPolicy and admission policy, and on the ODH build strict NetworkPolicy has to allow the namespace of the proxy.
- The TLS of the EPP is controlled by a cluster-wide KServe setting. How the connection from the proxy to the EPP is secured is an open question.
- No new data is stored. The proxy reads the request body to find the model name, as `praxis-extproc` does on MaaS gateways today.

## Adopting the ModelProvider later

The preferred option is the first step towards option 2 in [Alternatives](alternatives.md), where MaaS creates one `ModelProvider` per `MaaSModelRef`. The step can be taken when the API is defined and implemented.

- `gateway-controller` adds the type, its controller and the routing that is generated from it.
- `ai-gateway-controller` stops writing routing entries into the `Proxy`. MaaS creates one `ModelProvider` per `MaaSModelRef`, and the routing slot of the tenant is handed to `gateway-controller`.
- KServe changes nothing, because the status contract is the same.
- Users change nothing, because `MaaSModelRef` stays the object they write. The Praxis design maps it the same way: a `MaaSModelRef` becomes a `Model` and a `ModelProvider` ([`docs/design/api.md:549`](https://github.com/praxis-proxy/gateway-controller/blob/f6a12554d9294130010ed16abea775657914bb6f/docs/design/api.md?plain=1#L549)).
- Which `ModelProvider` arrives is open. The design in the repository and the proposal describe different fields, and the design leaves weighting and failover out of scope ([`docs/design/api-v1alpha1.md:386-387`](https://github.com/praxis-proxy/gateway-controller/blob/f6a12554d9294130010ed16abea775657914bb6f/docs/design/api-v1alpha1.md?plain=1#L386-L387)).

## Changes in upstream KServe

KServe creates no new objects. It has to publish complete status for a service without a route: at the reviewed revision such a service with a scheduler never becomes `Ready`, and its status does not include the pool. This is read from [`kserve/kserve`](https://github.com/kserve/kserve) master at [`cdbe986058`](https://github.com/kserve/kserve/commit/cdbe9860583e36f29d46a58179d86299e8faa41d), in the files under `pkg/controller/v1alpha2/llmisvc/`. The sizes are estimates from reading the code. These estimates describe that revision. See [the migration dependencies](flows.md#changes-in-kserve) for the distinction between reporting the scheduler and verifying a pool with a forwarding Gateway.

| Change | Today | Size |
|---|---|---|
| Mark a service with a scheduler and no route `Ready`, and publish its pool in `status.router.scheduler` with the v1 API group. One PR. | It stays `InferencePoolReady=False` with reason `WaitingForGateway` ([`router.go:801`](https://github.com/kserve/kserve/blob/cdbe9860583e36f29d46a58179d86299e8faa41d/pkg/controller/v1alpha2/llmisvc/router.go#L801), [`:975`](https://github.com/kserve/kserve/blob/cdbe9860583e36f29d46a58179d86299e8faa41d/pkg/controller/v1alpha2/llmisvc/router.go#L975)), and `status.router` is cleared ([`router.go:484`](https://github.com/kserve/kserve/blob/cdbe9860583e36f29d46a58179d86299e8faa41d/pkg/controller/v1alpha2/llmisvc/router.go#L484)). Both changes have to ship together because MaaS interprets "`Ready` and no pool in status" as a service without a scheduler. | Small, status only |
| Publish which request paths go through the EPP and which go to the workload Service directly. | The split exists only in the route preset. Thirteen of its sixteen rules send seven inference endpoints, such as `/v1/chat/completions`, to the `InferencePool`, and [three catch-all rules](https://github.com/kserve/kserve/blob/cdbe9860583e36f29d46a58179d86299e8faa41d/config/llmisvcconfig/config-llm-router-route.yaml#L439-L495) send every other path, such as `/v1/models`, to the workload Service. The status names the pool, the EPP ([`llm_inference_service_types.go:791-799`](https://github.com/kserve/kserve/blob/cdbe9860583e36f29d46a58179d86299e8faa41d/pkg/apis/serving/v1alpha2/llm_inference_service_types.go#L791-L799)) and the Service ([`:887`](https://github.com/kserve/kserve/blob/cdbe9860583e36f29d46a58179d86299e8faa41d/pkg/apis/serving/v1alpha2/llm_inference_service_types.go#L887)), and no paths. | Medium, API change |
| Publish served model names on the address of a service with no route. | `status.addresses[].models` is filled from gateway URLs only ([`router_discovery_filter.go:90-157`](https://github.com/kserve/kserve/blob/cdbe9860583e36f29d46a58179d86299e8faa41d/pkg/controller/v1alpha2/llmisvc/router_discovery_filter.go#L90-L157)). | Small |
| Add the port to that address, and clear `status.url` when the route is removed. | The address is the workload Service host with no port, and the Service listens on 8000 ([`router.go:493-500`](https://github.com/kserve/kserve/blob/cdbe9860583e36f29d46a58179d86299e8faa41d/pkg/controller/v1alpha2/llmisvc/router.go#L493-L500)). `status.url` is only written when there is a route ([`router.go:545-550`](https://github.com/kserve/kserve/blob/cdbe9860583e36f29d46a58179d86299e8faa41d/pkg/controller/v1alpha2/llmisvc/router.go#L545-L550)), so the old value may persist after route removal. | Small |
| Publish `group` and `weight` in status when the HTTPRoute is not created. | They are fields of `spec.router.route`, which stays in the spec. The group status assumes a route, and `status.router` is cleared without one. | Medium |
| No change for the workload Service. | It is already in `status.workloads.service`, and a service with no scheduler and no route is already `Ready`. | None |

- Since [`kserve/kserve#5972`](https://github.com/kserve/kserve/pull/5972), a service with `gateway.refs` and no route waits for a referenced Gateway to accept its pool ([`#5986`](https://github.com/kserve/kserve/issues/5986)). A Gateway that only forwards to Praxis has no route to the pool.
- Do not make readiness wait for Praxis. The routing entry is written only after the service is `Ready`, so waiting for Praxis would create a circular dependency.

## Changes in the ODH build of KServe

- Watch `AITenant` status in the platform namespace. When a claim or delegation changes, reconcile only services that reference the affected Gateways, including the previous Gateway if the claim moved.
- Require `InferencePool` acceptance only from Gateways that still route directly to the pool. Delegated parents cannot cause `WaitingForGateway`. Keep the workload, pool and endpoint picker checks and report the declared Gateways in service status.
- Reconcile the scheduler before the Kuadrant auth check. Today the check returns first, so with the `AuthPolicy` CRD gone no EPP is created for a service with auth enabled.
- Give strict NetworkPolicy a way to allow the proxy's namespace. Today it takes the allowed namespaces from Gateway references only.

## Changes in MaaS

MaaS has the larger share of the work. It derives nearly all model information from the HTTPRoute today, so that dependency has to be removed first. Most rows are needed for any integration with Praxis. The last four are what `ai-gateway-controller` needs from `maas-controller` to write the routing. This comes from [`opendatahub-io/models-as-a-service`](https://github.com/opendatahub-io/models-as-a-service) at [`e0afdbc`](https://github.com/opendatahub-io/models-as-a-service/commit/e0afdbc2fba21070ec56e67a340f221bc448e3be), and paths are under `maas-controller/pkg/controller/maas/` unless they say otherwise.

| Change | Today | Size |
|---|---|---|
| Read the backend, the port, the model names and `Ready` from the `LLMInferenceService` status. Stop looking up the HTTPRoute. | MaaS finds the route by label and requires the tenant Gateway as its parent ([`providers_llmisvc.go:45-115`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-controller/pkg/controller/maas/providers_llmisvc.go#L45-L115)). No route means `Pending`, "Waiting for HTTPRoute to be created" ([`maasmodelref_controller.go:199-218`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-controller/pkg/controller/maas/maasmodelref_controller.go#L199-L218)). | Medium |
| Take a model's endpoint from the tenant's ingress host, and rename the `httpRoute*` status fields. | The endpoint comes from route hostnames or Gateway listeners ([`providers_llmisvc.go:154-190`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-controller/pkg/controller/maas/providers_llmisvc.go#L154-L190)). `maas-api` builds the model URL from `status.httpRouteHostnames[0]` ([`maas-api/internal/models/maasmodelref.go:127-132`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-api/internal/models/maasmodelref.go#L127-L132)). | Medium, API change |
| Resolve the tenant from the service's `gateway.refs` when `spec.tenantRef` is empty. | It is looked up from the route's parent Gateway ([`maasmodelref_controller.go:1087-1204`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-controller/pkg/controller/maas/maasmodelref_controller.go#L1087-L1204)). The dashboard never sets `tenantRef`, so it has to stay optional. | Small |
| Write the `InferenceObjective` without checking the route. | It is only written when the model's route is on the tenant Gateway ([`maassubscription_inferenceobjective.go:396-408`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-controller/pkg/controller/maas/maassubscription_inferenceobjective.go#L396-L408)). | Small |
| Generate per-model token limits that do not attach to a route. | The rate limit policy targets the HTTPRoute and has it as owner ([`maassubscription_controller.go:806-816`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-controller/pkg/controller/maas/maassubscription_controller.go#L806-L816)). PPE supports [limits keyed by model](https://github.com/praxis-proxy/policy/pull/405) and [token debits](https://github.com/praxis-proxy/policy/pull/417). Verify that the generated policy preserves each subscription’s limits. | New |
| Publish in the `MaaSSubscription` status whether the limits of each model are in place, and read that in `maas-api`. | For a `Degraded` subscription, `maas-api` rejects a request to a model with a token budget unless `status.tokenRateLimitStatuses` reports its rate limit policy as ready ([`maas-api/internal/subscription/selector.go:1310-1356`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-api/internal/subscription/selector.go#L1310-L1356)). The list has no source once the Kuadrant policies are removed, so every such request would be rejected. | Medium, API change |
| Generate a Praxis `Policy` from `MaaSAuthPolicy`. | It becomes a Kuadrant `AuthPolicy` that targets the tenant Gateway ([`maasauthpolicy_controller.go:1458-1463`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-controller/pkg/controller/maas/maasauthpolicy_controller.go#L1458-L1463)). PPE supports Kubernetes [`TokenReview`](https://github.com/praxis-proxy/policy/issues/213). MaaS must verify the token audience and access rules in the generated policy. | New |
| Create a `Policy` for an `AITenant`, and record the `Proxy` of the tenant on it. | An `AITenant` names its Gateway and checks it ([`aitenant_controller.go:225-232`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-controller/pkg/controller/maas/aitenant_controller.go#L225-L232)). It has no field for a `Proxy`. | New |
| Publish the backend, the request paths and the model ID of each published model in the `MaaSModelRef` status, and set it `Ready` when `ai-gateway-controller` reports the routing entry as applied. | The status carries the endpoint and the `httpRoute*` fields, which come from the route. Nothing in it describes the backend. | New, API change |
| Use the current model ID as the routing key. | `ResolveModelAlias` takes it from the service's status addresses, or builds `publishers/{ns}/models/{name}` from the spec ([`providers_llmisvc.go:330-348`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-controller/pkg/controller/maas/providers_llmisvc.go#L330-L348)). | Small |
| Read canary weights from the service status. | `MaaSModelRef` has no weight, and two refs in one tenant with the same model ID are a conflict ([`model_identity_conflict.go:33-56`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-controller/pkg/controller/maas/model_identity_conflict.go#L33-L56)). | New, when Praxis routes by weight |

- MaaS has no Praxis control-plane code today. Nothing in the repository refers to `praxis.io`.
- Grid in [`odh-model-controller`](https://github.com/opendatahub-io/odh-model-controller) needs the first change too: it stops publishing a provider when `status.router` is empty ([`grid_controller.go:759-768`](https://github.com/opendatahub-io/odh-model-controller/blob/a67a53c9d80915e428ac62c3dbab3e4b38961b00/internal/controller/serving/llm/grid_controller.go#L759-L768)).

## Changes in ai-gateway-controller

`ai-gateway-controller` writes the `Proxy` of a tenant. Today it installs the Praxis `ext_proc` deployment of a tenant and creates no Praxis object. This comes from [`opendatahub-io/ai-gateway-controller`](https://github.com/opendatahub-io/ai-gateway-controller) at [`0f2426f`](https://github.com/opendatahub-io/ai-gateway-controller/commit/0f2426f2677a11be01e0ea373daebec9353fe4b4). The rows are read from its design document and its RBAC, and the sizes are not estimated.

| Change | Today |
|---|---|
| Create the `Proxy` of a tenant, with the `Policy` of the tenant in its filter chain. | For a tenant that selects Praxis it applies a copy of the `praxis-extproc` manifests next to the tenant Gateway ([`DESIGN.md:14-21`](https://github.com/opendatahub-io/ai-gateway-controller/blob/0f2426f2677a11be01e0ea373daebec9353fe4b4/DESIGN.md?plain=1#L14-L21)). Nothing in the repository refers to `praxis.io`. |
| Write a routing entry for each published model into that `Proxy` from the `MaaSModelRef` status, and remove it when the service stops or is deleted. | It has no code for this. |
| Write two kinds of entries for a model with a scheduler: the inference endpoints through the EPP, and every other path to the workload Service. | The HTTPRoute carries the split today. The paths have to come from the service status, and not from a list in a controller. |
| Create the forwarding route on the tenant Gateway. | It can create HTTPRoutes, which it does for external models ([`clusterrole.yaml:167-169`](https://github.com/opendatahub-io/ai-gateway-controller/blob/0f2426f2677a11be01e0ea373daebec9353fe4b4/config/self/rbac/clusterrole.yaml#L167-L169)). |
| Record routing delegation in `AITenant` status after verification. Preserve the Gateway claim written by `maas-controller`. | AGC already [updates `status.consumerPortal`](https://github.com/opendatahub-io/ai-gateway-controller/blob/ebf050d1f277250b654f56a41011de5a8227ceed/pkg/consumerportal/portalstatus.go#L90-L129) independently. |
| Report which revision of a model's routing entry is applied. | No such report exists. It is part of the contract with `maas-controller`, which is an open question. |
| Add RBAC and watches for the Praxis types and for `MaaSModelRef`. | It watches the tenant configuration and its own external model kinds. |

## Impact on users and the dashboard

The dashboard uses the Gateway reference to identify a MaaS publication. Keeping the reference in the service spec lets ODH KServe remove a delegated parent without changing what the dashboard reads or writes.

| What users and the dashboard touch | Today | Risk in the end state | How it stays unchanged |
|---|---|---|---|
| `spec.router.route` and `spec.router.gateway.refs` on the service | The dashboard writes `router: {route: {}, gateway: {}}` on every new service and adds `maas-default-gateway` when the user selects MaaS. It decides whether a service is published to MaaS from that reference. | If the reference is removed, the next edit and save in the dashboard deletes the `MaaSModelRef`. | Keep both fields. ODH KServe omits only the delegated parent from the managed `HTTPRoute`. |
| `spec.tenantRef` on `MaaSModelRef` | The dashboard never sets it, and the MaaS documentation says to omit it. MaaS looks the tenant up from the route's parent Gateway. | Making the field required breaks what the dashboard creates. | MaaS resolves the tenant from the service's `gateway.refs`. |
| Endpoint URL and hostname | Taken from route hostnames, Gateway listeners or the service status. | The hostname changes if Praxis is exposed without the tenant Gateway. | MaaS publishes the tenant Gateway hostname. The public endpoint must remain discoverable even when KServe clears a URL derived from a retired route. |
| Model ID in `/v1/models` | `status.resolvedModelAlias` of the `MaaSModelRef`. | A changed ID breaks clients. | The routing key equals the alias. |
| `MaaSSubscription` and `MaaSAuthPolicy` | Written by admins, and turned into Kuadrant policies. | None in the spec. | No change. MaaS generates the Praxis `Policy` from the same objects. |
| `AITenant.spec.gateway` | Names the tenant Gateway. | None while the Gateway stays. | No change. |

### What cannot be hidden

- Per-model path URLs of the form `/<namespace>/<name>/v1/...` stop working unless Praxis serves paths. Setting `serving.kserve.io/model-based-routing-only` on a Gateway has the same effect for clients today, so it can be used to find affected clients first.
- The Kuadrant objects disappear, together with the documented `kubectl get authpolicy` and `tokenratelimitpolicy` checks and the status fields that list those objects.
- The `HTTPRoute` column of `MaaSModelRef` is empty, and two steps disappear from the progress list in the dashboard.
- AFAICT rate limit counters restart at the cut-over.

## Migration

The [proposed migration ADR](migration-adr.md) covers the 3.7 upgrade, verified delegation and recovery on Praxis. The [walkthrough](walkthrough.md) connects the API fields. The [operator procedure](migration.md) explains the checks before a route can be detached.

## Not verified

The decision is based on reading code, issues and the proposal. The following was not verified.

- The assessment of route-independent readiness draws on code review and two passing KServe unit tests. The [migration spike](cutover.md) did not exercise KServe reconciliation.
- That routing can stay MaaS-defined is taken from a remark in the proposal. What an inline filter chain in a `Proxy` can express was read from the types, and nothing renders it yet.
- How a routing change reaches the proxy pods, and which status `gateway-controller` sets, is read from the main branch of `gateway-controller` at [`4daff46f4b`](https://github.com/praxis-proxy/gateway-controller/commit/4daff46f4bc7400aaffcad357048fd98f4ceb2f8), which includes [`gateway-controller#82`](https://github.com/praxis-proxy/gateway-controller/pull/82). It was not run.
- The dashboard was read on `main` at [`16366ea`](https://github.com/opendatahub-io/odh-dashboard/tree/16366ea36ccdeb8f4417c9154e724682dd45b73b). Its release branches were not read, and nothing was exercised in a browser.
- The MaaS change list comes from a single read of the code. The rows about the route, the rate limit policy, `maas-api`, the `InferenceObjective` and the tenant Gateway were rechecked, and the rest is taken from the note.
- The change list for `ai-gateway-controller` comes from its design document and its RBAC. Its controller code was not read for it.
