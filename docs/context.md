# Routing and policy for MaaS models

Analysis, MaaS inference.

Two requests can use the same URL and API key but name different models in the body. MaaS must check access, select the backend and charge the right subscription for each request.

| Topic | Summary | Detail |
|---|---|---|
| Request path | [Data plane modes](modes.md) | Compare how Envoy and Praxis select a model, enforce policy and reach a worker. |
| Ownership | [Component map](components.md) | Trace the controllers, processes and [resources](resources.md) involved in publishing and serving a model. |
| Dependencies | [Architecture assessment](assessment.md) | Identify where controllers rely on shared names, labels and filter order, and which changes would reduce that coupling. |

## Why standalone Praxis

The [Gateway API Inference Extension (GIE)](https://gateway-api-inference-extension.sigs.k8s.io/) already supports model-aware routing. RHOAI 3.6 can already use [Praxis as an external processor](https://github.com/opendatahub-io/praxis-extproc). Standalone Praxis would bring payload processing, policy enforcement and backend selection into one process.

| Task | RHOAI 3.6 · Envoy + ExtProc | Proposed · Praxis behind Envoy |
|---|---|---|
| Publish a model | KServe creates a model HTTPRoute. MaaS attaches the token limit to that route. | The AI Gateway Controller updates the tenant `Proxy` using [KServe status](decision.md). MaaS updates the `Policy`. The forwarding route stays the same. |
| Process a request | Envoy calls an external processor to extract the model ID, runs Kuadrant checks and calls a second processor to prepare the request. | Praxis reads the model ID, runs the [Praxis Policy Engine](https://github.com/praxis-proxy/praxis/blob/main/docs/filters/http/security/policy.md) in process and prepares the upstream request. |
| Select a worker | For an InferencePool, Envoy calls the endpoint picker and connects to the selected worker. | Praxis calls the same picker over [`ext_proc`](https://llm-d.ai/docs/architecture/router/proxy). A model without a picker still uses its Service. |

**Operational benefit.** The [3.6 stack](https://github.com/opendatahub-io/ai-gateway-controller/blob/main/docs/praxis-dataplane-evolution.md#praxis-for-36-gateway-mode) depends on filter order. In the [streaming tests](cutover.md#direct-streams-and-filter-order), some HTTP responses remained open with the picker before Kuadrant. The shipped order worked. Praxis would let operators change model processing without patching the customer’s Envoy filter chain.

**Network cost.** Keeping Envoy as the only proxy avoids an extra forwarding hop. The proposal removes two external payload processing stages but adds an HTTP hop from Envoy to Praxis. The picker, MaaS lookups and shared quota storage can still require network calls.

**Deployment cost.** Each tenant gains a proxy to scale and monitor. The [3.7 proposal](migration-adr.md#problem) assumes standalone Praxis for inference and the public API. RHOAI 3.7 excludes Praxis as an Envoy external processor. RHCL continues to protect `/maas-portal`. [Measure the net effect](acceptance.md#comparing-the-two-paths) on the deployed stack.

[Red Hat’s longer-term direction](https://www.redhat.com/en/blog/ai-gateway-36-laying-foundation-ai-native-gateway-capabilities) describes Praxis serving as the ingress itself. The [migration proposal](migration-adr.md) keeps the existing Istio Gateway so customers can retain their listener and client URL.

## Praxis in the request path

The [Praxis Gateway Controller](https://github.com/praxis-proxy/gateway-controller) configures a standalone proxy behind the existing ingress. The tenant Gateway forwards requests to Praxis, which [selects the backend](https://github.com/praxis-proxy/gateway-controller/blob/f6a12554d9294130010ed16abea775657914bb6f/docs/design/api.md?plain=1#L311) using the `model` field in the request body.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/request-path-dark.svg"><img src="figs/request-path.svg" alt="Request path today and with Praxis"></picture>

Today the per-model routing decision is an HTTPRoute on the Gateway. KServe writes it and Istio answers with status. With Praxis it is proxy configuration keyed on the model name, and the ingress only forwards. The EPP and the pods are the same in both columns.

### Today: who does what, and why

- KServe writes the HTTPRoute, the `InferencePool`, the EPP and the Service. The route exposes the service, and KServe derives `Ready` and the URL from the route status.
- MaaS writes the `AuthPolicy` on the Gateway and a token rate limit policy on each model's HTTPRoute. Kuadrant enforces by attaching to Gateway API objects, so a per-model limit needs a per-model route.
- Istio implements the Gateway. It adds the `ext_proc` filter for rules that target a pool, and it writes the route and pool status.
- On MaaS tenant gateways `praxis-extproc` runs as an `ext_proc` server around Kuadrant. It reads the model name from the request body, among other payload processing.

### With Praxis: who does what, and why

- The platform ingress only forwards. The proxy is not tied to any Gateway API implementation.
- For each tenant, the AI Gateway Controller (AGC) writes the `Proxy` and the MaaS controller writes the `Policy`. The `Policy` is a separate object so MaaS can delegate edit access without exposing the `Proxy`.
- `gateway-controller` renders the Praxis config from the `Proxy` and the `Policy`. In the Praxis design a `ModelProvider` per model also feeds the routing, and its API is still open. The rendered config has exactly one owner.
- KServe still creates the EPP, the pool, the Service and the pods. Scheduling stays with the EPP.
- Nothing writes status back to the `LLMInferenceService`. KServe readiness reads route and pool status today, so that has to change.

## Shortcomings in today's integration

At the revisions reviewed on 19 November 2026, MaaS inferred the tenant from the HTTPRoute and attached model policies to it. The [approved integration](decision.md) uses `MaaSModelRef` for publication and KServe status for backend discovery. The tables below record the gaps identified in that review.

### Between MaaS and KServe

| Shortcoming | What it causes | Fix |
|---|---|---|
| MaaS reads KServe's HTTPRoute. There is no single contract on the `LLMInferenceService` status. | MaaS finds the route by label, checks its parent Gateway and takes the hostname from it. 42 places in the MaaS code depend on an HTTPRoute or a Gateway. Without the route a `MaaSModelRef` becomes `Pending` although the service is `Ready`. | MaaS reads the backend, the port, the model names and `Ready` from the service status, and nothing else. |
| KServe only publishes that status when a route exists. | Without a route `status.router` is empty, the address has no port and no model names, and a service with a scheduler never becomes `Ready`. | KServe publishes the same status with or without a route. |
| A MaaS policy is owned by a KServe object. | The per-model rate limit policy targets the HTTPRoute and has it as owner. Deleting the route deletes the limit. | MaaS generates [per-model limits](policy-parity.md#token-accounting) in the tenant’s Praxis `Policy`. Removing a route leaves the configured limit intact. Carrying over usage requires separate verification. |
| Tenant identity is bound to a Gateway. | An `AITenant` fails without a Gateway, and a model's tenant is looked up from its route's parent Gateway. The proposal allows an ingress with no Gateway API. | Keep the Gateway as the tenant's entry point, resolve the tenant from the service's `gateway.refs`, and point an `AITenant` at a `Proxy`. An ingress without Gateway API would need `spec.tenantRef`. |
| The model ID is only published on gateway addresses. | The ID clients send is a contract. MaaS takes it from `status.addresses[].models`, which KServe fills from gateway URLs only. Without a route MaaS rebuilds it from the spec, and AFAICT that misses a name set through a `baseRef` and LoRA adapter names. | KServe publishes served model names without a route. MaaS uses them as the routing key. |
| Which requests go through the EPP is only defined in the HTTPRoute. | KServe's route preset sends seven inference endpoints to the `InferencePool`, which means through the EPP, and every other path, such as `/v1/models`, directly to the workload Service. The service status names the pool, the EPP and the Service, and not which request paths belong to which. The preset is configuration and a service can carry its own route spec, so the list cannot be copied into MaaS. | KServe publishes in status which request paths go through the EPP and which go to the Service directly. MaaS writes the routing from it. |
| Canary weights only exist on a route. | `group` and `weight` are fields of `spec.router.route`, and their status needs a route. `MaaSModelRef` has no weight. A service without a route cannot take part in a canary. | `group` and `weight` stay in `spec.router.route`. KServe publishes them in status when the HTTPRoute is not created, and MaaS reads them from there. |

### In Praxis

The following gaps were recorded at the pinned revisions. The [subsequent rehearsal](cutover.md#controller-rehearsal) exercised a controller-deployed proxy and policy. See the [remaining prerequisites](migration.md#prerequisites) for production migration.

| Shortcoming | What it causes | Fix |
|---|---|---|
| The EPP client does not cover the endpoint picker protocol. | It rejects the EPP's list of fallback endpoints ([`praxis#1588`](https://github.com/praxis-proxy/praxis/issues/1588)), never reports which pod served the request and does not send response bodies to the EPP ([`ai#2111`](https://github.com/praxis-proxy/ai/issues/2111)). AFAICT it has no TLS. It is off in published builds ([`ai#2112`](https://github.com/praxis-proxy/ai/issues/2112)). The issues were opened on 2026-11-23 and have no milestone. | Follow the issues, and test against the real EPP with KServe's presets. |
| PPE features depend on the proxy build. | Library support for authentication and shared counters does not establish which features a deployed proxy enables. | Verify [policy parity](policy-parity.md), including streaming, reloads and FIPS, on the release image. |
| Policy publication and enforcement can diverge. | The Praxis Gateway Controller [mounts referenced policy documents](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/pkg/controller/praxis/proxy_config.go#L381-L396). A policy edit can update the mounted configuration without replacing Pods. [`Programmed=True`](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/docs/status-reference.md#policy-status) confirms publication. | Before moving traffic, require [current reports](migration-adr.md#praxis-readiness-for-automatic-cutover) from every serving process that it has loaded the intended routes and policy. |

## Gateway API support in Praxis

Praxis has no Gateway API implementation that could reliably serve the HTTPRoute KServe already generates. The only Gateway API code is in the Rust [`operator`](https://github.com/praxis-proxy/operator), and new work happens in `gateway-controller`, which renders the Praxis config and deploys the proxy ([`#82`](https://github.com/praxis-proxy/gateway-controller/pull/82)). The design also rules out a separate Gateway API controller next to it, because the Gateway API implementation "must therefore be the same controller that implements the Praxis Core API" ([`api.md`, section 12](https://github.com/praxis-proxy/gateway-controller/blob/f6a12554d9294130010ed16abea775657914bb6f/docs/design/api.md#12-stance-on-gateway-api)). `gateway-controller` has no Gateway API code. An epic that makes it a Gateway API implementation with `InferencePool` backends was opened on 2026-11-26 and has no milestone ([`#97`](https://github.com/praxis-proxy/gateway-controller/issues/97), with a spike for a KServe model in [`#99`](https://github.com/praxis-proxy/gateway-controller/issues/99)).

The operator also cannot serve the HTTPRoute that KServe generates. It passes Gateway API HTTP conformance, core and extended, but thirteen of the sixteen rules in [KServe's route preset](https://github.com/kserve/kserve/blob/cdbe9860583e36f29d46a58179d86299e8faa41d/config/llmisvcconfig/config-llm-router-route.yaml) point at an `InferencePool`, and the operator accepts `core/Service` only ([`src/gateway_api/route_status.rs:142-148`](https://github.com/praxis-proxy/operator/blob/1a9f9d57cd6bf5362291bcf9e1655770747224a3/src/gateway_api/route_status.rs#L142-L148) at [`1a9f9d5`](https://github.com/praxis-proxy/operator/commit/1a9f9d57cd6bf5362291bcf9e1655770747224a3)).

| KServe's route preset uses | Praxis operator (being replaced) | AI Gateway API (design) |
|---|---|---|
| Path and header matches | Yes, prefix and exact | No surface, routes on body `model` |
| Prefix rewrite, 14 of 16 rules | Yes | None |
| Weighted backendRefs | Yes | On `Model.providers[]`, out of v1alpha1 scope |
| Request timeout, 4 rules at 600s | Partial | None |
| `InferencePool` backendRef, 13 of 16 rules | No: `InvalidKind`, generated 500 | Not in the design, only in [PR #26](https://github.com/praxis-proxy/gateway-controller/pull/26) |
| `Service` backendRef, 3 rules | Yes, plaintext upstream only | `backend.serviceRef` |
| Pool parent status for readiness | No | No |
| TLS to pods and to the EPP | Core supports upstream TLS, operator does not emit it | Unspecified |

- The operator has no tags, no releases and no users in the demos. A maintainer wrote on 2026-11-13 that they are "considering archiving" it once `gateway-controller` covers conformance.
- No HTTPRoute support is being built for Praxis today. The AI Gateway API has no Gateway API dependency by design. Gateway API support is only mentioned as something for later ("When we implement GWAPI for praxis", [`policy#104`](https://github.com/praxis-proxy/policy/issues/104#issuecomment-6942155676), 2026-11-17), with no issue and no date.
- The HTTPRoute does not need translating. Most of it is specific to Gateway API. Six pieces of information have to be passed on, and only KServe has them: the backend (pool or Service, name, port), which request paths go through the EPP and which go to the Service directly, served model names including LoRA adapters, backend TLS and its trust anchor, lifecycle (ready, stopped, deleting), and `group` and `weight` if the service stays the canary API.
- Not available unless Praxis implements them: the catch-all rules that send non-inference paths such as `/v1/models` to the Service, and the unlimited request timeout.

## Not verified

The findings are based on reading code, issues and the proposal. The following was not verified.

- Nothing was run on a cluster. What the operator does with KServe's route is read from code.
- Whether [PR #26](https://github.com/praxis-proxy/gateway-controller/pull/26) on `gateway-controller` is still the intent. It was last pushed on 2026-11-12 and is unapproved. The pivot to the current proposal is not in any public thread.
- How the proxy is deployed. `gateway-controller` has open issues for the `Proxy` ConfigMap, Deployment and Service ([`#15`](https://github.com/praxis-proxy/gateway-controller/issues/15) to [`#17`](https://github.com/praxis-proxy/gateway-controller/issues/17)) and nothing merged.
- That the Praxis `ext_proc` client cannot do TLS. This is inferred from its config and dependencies.
