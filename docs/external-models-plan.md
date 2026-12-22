# External models: work plan

Migration, external models, 21 December 2026.

On 3.6 the tenant Gateway serves external models through per-model routes and Istio objects. In the 3.7 upgrade the tenant proxy serves them. That needs controller code in AGC and `maas-controller`, changes in the Praxis projects and a few pending decisions, each with an owner and a dependency.

## Work plan

[External models](external-models.md) states the decision that this work implements. Praxis has the filters and the upstream cluster settings for each step of the request at the reviewed revisions. It translates some pairs of API formats, and AGC already uses the filters that translate Chat Completions to the Anthropic API. The work is the controller code that writes this configuration, the changes that other projects deliver and the pending decisions.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/external-steps-praxis-dark.svg"><img src="figs/external-steps-praxis.svg" alt="The five steps of a request to an external model with standalone Praxis, and what each step still needs"></picture>

The five steps of a request to an external model with standalone Praxis, and what each step still needs. The tenant proxy runs steps 2 to 5. Nothing in this path was run.

### Responsibilities for the work

- AGC owns the work in steps 1, 3, 4 and 5, because AGC writes the forwarding route and the tenant `Proxy`.
- `maas-controller` owns the work in step 2, because it writes the tenant `Policy`.
- Praxis, `gateway-controller` and PPE deliver what the column "Depends on" names.
- ODH KServe has no work for external models.

