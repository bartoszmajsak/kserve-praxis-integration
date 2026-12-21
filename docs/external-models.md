# External models

Praxis data plane, MaaS.

The [approved ADR](decision.md) covers KServe models. The [migration proposal](migration-adr.md) moves a mixed tenant only after every KServe publication and external provider passes its checks. The [external model ADR](https://github.com/opendatahub-io/architecture-decision-records/pull/191) covers provider routing independently of KServe.

| Topic | Summary | Detail |
|---|---|---|
| Today | Envoy connects to the provider | `ai-gateway-controller` chooses the provider in a Praxis `ext_proc` filter and returns the choice to Envoy through an HTTPRoute. Istio objects configure the TLS. |
| With Praxis | The proxy can connect to the provider | Praxis can connect to a provider over TLS, inject its credential and translate some API formats today. Weights work in one filter only, and failover is missing. |
| Open | Provider routing and status | The external model ADR must settle who configures provider routes. A spike will test how MaaS verifies an attachment after the direct route is removed. |

## Two backends behind one URL

Consider a tenant publishing `llama` through KServe and `orca` through an external provider. The client sends the model ID in the request body. The proposed production path sends both models to Praxis. In the [AGC test](cutover.md#policy-isolation-on-two-listeners), `orca` stayed on the direct path with a synthetic provider. Standalone provider translation and accounting remain unverified. The ID determines which access rules, accounting and upstream behavior apply.

| Responsibility | Local · llama | External · orca |
|---|---|---|
| Publish | Owner references an `LLMInferenceService`. | Owner references an `ExternalModel` with one or more `ExternalProvider` bindings. |
| Prepare | KServe reports the backend, pool and picker. AGC configures Praxis to call the picker when the service uses one. | Validate provider references, grants, credentials, trusted certificate authorities, weights, target model, request path and API format. |
| Routing on 3.6 | Envoy enforces MaaS policy with Kuadrant and calls the EPP. | On the Praxis external processing path, Envoy and its filters enforce access, select the provider and translate the request. Istio handles upstream transport. |
| Routing on 3.7 | The Praxis Policy Engine (PPE) checks access and limits. Praxis calls the picker and streams to the selected worker. | PPE checks access and limits. Praxis selects an eligible binding, translates the request, injects provider credentials and calls the provider over TLS. |
| Settle usage | Associate worker usage with the publication and subscription. | Translate streamed and final usage back to the client format. Charge the published ID once, even when the upstream model name differs. |
| Switch routes | ODH KServe detaches the matching Gateway parent. | AGC detaches its provider route from the delegated Gateway. Preserve other attachments and the credentials and configuration needed by in-flight requests. |

KServe participates only for local models. One incompatible provider blocks preflight for the cluster. Once the upgrade starts, [recover on Praxis](migration.md#recovery-on-praxis) and retain the dependencies of requests already in progress.

## What the owner declares

The existing MaaS publication API already accepts both local model kinds. The example assumes an existing provider and credential in `research`. The client continues to request `orca`.

### Existing provider binding

```yaml
apiVersion: inference.opendatahub.io/v1alpha1
kind: ExternalModel
metadata: {name: orca, namespace: research}
spec:
  modelName: orca
  gatewayRefs:
    - name: acme-gw
      namespace: openshift-ingress
  externalProviderRefs:
    - ref: {name: ocean}
      targetModel: orca-v2
      apiFormat: openai-chat
      path: /v1/chat/completions
      weight: 1
```

### Existing publication

```yaml
apiVersion: maas.opendatahub.io/v1alpha1
kind: MaaSModelRef
metadata: {name: orca, namespace: research}
spec:
  tenantRef: acme
  modelRef:
    kind: ExternalModel
    name: orca
```

AGC resolves the upstream and its credential. Keep credential data out of the publication and its status.

`ExternalModel.spec.gatewayRefs` names the Gateway. Check the effective listener and direct matches before adding the catch-all. After detachment, verify that Praxis selects the intended provider.

## What a shared route breaks

Today a per-model route connects attachment permission, readiness and policy. Removing the route breaks all three. The shared route only proves that requests can reach the proxy.

| Dependency today | Required behavior after migration |
|---|---|
| For an additional cross-namespace attachment, AGC waits for Gateway acceptance before copying credentials and publishing provider entries. | Preserve that authorization boundary. Independently validate the namespace’s right to attach, tenant claim, provider grants and current publication before resolving or projecting credentials. Define a trusted admission decision for standalone operation. A shared forwarding route cannot grant every model namespace access. |
| MaaS verifies a per-Gateway route and its parent. | Verify permission and routing separately for each attachment. Preserve other tenants’ routes to the same provider. |
| MaaS uses a model route to apply token limits. | Keep accounting for earlier calls available while PPE starts charging new ones. Associate both with the published ID and the correct subscription. |

### Attachment status

`ExternalModel.status.gateways[]` can identify a Gateway without an `httpRouteRef`. A missing reference alone says nothing about permission to attach or provider availability.

Leave the status contract open until a provider spike verifies how MaaS can distinguish an authorized attachment from a pending or revoked one. Test revoking one grant while another tenant keeps access to the same provider.

## Provider checks before delegation

Verify provider access separately from KServe backend health. Include a provider shared across tenants and a binding that crosses namespaces.

- **Credentials and trust.** Confirm the provider receives its configured credential and no caller credential. Test per-binding auth, rotation, egress, private CA and TLS identity. Existing CA paths refer to the Gateway environment. Praxis supports file sources in its own namespace at the reviewed revision. Verify authorized projection, refresh, withdrawal and cleanup for each dependent tenant.
- **Provider behavior.** Compare paths, target model, header handling, API conversion and streamed errors. Preserve zero-weight exclusions and positive weight ratios. Reject unsupported bindings. Avoid automatic replay of potentially billable requests.
- **Revocation and recovery.** Change only a provider Secret, CA or grant. Reconcile affected bindings and recheck each serving process. Verify that a revoked binding remains denied through [recovery on Praxis](migration.md#recovery-on-praxis).

No provider call was exercised by the [listener spike](cutover.md). The [external model proposal](https://github.com/opendatahub-io/architecture-decision-records/pull/191) gives the background. The cross-namespace replacement check and proxy support for each required provider remain open.

## Request path

The component that chooses the provider is the same in both setups, a Praxis filter. What changes is which component connects to the provider. Today that is Envoy, with Istio objects for the TLS. With Praxis as the proxy it is an upstream cluster of the proxy.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/external-request-path-dark.svg"><img src="figs/external-request-path.svg" alt="Request path of an external model today and with Praxis as the proxy"></picture>

Today a Praxis `ext_proc` server chooses the provider, and Envoy connects to it. With Praxis as the proxy the same filters run in-process, and the proxy connects to the provider. The right column follows the AGC draft and what Praxis offers today. It is not built.

### Envoy with external processing

- The user writes the `ExternalProvider`, the `ExternalModel` and the credential Secret, and publishes the model with a `MaaSModelRef`.
- MaaS writes the `AuthPolicy` and the `TokenRateLimitPolicy` on the route, and takes the status of the `MaaSModelRef` from the route.
- AGC writes the routing data, the credential projections, the HTTPRoute and the Istio objects.
- Kuadrant enforces authentication and token limits in the Gateway.
- Praxis runs as two `ext_proc` servers. One reads the model name, the other chooses the provider, translates and adds the credential.
- Envoy, configured by Istio, connects to the provider.

### Standalone Praxis

- The tenant Gateway forwards to the proxy of the tenant. It no longer carries the routing of a model.
- Praxis chooses the provider, adds the credential, translates and connects to the provider, all in one process. No `ext_proc` call is involved.
- The external model ADR must assign ownership of provider routes and upstream clusters.
- PPE must apply the subscription to the published model ID. Verify final usage after response translation.
- Keep the 3.6 transport resources until outstanding requests finish and their charges settle. Preserve other Gateway attachments.

## External models today

An external model is a model at a provider outside the cluster, such as OpenAI or Anthropic. How it is modelled and routed is read from `ai-gateway-controller` (AGC) at [`02aa443`](https://github.com/opendatahub-io/ai-gateway-controller/commit/02aa4430a07c484a76f5dbcb338ebd726fa48863) and in MaaS at [`e0afdbc`](https://github.com/opendatahub-io/models-as-a-service/commit/e0afdbc2fba21070ec56e67a340f221bc448e3be).

### Objects

- `ExternalProvider` and `ExternalModel` are in the group `inference.opendatahub.io/v1alpha1`. Their Go types are in AGC ([`groupversion_info.go:28`](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/api/inference/v1alpha1/groupversion_info.go#L28)).
- An `ExternalProvider` holds the provider type, its host name and a reference to the credential Secret ([`externalprovider_types.go:48-70`](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/api/inference/v1alpha1/externalprovider_types.go#L48-L70)). An `ExternalModel` holds the model name clients use and one or more provider references, each with a target model, an API format and a weight ([`externalmodel_types.go:48-127`](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/api/inference/v1alpha1/externalmodel_types.go#L48-L127)).
- A user publishes an external model with a `MaaSModelRef` whose `modelRef.kind` is `ExternalModel` ([`maasmodelref_types.go:77-90`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-controller/api/maas/v1alpha1/maasmodelref_types.go#L77-L90)).
- MaaS does not create the route of an external model. It takes the route name from the status of the `ExternalModel` and checks that the route exists and is accepted by the Gateway ([`providers_external.go:63-66`](https://github.com/opendatahub-io/models-as-a-service/blob/e0afdbc2fba21070ec56e67a340f221bc448e3be/maas-controller/pkg/controller/maas/providers_external.go#L63-L66)).
- AGC writes the rest. It reconciles both kinds ["into the tenant-local ExtProc overlay, credential projections, and Envoy-owned provider transport"](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/DESIGN.md?plain=1#L21-L23).

### Request path

| Step | Where | What happens |
|---|---|---|
| 1 | Gateway, before Kuadrant | A Praxis `ext_proc` server reads the model name from the request body into the header `X-Gateway-Model-Name` ([`configmap.yaml:30-45`](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/config/manifests/praxis-extproc/base/config/configmap.yaml#L30-L45)). |
| 2 | Gateway, Kuadrant | Authorino and Limitador enforce the `AuthPolicy` and the `TokenRateLimitPolicy` that MaaS wrote on the HTTPRoute of the model. |
| 3 | Gateway, after Kuadrant | A second Praxis `ext_proc` server, one Deployment per tenant, runs `intelligent_route`, the translation filters when translation is enabled, and `credential_inject` ([`extproc.go:562-602`](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/pkg/tenant/extproc.go#L562-L602)). The provider is chosen from the `routing-overlay` ConfigMap that AGC publishes. The credential is read from a Secret that the kubelet projects into the pod ([`extproc.go:280-282`](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/pkg/tenant/extproc.go#L280-L282)). |
| 4 | Gateway, Envoy | The filter sets the header `X-AI-Routing-Candidate`, and Envoy selects the route again. A rule of the HTTPRoute `external-model-<model>` matches the header and points at an `ExternalName` Service for the provider ([`reconciler.go:2956-2966`](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/pkg/controller/reconciler.go#L2956-L2966), [`:2996-2999`](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/pkg/controller/reconciler.go#L2996-L2999)). |
| 5 | Gateway, Envoy | Envoy opens the TLS connection to the provider. A `ServiceEntry` makes the host reachable, and a `DestinationRule` sets the TLS mode, the SNI and an optional CA ([`reconciler.go:2813-2856`](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/pkg/controller/reconciler.go#L2813-L2856)). |

- The provider is chosen at random or by weight. There is no failover: the controller ["does not add controller/ExtProc rollout coordination, health-aware selection, or retries"](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/DESIGN.md?plain=1#L61-L63), and the filter ["does not probe upstream health or retry another candidate when a selected upstream fails"](https://github.com/praxis-proxy/ai/blob/a59c9270258a68c68f45419ef02d3f5a0a195fdd/docs/filters/intelligent_route.md?plain=1#L224-L225).
- Praxis never connects to the provider in this setup. It selects the provider, and Envoy forwards the request.

## Dependencies on Gateway API and Istio

In the 3.6 path, Envoy connects to the selected provider. With standalone Praxis, a provider needs an upstream cluster in the proxy. The following resources may still serve other Gateway attachments.

| Object | Why it exists | Written by |
|---|---|---|
| HTTPRoute `external-model-<model>` | It carries the choice of the provider back to Envoy through a header match, and it is the target of the MaaS policies. | AGC |
| `ExternalName` Service | It gives the HTTPRoute a backend for the provider. | AGC |
| `ServiceEntry` | It lets Envoy resolve and reach the host of the provider. | AGC |
| `DestinationRule` | It originates TLS to the provider, with SNI and an optional CA. | AGC |
| Two `EnvoyFilter` objects | They insert the two `ext_proc` filters around the Kuadrant filter and enable them per route ([`external-model-envoy-filter.yaml:3-66`](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/config/manifests/external-model/overlays/odh/external-model-envoy-filter.yaml#L3-L66)). | AGC |
| `AuthPolicy` and `TokenRateLimitPolicy` | They attach to the HTTPRoute of the model. | MaaS |

## What AGC plans

AGC describes two modes for Praxis ([`praxis-dataplane-evolution.md:15-22`](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/docs/praxis-dataplane-evolution.md?plain=1#L15-L22)). In gateway mode, which is the setup above, Praxis is an `ext_proc` side-call and Envoy opens the upstream connection. In standard mode Praxis is the tenant-facing gateway, the AI filters run in-process, and Praxis opens the connection.

- Standard mode is a draft. The document calls it ["Direction of travel from the research spike, not a committed product design"](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/docs/praxis-dataplane-evolution.md?plain=1#L133-L134), and says that authentication, quota and token accounting remain open.
- In that draft Praxis ["opens the connection to the generated KServe Service (or ExternalModel provider) without Envoy or Istio on the inference path"](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/docs/praxis-dataplane-evolution.md?plain=1#L136-L140).
- AGC is named as the component that would ["Compile Gateway / KServe / ExternalModel intent into Praxis runtime config"](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/docs/praxis-dataplane-evolution.md?plain=1#L202).
- No code for standard mode was found in AGC or in MaaS.

## Provider capabilities at the reviewed revisions

These findings describe the linked upstream revisions. Qualify the deployed builds for each tenant’s provider configuration, including failover and egress through an HTTP proxy where required.

| Capability | State | Detail |
|---|---|---|
| Connect to a provider by host name over TLS, with SNI and a CA | Available | An upstream cluster has a CA, a client certificate, an SNI and a verify setting ([`cluster.rs:49-63`](https://github.com/praxis-proxy/praxis/blob/2212314b12a4536774f41ed4e1aec1619d403459/crates/tls/src/config/cluster.rs#L49-L63)). The CA is taken per cluster, globally or from the system trust store ([`tls.md:222-232`](https://github.com/praxis-proxy/praxis/blob/2212314b12a4536774f41ed4e1aec1619d403459/docs/operating/tls.md?plain=1#L222-L232)). |
| Inject the provider credential | Available | `credential_inject` takes the token from a file, an environment variable or an inline value, as a bearer token or an API key. A file is read again after a Secret rotation ([`credential_inject.md:20-25`](https://github.com/praxis-proxy/ai/blob/a59c9270258a68c68f45419ef02d3f5a0a195fdd/docs/filters/credential_inject.md?plain=1#L20-L25)). At a later revision the filter is deprecated in favour of the `policy` filter ([`credential_inject.md:10`](https://github.com/praxis-proxy/ai/blob/790595734d97e865ff4a36199573a5a0f09bc730/docs/filters/providers/credential_inject.md?plain=1#L10)). |
| Translate API formats | Available for some pairs | AGC already uses the filters that translate Chat Completions to the Anthropic API ([`extproc.go:579-586`](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/pkg/tenant/extproc.go#L579-L586)). |
| Choose between providers by weight | Available in one filter | `intelligent_route` supports `weightedRandom` with an overlay ([`intelligent_route.md:201-204`](https://github.com/praxis-proxy/ai/blob/a59c9270258a68c68f45419ef02d3f5a0a195fdd/docs/filters/intelligent_route.md?plain=1#L201-L204)). `model_to_provider` maps a model to one upstream and has no weight ([`model_to_provider.md:26-31`](https://github.com/praxis-proxy/ai/blob/a59c9270258a68c68f45419ef02d3f5a0a195fdd/docs/filters/model_to_provider.md?plain=1#L26-L31)). |
| Fail over to another provider | Missing | `intelligent_route` does not retry another candidate. An experimental `iterative_request_router` for provider failover exists and is off by default ([`build-features.md:166`](https://github.com/praxis-proxy/praxis/blob/2212314b12a4536774f41ed4e1aec1619d403459/docs/operating/build-features.md?plain=1#L166)). |
| Count tokens from provider responses | Usage extraction available | `token_count` can read streaming and non-streaming usage for five providers ([`token_count.md:10`](https://github.com/praxis-proxy/ai/blob/a59c9270258a68c68f45419ef02d3f5a0a195fdd/docs/filters/token_count.md?plain=1#L10)). Verify [PPE enforcement](policy-parity.md#policy-ownership) and one final debit per billable request separately. |
| Reach the provider through an HTTP CONNECT proxy | Missing | We found no setting for an upstream proxy. The `forward-proxy` feature is for clients that use Praxis as their proxy ([`build-features.md:169`](https://github.com/praxis-proxy/praxis/blob/8e91faaa05ca53721eac3a723977bb53d6f09e82/docs/operating/build-features.md?plain=1#L169)). It is requested in [`praxis#1589`](https://github.com/praxis-proxy/praxis/issues/1589). |

- `intelligent_route` selects a cluster and does not define it ([`intelligent_route.md:38-40`](https://github.com/praxis-proxy/ai/blob/a59c9270258a68c68f45419ef02d3f5a0a195fdd/docs/filters/intelligent_route.md?plain=1#L38-L40)). Every provider needs an upstream cluster in the proxy configuration, and a reload of the overlay cannot add one ([`:626-628`](https://github.com/praxis-proxy/ai/blob/a59c9270258a68c68f45419ef02d3f5a0a195fdd/docs/filters/intelligent_route.md?plain=1#L626-L628)).

## Egress and the cluster-wide proxy

On 3.6 the Gateway Envoy connects to the provider. With standalone Praxis the tenant proxy does, from another Pod, so every egress rule written for the Gateway has to be stated again for the proxy. We read Praxis at `103c194`, the gateway-controller at `500718e` and AGC at `59c8aa0`. Nothing was run.

### What Praxis and the `Proxy` API allow

- The connect address, the TLS server name and the HTTP authority are three separate cluster settings ([`cluster.rs:269-284`](https://github.com/praxis-proxy/praxis/blob/103c194acf1a2c7788d544b71f42167c7d67fb1e/crates/core/src/config/cluster.rs#L269-L284)), so a cluster can connect to one host and present another.
- Praxis has no client for an upstream HTTP CONNECT proxy. The upstream peer is built from an address, TLS and an SNI ([`pingora.rs:48-70`](https://github.com/praxis-proxy/praxis/blob/103c194acf1a2c7788d544b71f42167c7d67fb1e/crates/core/src/egress/pingora.rs#L48-L70)), and a search found no reader of `HTTPS_PROXY`, `HTTP_PROXY` or `NO_PROXY`. [`praxis#1589`](https://github.com/praxis-proxy/praxis/issues/1589) was open and not triaged on 2026-12-18.
- The typed cluster of the `Proxy` API has `sni` and `verify` only ([`proxy_types.go:329-339`](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/api/praxis/v1alpha1/proxy_types.go#L329-L339)), and no files are projected for clusters ([`proxy_config.go:623-656`](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/pkg/controller/praxis/proxy_config.go#L623-L656)). A provider with a private CA, and any provider behind a proxy that inspects TLS, needs its CA on a cluster inside an inline `load_balancer` filter ([`file-dependencies.md:423-491`](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/docs/guides/file-dependencies.md?plain=1#L423-L491)) or a change of the API.
- A name that resolves to a private address is refused unless the cluster lists it as trusted ([`security-hardening.md:60-84`](https://github.com/praxis-proxy/praxis/blob/103c194acf1a2c7788d544b71f42167c7d67fb1e/docs/operating/security-hardening.md?plain=1#L60-L84)). [`ai-gateway-controller#44`](https://github.com/opendatahub-io/ai-gateway-controller/issues/44) tracks this for providers inside the cluster.
- The `Proxy` API has no field for an environment variable, a Pod template or a sidecar ([`proxy_types.go:26-101`](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/api/praxis/v1alpha1/proxy_types.go#L26-L101)).
- The policy engine fetches signing keys and tokens through the same connector, so calls to an identity provider from the proxy Pod have the same limits. This comes from the same review and was not read again.

### What OpenShift provides

- The cluster-wide proxy applies to system components and not to user workloads ([`enable-cluster-wide-proxy.adoc:66`](https://github.com/openshift/openshift-docs/blob/6ad5b64042a699e1f2112d30c303187c8b8fc4bc/networking/configuring_network_settings/enable-cluster-wide-proxy.adoc?plain=1#L66)).
- Operators installed by OLM receive the three proxy variables and have to pass them to their operands themselves ([`olm-overriding-proxy-settings.adoc:10-22`](https://github.com/openshift/openshift-docs/blob/6ad5b64042a699e1f2112d30c303187c8b8fc4bc/modules/olm-overriding-proxy-settings.adoc?plain=1#L10-L22)).
- The merged CA bundle is injected into a ConfigMap that carries a label, and the workload has to mount it ([`certificate-injection-using-operators.adoc:16-58`](https://github.com/openshift/openshift-docs/blob/6ad5b64042a699e1f2112d30c303187c8b8fc4bc/modules/certificate-injection-using-operators.adoc?plain=1#L16-L58)).

### What 3.6 does

AGC writes a `ServiceEntry` with DNS resolution ([`reconciler.go:2893-2903`](https://github.com/opendatahub-io/ai-gateway-controller/blob/59c8aa03ab306f0bd3882700669d3d02fbb2dff4/pkg/controller/reconciler.go#L2893-L2903)) and a `DestinationRule` with TLS ([`reconciler.go:2917-2950`](https://github.com/opendatahub-io/ai-gateway-controller/blob/59c8aa03ab306f0bd3882700669d3d02fbb2dff4/pkg/controller/reconciler.go#L2917-L2950)), and Envoy connects to the provider directly. AGC does not read the cluster proxy configuration. We infer that a cluster which reaches providers only through the cluster-wide proxy has no external model path from AGC alone on 3.6 either. Where it works today, it depends on configuration outside AGC that applies to the Gateway Envoy.

### Options for a cluster with a proxy

No decision selects one of these four.

| Option | Exists | Missing | Owner |
|---|---|---|---|
| A CONNECT client in Praxis | The request in `praxis#1589`. | A proxy setting on the cluster, matching of `noProxy`, a field in the `Proxy` API and a reader of the cluster proxy configuration in AGC. | Praxis, gateway-controller and AGC |
| A shared SNI tunnel that Praxis uses as an ordinary upstream | The three cluster settings. It is the only option that today's fields can express. TLS stays end to end between Praxis and the provider. | An owner and code for the tunnel, its list of allowed provider hosts, `NetworkPolicy` rules, and the corporate CA when the proxy inspects TLS. It has not been run with Praxis as the client. | AGC |
| Provider egress stays on Istio | The 3.6 objects. | It adds no proxy support by itself. The `Proxy` API cannot add a sidecar, and keeping `ext_proc` contradicts the [migration decision](migration-adr.md#decision). | AGC |
| A preflight check blocks the upgrade | Readable inputs: the status of `proxies.config.openshift.io/cluster` and the `ExternalProvider` endpoints. | The check and its owner. It holds the whole cluster on 3.6, and a transparent proxy is not visible in those inputs. | The platform operator and AGC |

## Gaps for tenants with external models

These block the move of a tenant that publishes an external model, most severe first. They were read at the same revisions.

| Gap | Detail |
|---|---|
| No controller writes provider configuration into a `Proxy` | AGC writes no `Proxy` on its main branch, and the draft [`ai-gateway-controller#312`](https://github.com/opendatahub-io/ai-gateway-controller/pull/312) writes one with a static response only. |
| MaaS readiness and policy attachment read the per-model route | A model reports not ready while it has no route ([`providers_external.go:459-475`](https://github.com/opendatahub-io/models-as-a-service/blob/129dd820801f130fa8ee22656f2e2c634d232b6a/maas-controller/pkg/controller/maas/providers_external.go#L459-L475)). Deleting the route before `maas-controller` reads another status would turn every external model not ready (inferred). |
| No path through a cluster-wide proxy | See [the options above](#egress-and-the-cluster-wide-proxy). The same applies to identity provider calls from the proxy Pod. |
| A private CA cannot be set on a typed cluster | The existing `ExternalProvider` inputs point at the Gateway namespace or the Gateway file system, which the proxy Pod does not have. |
| The provider `ServiceEntry`, `DestinationRule` and ExternalName `Service` have no decided end | The mesh provides the list of allowed hosts today. A `NetworkPolicy` cannot match host names, so nothing replaces it yet. |
| The credential path has no single owner | `credential_inject` is deprecated in favour of the `policy` filter ([`credential_inject.md:10`](https://github.com/praxis-proxy/ai/blob/790595734d97e865ff4a36199573a5a0f09bc730/docs/filters/providers/credential_inject.md?plain=1#L10)). `maas-controller` writes the `Policy` and AGC the credential copies. `sigv4` and `oauth2` are valid credential types today ([`common_types.go:20-34`](https://github.com/opendatahub-io/ai-gateway-controller/blob/59c8aa03ab306f0bd3882700669d3d02fbb2dff4/api/inference/v1alpha1/common_types.go#L20-L34)). |
| Weights need a mounted overlay file, and failover is missing | `intelligent_route` does not retry another candidate ([`intelligent_route.md:224-225`](https://github.com/praxis-proxy/ai/blob/790595734d97e865ff4a36199573a5a0f09bc730/docs/filters/routing/intelligent_route.md?plain=1#L224-L225)). |
| Settings that exist only on the route | The 300-second request timeout and the admission by the listener's `allowedRoutes` ([`reconciler.go:3004-3095`](https://github.com/opendatahub-io/ai-gateway-controller/blob/59c8aa03ab306f0bd3882700669d3d02fbb2dff4/pkg/controller/reconciler.go#L3004-L3095)) need an equivalent before the route is deleted. |
| Egress rules written for the Gateway Pods | An egress firewall rule or an egress IP that admits the Gateway Pods has to admit the proxy Pods as well. |

## What the Praxis design says

The control-plane design in `gateway-controller` covers external providers with the same two objects it uses for models in the cluster. Neither is implemented ([`#40`](https://github.com/praxis-proxy/gateway-controller/issues/40), [`#42`](https://github.com/praxis-proxy/gateway-controller/issues/42)).

- A `ModelProvider` can name an external upstream URL in place of a Service, with a credential Secret and the header to present it in ([`api-v1alpha1.md:281-294`](https://github.com/praxis-proxy/gateway-controller/blob/f6a12554d9294130010ed16abea775657914bb6f/docs/design/api-v1alpha1.md?plain=1#L281-L294)).
- The design maps `ExternalProvider` and `ExternalModel` to `ModelProvider` and `Model` as ["Near 1:1"](https://github.com/praxis-proxy/gateway-controller/blob/f6a12554d9294130010ed16abea775657914bb6f/docs/design/api.md?plain=1#L550), and calls it a candidate for MaaS to delegate. It lists the question as open ([`api.md:621`](https://github.com/praxis-proxy/gateway-controller/blob/f6a12554d9294130010ed16abea775657914bb6f/docs/design/api.md?plain=1#L621)).
- Weighting and failover between providers are out of scope of the first API version ([`api-v1alpha1.md:386-387`](https://github.com/praxis-proxy/gateway-controller/blob/f6a12554d9294130010ed16abea775657914bb6f/docs/design/api-v1alpha1.md?plain=1#L386-L387)).

## One option for provider routing

In this example AGC resolves providers and writes their routes alongside KServe routes in the tenant `Proxy`. This keeps one writer for the ordered filter chain. The [external model ADR](https://github.com/opendatahub-io/architecture-decision-records/pull/191) will determine which controller owns provider configuration.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/external-control-plane-dark.svg"><img src="figs/external-control-plane.svg" alt="Custom resources of an external model with ai-gateway-controller as the writer of the Proxy"></picture>

This option assigns provider routing, attachment status and credential projection to AGC. MaaS writes the `Policy`. The [diagram key](alternatives.md) explains the symbols.

### Responsibilities in this example

- The user writes the `ExternalProvider`, the `ExternalModel`, the credential Secret and the `MaaSModelRef`, as today.
- AGC resolves the providers of an `ExternalModel` into its status: the host, the port, the TLS settings, the credential reference and the weight. It computes this today in a resolver that has no access to the cluster ([`resolver.go:1-2`](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/pkg/resolver/resolver.go#L1-L2)). It also copies the credential Secret into the tenant namespace, as it does today ([`attachment.go:72`](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/pkg/controller/attachment.go#L72)).
- AGC writes the routing and one upstream cluster per provider into the `Proxy` of the tenant, next to the entries for KServe models.
- MaaS writes the `Policy` of the tenant from the subscriptions and the auth policies.
- `gateway-controller` renders and deploys the proxy, and the proxy connects to the provider.

### Why consider AGC

- **One writer per `Proxy`.** The filters of a chain are ordered, so two controllers that compose one chain depend on the output of each other.
- **The same writer as for KServe models.** The decision for KServe models names AGC as the writer of the `Proxy`.
- **The provider logic stays in AGC.** Weights, references to providers in other namespaces, credential copies and the API format per provider are implemented there, so the entries of an external model need no contract with another controller.

### What it does not solve

- Weights need the overlay file in the proxy, because inline candidates of `intelligent_route` cannot carry weights ([`intelligent_route.md:201-204`](https://github.com/praxis-proxy/ai/blob/a59c9270258a68c68f45419ef02d3f5a0a195fdd/docs/filters/intelligent_route.md?plain=1#L201-L204)). At the revision read for this section a `Proxy` had no field for a mounted file. At `500718e` an inline filter and a `Policy` can mount a Secret or a ConfigMap as a file ([`filterchain_types.go:55-74`](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/api/praxis/v1alpha1/filterchain_types.go#L55-L74)).
- At the earlier API revision, a `Proxy` exposed Secret keys as environment variables only. A running container needs a restart to read an updated Secret through an environment variable.
- The alternative that is also consistent is `maas-controller` as the single writer of the `Proxy`, with AGC publishing the resolved providers in the status of the `ExternalModel`. An earlier revision of the draft decision for external models described it ([`architecture-decision-records#191`](https://github.com/opendatahub-io/architecture-decision-records/pull/191)). It needs a status contract for every external model and moves the order of the filter chain away from the controller that owns the filters.
- Later both kinds can move to `ModelProvider` and `Model`, rendered by `gateway-controller`.

## Open points

The external model ADR covers controller responsibilities. The provider spike must verify attachment, credentials and request handling for each supported configuration.

- **Provider configuration.** The draft decision for external models, at `7ca0276`, has AGC write the routing entries and the provider clusters into the tenant `Proxy` ([`PR 191:122`](https://github.com/jland-redhat/architecture-decision-records/blob/7ca0276f78dde9d1407b782b956c08a743a75792/architecture-decision-records/ai-gateway/external-model-praxis-routing-adr-11-23.md?plain=1#L122)). It still moves tenants one at a time, which differs from the cluster-wide upgrade, and it keeps the provider `ServiceEntry`.
- **Attachment status.** Verify how MaaS can establish `MaaSModelRef` availability and target the correct policy after the per-model route disappears.
- **How the credential reaches the proxy.** Today the kubelet projects the Secret as a file into the `ext_proc` pod. The earlier `Proxy` revision documented here exposed Secret keys as environment variables only ([`proxy_types.go:41-43`](https://github.com/praxis-proxy/gateway-controller/blob/f6a12554d9294130010ed16abea775657914bb6f/api/proxy/v1alpha1/proxy_types.go#L41-L43)).
- **How a private CA is trusted.** An `ExternalProvider` defines it in Istio terms, as a Secret in the Gateway namespace or a file mounted in the Gateway ([`externalprovider_types.go:65-69`](https://github.com/opendatahub-io/ai-gateway-controller/blob/02aa4430a07c484a76f5dbcb338ebd726fa48863/api/inference/v1alpha1/externalprovider_types.go#L65-L69)). Praxis needs the CA as a file in its own pod.
- **Weights and failover.** Weights between providers work today. The Praxis design leaves them out of the first API version, and failover exists in neither.
- **How a new provider is added.** It needs a new upstream cluster, so it is a change of the proxy configuration and not only of the routing data.
- **Provider usage.** Verify final token counts for streams and translated responses. Include a [late 3.6 debit](migration.md#token-limits-during-a-tenant-switch) after Praxis accepts its first request. Charge each request once against the published ID.
- **Egress through an HTTP proxy.** Praxis has no upstream proxy setting, which matters for clusters that reach providers only through a proxy. [Egress and the cluster-wide proxy](#egress-and-the-cluster-wide-proxy) lists the four options and what each one lacks.

## Not verified

The findings are based on reading code and design documents. The following was not verified.

- Nothing was run on a cluster.
- The SNI tunnel with Praxis as the client, and Praxis behind a proxy that inspects TLS.
- Whether a change of a cluster in a `Proxy` is applied by a configuration reload or by a rollout of the Pods.
- The two Praxis repositories were read at [`a59c927`](https://github.com/praxis-proxy/ai/commit/a59c9270258a68c68f45419ef02d3f5a0a195fdd) and [`2212314`](https://github.com/praxis-proxy/praxis/commit/2212314b12a4536774f41ed4e1aec1619d403459). Both have moved since, so a capability listed as missing may have been added.
- That users write the `ExternalProvider` and the `ExternalModel` is inferred. No controller that creates them was found, apart from a migration of the older kind.
- How Kuadrant reads the token usage from the response of a provider.
- That no upstream proxy setting exists in Praxis is the result of a search, not a statement of the project.
