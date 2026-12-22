# What MaaS needs from the Praxis Policy Engine

Proposed policy contract, Upstream review 18 December 2026.

MaaS defines who can use each model and how much they can spend. In the [proposed 3.7 data plane](migration-adr.md#policy-enforcement), the Praxis Policy Engine (PPE) enforces those rules inside each tenant’s proxy. Every replica must reach the same decision and share the same counters.

## Policy ownership

`maas-controller` translates `MaaSAuthPolicy` and `MaaSSubscription` into a Praxis `Policy`. The AI Gateway Controller (AGC) writes the `Proxy` that references it. The Praxis Gateway Controller [renders the policy document](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/pkg/controller/praxis/proxy_config.go#L381-L396) alongside the proxy configuration.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/mode-policy-engine-dark.svg"><img src="figs/mode-policy-engine.svg" alt="MaaS owns Policy, AGC owns Proxy and the Praxis Gateway Controller renders both. PPE calls maas-api for the subscription and uses Redis for the shared allowance."></picture>

Each serving process must confirm the policy it loaded. Praxis authenticates internal calls to maas-api separately from client requests.

A separate policy ConfigMap written by MaaS could diverge from the referenced `Policy`. Only the Praxis Gateway Controller writes the mounted configuration.

The [cluster upgrade](migration-adr.md#decision) determines when enforcement moves. There is no tenant policy-engine selector.

## Identity and trust

Praxis resolves the published model from the request before applying model-specific rules. For protected operations, the first applicable credential takes precedence. Check for a MaaS API key first, then an external OIDC token, then a Kubernetes token. Reject a failed check without trying another identity. Keep `GET /maas-api/health` public.

- `maas-api` keeps issuing and validating keys. Existing keys retain their scope, expiry and revocation behavior. PPE does not issue replacement credentials.
- Authenticate the tenant proxy for internal key validation and subscription selection. Call the tenant’s `maas-api` Service directly. The [public API route](flows.md#maas-api-requests) exposes only its documented operations.
- Reject client-supplied identity claims in reserved headers. Populate trusted identity and scheduling metadata from the verified caller and selected subscription. Strip caller credentials before contacting workers or providers.
- Reject requests when the identity provider, subscription lookup or policy required for the decision is unavailable. Verify that denied requests reach no inference backend and incur no token charge.

## Authentication and authorization

[Policy #195](https://github.com/praxis-proxy/policy/issues/195) tracks the required AuthPolicy features. The [MaaS demo](https://github.com/praxis-proxy/policy/issues/348) uses mock services. Verify the generated policy against the deployed `maas-api` before release.

| Capability | Upstream status | What MaaS must verify |
|---|---|---|
| API keys | PPE supports an [HTTP key directory](https://github.com/praxis-proxy/policy/issues/108). | Verify a key issued on 3.6 and a newly issued key. Check bearer keys and, where enabled, `x-api-key`. Verify scope and revocation. |
| Credential precedence | [Conditional authentication](https://github.com/praxis-proxy/policy/pull/448) merged in PPE. Its MaaS test covers API keys and Kubernetes tokens. | Test API keys, external OIDC and Kubernetes tokens together. A rejected key must not select another identity. |
| Inference OIDC | PPE supports [issuer discovery](https://github.com/praxis-proxy/policy/pull/391) and [audience validation](https://github.com/praxis-proxy/policy/blob/843e84bebbabceda982dbf2616d82a560589a27d/crates/builtins/src/plugins/identity_jwt/config.rs#L1163-L1176). | Verify the issuer and inference audience. Require `azp` to match the configured client ID and enforce group name restrictions. Never disable audience validation. Check [legacy configurations](migration.md#final-preflight) before migration. |
| Kubernetes identity | PPE supports [TokenReview](https://github.com/praxis-proxy/policy/issues/213) and [SubjectAccessReview](https://github.com/praxis-proxy/policy/issues/214). | Verify the cluster audience and permissions. Run access reviews where required. |
| Subscription selection | [HTTP metadata calls](https://github.com/praxis-proxy/policy/issues/184) and [cache revalidation](https://github.com/praxis-proxy/policy/pull/427) are implemented. | Check model, user and subscription against `maas-api`. Keep validation and selection endpoints private. Reject untrusted identity headers. |
| Authorization rules | PPE supports CEL and Rego v1. MaaS generates [Rego v0 rules](https://github.com/opendatahub-io/models-as-a-service/blob/129dd820801f130fa8ee22656f2e2c634d232b6a/maas-controller/pkg/controller/maas/maasauthpolicy_controller.go#L1018-L1030) for RHCL. | Generate equivalent PPE rules from MaaS resources. Compare access decisions for inference, key management, model discovery and the health endpoint. |
| Policy reloads | The controller [updates policy content in place](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/docs/operations.md?plain=1#L58-L71). PPE tracks [plugin initialization on reload](https://github.com/praxis-proxy/policy/issues/303). | Verify ordinary policy and filter changes [without restarting Pods](flows.md#model-publication). Test a revoked grant, a changed limit and an invalid update. Check Secret rotation separately. |
| Scheduling priority | The [MaaS integration](flows.md#changes-in-maas) still needs verification without a model route. | Derive the inference objective and fairness ID from the selected subscription. Verify both at the endpoint picker. |

AGC keeps `/maas-portal` and its sign-in flow on RHCL. Test portal calls to the public MaaS API through Praxis. [Browser OIDC](https://github.com/praxis-proxy/policy/issues/129) is separate from inference authentication. Batch is unsupported on MaaS Gateways.

## Granularity of limits and policy objects

The limit has the same granularity before and after the upgrade: a token budget for one subscription on one model, in a time window. The object that carries it differs. On 3.6 MaaS writes one `TokenRateLimitPolicy` per model. With Praxis the limits of all models of a tenant are entries in one document, in one `Policy`. MaaS at `4e7bcfe` has no code that writes a `Policy`, so the right column describes the `Policy` API of the Praxis Gateway Controller at `500718e` and the ownership described above.

| Aspect | `TokenRateLimitPolicy` on 3.6 | Praxis `Policy` |
|---|---|---|
| Number of objects | One per model, [named `maas-trlp-<model>`](https://github.com/opendatahub-io/models-as-a-service/blob/4e7bcfe4e3d34e71e26b3b2ece3ea7512b2837d7/maas-controller/pkg/controller/maas/maassubscription_controller.go#L763), in the namespace of the route. | One per tenant. The object holds [one document as a YAML string](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/api/praxis/v1alpha1/policy_types.go#L25-L29). |
| Target | [The HTTPRoute of the model](https://github.com/opendatahub-io/models-as-a-service/blob/4e7bcfe4e3d34e71e26b3b2ece3ea7512b2837d7/maas-controller/pkg/controller/maas/maassubscription_controller.go#L916-L921). | None. A filter chain of the tenant `Proxy` references the `Policy`. |
| Where a model appears | The object stands for the model. | [An entry under `routes`](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/examples/ollama-model-routing/policy.yaml#L45-L52) in the document. |
| Where a subscription appears | [One limit per distinct rate](https://github.com/opendatahub-io/models-as-a-service/blob/4e7bcfe4e3d34e71e26b3b2ece3ea7512b2837d7/maas-controller/pkg/controller/maas/maassubscription_controller.go#L869-L875) among the subscriptions of the model, and [one shared limit](https://github.com/opendatahub-io/models-as-a-service/blob/4e7bcfe4e3d34e71e26b3b2ece3ea7512b2837d7/maas-controller/pkg/controller/maas/maassubscription_controller.go#L210-L222) for the unlimited ones. | A limit in the `ratelimit/limitador` plugin of the document, with conditions on the model and the identity and a counter key. The policy engine [counts tokens](https://github.com/praxis-proxy/policy/blob/08fc5d3858060bd050ce99babcf3283fd0cfec13/docs/content/guides/rate-limiting.md#L171-L205) when the plugin sets `unit: tokens`, behind the build feature `experimental-ratelimit`. The [Praxis design](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/docs/design/api-v1alpha1.md#L415-L444) for a `Model` API with token budgets is marked as speculative ([policy#308](https://github.com/praxis-proxy/policy/issues/308)), and no `Model` type exists at the reviewed revision. |
| Lifetime | [Owned by the route](https://github.com/opendatahub-io/models-as-a-service/blob/4e7bcfe4e3d34e71e26b3b2ece3ea7512b2837d7/maas-controller/pkg/controller/maas/maassubscription_controller.go#L911) and deleted with it. Limitador can then delete the counters. | Independent of any route. MaaS has to remove an entry when the publication or the subscription is deleted. |
| Effect of a change | Kuadrant copies every limit into the Wasm configuration of the Gateway. | The controller [updates the mounted document in place](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/pkg/controller/praxis/proxy_controller.go#L1133-L1139) and the proxy reloads it, while the mount layout is unchanged. |
| Status | One status per policy, so one per model. | [One `Accepted` condition](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/api/praxis/v1alpha1/policy_types.go#L138-L154) for the whole document. |

- Every change to a subscription or a publication of the tenant rewrites the same document. `maas-controller` stays its only writer.
- The document is accepted or rejected as a whole, so a status per model needs another source. What the proxy enforces while a new document is rejected was not checked.
- Whether several `Policy` objects in one filter chain could divide the document by model was not checked.

### Size limit of the tenant configuration

On RHOAI 3.5 the Wasm configuration of a Gateway could grow past the size limit of etcd, because Kuadrant [copies every limit](https://github.com/Kuadrant/kuadrant-operator/blob/v1.5.3/internal/wasm/utils.go#L268-L340) into it once for each route match, listener and hostname. The Praxis Gateway Controller has no such multiplier: it [stores each document once](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/pkg/controller/praxis/proxy_config_test.go#L1621-L1624) for a proxy. **It has a hard limit instead.** The rendered proxy configuration and the sum of all policy documents of a proxy [must each fit in 1 MiB](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/pkg/controller/praxis/configmap_size.go#L15-L30), the limit of a ConfigMap.

- Over the limit the controller [publishes neither ConfigMap](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/pkg/controller/praxis/proxy_controller.go#L244-L252) and [sets `Programmed` to false](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/pkg/controller/praxis/configmap_size.go#L32-L48) with the reason `ConfigMapSizeLimitExceeded`. The proxy keeps the last configuration that fit.
- From then on no change for that tenant takes effect: a new model, a new subscription, a changed limit or a revoked one.
- A request for a model that the running configuration does not know is denied. We ran the Praxis AI runtime [0.15.1](https://github.com/praxis-proxy/ai/releases/tag/v0.15.1), the latest release, on a configuration that the controller rendered for one model. A request for another model returned HTTP 403 with the code `llm.no_route` from the policy filter, which [denies a model without a policy route](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/api/praxis/v1alpha1/policy_types.go#L115-L118). With a wildcard route in the document it returned HTTP 404 from `intelligent_route`. Without a key both returned HTTP 401.
- A revoked grant or a lowered limit stays in force, because the earlier document keeps running. This follows from the first point and was not run, and neither was the controller rejecting an update on a cluster.
- Both ConfigMaps grow with the tenant. The proxy configuration gains an upstream cluster and a routing entry for each model, and the document gains an entry for each model and a rule for each subscription on it.
- The growth depends on how `maas-controller` writes the rules. One rule for each pair of subscription and model is the shape MaaS wrote on 3.5, and it grows with every subscription. Grouping subscriptions by rate, as [MaaS #1537](https://github.com/opendatahub-io/models-as-a-service/pull/1537) did for the `TokenRateLimitPolicy`, makes it grow with the number of distinct rates.
- Dividing the document over several `Policy` objects does not help, because the limit applies to their sum.
- MaaS has to report the failed `Proxy` condition on the tenant.

### Measured headroom

We ran the render and the size check of the Praxis Gateway Controller at `500718e` over generated tenants with 1 to 2,000 models and 1 to 20 subscriptions on each model. The documents follow the [rate limiting guide](https://github.com/praxis-proxy/policy/blob/08fc5d3858060bd050ce99babcf3283fd0cfec13/docs/content/guides/rate-limiting.md) of the policy engine at `08fc5d3`. The engine did not load them, so the numbers are sizes only.

- The proxy configuration takes 460 bytes for each model, with one upstream cluster and one routing entry. It reaches the limit at 2,278 models.
- The document takes 258 bytes for each model, for its route and its authorization rule. What each subscription adds depends on how the limits are written.

| How the limits are written | Bytes for each subscription on a model | Models at 5 subscriptions each | Models at 10 | Models at 20 |
|---|---|---|---|---|
| One limit for each subscription and model | 245 | 707 | 387 | 203 |
| One limit for each model and rate, as MaaS #1537 groups a `TokenRateLimitPolicy` | 62, and about 170 for each limit | 971 | 819 | 624 |
| One limit for each rate of the tenant, with the pairs listed by name | 69 | 1,736 | 1,104 | 639 |
| One limit for each rate of the tenant, with the pairs listed by a 16-character ID | 19 | 2,278, limited by the proxy configuration | 2,278, limited by the proxy configuration | 1,641 |

- Written as one limit for each pair, a tenant reaches the limit at about 4,000 pairs of subscription and model. Listing the pairs by a short ID under one limit for each rate raises that to about 32,000.
- The generated names are 28 characters for a model and 37 for a subscription key. Each model has three groups in its authorization rule, and the tenant has three distinct rates. Longer names and more groups lower the numbers.
- The tenants have KServe models only. External providers, guardrails and translation filters add to the proxy configuration and were not generated.
- Not tested: whether the policy engine accepts a condition that lists thousands of pairs, what it costs for each request, and how Praxis loads a configuration of this size.

## Token accounting

PPE embeds the Limitador library. Before inference, Praxis [checks the allowance](https://github.com/praxis-proxy/praxis/blob/421b9f57453cf0d8bb7a1b2c721640c41d76f21e/crates/filter/src/builtins/http/security/policy/filter.rs#L528-L534) for the resolved model. Praxis must [report final usage](https://github.com/praxis-proxy/praxis/issues/1833) so PPE can debit that allowance once. Inference must not call the RHCL Limitador service after migration.

| Capability | Upstream status | What the integrated build must prove |
|---|---|---|
| Request and model limits | PPE supports request counts, [model-based rate limits](https://github.com/praxis-proxy/policy/pull/405) and [HTTP header matching](https://github.com/praxis-proxy/policy/pull/454). | Use the authorized model and subscription. Test aliases, unlimited plans and separate windows. Distinguish request counts from token charges. Exclude model discovery from inference quota. |
| Token debits | PPE supports [token checks and reports](https://github.com/praxis-proxy/policy/pull/417). Praxis [added settlement](https://github.com/praxis-proxy/praxis/pull/1852) for buffered, successful responses. It [requires writable body access](https://github.com/praxis-proxy/praxis/blob/421b9f57453cf0d8bb7a1b2c721640c41d76f21e/crates/filter/src/builtins/http/security/policy/filter.rs#L536-L547). | Compare reported tokens with the debit. Check missing usage, the buffer limit and [read-only body handling](https://github.com/praxis-proxy/praxis/issues/1853). Detect failed reports independently of the HTTP result. |
| Streaming and cancellation | Praxis tracks [event streams](https://github.com/praxis-proxy/praxis/issues/1854) and [early termination](https://github.com/praxis-proxy/praxis/issues/1856) separately. Both are open. | Reconcile late usage after disconnects, timeouts and resets. A completed stream alone cannot confirm the charge. |
| Shared Redis counters | [Redis support](https://github.com/praxis-proxy/policy/pull/435) requires an experimental feature and host-supplied connections. Memory is the default. | Share one allowance across replicas. Verify it survives Pod replacement even with a single replica. Deny new inference when the required store is unavailable. |
| Concurrent admissions | [Reserving tokens before inference](https://github.com/praxis-proxy/policy/issues/404) remains open. | Measure how far concurrent requests can exceed the remaining allowance before usage arrives. Redis sharing alone cannot bound that excess. |
| Quota exhaustion | PPE provides denial headers. [Forwarding the full set](https://github.com/praxis-proxy/praxis/issues/1758) remains open in Praxis. | Check HTTP 429, retry timing and the remaining balance. An exhausted request must reach no backend. |
| Usage records | [PPE accounting telemetry](https://github.com/praxis-proxy/policy/issues/308) and [Praxis metering](https://github.com/praxis-proxy/praxis/issues/1656) have separate trackers. | Identify the producer for MaaS usage logs. Trace each billable request to one subscription debit and, where enabled, one usage record and the expected dashboard update. |

## Usage metrics and logs

V2 adds the tenant, subscription and organization to gateway metrics as labels. Praxis metrics carry a [fixed set of labels](https://github.com/praxis-proxy/praxis/blob/6b99825c2c5bf728179198af12778997291c1a93/crates/core/src/config/metrics.rs#L15-L30), and none comes from the request or the identity. [Praxis #1656](https://github.com/praxis-proxy/praxis/issues/1656) plans one usage event per upstream call, sent to a collector and a metering service. Any dashboard, alert or report that queries the V2 labels needs another source after the upgrade.

| Capability | Upstream status | What MaaS must verify |
|---|---|---|
| Latency by subscription | An Istio `Telemetry` adds [tenant, subscription and organization labels](https://github.com/opendatahub-io/models-as-a-service/blob/129dd820801f130fa8ee22656f2e2c634d232b6a/maas-controller/pkg/platform/tenantreconcile/postrender.go#L297-L325) to request duration on each tenant Gateway. Praxis has no equivalent label. | List the dashboards and alerts that query these labels. Decide whether the metering service publishes the same series or the dashboards read its data. |
| Token usage labels | A Kuadrant `TelemetryPolicy` adds [subscription, cost center, priority class and organization](https://github.com/opendatahub-io/models-as-a-service/blob/129dd820801f130fa8ee22656f2e2c634d232b6a/maas-controller/pkg/platform/tenantreconcile/postrender.go#L488-L530) and, where enabled, user, group and model. The Praxis [`cloud_events` filter](https://github.com/praxis-proxy/praxis/blob/6b99825c2c5bf728179198af12778997291c1a93/docs/filters/http/observability/cloud_events.md) sends identity claims and token counts for each request. It needs a build feature that is off by default, and its documentation describes delivery as best effort. | Carry cost center and priority class in the event. Compare event totals with PPE debits. Verify what happens to events while the receiver is unavailable. |
| Usage logs | An [`EnvoyFilter`](https://github.com/opendatahub-io/models-as-a-service/blob/129dd820801f130fa8ee22656f2e2c634d232b6a/deployment/components/observability/usage-logs/dsci-managed/envoy-otel-access-log.yaml#L52) exports OpenTelemetry access logs with identity fields when tenant telemetry is enabled. The Praxis [`access_log` filter](https://github.com/praxis-proxy/praxis/blob/6b99825c2c5bf728179198af12778997291c1a93/docs/filters/http/observability/access_log.md) renders a template with allowlisted request headers. | Record the authenticated subscription and, where enabled, the user from the PPE identity. A header supplied by the client must not set either field. |

## Reusing Limitador counters

Preserve configured limits. When V2 uses Redis, the preferred approach is to keep the datastore and counter format. [Policy #349](https://github.com/praxis-proxy/policy/issues/349) asks for compatible limit definitions. Reusing live balances across the upgrade remains under investigation.

1. Compare the generated limits. Match the Redis database, key encoding, route-derived Limitador namespace, window, conditions and counter variables. Include both legacy and current subscription identifiers.
2. Run a long 3.6 stream and let a Praxis request finish first. Check that both paths use the intended allowance and apply the [late charge](migration.md#token-limits-during-a-tenant-switch) once.
3. Detach the route under load. Limitador can [delete the associated Redis keys](https://github.com/Kuadrant/limitador/blob/v2.7.1/limitador/src/storage/redis/redis_async.rs#L351-L368) when a limit disappears. Verify the balance and original expiry at detachment, after the last debit and after cleanup.
4. Restart the controllers and repeat reconciliation. Verify partially spent, exhausted and expiring windows. A retry must preserve new charges.

Shared storage alone cannot establish compatibility or protect a counter during cleanup. If a [one-time reset](migration.md#when-balances-cannot-transfer) is necessary, warn admins in preflight. Product and MaaS still need to decide how late 3.6 debits affect a reset if counter reuse proves infeasible.

## Release qualification

The [PPE 0.9.0 prerelease](https://github.com/praxis-proxy/policy/releases/tag/v0.9.0) includes conditional authentication, HTTP header matching, token accounting and experimental Redis support. The reviewed [Praxis lockfile](https://github.com/praxis-proxy/praxis/blob/421b9f57453cf0d8bb7a1b2c721640c41d76f21e/Cargo.lock#L3354-L3356) pins 0.9.0. The [Praxis AI lockfile](https://github.com/praxis-proxy/ai/blob/195afd9d71920a1dac9d3eaa7d2c49e6adc6ca7a/Cargo.lock#L3901-L3903) still pins an [earlier revision](https://github.com/praxis-proxy/policy/compare/f66eb93f9630440235ba1c2d0ec9ac537935b21a...843e84bebbabceda982dbf2616d82a560589a27d) that predates the Redis change.

Record the image digest and enabled features. Verify that the host enables [`experimental-ratelimit-redis`](https://github.com/praxis-proxy/policy/blob/843e84bebbabceda982dbf2616d82a560589a27d/crates/ppe/Cargo.toml#L131-L134) and supplies the store. Test the [combined proxy and engine](https://github.com/praxis-proxy/policy/issues/327) with real subscriptions and the endpoint picker on each [supported deployment](acceptance.md#release-qualification). The source review alone cannot qualify a release image.