| Owner | Action | On 3.6 or at the reviewed revisions | Depends on |
|---|---|---|---|
| AGC | Write the provider routing entries and one upstream cluster per provider into the tenant `Proxy`. | AGC writes no `Proxy` on its main branch. The draft [`ai-gateway-controller#312`](https://github.com/opendatahub-io/ai-gateway-controller/pull/312) writes one with a static response only. | Nothing. |
| AGC | Mount the routing overlay as a file in the tenant proxy, so that weights between providers keep working. | The Praxis `ext_proc` server reads the `routing-overlay` ConfigMap. `intelligent_route` supports `weightedRandom` with an overlay, and its inline candidates cannot carry weights. `model_to_provider` maps a model to one upstream cluster and has no weight. | The file mount of `gateway-controller` at `500718e`, where an inline filter and a `Policy` can mount a Secret or a ConfigMap. The revision that was read first had no mounted file and exposed Secret keys as environment variables only. |
| AGC | Give the credential copy to the tenant proxy as a file. PPE injects it into the request. | The kubelet mounts the copy as a file into the `ext_proc` Pod, and `credential_inject` adds it to the request. AGC accepts the authentication type `apikey` only. A later revision of the Praxis AI runtime deprecates `credential_inject` in favor of the `policy` filter. | The same file mount, and PPE `v0.9.0` or later: [`policy#380`](https://github.com/praxis-proxy/policy/issues/380) covers the injection of the credential that the routing decision selected, and a rotation without a restart. Pending: which object carries the credential reference. |
| AGC | Report `Accepted`, `Programmed` and `Ready` per Gateway, each with `observedGeneration` and without `httpRouteRef`. | A single `Ready` condition and the name of the per-model route. | The same release as the `maas-controller` change. |
| AGC | Check [consent](external-models.md#consent-to-a-model-from-another-namespace) before it copies a credential or writes a provider routing entry. Use the field on the `AITenant`, or the `allowedRoutes` of the listener when the field is not set. | AGC waits until the Gateway has accepted the per-model route. | The field on the `AITenant`. |
| AGC | Delete the per-model route, the ExternalName `Service`, the `ServiceEntry` and the `DestinationRule` of every external model once routing is [delegated](migration-adr.md#tenant-status-and-route-delegation) and the requests in progress have finished. | AGC writes these four objects for each Gateway attachment. | `maas-controller` reads readiness from the status first. The upstream cluster of the provider carries the TLS settings, the SNI and the CA. |
| AGC | Set the CA of a provider with a private CA on its upstream cluster. | An `ExternalProvider` defines the CA in Istio terms, as a Secret in the Gateway namespace or a file mounted in the Gateway. The proxy Pod has neither. A Praxis upstream cluster has a CA, a client certificate, an SNI and a verify setting, and Praxis takes the CA per upstream cluster, globally or from the system trust store. The typed upstream cluster of the `Proxy` API has `sni` and `verify` only and mounts no files. | Pending: an inline `load_balancer` filter in the tenant `Proxy`, or a change of the `Proxy` API. |
| AGC | List a provider inside the cluster as trusted on its upstream cluster. | Praxis refuses a name that resolves to a private address unless the upstream cluster lists it as trusted. | [`ai-gateway-controller#44`](https://github.com/opendatahub-io/ai-gateway-controller/issues/44) tracks it. |
| `maas-controller` | Read the readiness, the Gateway and the endpoint URL of an external model as [Readiness of an external model](external-models.md#readiness-of-an-external-model) describes. | `maas-controller` takes the route name from the entry and checks that the route exists and that the Gateway accepted it. | The same release as the AGC status change, and before AGC detaches a per-model route. |
| `maas-controller` | Add the consent field to the `AITenant` API. | The spec of the `AITenant` has the fields `gateway`, `oidc`, `rbac`, `guardrails` and `consumerPortal`. | Nothing. |
| `maas-controller` | Write one `Policy` per tenant. Remove the entry of a model when its publication or its subscription is deleted. | A `TokenRateLimitPolicy` on the per-model route and an `AuthPolicy` on the Gateway. | PPE applies the subscription to the published model ID. |
| RHOAI Operator | Hold the upgrade in preflight for the whole cluster when one provider cannot be served through Praxis. | The rule is stated, and the list of provider configurations is not. | Pending: which provider configurations hold the upgrade. |
| No owner yet | Set a request timeout for provider requests in the tenant proxy. | The per-model route sets 300 seconds. | Pending: the owner and the mechanism. |

The dependencies of the egress options are listed under [Egress and the cluster-wide proxy](#egress-and-the-cluster-wide-proxy). The rows give a reason for the following order.

1. The status change in AGC and the readiness change in `maas-controller` ship in the same release, before AGC detaches a per-model route. Otherwise every external model turns not ready (inferred).
2. The request timeout and the consent check have an equivalent before AGC deletes a per-model route.
3. AGC writes the upstream cluster of a provider before, or together with, the provider routing entry that selects it (inferred).
4. AGC can write the provider configuration while 3.6 still serves the model, because the per-model route receives the requests for as long as it is attached (inferred).
5. The 3.6 objects and the credentials stay until the requests in progress finish and their charges settle. Their deletion is the last step.
6. Preflight runs before the upgrade starts, because there is no return to the 3.6 path afterwards.
7. The egress decision comes before any request to Praxis or `gateway-controller` for egress support, because the three options need different code from different owners (inferred).

## Egress and the cluster-wide proxy

No option for egress through a cluster-wide proxy is selected. On 3.6 the Gateway Envoy connects to the provider. With standalone Praxis the tenant proxy connects, from another Pod, so every egress rule that was written for the Gateway Pods has to be written again for the proxy Pods. A cluster administrator who restricts egress for the Gateway Pods, with an egress firewall rule or an egress IP, has to admit the proxy Pods as well before the upgrade.

- Praxis has no client for an upstream HTTP CONNECT proxy. The upstream peer is built from an address, TLS and an SNI. A search found no reader of `HTTPS_PROXY`, `HTTP_PROXY` or `NO_PROXY`, and the `forward-proxy` feature is for clients that use Praxis as their proxy. [`praxis#1589`](https://github.com/praxis-proxy/praxis/issues/1589) requests the client. It was open and not triaged on 2026-12-18.
- The connect address, the TLS server name and the HTTP authority are three separate settings of an upstream cluster. An upstream cluster can therefore connect to one host and present another.
- The `Proxy` API has no field for an environment variable, a Pod template or a sidecar.
- An egress proxy that inspects TLS needs its CA on the upstream cluster, as a provider with a private CA does.
- PPE fetches signing keys and tokens through the same connector, so calls to an identity provider from the proxy Pod have the same limits. This comes from the same review and was not read again.
- On OpenShift the cluster-wide proxy applies to system components and not to user workloads. Operators that OLM installs receive the three proxy variables and have to pass them to their operands. The merged CA bundle is injected into a ConfigMap that carries a label, and the workload has to mount it.
- On 3.6 AGC writes a `ServiceEntry` with DNS resolution and a `DestinationRule` with TLS, and Envoy connects to the provider directly. AGC does not read the cluster proxy configuration. A cluster that reaches providers only through the cluster-wide proxy therefore has no external model path from AGC alone on 3.6 either (inferred). Where it works on 3.6, it depends on configuration outside AGC that applies to the Gateway Envoy.

Three options exist for a cluster with a cluster-wide proxy. No decision selects one of them.

| Option | Exists | Missing | Owner |
|---|---|---|---|
| A CONNECT client in Praxis | The request in `praxis#1589`. | A proxy setting on the upstream cluster, matching of `noProxy`, a field in the `Proxy` API and a reader of the cluster proxy configuration in AGC. | Praxis, `gateway-controller` and AGC |
| A shared SNI tunnel that Praxis uses as an ordinary upstream cluster | The three settings of an upstream cluster. It is the only option that the fields at the reviewed revision can express. TLS stays end to end between Praxis and the provider. | An owner and code for the tunnel, its list of allowed provider hosts, `NetworkPolicy` rules, and the corporate CA when the egress proxy inspects TLS. It has not been run with Praxis as the client. | AGC |
| A preflight check blocks the upgrade | Readable inputs: the status of `proxies.config.openshift.io/cluster` and the `ExternalProvider` endpoints. | The check and its owner. It holds the whole cluster on 3.6, and a transparent proxy is not visible in those inputs. | The platform operator and AGC |

## Other alternatives

The decision lists the two alternatives that mirror its choices under [Alternatives](external-models.md#alternatives). These were also considered.

| Alternative | Why it was considered | Limitation |
|---|---|---|
| Praxis as the tenant-facing gateway, which the AGC data plane document calls standard mode | The document describes two modes. Gateway mode is the 3.6 setup, with Praxis as an `ext_proc` call and Envoy as the component that connects. In standard mode the AI filters run in-process, and Praxis ["opens the connection to the generated KServe Service (or ExternalModel provider) without Envoy or Istio on the inference path"](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/docs/praxis-dataplane-evolution.md?plain=1#L136-L140). AGC would ["Compile Gateway / KServe / ExternalModel intent into Praxis runtime config"](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/docs/praxis-dataplane-evolution.md?plain=1#L202). | The document calls it a ["Direction of travel from the research spike, not a committed product design"](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/docs/praxis-dataplane-evolution.md?plain=1#L133-L134). Authentication, quota and token accounting remain open in it. No code for standard mode was found in AGC or in MaaS. |
| `ModelProvider` and `Model`, rendered by `gateway-controller` | A `ModelProvider` can name an external upstream URL in place of a Service, with a credential Secret and the header to present it in. The design maps `ExternalProvider` and `ExternalModel` to the two objects as ["Near 1:1"](https://github.com/praxis-proxy/gateway-controller/blob/f6a12554d9294130010ed16abea775657914bb6f/docs/design/api.md?plain=1#L550) and calls it a candidate for MaaS to delegate. | Neither object is implemented ([`#40`](https://github.com/praxis-proxy/gateway-controller/issues/40), [`#42`](https://github.com/praxis-proxy/gateway-controller/issues/42)). Weighting and failover between providers are out of scope of the first API version, and the design lists the delegation as an open question. Both kinds of model can move to these objects later. |
| A fixed list of namespaces on the `AITenant`, written during the upgrade | The consent is explicit on the first day. | A list cannot express the label selector that administrators use on 3.6. A controller would write a spec that the administrator owns, and a tool that applies the `AITenant` from Git would revert the list and withdraw the models. |
| No model from another namespace in 3.7 | The namespace becomes the boundary of the tenant for models, and no consent is needed. | The attachment of a model from another namespace is deliberate on 3.6. Preflight would hold the upgrade of every cluster that has one. |
| Provider egress stays on Istio | The 3.6 objects exist. The external model ADR draft keeps the `ServiceEntry` for an interim, with an Istio sidecar on the proxy Pod. | Mesh objects would remain after the upgrade, which contradicts the [migration decision](migration-adr.md#decision). It adds no support for an egress proxy by itself, and the `Proxy` API cannot add a sidecar. |

## Not verified

The findings come from reading code and design documents at the revisions in the table. The following was not verified.

- Nothing was run on a cluster. None of the replacements for the functions of the per-model route was run.
- Provider routing, translation and accounting with standalone Praxis were not tested. In the [listener test](cutover.md#longer-drain-on-one-listener), `orca` stayed on its per-model route with a synthetic provider while the forwarding route was in place.
- Support in the tenant proxy for each required provider.
- Credential injection by PPE was not run. The state of `policy#380` and `policy#375` was read from the issues, and the PPE code was not read.
- That the tenant proxy connects only to the upstream clusters in its `Proxy`.
- The SNI tunnel with Praxis as the client, and Praxis behind an egress proxy that inspects TLS.
- Whether a change of an upstream cluster in a `Proxy` is applied by a configuration reload or by a rollout of the Pods.
- That model owners write the `ExternalProvider` and the `ExternalModel` is inferred. No controller that creates them was found, apart from a migration of the older kind.
- How Kuadrant reads the token usage from the response of a provider.
- That Praxis has no setting for an upstream egress proxy is the result of a search, not a statement of the Praxis project.
- The two Praxis repositories have moved since they were read, so a capability listed as missing may have been added.

| Repository | Revisions | Read for |
|---|---|---|
| `ai-gateway-controller` | [`02aa443`](https://github.com/opendatahub-io/ai-gateway-controller/commit/02aa4430a07c484a76f5dbcb338ebd726fa48863), `59c8aa0` | The 3.6 path, the design documents and the provider capabilities at `02aa443`. Egress and the accepted authentication type at `59c8aa0`, and the same check on the downstream branch `rhoai-3.6` at `88460ff`. |
| `models-as-a-service` | [`e0afdbc`](https://github.com/opendatahub-io/models-as-a-service/commit/e0afdbc2fba21070ec56e67a340f221bc448e3be), `4e7bcfe` | The 3.6 path at `e0afdbc`. The spec of the `AITenant` at `4e7bcfe`. |
| Praxis Policy Engine | [`v0.9.0`](https://github.com/praxis-proxy/policy/releases/tag/v0.9.0) | The state of `policy#380` and `policy#375` on 2026-12-21. The code was not read. |
| Praxis AI runtime | [`a59c927`](https://github.com/praxis-proxy/ai/commit/a59c9270258a68c68f45419ef02d3f5a0a195fdd), `7905957` | The provider capabilities. |
| Praxis | [`2212314`](https://github.com/praxis-proxy/praxis/commit/2212314b12a4536774f41ed4e1aec1619d403459), `8e91faa`, `103c194` | The provider capabilities at the first two. Egress at `103c194`. |
| `gateway-controller` | `500718e`, `f6a1255` | Egress, the file mount and the `Tenant` design at `500718e`. The design of `ModelProvider` and `Model` at `f6a1255`. |
| External model ADR draft | `7ca0276` | The writer of the provider configuration. |
