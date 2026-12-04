# Data plane modes

Praxis data plane, repositories read 2026-12-04.

A request for a model served by KServe reaches the pod on one of three paths today, and Envoy is the proxy on all of them. Praxis is either absent or a server that Envoy calls. The decided arrangement makes Praxis the proxy behind the tenant Gateway, which moves every step that depends on the model out of Envoy and leaves the wiring that was written for Istio without a reader.

| Topic | Summary | Detail |
|---|---|---|
| In use today | Envoy is the proxy in every mode | Istio deploys the Envoy of the Gateway, programs it from the HTTPRoute of the model and Envoy connects to the pod. On a MaaS tenant Gateway Praxis is an `ext_proc` server that Envoy calls twice for each request. |
| Decided | Praxis is the proxy behind the tenant Gateway | The Gateway keeps the hostname and forwards with one route. Authentication, token limits, routing by model name, the call to the EPP and the connection to the pod move into the Praxis proxy of the tenant. |
| What changes across the stack | The objects that configure Envoy lose their purpose | The per-model HTTPRoute, the `EnvoyFilter`, the `DestinationRule`s and the Kuadrant policies all configure Envoy. Each one is replaced by configuration of the proxy or is no longer needed, and nothing writes route and pool status for KServe. |

## The modes

The first three modes exist in code. A tenant Gateway is in the second or the third, selected by an annotation, and a service that is not published through MaaS is in the first. The fourth is the arrangement of [Decision](decision.md). The last two are proposals from drafts and are outside the decision. One keeps Envoy and replaces Kuadrant, and the other removes Envoy.

| Mode | State | What Praxis is | Connects to the pod | Selected by |
|---|---|---|---|---|
| Gateway API on Istio, without MaaS | In use | Not present | Envoy | A service whose Gateway is not a tenant Gateway |
| MaaS tenant Gateway with the payload processor | In use | Not present. The two `ext_proc` servers are the payload processor of MaaS. | Envoy | `maas.opendatahub.io/payload-processing-type: ipp` on the `MaasTenantConfig` |
| MaaS tenant Gateway with Praxis as `ext_proc` server | In use, the default | Two `ext_proc` servers per tenant | Envoy | The same annotation, absent or with any other value |
| Praxis as the proxy behind the tenant Gateway | Decided, not built | The proxy of the tenant | Praxis | A property of the tenant Gateway, to be confirmed |
| Praxis policy engine in place of Kuadrant | Alternative proposal, draft | One `ext_proc` deployment per tenant that also authenticates and limits | Envoy | An annotation on the `AITenant`, in the draft |
| Praxis in place of the Gateway | Drafts | The entry point itself | Praxis | Not defined |

## Gateway API on Istio, without MaaS

A service that is not published through MaaS is served by the Gateway alone. KServe writes Gateway API objects, Istio turns them into Envoy configuration and reports the result in their status. Every other mode in use adds to this path and keeps it.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/mode-gateway-api-dark.svg"><img src="figs/mode-gateway-api.svg" alt="Request path on Gateway API with Istio, for a service that is not published through MaaS"></picture>

The filters of the Gateway's Envoy in the order a request passes them, and the process each one calls. The request leaves Envoy for the pod the EPP picked, or for the workload Service on a rule that does not target the pool.

### Who does what, and why

