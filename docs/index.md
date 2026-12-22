# KServe, MaaS and Praxis

Standalone Praxis would simplify how MaaS implements and operates model routing and policy enforcement. Moving those decisions out of Envoy’s filter chain would let platform teams upgrade the Gateway with less risk of disrupting inference.

## Inference request and response

[Why Praxis?](context.md#why-standalone-praxis) [Migration walkthrough](walkthrough.md)

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/overview-dark.svg"><img src="figs/overview.svg" alt="In 3.6, Envoy selects a model HTTPRoute. Kuadrant applies the Gateway AuthPolicy and the model route’s TokenRateLimitPolicy. In the proposal, one tenant HTTPRoute forwards to Praxis. Praxis selects the model and enforces the tenant policy. The endpoint picker returns a worker address to the calling proxy. The response streams back through the same proxies to the client."></picture>

In 3.6, MaaS attaches access rules to the Gateway and token limits to each model route. Praxis would enforce both behind one tenant route.

<details>
<summary>Which component maps the model ID to a backend?</summary>

### RHOAI 3.6

- **Envoy** → **ExtProc** (Request body)
- **ExtProc** → **Envoy** (Model header)

A processor extracts `llama` into a header before Kuadrant checks access. A second processor prepares the upstream request. Envoy matches the model’s HTTPRoute.

### Standalone Praxis

- **Envoy** → **Praxis** (HTTP request)

Envoy forwards the request to Praxis. Praxis reads `llama` from the body, checks the model policy and selects the backend in the same process.

Publishing another model changes the [tenant proxy configuration](flows.md#model-publication). The Gateway keeps the same forwarding route.

</details>

<details>
<summary>Where do access and token policies apply?</summary>

### RHOAI 3.6

- **MaaS** → **Kuadrant** (Gateway policy)
- **MaaS** → **Kuadrant** (Route limit)

MaaS targets the Gateway with an `AuthPolicy` and each model HTTPRoute with a `TokenRateLimitPolicy`. Authorino checks access. Limitador enforces the subscription limit.

### Standalone Praxis

- **MaaS** → **Praxis** (Tenant policy)

The Praxis Policy Engine reads the tenant `Policy` to check access and quota for `llama`. The Gateway forwards requests to Praxis through a single HTTPRoute.

Before [cleanup](migration.md#cleanup-criteria), confirm the final 3.6 charges. Verify the configured limit and either the remaining balance or the announced reset in PPE.

</details>

<details>
<summary>Who calls the endpoint picker (EPP)?</summary>

### RHOAI 3.6

- **Envoy** → **KServe EPP** (gRPC request)
- **KServe EPP** → **Envoy** (Worker address)

Istio configures Envoy to call the picker for the InferencePool named by the model route.

### Standalone Praxis

- **Praxis** → **KServe EPP** (gRPC request)
- **KServe EPP** → **Praxis** (Worker address)

Praxis calls the same picker using the backend information KServe publishes in service status.

KServe keeps the pool and scheduling logic. The picker still uses the `ext_proc` protocol. Praxis must [verify the picker’s identity](flows.md#controller-dependencies).

</details>

<details>
<summary>Where does the response stream?</summary>

### RHOAI 3.6

**Worker** → **Envoy** → **Client**

Envoy connects to the selected worker and streams the response to the client. The original path must settle final token usage.

### Standalone Praxis

**Worker** → **Praxis** → **Envoy** → **Client**

Praxis streams the worker’s response back to the same ingress Envoy that received the client request. The Praxis Policy Engine must account for usage.

Praxis adds a proxy hop. During a switch, [stream completion and final accounting](cutover.md#longer-drain-on-one-listener) both need verification on the path that accepted the request.

</details>

<details>
<summary>Full request flow</summary>

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/requests-dark.svg"><img src="figs/requests.svg" alt="The RHOAI 3.6 and proposed MaaS data planes use the same Gateway, endpoint picker and workers."></picture>

The picker returns an address. The calling proxy sends the inference request to the worker. For a [model without a picker](flows.md#one-inference-request), it uses the workload Service.

</details>

Approved

## [KServe integration](decision.md)

Model owners keep publishing through `MaaSModelRef`. KServe reports the backend, MaaS defines policy and the AI Gateway Controller configures routing.

Proposed

## [Tenant migration](migration-adr.md)

One ineligible tenant keeps MaaS and AI Gateway on 3.6. When all tenants qualify, they move to Praxis automatically. Clients keep their URL and model IDs.

<details>
<summary>All documentation</summary>

### Integration

- [Decision](decision.md)
- [Alternatives](alternatives.md)
- [Integration doc edition](doc-edition.md)

### Migration

- [Migration ADR](migration-adr.md)
- [Walkthrough](walkthrough.md)
- [API](api.md)
- [Flows](flows.md)
- [Procedure](migration.md)
- [External models](external-models.md)
- [External models work plan](external-models-plan.md)
- [Migration doc edition](migration-edition.md)

### Analysis

- [Context](context.md)
- [MaaS policy parity](policy-parity.md)
- [Data plane modes](modes.md)
- [Component map](components.md)
- [Resources](resources.md)
- [Features](features.md)
- [Code map](code-map.md)
- [Assessment](assessment.md)
- [Control planes](control-planes.md)

### Testing

- [Acceptance tests](acceptance.md)
- [Spike results](cutover.md)
- [Coverage audit](testing.md)

</details>

[Spike results](cutover.md)
