# Assessment of the architecture

Component map, repositories read 2026-12-05.

The integration works, and where it fails it mostly fails by denying requests. Its weakness is how the components are connected: by names, labels, headers and filter positions that no API declares. That makes each component hard to change without breaking another, and the failures with the highest cost are the ones no status reports.

| Topic | Summary | Detail |
|---|---|---|
| Boundaries | KServe is independent, MaaS and AGC are not | KServe needs neither of the others. MaaS and AGC are installed by one toggle, share one tenant object and depend on each other in both directions. |
| Contracts | Thirteen conventions carry the integration | They are listed in [Resources](resources.md). Two of them can leave a model open or unscheduled without any resource reporting it. |
| Praxis | Praxis as `ext_proc` adds parts and removes none yet | It takes the place of the payload processor, behind a hand-off, with Istio and Kuadrant unchanged. The simplification depends on Praxis becoming the proxy. |

## How to read the judgements

Each row says what it rests on. "Read in code" is a statement about the commits linked on the other pages. "Measured" refers to an earlier run recorded in the knowledge base, often at an older commit. "Opinion" is our judgement and is open to challenge. Ratings of likelihood are opinion throughout.

## What holds up

Several decisions in this design are sound and should survive any rework. We list them first because the criticism that follows does not apply to them.

