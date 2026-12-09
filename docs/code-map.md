# Reading the code

Component map, repositories read 2026-12-05.

The flows between MaaS, KServe, AGC and odh-model-controller are spread over seven repositories. Each flow is given as a reading order: the function to open, and what it shows. Every link is pinned to the commit that was read.

| Topic | Summary | Detail |
|---|---|---|
| Start | The watch registrations are the map | `SetupWithManager` of each reconciler lists every kind it reacts to. Reading them gives the reactions table of [Resources](resources.md). |
| Contract | One function defines the request contract | `buildGatewayAuthPolicySpec` in maas-controller holds the authentication rules, the calls to `maas-api`, the header names and the cache keys. |
| Protocol | The hand-off is implemented twice | `pipeline.go` in MaaS and `migration.go` in AGC implement the two halves of the same annotation protocol. |

## Entry points

For each repository: where the reconcilers are registered and the flags defined, the RBAC file that lists every kind the controller touches, and the design document that is closest to the code.

| Repository | Start at | RBAC | Design documents |
|---|---|---|---|
| MaaS | [`main.go`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/cmd/manager/main.go#L1130-L1155) | [`clusterrole.yaml`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/deployment/base/maas-controller/rbac/clusterrole.yaml) | [`controller-architecture.md`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/docs/content/architecture-internals/controller-architecture.md), [`reconciliation-flow.md`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/docs/content/architecture-internals/reconciliation-flow.md) |
| AGC | [`main.go`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/cmd/manager/main.go#L85-L124) | [`clusterrole.yaml`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/config/self/rbac/clusterrole.yaml) | [`DESIGN.md`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/DESIGN.md), [`praxis-dataplane-evolution.md`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/docs/praxis-dataplane-evolution.md) |
| praxis-extproc | [`Cargo.toml`](https://github.com/opendatahub-io/praxis-extproc/blob/5cbb379fd5c5974e8c2a8f6bb60f35e1d297a905/Cargo.toml#L16-L38) | a ClusterRole for token and access reviews on its metrics endpoint, and none for configuration | [`architecture.md`](https://github.com/opendatahub-io/praxis-extproc/blob/5cbb379fd5c5974e8c2a8f6bb60f35e1d297a905/docs/architecture.md), [`migration-ipp-to-praxis.md`](https://github.com/opendatahub-io/praxis-extproc/blob/5cbb379fd5c5974e8c2a8f6bb60f35e1d297a905/docs/migration-ipp-to-praxis.md) |
| KServe | [`controller.go: SetupWithManager`](https://github.com/kserve/kserve/blob/9df4d3da9c24b02a5605ba36320f44221705719d/pkg/controller/v1alpha2/llmisvc/controller.go#L499) | [`role.yaml`](https://github.com/kserve/kserve/blob/9df4d3da9c24b02a5605ba36320f44221705719d/config/rbac/llmisvc/role.yaml) | [`the presets`](https://github.com/kserve/kserve/blob/9df4d3da9c24b02a5605ba36320f44221705719d/config/llmisvcconfig/config-llm-scheduler.yaml) |
| odh-model-controller | [`gateway_controller.go: SetupWithManager`](https://github.com/opendatahub-io/odh-model-controller/blob/7de102594c2bcb13ace531afd25392afe70b4758/internal/controller/serving/llm/gateway_controller.go#L948) | kubebuilder markers on each reconciler | |
| ai-gateway-operator | [`aigateway.go: NewModule`](https://github.com/opendatahub-io/ai-gateway-operator/blob/1a12632c4e2f05d2dd65c740aac8dcbd9a5c75f1/internal/controller/aigateway/aigateway.go#L175) | | [`integration-opendatahub-operator.md`](https://github.com/opendatahub-io/ai-gateway-operator/blob/1a12632c4e2f05d2dd65c740aac8dcbd9a5c75f1/docs/integration-opendatahub-operator.md) |
| Payload processor | [`controllers.go`](https://github.com/opendatahub-io/ai-gateway-payload-processing/blob/804c4a771a5e54c1b0b143043f4cc5c6bd24a528/cmd/controllers.go#L44-L98) | | [`plugins.go`](https://github.com/opendatahub-io/ai-gateway-payload-processing/blob/804c4a771a5e54c1b0b143043f4cc5c6bd24a528/pkg/plugins/plugins.go#L31-L41) |

The watch registrations, by reconciler: MaaS [`aitenant_controller.go:354`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/aitenant_controller.go#L354), [`tenant_controller.go:364`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/tenant_controller.go#L364), [`maasmodelref_controller.go:702`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/maasmodelref_controller.go#L702), [`maasauthpolicy_controller.go:2496`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/maasauthpolicy_controller.go#L2496), [`maassubscription_controller.go:1487`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/maassubscription_controller.go#L1487). AGC [`reconciler.go:284`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/tenant/reconciler.go#L284), [`reconciler.go:122`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/controller/reconciler.go#L122), [`reconciler.go:154`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/guardrail/reconciler.go#L154). KServe [`controller.go:499`](https://github.com/kserve/kserve/blob/9df4d3da9c24b02a5605ba36320f44221705719d/pkg/controller/v1alpha2/llmisvc/controller.go#L499) and [`controller_setup_odh.go:50`](https://github.com/opendatahub-io/kserve/blob/2b03e46a6e0da008742b6805a6a6049d631fcd0b/pkg/controller/v1alpha2/llmisvc/controller_setup_odh.go#L50). odh-model-controller [`gateway_controller.go:948`](https://github.com/opendatahub-io/odh-model-controller/blob/7de102594c2bcb13ace531afd25392afe70b4758/internal/controller/serving/llm/gateway_controller.go#L948), [`llm_inferenceservice_controller.go:158`](https://github.com/opendatahub-io/odh-model-controller/blob/7de102594c2bcb13ace531afd25392afe70b4758/internal/controller/serving/llm/llm_inferenceservice_controller.go#L158), [`grid_controller.go:102`](https://github.com/opendatahub-io/odh-model-controller/blob/7de102594c2bcb13ace531afd25392afe70b4758/internal/controller/serving/llm/grid_controller.go#L102).

## Flows

The numbers after a function name are line numbers in the same file.

### A tenant is created

From the `AITenant` to a ready tenant with its servers.

| Read | What to look for |
|---|---|
| [`aitenant_controller.go:147`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/aitenant_controller.go#L147) `Reconcile` | The order: status references, the Gateway check and claim (479), then the namespace (`ensureTenantNamespace`, 434) and the `MaasTenantConfig` (`ensureTenantConfig`, 894) together, admin Roles, status. The default tenant creates namespace and configuration before the Gateway check. |
| [`tenant_controller.go:158`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/tenant_controller.go#L158) `Reconcile` | The second reconciler, on the `MaasTenantConfig`. It builds the platform context and calls the pipeline. |
| [`pipeline.go:59`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/platform/tenantreconcile/pipeline.go#L59) `RunPlatform` | What is rendered and applied for a tenant, and the two readiness checks `MaasAPIDeploymentReady` (578) and `PayloadProcessingEnvoyFilterReady` (610). |
| [`apply.go:20`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/platform/tenantreconcile/apply.go#L20) `ssaFieldOwner` | Server-side apply with forced ownership, and the skip for objects marked as not managed. |
| [`reconciler.go:431`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/tenant/reconciler.go#L431) `Reconcile` | The AGC side on the same object: `preparePraxisOwnerForApply` (591) and `reconcilePraxis` (643). |
| [`extproc.go:186`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/tenant/extproc.go#L186) `sharedExtProcConfig` | The Praxis filter chain as AGC writes it, filter by filter. |

### The hand-off between the payload processor and Praxis

Two files, one per controller, implement the same protocol.

| Read | What to look for |
|---|---|
| [`constants.go:65`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/platform/tenantreconcile/constants.go#L65) `annotations` | The comment block defines the values and who may write each. |
| [`pipeline.go:346`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/platform/tenantreconcile/pipeline.go#L346) `reconcilePayloadProcessingSwitch` | The MaaS side: `cleanupIPPResources` (883), `ensureLegacyMayDeploy` (698), `claimLegacySteady` (726). |
| [`migration.go:60`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/tenant/migration.go#L60) `EnsurePraxisMayDeploy` | The AGC side, with the optimistic claim in `claimPraxisSteady` (82). |
| [`reconciler.go:1454`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/tenant/reconciler.go#L1454) `reconcileNotPraxis` | What AGC deletes when the tenant selects the payload processor, and the finalizer. |
| [`ownership.go:66`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/tenant/ownership.go#L66) `shouldDeletePraxisResource` | The field manager check that keeps AGC from deleting objects of MaaS. |

### A KServe model is published

KServe first, then the lookup of MaaS.

| Read | What to look for |
|---|---|
| [`controller.go:312`](https://github.com/kserve/kserve/blob/9df4d3da9c24b02a5605ba36320f44221705719d/pkg/controller/v1alpha2/llmisvc/controller.go#L312) `reconcile` | The top level: presets are merged, then workload, scheduler and router are reconciled. |
| [`config_merge.go:436`](https://github.com/kserve/kserve/blob/9df4d3da9c24b02a5605ba36320f44221705719d/pkg/controller/v1alpha2/llmisvc/config_merge.go#L436) `reconcileBaseRefs` | How presets and the user spec are combined, and `expandLoRAAdapterMatches` (1181) for the route matches. |
| [`router.go:208`](https://github.com/kserve/kserve/blob/9df4d3da9c24b02a5605ba36320f44221705719d/pkg/controller/v1alpha2/llmisvc/router.go#L208) `reconcileHTTPRoutes` | The managed route (`expectedHTTPRoute`, 358) and referenced routes (`collectReferencedRoutes`, 328). |
| [`scheduler.go:77`](https://github.com/kserve/kserve/blob/9df4d3da9c24b02a5605ba36320f44221705719d/pkg/controller/v1alpha2/llmisvc/scheduler.go#L77) `reconcileScheduler` | The EPP Deployment, its Service and the `InferencePool` (`expectedSchedulerInferencePool`, 393). |
| [`router.go:472`](https://github.com/kserve/kserve/blob/9df4d3da9c24b02a5605ba36320f44221705719d/pkg/controller/v1alpha2/llmisvc/router.go#L472) `updateRoutingStatus` | How `status.addresses` and the model IDs are produced, with `DiscoverURLs` in [`router_discovery.go:137`](https://github.com/kserve/kserve/blob/9df4d3da9c24b02a5605ba36320f44221705719d/pkg/controller/v1alpha2/llmisvc/router_discovery.go#L137). |
| [`router_platform_networking_odh.go:101`](https://github.com/opendatahub-io/kserve/blob/2b03e46a6e0da008742b6805a6a6049d631fcd0b/pkg/controller/v1alpha2/llmisvc/router_platform_networking_odh.go#L101) `reconcileRouterPlatformNetworking` | The ODH additions: `DestinationRule`s for the Istio Gateway, and the `AuthPolicy` precondition in [`router_preconditions_odh.go:51`](https://github.com/opendatahub-io/kserve/blob/2b03e46a6e0da008742b6805a6a6049d631fcd0b/pkg/controller/v1alpha2/llmisvc/router_preconditions_odh.go#L51). |
| [`maasmodelref_controller.go:157`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/maasmodelref_controller.go#L157) `Reconcile` | The MaaS side: backend lookup, then `checkGovernanceAttached` (274) and `deriveModelPhase` (354). |
| [`providers_llmisvc.go:45`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/providers_llmisvc.go#L45) `validateLLMISvcHTTPRoute` | The label lookup, then `GetModelEndpoint` (154), `selectAddress` (264) and `ResolveModelAlias` (330). |

### Access policy and token limit

From the two MaaS resources to the Kuadrant policies.

| Read | What to look for |
|---|---|
| [`maasauthpolicy_controller.go:615`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/maasauthpolicy_controller.go#L615) `Reconcile` | It makes sure the one `AuthPolicy` of the Gateway exists, in `reconcileGatewayAuthPolicy` (1783). The subjects of an access policy are not written into it. |
| [`maasauthpolicy_controller.go:913`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/maasauthpolicy_controller.go#L913) `buildGatewayAuthPolicySpec` | The whole policy: authentication rules, the two calls to `maas-api`, the authorization rules and the response headers. Six hundred lines that define the request contract. |
| [`maassubscription_controller.go:485`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/maassubscription_controller.go#L485) `Reconcile` | Then `reconcileTRLPForModel` (660), which merges all subscriptions of a model into one policy. |
| [`ratetier.go:146`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/ratetier.go#L146) `counters` | The limit names and the counter expression, which decide what shares a budget. |
| [`maassubscription_inferenceobjective.go:316`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/maassubscription_inferenceobjective.go#L316) `resolveFlowControl` | Priority: the pool lookup (`resolveModelInferencePool`, 177) and `buildInferenceObjective` (472). |

### A request at run time

The code that runs per request is small, and most of it is in `maas-api`.

| Read | What to look for |
|---|---|
| [`handler.go:784`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-api/internal/api_keys/handler.go#L784) `ValidateAPIKeyHandler` | Called by Authorino. The lookup is `ValidateAPIKey` in [`service.go:216`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-api/internal/api_keys/service.go#L216). |
| [`handler.go:73`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-api/internal/subscription/handler.go#L73) `SelectSubscription` | Called by Authorino. It always answers 200 and puts the outcome into the body, which the policy then evaluates. |
| [`discovery.go:154-200`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-api/internal/models/discovery.go#L154-L200) | The model list of `GET /v1/models`: models from the informer on `MaaSModelRef`, filtered by readiness and subscription, without a probe of the backend. |
| [`cluster_config.go:130`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-api/internal/config/cluster_config.go#L130) `informers` | What `maas-api` watches, and the lookup of the Gateway Service (240). |
| [`envoy-filter.yaml:4-13`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/config/manifests/praxis-extproc/overlays/odh/envoy-filter.yaml#L4-L13) | Where the filters are placed in Envoy. The comments explain each anchor and the move of the EPP filter (265). |

### An external model

AGC reconciles the two kinds in one file, and the attachment to other Gateways in a second.

| Read | What to look for |
|---|---|
| [`reconciler.go:785`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/controller/reconciler.go#L785) `reconcileModel` | Then `reconcileHomeModel` (835) for the Gateway of the tenant the model lives in. |
| [`reconciler.go:1754`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/controller/reconciler.go#L1754) `applyProviderTransport` | The Service, ServiceEntry and DestinationRule of a provider. |
| [`attachment.go:476`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/controller/attachment.go#L476) `reconcileAttachedModel` | Models attached through `gatewayRefs`, and the status write in `applyModelStatus` (736). |
| [`envelope.go:507`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/envelope/envelope.go#L507) `StrategyFor` | Which credentials AGC can render. |
| [`extproc.go:532`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/tenant/extproc.go#L532) `extprocPostAuthConfig` | The filter chain of the server for external models. |
| [`providers_external.go:66`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/providers_external.go#L66) `ReconcileRoute` | What MaaS reads back: `externalModelGatewayRoutes` (299) and `selectGatewayRoute` (331). |
| [`agc_managed.go:85`](https://github.com/opendatahub-io/ai-gateway-payload-processing/blob/804c4a771a5e54c1b0b143043f4cc5c6bd24a528/pkg/controller/common/agc_managed.go#L85) `IsAGCServed` | How the reconciler inside the payload processor stays away from a model AGC serves. |

### Guardrails

Three components take part.

| Read | What to look for |
|---|---|
| [`reconciler.go:275`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/guardrail/reconciler.go#L275) `Reconcile` | Validation of an `AIGuardrail` and its status. |
| [`check_id.go:24`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/guardrail/check_id.go#L24) `header name` | The header per check, which MaaS imports. |
| [`maasauthpolicy_controller.go:1550`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/maas-controller/pkg/controller/maas/maasauthpolicy_controller.go#L1550) `selectedGuardrailHeader` | How MaaS sets a header per selected check, with the Rego in `selectedGuardrailChecksRego` (1563). |
| [`nemocaller.go:502`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/tenant/nemocaller.go#L502) `compileNemoExtproc` | The `ai_guardrails` filters that read those headers (`nemoFilterEntry`, 572). |

### Authentication for KServe without MaaS, and Grid

odh-model-controller reconciles the Gateway and the service in separate reconcilers.

| Read | What to look for |
|---|---|
| [`gateway_controller.go:94`](https://github.com/opendatahub-io/odh-model-controller/blob/7de102594c2bcb13ace531afd25392afe70b4758/internal/controller/serving/llm/gateway_controller.go#L94) `Reconcile` | The decision table: when the `EnvoyFilter` and the `AuthPolicy` are written or deleted. |
| [`utils.go:398`](https://github.com/opendatahub-io/odh-model-controller/blob/7de102594c2bcb13ace531afd25392afe70b4758/internal/controller/utils/utils.go#L398) `IsExplicitlyUnmanaged` | The label and annotation checks that MaaS relies on for its Gateway. |
| [`kserve_authpolicy_reconciler.go:79`](https://github.com/opendatahub-io/odh-model-controller/blob/7de102594c2bcb13ace531afd25392afe70b4758/internal/controller/serving/llm/reconcilers/kserve_authpolicy_reconciler.go#L79) `anonymous policy` | The route policy for a service with authentication off. |
| [`grid_controller.go:166`](https://github.com/opendatahub-io/odh-model-controller/blob/7de102594c2bcb13ace531afd25392afe70b4758/internal/controller/serving/llm/grid_controller.go#L166) `Reconcile` | The Grid `InferenceProvider`: `desiredPublications` (239) and `reconcileProvider` (481). |

### Installation

One controller in the operator covers the three toggles.

| Read | What to look for |
|---|---|
| [`aigateway.go:252`](https://github.com/opendatahub-io/ai-gateway-operator/blob/1a12632c4e2f05d2dd65c740aac8dcbd9a5c75f1/internal/controller/aigateway/aigateway.go#L252) `initialize` | Which manifest directories belong to which toggle. |
| [`aigateway.go:570`](https://github.com/opendatahub-io/ai-gateway-operator/blob/1a12632c4e2f05d2dd65c740aac8dcbd9a5c75f1/internal/controller/aigateway/aigateway.go#L570) `reportSubModuleStatus` | How the conditions are derived, with `tenantsHealthFromConfig` (512). |
| [`get-manifests.sh:177`](https://github.com/opendatahub-io/ai-gateway-operator/blob/1a12632c4e2f05d2dd65c740aac8dcbd9a5c75f1/hack/scripts/get-manifests.sh#L177) `COMPONENTS` | The pinned commit of every component. |

## Documents that differ from the code

Four documents were found to say something else than the code at the same commit.

| Document | It says | The code |
|---|---|---|
| [`DESIGN.md:827-828`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/DESIGN.md#L827-L828) | AGC does not write any `AITenant`, status included. | The consumer portal reconciler patches a condition on the `AITenant` status, and the RBAC grants it ([`clusterrole.yaml:32-40`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/config/self/rbac/clusterrole.yaml#L32-L40)). |
| [`migration-ipp-to-praxis.md:159`](https://github.com/opendatahub-io/praxis-extproc/blob/5cbb379fd5c5974e8c2a8f6bb60f35e1d297a905/docs/migration-ipp-to-praxis.md#L159) | The plugin `stream-usage-enforcer` of the payload processor has no Praxis filter. | AGC renders a `stream_usage_inject` filter into the chain ([`extproc.go:273-274`](https://github.com/opendatahub-io/ai-gateway-controller/blob/90795f9baf65f84426e0da296702512ebe633984/pkg/tenant/extproc.go#L273-L274)). |
| [`integration-opendatahub-operator.md:59-62`](https://github.com/opendatahub-io/ai-gateway-operator/blob/1a12632c4e2f05d2dd65c740aac8dcbd9a5c75f1/docs/integration-opendatahub-operator.md#L59-L62) | The example sets the field `maas` on the `AIGateway` component. | The field is `modelsAsAService` ([`aigateway_types.go:37`](https://github.com/opendatahub-io/ai-gateway-operator/blob/1a12632c4e2f05d2dd65c740aac8dcbd9a5c75f1/api/components/v1alpha1/aigateway_types.go#L37)). |
| [`controller-architecture.md:119`](https://github.com/opendatahub-io/models-as-a-service/blob/781174786ecd6a981c8ba71ac1f9b737fee11a6c/docs/content/architecture-internals/controller-architecture.md#L119) | The tenant reconciler deploys the platform workloads of a tenant. | The document does not mention AGC, Praxis or the payload processor, so the hand-off and the second controller on the `MaasTenantConfig` are missing from it. |

## Not verified

- The EPP was not read beyond a search for the objective header. Its repository has no entry here.
- opendatahub-operator and the Grid operator were not read.
- The design documents were compared with the code only where a statement was needed for these pages.