- KServe writes the HTTPRoute, the `InferencePool`, the EPP and the workload Service. The route exposes the service, and KServe derives `Ready` and the URL from the status that Istio writes on the route and the pool.
- Istio deploys the Envoy of the Gateway and sends it the routes over xDS. A Gateway with a route to a pool gets one `ext_proc` filter that does nothing on its own ([`filters.go:172-199`](https://github.com/istio/istio/blob/1.29.2/pilot/pkg/xds/filters/filters.go#L172-L199) at Istio 1.29.2), and each route rule that targets a pool turns it on with the EPP of that pool as its target.
- The EPP picks the pod. Envoy connects to it, so Envoy needs the TLS settings for the EPP and for the pods.
- The ODH build of KServe writes a `DestinationRule` for the EPP, for the workload Service and for the Service Istio creates for the pool, so that Envoy connects to them with TLS ([`router_platform_networking_odh.go:138-150`](https://github.com/opendatahub-io/kserve/blob/2b03e46a6e0da008742b6805a6a6049d631fcd0b/pkg/controller/v1alpha2/llmisvc/router_platform_networking_odh.go#L138-L150)). It does so only when a Gateway of the service is implemented by Istio ([`:58-62`](https://github.com/opendatahub-io/kserve/blob/2b03e46a6e0da008742b6805a6a6049d631fcd0b/pkg/controller/v1alpha2/llmisvc/router_platform_networking_odh.go#L58-L62)). Upstream KServe has the hook and writes nothing in it ([`router_platform_networking_default.go:27-31`](https://github.com/kserve/kserve/blob/e593c2801dfa081a8a09a3906b5c03ae13577fbc/pkg/controller/v1alpha2/llmisvc/router_platform_networking_default.go#L27-L31)).
- In the ODH build `odh-model-controller` attaches one `AuthPolicy` to the Gateway ([`gateway_controller.go:247-252`](https://github.com/opendatahub-io/odh-model-controller/blob/5a7668223b1dceca8019f7fe04de22a339487b34/internal/controller/serving/llm/gateway_controller.go#L247-L252)). Kuadrant enforces it with a filter in the same Envoy, which asks Authorino to review the Kubernetes token and the access of the caller.

## MaaS tenant Gateway

On a tenant Gateway the same path has three more filters. Access and token limits of MaaS are per model, and the model name is in the request body, which Kuadrant does not read. An `ext_proc` filter in front of Kuadrant reads the name into a header, and a second one behind Kuadrant prepares the request for the backend. The two filters call either the payload processor of MaaS or Praxis. The filter names, their order and the Kuadrant policies are the same for both, so one figure covers the two modes.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/mode-maas-extproc-dark.svg"><img src="figs/mode-maas-extproc.svg" alt="Request path on a MaaS tenant Gateway, with the payload processor or Praxis as ext_proc servers"></picture>

The five steps in the Envoy of a tenant Gateway and the process each one calls. The two servers with the coloured border are the payload processor or Praxis, depending on the annotation of the tenant. Envoy matches the HTTPRoute of the model and connects to the pod, as it does without MaaS.

### Who does what, and why

- The `EnvoyFilter` `payload-processing` inserts the filter `ipp-pre` in front of the Kuadrant filter and `ipp` behind it. It finds the Kuadrant filter by its name, and that name differs between Istio releases and Kuadrant versions, so the resource carries one pair of patches for each variant. The references are to the manifests that `ai-gateway-controller` installs for Praxis ([`envoy-filter.yaml:6-13`](https://github.com/opendatahub-io/ai-gateway-controller/blob/06dbfa374583ef11c633882aa66ae15618bdd619/config/manifests/praxis-extproc/overlays/odh/envoy-filter.yaml#L6-L13)).
- The first server copies the `model` field of the body into the header `X-Gateway-Model-Name` ([`configmap.yaml:30-45`](https://github.com/opendatahub-io/ai-gateway-controller/blob/06dbfa374583ef11c633882aa66ae15618bdd619/config/manifests/praxis-extproc/base/config/configmap.yaml#L30-L45)). KServe's rules for a model match on [an exact path and that header](https://github.com/kserve/kserve/blob/cdbe9860583e36f29d46a58179d86299e8faa41d/config/llmisvcconfig/config-llm-router-route.yaml#L193-L200), so the header decides which HTTPRoute the request follows.
- Kuadrant authenticates with one `AuthPolicy` on the Gateway, which `maas-controller` writes. Authorino asks `maas-api` to validate the key and to select the subscription ([`maasauthpolicy_controller.go:921-922`](https://github.com/opendatahub-io/models-as-a-service/blob/4ac1f1c453f02259278bcb394f52b3899b20a17a/maas-controller/pkg/controller/maas/maasauthpolicy_controller.go#L921-L922)).
- Token limits are enforced by Limitador. Each model has a `TokenRateLimitPolicy` that targets the HTTPRoute of the model and is owned by it ([`maassubscription_controller.go:806-818`](https://github.com/opendatahub-io/models-as-a-service/blob/4ac1f1c453f02259278bcb394f52b3899b20a17a/maas-controller/pkg/controller/maas/maassubscription_controller.go#L806-L818)). A policy on the Gateway allows 0 tokens on a route that has none ([`gateway-default-deny.yaml:36-45`](https://github.com/opendatahub-io/models-as-a-service/blob/4ac1f1c453f02259278bcb394f52b3899b20a17a/deployment/base/maas-controller/policies/gateway-default-deny.yaml#L36-L45)).
- The second server removes the credentials of the client and the internal MaaS headers before the request leaves the Gateway ([`configmap.yaml:70-111`](https://github.com/opendatahub-io/ai-gateway-controller/blob/06dbfa374583ef11c633882aa66ae15618bdd619/config/manifests/praxis-extproc/base/config/configmap.yaml#L70-L111)). For an external model it also chooses the provider and adds its credential, which is described in [External models](external-models.md).
- The same `EnvoyFilter` removes the `ext_proc` filter that Istio adds for pools and inserts a copy of it in front of the router ([`envoy-filter.yaml:264-330`](https://github.com/opendatahub-io/ai-gateway-controller/blob/06dbfa374583ef11c633882aa66ae15618bdd619/config/manifests/praxis-extproc/overlays/odh/envoy-filter.yaml#L264-L330)). The filter reads its target from the route that is matched when it runs. With a Kuadrant version that places its filter next to the router, Istio's position is ahead of `ipp-pre`, the model header is not set yet, the EPP is never asked and Envoy spreads the requests over the pods of the pool.

### The payload processor and Praxis compared

The annotation `maas.opendatahub.io/payload-processing-type` on the `MaasTenantConfig` of a tenant selects which servers run behind the two filters. The request path is the same. What differs is the controller that installs them and the way Envoy connects to them.

| | Payload processor | Praxis |
|---|---|---|
| Selected by | The value `ipp`. | No annotation, or any other value ([`platform_context.go:119-127`](https://github.com/opendatahub-io/models-as-a-service/blob/4ac1f1c453f02259278bcb394f52b3899b20a17a/maas-controller/pkg/platform/tenantreconcile/platform_context.go#L119-L127)). |
| Installed by | `maas-controller`, together with its own `EnvoyFilter`. | `ai-gateway-controller`, from the manifests of `praxis-extproc`, one copy per tenant in the namespace of the Gateway ([`DESIGN.md:14-21`](https://github.com/opendatahub-io/ai-gateway-controller/blob/06dbfa374583ef11c633882aa66ae15618bdd619/DESIGN.md?plain=1#L14-L21), [`:319-324`](https://github.com/opendatahub-io/ai-gateway-controller/blob/06dbfa374583ef11c633882aa66ae15618bdd619/DESIGN.md?plain=1#L319-L324)). `maas-controller` then leaves its own servers and filter out. |
| What runs | Plugins of the payload processor, such as `model-extractor`, `maas-headers-guard` and `apikey-injection` ([`plugins-configmap.yaml:12-46`](https://github.com/opendatahub-io/models-as-a-service/blob/4ac1f1c453f02259278bcb394f52b3899b20a17a/deployment/base/payload-processing/manager/plugins-configmap.yaml#L12-L46)). | Praxis filters in a gRPC server. Its configuration has no listeners and no clusters, "because Envoy owns networking" ([`config.rs:7`](https://github.com/opendatahub-io/praxis-extproc/blob/5cbb379fd5c5974e8c2a8f6bb60f35e1d297a905/src/config.rs#L7)), so this deployment cannot become the proxy. |
| How Envoy connects | Through the cluster Istio generates for the Service of each server ([`envoy-filter.yaml:44-49`](https://github.com/opendatahub-io/models-as-a-service/blob/4ac1f1c453f02259278bcb394f52b3899b20a17a/deployment/base/payload-processing/manager/envoy-filter.yaml#L44-L49)). | Through two clusters that the `EnvoyFilter` adds, with TLS verified against the service CA of the cluster. Istio's own clusters add its metadata exchange to the connection, and Praxis rejects that as a protocol error ([`envoy-filter.yaml:406-410`](https://github.com/opendatahub-io/ai-gateway-controller/blob/06dbfa374583ef11c633882aa66ae15618bdd619/config/manifests/praxis-extproc/overlays/odh/envoy-filter.yaml#L406-L410)). |

The payload processor and Praxis use the same resource names in the namespace of the Gateway, so a tenant cannot run both. The two controllers hand the names over through a second annotation, `maas.opendatahub.io/payload-processing-status`, with the values `cleanup-complete` and `steady` ([`DESIGN.md:367-408`](https://github.com/opendatahub-io/ai-gateway-controller/blob/06dbfa374583ef11c633882aa66ae15618bdd619/DESIGN.md?plain=1#L367-L408)).

## Praxis as the proxy behind the tenant Gateway

In the decided arrangement the tenant Gateway stays the entry point, and its Envoy forwards every model request of the tenant to a Praxis proxy with one route. Every step that depends on the model moves into the proxy: authentication and token limits, the choice of the backend, the call to the EPP and the connection to the pod. Istio still terminates the connection of the client and no longer knows which model a request is for.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/mode-proxy-dark.svg"><img src="figs/mode-proxy.svg" alt="Request path with Praxis as the proxy behind the tenant Gateway"></picture>

The path of the decision. The Envoy of the tenant Gateway has one route, and the Praxis proxy of the tenant runs its filter chain and connects to the pod. The EPP and the pods are the ones KServe creates today.

### Who does what, and why

- The tenant Gateway keeps the hostname and the listener, so clients keep the URL they use. `ai-gateway-controller` writes one forwarding route to the Service of the proxy. The route does not exist yet.
- `ai-gateway-controller` writes the `Proxy` of the tenant with the routing of each published model, and `maas-controller` writes the `Policy`. The split is described in [Decision](decision.md).
- `gateway-controller` creates a ConfigMap, a Deployment and a Service from the `Proxy`. The Service is a `ClusterIP` unless the `Proxy` names another type ([`proxy_controller.go:947-952`](https://github.com/praxis-proxy/gateway-controller/blob/ce372ecabfef53e07b868aa2cfe40ffad037a965/pkg/controller/praxis/proxy_controller.go#L947-L952)). It renders a referenced `Policy` into the policy filter and does not mount the policy document into the proxy yet ([`README.md:19-29`](https://github.com/praxis-proxy/gateway-controller/blob/ce372ecabfef53e07b868aa2cfe40ffad037a965/README.md?plain=1#L19-L29)).
- KServe creates the pool, the EPP and the pods as today. It creates no HTTPRoute for the tenant Gateway, and it publishes the backend, the port, the model names and the request paths that go through the EPP in the service status.
- The EPP is called by a filter of Praxis over `ext_proc`. That client rejects the EPP's list of fallback endpoints ([`praxis#1588`](https://github.com/praxis-proxy/praxis/issues/1588)), does not send response bodies to the EPP ([`ai#2111`](https://github.com/praxis-proxy/ai/issues/2111)) and is off in published builds ([`ai#2112`](https://github.com/praxis-proxy/ai/issues/2112)). The three issues are open and have no milestone.
- Nothing writes the status of a route or of the pool, so KServe cannot derive `Ready` from it.

## Alternative proposal: Praxis policy engine in place of Kuadrant

A draft decision record proposes a different step. It replaces Kuadrant on the inference path with the policy engine of Praxis and keeps Envoy as the listener ([`architecture-decision-records#192`](https://github.com/opendatahub-io/architecture-decision-records/pull/192), read at `7a3b3d4e48`). The three steps around authentication become one Praxis deployment per tenant, which reads the model name, runs the policy engine and then the payload filters. The HTTPRoutes, the filter of the pool and the connection to the pod are not part of the draft.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/mode-policy-engine-dark.svg"><img src="figs/mode-policy-engine.svg" alt="Request path in the draft that replaces Kuadrant with the Praxis policy engine"></picture>

The path of the alternative proposal. One Praxis deployment takes the place of the two servers and of Kuadrant, and it asks `maas-api` for the key and the subscription. Envoy still matches the HTTPRoute of the model, asks the EPP and connects to the pod.

### Who does what, and why

- `maas-controller` renders the policy document of a tenant, first into a ConfigMap that is mounted into the Praxis deployment and later through a `Policy`. `maas-api` stays the place where keys and subscriptions are looked up at first.
- `ai-gateway-controller` renders the data plane of a tenant according to an annotation on the `AITenant` that selects Kuadrant or the policy engine. The annotation is independent of the one that selects the payload processor.
- Kuadrant stays installed while tenants move. The Kuadrant policies of a tenant are removed after the policy engine is confirmed to enforce.
- The per-model token limit has no equivalent yet. It is attached to the HTTPRoute of the model today, and route matching in the policy engine cannot use headers ([`policy#352`](https://github.com/praxis-proxy/policy/issues/352), open, milestone 0.9.0).
- The draft does not say how Envoy calls the single deployment, or where the filter of the pool runs relative to it. Today that position is set by the `EnvoyFilter` relative to the two payload filters and the Kuadrant filter.

The draft changes the order of the [migration stages](migration.md). There Kuadrant is removed last, after the per-model routes. In the draft Kuadrant is removed first, while the per-model routes and Envoy stay.

## Praxis in place of the Gateway

Two drafts remove Envoy from the inference path altogether. Neither is part of the decision, which keeps the tenant Gateway so that clients keep the URL they use.

- The design document of `ai-gateway-controller` has a "standard mode" in which Praxis is the tenant-facing gateway, "without Envoy or Istio on the inference path", and the controller compiles the HTTPRoute that KServe generates into Praxis configuration ([`praxis-dataplane-evolution.md:131-139`](https://github.com/opendatahub-io/ai-gateway-controller/blob/06dbfa374583ef11c633882aa66ae15618bdd619/docs/praxis-dataplane-evolution.md?plain=1#L131-L139)). The document calls it a draft, and leaves the pool and the EPP out of its first cut ([`:170-172`](https://github.com/opendatahub-io/ai-gateway-controller/blob/06dbfa374583ef11c633882aa66ae15618bdd619/docs/praxis-dataplane-evolution.md?plain=1#L170-L172)). The decision takes the routing from the service status and not from an HTTPRoute.
- `gateway-controller` has an epic that makes it an implementation of Gateway API with `InferencePool` backends ([`#97`](https://github.com/praxis-proxy/gateway-controller/issues/97), with a spike for a KServe model in [`#99`](https://github.com/praxis-proxy/gateway-controller/issues/99)). Both are open and have no milestone.
- Since 2026-12-03 `gateway-controller` also has an `AIGateway` kind with a listener port and a certificate of its own. Its controller validates the object and sets `Ready`, and creates nothing yet ([`aigateway_controller.go:63-68`](https://github.com/praxis-proxy/gateway-controller/blob/ce372ecabfef53e07b868aa2cfe40ffad037a965/pkg/controller/aigateway/aigateway_controller.go#L63-L68)).
- The draft that replaces Kuadrant lists removing Envoy as a non-goal, because the URL of the Gateway is not under the control of MaaS.

## Istio and Praxis across the stack

Envoy does the same work in all modes that are in use, and Praxis does it in the decided one. The first table follows a request and names the component that handles each step. The second lists the objects that exist to configure Istio's Envoy, with what becomes of each when Praxis is the proxy.

| Step of a request | Without MaaS | MaaS tenant Gateway | Praxis as the proxy | Policy engine, alternative proposal |
|---|---|---|---|---|
| Terminates the connection of the client | Envoy | Envoy | Envoy, which forwards to the proxy | Envoy |
| Reads the model name from the body | Not read. The route matches on the path, or on a header the client sends. | The `ipp-pre` server | The Praxis proxy | The Praxis `ext_proc` deployment |
| Authenticates and authorizes | Kuadrant, in the ODH build | Kuadrant, with `maas-api` | The Praxis policy engine | The Praxis policy engine, with `maas-api` |
| Limits tokens | Nothing | Limitador, per HTTPRoute | The Praxis policy engine or a Praxis filter, which is open | The Praxis policy engine |
| Selects the backend of the model | Envoy, from the HTTPRoute | Envoy, from the HTTPRoute | Praxis, from the routing in the `Proxy` | Envoy, from the HTTPRoute |
| Asks the EPP for a pod | Envoy, with the filter Istio adds | Envoy, with the filter the `EnvoyFilter` re-inserts | A Praxis filter | Envoy |
| Connects to the pod | Envoy | Envoy | Praxis | Envoy |
| Reports back to KServe | Istio, in route and pool status | Istio, in route and pool status | Nothing | Istio, in route and pool status |

### Objects that configure Envoy

Each object below is written by one component and read by Istio or by Kuadrant, which then configure the Envoy of the Gateway. With Praxis as the proxy the model requests no longer depend on what these objects configure.

| Object | Written by | What it does today | With Praxis as the proxy |
|---|---|---|---|
| HTTPRoute per model | KServe | Istio programs its rules into Envoy. MaaS finds the route by its labels ([`providers_llmisvc.go:45-52`](https://github.com/opendatahub-io/models-as-a-service/blob/4ac1f1c453f02259278bcb394f52b3899b20a17a/maas-controller/pkg/controller/maas/providers_llmisvc.go#L45-L52)) and attaches the token limit of the model to it. | Not created for the tenant Gateway. The routing of a model is an entry in the `Proxy`, and one forwarding route remains on the Gateway. |
| Status of the route and of the pool | Istio | KServe derives `Ready` and the URL from it. | It has no writer. The changes to KServe readiness are listed in [Decision](decision.md). |
| `ext_proc` filter of the pool | Istio | Calls the EPP and passes the picked pod to Envoy's load balancer. | Replaced by the EPP client of Praxis, which does not cover the protocol yet. |
| `EnvoyFilter` `payload-processing` | `ai-gateway-controller`, or `maas-controller` for the payload processor | Inserts the two payload filters, adds their clusters, moves the filter of the pool and turns the payload filters off on the routes of `maas-api`, which it addresses by the name Istio gives a route ([`envoy-filter.yaml:331-336`](https://github.com/opendatahub-io/ai-gateway-controller/blob/06dbfa374583ef11c633882aa66ae15618bdd619/config/manifests/praxis-extproc/overlays/odh/envoy-filter.yaml#L331-L336)). | The order of the steps is the filter chain of the `Proxy`. Unless the payload filters are removed from the Gateway or turned off on the forwarding route, AFAICT they process each request before the proxy does. |
| `DestinationRule` for the EPP, the workload Service and the pool | KServe, ODH build | Gives Envoy the TLS settings for its connections to the EPP and to the pods. | Envoy no longer makes these connections. Praxis needs TLS settings and a trust anchor of its own for them. On today's code KServe keeps writing the rules while the service spec has a route, because it checks the route it would create ([`router_platform_networking_odh.go:112-135`](https://github.com/opendatahub-io/kserve/blob/2b03e46a6e0da008742b6805a6a6049d631fcd0b/pkg/controller/v1alpha2/llmisvc/router_platform_networking_odh.go#L112-L135)). |
| `ServiceEntry` and `DestinationRule` per provider | `ai-gateway-controller` | Let Envoy connect to the provider of an external model. | An upstream cluster in the `Proxy`, as described in [External models](external-models.md). |
| `AuthPolicy` and `TokenRateLimitPolicy` | `maas-controller`, and `odh-model-controller` without MaaS | Kuadrant adds its filter to the Envoy of the Gateway and applies a rule by the Gateway or the HTTPRoute it targets. | A `Policy` that the proxy evaluates. A limit per model needs a scope other than the route ([`policy#352`](https://github.com/praxis-proxy/policy/issues/352)). |

### Differences between the two proxies

- Istio sends configuration to Envoy over xDS. A change of a route does not interrupt requests that are running. A change that rebuilds the listener, which includes an `EnvoyFilter` that adds or removes an HTTP filter, ends the requests that are still open after the drain time. Both were measured, and the numbers are in [Migration](migration.md). Switching a tenant between the modes that keep Envoy changes the filters of its Gateway.
- Praxis reads its configuration from a ConfigMap that is mounted into the pod. A change of a filter chain is reloaded without replacing pods, and it arrives when the kubelet has updated the mounted file. A change of a listener replaces the pods ([`README.md:5-17`](https://github.com/praxis-proxy/gateway-controller/blob/ce372ecabfef53e07b868aa2cfe40ffad037a965/README.md?plain=1#L5-L17)), and a pod that is replaced has 30 s to finish its requests ([`proxy_controller.go:38`](https://github.com/praxis-proxy/gateway-controller/blob/ce372ecabfef53e07b868aa2cfe40ffad037a965/pkg/controller/praxis/proxy_controller.go#L38)).
- The `EnvoyFilter` depends on details of Istio. It anchors on filter names that changed between releases, it carries a copy of the pool filter that Istio generates and has to follow a change to it ([`envoy-filter.yaml:275-284`](https://github.com/opendatahub-io/ai-gateway-controller/blob/06dbfa374583ef11c633882aa66ae15618bdd619/config/manifests/praxis-extproc/overlays/odh/envoy-filter.yaml#L275-L284)), and it names routes the way Istio does. A `Proxy` states the order of its filters directly.
- Envoy connects to any pod address. A `Proxy` does not route to private addresses unless `insecureOptions.allowPrivateEndpoints` is set ([`proxy_types.go:174-178`](https://github.com/praxis-proxy/gateway-controller/blob/ce372ecabfef53e07b868aa2cfe40ffad037a965/api/praxis/v1alpha1/proxy_types.go#L174-L178)). Pods have private addresses, so AFAICT the `Proxy` of a tenant needs it.
- The connection from the Envoy of the Gateway to the proxy is new. Its TLS and the TLS from the proxy to the EPP and to the pods are open questions in [Decision](decision.md).

## Not verified

The modes are described from code, manifests and drafts at the commits that are linked. The following was not verified.

- Nothing was run on a cluster for this comparison. The only measurements are the ones of requests in flight in [Migration](migration.md).
- The mode with the policy engine and the two arrangements without Envoy are read from drafts that can change.
- Which Kuadrant version places its filter where is read from the comments in the `EnvoyFilter`.
- Whether the two payload filters stay on a tenant Gateway after its requests are forwarded to the proxy.
- Whether the connection from the Envoy of the Gateway to the Praxis proxy is affected by Istio's metadata exchange, as the connection to the Praxis `ext_proc` servers is.
- That a `Proxy` needs `allowPrivateEndpoints` to reach pods is inferred from the description of the field.