| Property | Why it holds | Basis |
|---|---|---|
| KServe does not depend on MaaS or AGC | Its controller watches none of their kinds and owns its children through ownerReferences ([`controller.go:511-559`](https://github.com/kserve/kserve/blob/9df4d3da9c24b02a5605ba36320f44221705719d/pkg/controller/v1alpha2/llmisvc/controller.go#L511-L559)). A model works without MaaS, and MaaS can be removed without touching the service. | Read in code |
| Most failures deny the request | The three Praxis filters have `failure_mode_allow: false`. A model route without its own limit gets the default limit of zero tokens. The ODH build of KServe deletes the route when the `AuthPolicy` CRD is missing. A guardrail check that cannot reach NeMo rejects the request ([`ai_guardrails.md:30`](https://github.com/praxis-proxy/ai/blob/e88829542814df6f4496c2cc5e30f0d5072b313e/docs/filters/ai_guardrails.md#L30)). Client copies of the MaaS headers are removed before the policy runs. | Read in code, and Measured, KB `maas-gateway-default-deny-trlp` |
| One policy owner per Gateway | MaaS writes the only gateway `AuthPolicy`, and odh-model-controller stays away from a Gateway marked as not managed ([`gateway_controller.go:119`](https://github.com/opendatahub-io/odh-model-controller/blob/7de102594c2bcb13ace531afd25392afe70b4758/internal/controller/serving/llm/gateway_controller.go#L119)). | Read in code |
| The hand-off is explicit | Both controllers implement the same documented annotation protocol, claim a tenant with an optimistic update, and skip objects with the field manager of the other before they delete ([`constants.go:65-99`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/platform/tenantreconcile/constants.go#L65-L99), [`migration.go:60-69`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/tenant/migration.go#L60-L69)). | Read in code |
| Status of external models is a typed contract | MaaS reads `status.gateways[].httpRouteRef` of the `ExternalModel` and does not search for the route by convention ([`providers_external.go:299-331`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/providers_external.go#L299-L331)). | Read in code |
| Server-side apply with named field managers | The operands are applied this way, so each controller can tell its own objects and fields from those of the other. That is what makes the shared Gateway namespace workable. | Read in code |
| An access policy does not change the gateway policy | The `AuthPolicy` has one generic rule, and `maas-api` decides access for each request ([`maasauthpolicy_controller.go:1008-1010`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/maasauthpolicy_controller.go#L1008-L1010)). A new `MaaSAuthPolicy` causes no new Kuadrant configuration. The price is that access depends on `maas-api` and its cache. | Read in code |

## Coupling by convention

The components agree on thirteen things that are not part of any API. We rate each by how likely it is to break and by how the break shows, because a dependency that fails into a visible status is a different risk from one that fails into an open route.

| Dependency | Breaks when | How it shows | Risk | Basis |
|---|---|---|---|---|
| The header `X-Gateway-Model-Name` | The name is changed in the KServe configuration, or a route matches requests that the policy cannot map to a model. | Requests pass without authentication and without a limit. Kuadrant runs no check when no rule matches, and a LoRA service with regex routing was open behind MaaS. | High | Measured, KB `maas-lora-regex-routing-skips-auth-and-limits`, Measured, KB `kuadrant-no-matching-actionset-skips-auth-and-limits` |
| The name of the Kuadrant filter, the priority, and the copy of the Istio filter for the pool | Kuadrant or Istio is upgraded. The `EnvoyFilter` of AGC already lists four names for the Kuadrant filter ([`envoy-filter.yaml:29`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/config/manifests/praxis-extproc/overlays/odh/envoy-filter.yaml#L29), [`envoy-filter.yaml:90`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/config/manifests/praxis-extproc/overlays/odh/envoy-filter.yaml#L90), [`envoy-filter.yaml:151`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/config/manifests/praxis-extproc/overlays/odh/envoy-filter.yaml#L151), [`envoy-filter.yaml:214`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/config/manifests/praxis-extproc/overlays/odh/envoy-filter.yaml#L214)). | The Praxis filters are not inserted, or the EPP is skipped and traffic is balanced round-robin. Neither changes a status. | High | Read in code, and Measured, KB `maas-epp-bypassed-on-kuadrant-1-5` |
| The two annotations on the tenant Gateway | An admin creates a Gateway for a new tenant and leaves one out. maas-controller neither sets nor checks them. | A second gateway `AuthPolicy` from odh-model-controller, or no TLS settings for Authorino where Authorino has TLS enabled. | Medium | Read in code. The effect of two gateway policies is not verified. |
| Guardrail header names through a Go import | AGC changes how it derives the header name. MaaS compiles the package in at the version of its `go.mod`, from 2026-10-16 ([`go.mod:26`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/go.mod#L26)). | MaaS sets headers that the filters of the running AGC do not read. AGC renders each check with a condition on its header, so we expect the check to be skipped. That was not verified. | Medium | Read in code |
| `ExternalModel`: installed by MaaS, reconciled by AGC or the payload processor, read by MaaS | The CRD that MaaS installs and the types AGC compiles differ after an upgrade of one of them. | The model stays `Pending` or its `MaaSModelRef` finds no route. | Medium | Read in code |
| Router labels on the HTTPRoute | A user references a route of their own, which KServe supports. | The `MaaSModelRef` reports that no route was found. | Medium, and visible | Read in code |
| Field manager names | One controller renames its manager. | During a switch each controller treats the objects of the other as its own or as foreign, and deletes or keeps the wrong ones. | Low, and severe | Read in code, and Measured, KB `maas-praxis-handoff-deletes-unmanaged-ipp` for a related case |
| Address names and the model ID format | KServe changes a name or the format. | MaaS publishes a wrong endpoint or alias, and requests for the model are denied. | Low | Read in code |
| Objective headers and the `InferenceObjective` | The EPP changes the header or the lookup. | The priority has no effect. Nothing reports it. | Low | Not verified |
| The wait for the `EnvoyFilter` of AGC | AGC is not running. | The tenant stays not ready, with a condition that says why. | Low, and visible | Read in code |

The two rows rated high have the same shape: the security and scheduling of a request depend on the position or the match of something another project owns. MaaS cannot detect either from the objects it watches.

## Objects with more than one writer

Where two controllers write the same object, the design adds a guard. The guards work, and they are also where most of the code and most of the recorded defects are.

| Object | Writers | Guard | Cost |
|---|---|---|---|
| The `ext_proc` servers in the Gateway namespace | maas-controller or AGC, never both | An annotation protocol with six states, a cleanup that skips the field manager of the other controller, a gate on the plugins ConfigMap, a finalizer with a timeout. `pipeline.go` alone is 1452 lines. | Three defects are recorded for it: `maas-praxis-handoff-deletes-unmanaged-ipp`, `maas-ipp-praxis-gate-runs-for-pre-3-6-tenants`, `maas-agc-ipp-disable-misses-maas-api-health`. |
| `ExternalModel` | AGC, the reconciler inside the payload processor of the default tenant, which sees every namespace, and the reconciler of the deprecated MaaS kind | A finalizer and the field `gatewayRefs` mark a model as served by AGC ([`agc_managed.go:69-86`](https://github.com/opendatahub-io/ai-gateway-payload-processing/blob/804c4a771a5e54c1b0b143043f4cc5c6bd24a528/pkg/controller/common/agc_managed.go#L69-L86)). A migration reconciler covers the deprecated kind. | Two kinds with the same name in two API groups, and three code bases that reconcile them. |
| `AITenant` status | maas-controller, and AGC for one condition | Ownership per condition type, stated in an RBAC comment. | The design document of AGC says the opposite. |
| The Envoy filter chain of the Gateway | Istio, Kuadrant, AGC and odh-model-controller, each with patches | Priorities and anchors on filter names. | The order is the result of four independent writers and is checked by none of them. On a tenant with guardrails the manifests do not fix the order of `ipp` and the filter for external models. |
| The HTTPRoute of a model | KServe or AGC writes it. MaaS, odh-model-controller and AGC attach policies and filters to it. | Each attaches by reference to the route. | Workable. The route is the one object every component agrees on. |

MaaS and AGC are one product in two repositories. AGC reads four MaaS kinds as unstructured objects and writes to two of them. MaaS imports a Go package of AGC and carries its field manager name as a constant. Neither can be released, tested or reasoned about alone, and the operator installs them with one toggle for that reason. In our opinion the split costs more than it gives until there is a declared API between the two.

## The request path

A request to a KServe model passes five processes besides Envoy before it reaches the pod, and a request to an external model four. We looked at what each adds in failure modes and in limits.

| Finding | Detail | Basis |
|---|---|---|
| Every request depends on two Praxis servers, and neither can be skipped | Each `ext_proc` filter fails closed. A KServe model depends on the two shared Deployments. An external model depends on `payload-pre-processing` and on the server for external models, and on all three on a tenant with guardrails. Authorino, Limitador and `maas-api` come on top. | Read in code |
| The request body of a KServe model is buffered and copied twice | `ipp-pre` and `ipp` both use `request_body_mode: BUFFERED` ([`envoy-filter.yaml:41`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/config/manifests/praxis-extproc/overlays/odh/envoy-filter.yaml#L41), [`envoy-filter.yaml:69`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/config/manifests/praxis-extproc/overlays/odh/envoy-filter.yaml#L69)), up to 10 MiB each. | Read in code |
| The default allows eight requests in flight per Praxis server | The Envoy clusters of the servers have a circuit breaker of 8 connections and 8 requests ([`envoy-filter.yaml:427-429`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/config/manifests/praxis-extproc/overlays/odh/envoy-filter.yaml#L427-L429), [`constants.go:128-133`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/tenant/constants.go#L128-L133)). With streamed responses a request holds its stream until the response ends. We read this as a ceiling of eight concurrent requests per Gateway pod unless the annotation raises it. It was not measured. | Read in code, the consequence is opinion |
| The cache trades freshness for independence | A grant, a revocation or a new subscription can take 60 s to apply, and an error reply of `maas-api` is cached like a decision. | Measured, KB `maas-metadata-cache-holds-denials-and-errors` |
| The EPP fails open without a signal | The pool preset sets `failureMode: FailOpen`, so a request is not failed when the EPP does not answer ([`config-llm-scheduler.yaml:10-11`](https://github.com/kserve/kserve/blob/9df4d3da9c24b02a5605ba36320f44221705719d/config/llmisvcconfig/config-llm-scheduler.yaml#L10-L11)). Which pod then serves it is Istio behaviour and was not read. Neither the client nor the status of the service shows it. | Read in code for the setting |
| A new route is briefly open | A new route match reaches the backend without authentication for a fraction of a second, and stays open if Kuadrant cannot write its configuration. | Measured, KB `kuadrant-new-route-match-unauthenticated-window`, Measured, KB `kuadrant-frozen-wasm-config-leaves-new-routes-open` |
| Chained filters depend on the Envoy version | The default response mode of the Praxis filter gave empty 200 responses on Envoy 1.36. | Measured, KB `maas-praxis-ipp-response-modes-empty-200` |

## Operability

The questions an operator asks are what runs on the cluster, why a model is not served, and what an upgrade changes. None of them has a short answer today.

| Finding | Detail | Basis |
|---|---|---|
| A fix crosses several pins before it runs | praxis crates are pinned in praxis-ai, praxis-ai by tag in praxis-extproc, praxis-extproc manifests by commit in AGC, AGC and MaaS by commit in ai-gateway-operator, and that operator in opendatahub-operator. MaaS also pins AGC as a Go module. The controller flags on a cluster come from the operator pin, not from the repository of the controller. | Read in code, and Measured, KB `maas-controller-args-on-rhoai-from-ai-gateway-operator` |
| The reason a model is not served is spread over seven kinds | `LLMInferenceService`, `MaaSModelRef`, `MaaSAuthPolicy`, `MaaSSubscription`, `ExternalModel`, `MaasTenantConfig` and `AITenant` each report a part. `MaaSModelRef` comes closest to a summary, and it does not cover the Praxis servers or the limit being enforced. | Read in code, opinion |
| The failures with the highest cost do not change a status | A skipped EPP, a route without authentication and a priority without effect all leave every resource ready. | Opinion |
| Upgrades carry state in annotations and in limit names | The hand-off depends on annotations written by the previous version. A change of limit names restarts the counters in Limitador. | Read in code, and Measured, KB `maas-1537-upgrade-resets-limitador-counters` |
| One object changes the policy of every Gateway | An `ExternalModel` with the API format `messages` in any namespace turns on authentication by `x-api-key` in every gateway policy MaaS writes ([`maasauthpolicy_controller.go:2252-2286`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/maasauthpolicy_controller.go#L2252-L2286)). | Read in code |
| Two watches depend on the install order | maas-controller checks for the `AIGuardrail` CRD, and for `ExternalModel` in the access policy reconciler, at start only. With AGC installed later it needs a restart ([`maasauthpolicy_controller.go:2562-2571`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/maasauthpolicy_controller.go#L2562-L2571), [`maasauthpolicy_controller.go:2610-2621`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/maasauthpolicy_controller.go#L2610-L2621)). | Read in code |
| Tests can pass without the second controller | External model tests were skipped, and reported green, when AGC was not deployed. | Measured, KB `maas-tenant-external-model-tests-skip-green-without-agc` |

## Options that do not carry across

Each component is flexible within its own API. The combination supports a narrow path through them, and the APIs do not say where that path is.

| Option | Offered by | In the combination |
|---|---|---|
| A referenced HTTPRoute, a service without a route, a traffic group | KServe | MaaS finds the route by label only, and reports priority as unsupported for a group. |
| LoRA adapters with their own names | KServe | MaaS lists, authorizes and charges the base model. |
| A configurable header for the model name | KServe | MaaS and the Praxis configuration of AGC use the literal name. |
| Credential types `sigv4` and `oauth2` | The `ExternalProvider` CRD, and praxis-extproc, whose image includes the SigV4 signer | AGC rejects them. |
| A service without authentication | KServe with odh-model-controller | MaaS has one policy per Gateway and no notion of an anonymous model. |
| Guardrail checks on the output | AGC and NeMo | Refused while API translation is on for the tenant. |
| The policy engine of Praxis | praxis-extproc, default build | AGC renders no chain that uses it, and the container image is built without it. |
| Up to 64 providers for one external model | The `ExternalModel` CRD | Seven fit the 16 rules of an HTTPRoute. AGC refuses a model over that ([`attachment.go:66-68`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/controller/attachment.go#L66-L68)). |
| An external model on several Gateways | AGC | MaaS needs `spec.tenantRef` on the `MaaSModelRef` to select one, and reports an error without it ([`providers_external.go:327-350`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/providers_external.go#L327-L350)). |

A user finds these limits by trying. Most of them fail visibly. The LoRA case does not, which is why it is rated separately in the coupling table.

## Changes that would remove the most risk

The order is by risk removed, not by effort. The first and third are structural and already under discussion. The second, fourth and seventh are small and do not depend on the move to Praxis as the proxy.

| | Change | What it removes | Depends on |
|---|---|---|---|
| 1 | Publish the backend of a service in the status of the `LLMInferenceService` and have MaaS read it. | The label lookup, the address names and the parsing of the model ID. It also lets MaaS support referenced routes and services without a route. | An API change in KServe. It is the subject of the [Decision](decision.md). |
| 2 | Deny a request on an inference path that no policy rule can map to a model. | The class of failures where a route or a header change leaves a model open. | A spike on what Kuadrant can express at the Gateway level. Not designed. |
| 3 | Remove the payload processor path once Praxis covers it, and with it the hand-off. | The second owner of the `ext_proc` servers, the reconcilers inside the payload processor and the deprecated `ExternalModel` kind. | Parity for metering and the missing credential types, and one release in which both are supported. |
| 4 | Assert the filter order from the Envoy configuration in a test, per supported Istio and Kuadrant version. | The silent loss of the EPP or of a Praxis filter after an upgrade. | Nothing. It is test work in MaaS or AGC. |
| 5 | Give `MaaSModelRef` one condition per stage: route, access policy enforced, limit enforced, Praxis servers ready. | The search through seven kinds. | AGC has to report readiness of the servers somewhere MaaS can read. |
| 6 | Define the contract between MaaS and AGC as an API: header names in the status of the `AIGuardrail`, and the CRD enum and provider limit reduced to what AGC renders. | The Go import across repositories and the options the API offers without support. | Agreement on which of the two repositories owns the inference CRDs. |
| 7 | Measure the concurrency ceiling of the Praxis servers and set a default from the result. | A capacity limit that today is an annotation few will find. | A load test on a tenant Gateway. |

## Not verified

- The concurrency ceiling of eight requests is read from the configuration. Its effect under load was not measured.
- What two gateway policies on one Gateway do, and what a guardrail filter does when its header is missing.
- Whether praxis-extproc accepts the guardrail filters as AGC renders them. The praxis-ai documentation at the pinned tag says a request condition on that filter is rejected.
- The measured entries were not repeated at the commits read here. Some may be fixed.
- The EPP, Kuadrant and Istio were not read. Statements about them rest on the knowledge base.
- Nothing here assesses Praxis as a proxy. That is covered in [Context](context.md) and [Modes](modes.md).
