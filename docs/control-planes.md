# Control plane ownership

Analysis, repositories reviewed 2026-12-21.

Five control planes take part in serving a MaaS tenant. Ownership of objects is sound: each object has one writer. Ownership of status and of decisions is not, and the upgrade to standalone Praxis puts its one irreversible signal into the status that two controllers share.

| Topic | Summary | Detail |
|---|---|---|
| Objects | One writer each, with two documented exceptions | The exceptions are status and metadata of `AITenant` and `MaasTenantConfig`. The [assessment](assessment.md) covers the request path and the conventions between components. |
| Status | Reported per kind, aggregated for tenants only | `Ready` means accepted. Enforcement, the state of each serving pod and the tenant result of AGC are reported nowhere. |
| 3.7 plan | Eight gaps before the switch can be safe | Most concern who records a decision and who can prove a step is complete. None needs a new kind. |

## How the judgements were made

Three reviews read the code at the commits linked below, one each for controller mechanics, API design and operations. We reread the statements marked as such. Nothing was run on a cluster, so every statement about 3.7 behaviour is an inference from 3.6 code and from the [migration decision](migration-adr.md). A gap is something wrong or unsafe as designed. A risk works and is fragile.

## Who writes what

The platform operator installs module operators and writes their configuration object. `ai-gateway-operator` (AGO) installs `maas-controller` and `ai-gateway-controller` (AGC) from pinned manifests. MaaS owns the tenant and what a caller may do. AGC owns what runs in the request path of the tenant Gateway. KServe owns the model.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/control-plane-owners-dark.svg"><img src="figs/control-plane-owners.svg" alt="Objects and status that each operator and controller writes in 3.6, and the four with more than one writer."></picture>

Objects and status by writer in 3.6, and the four objects with more than one writer.

### Operators

- `opendatahub-operator` turns the `DataScienceCluster` into the `Platform` object, one tracker per module and the `AIGateway` spec, because it is the only component that knows the release.
- AGO applies the operand manifests and reports on `AIGateway` status, because the operands are pinned to its build.

### Controllers

- `maas-controller` writes tenant and model status and the Kuadrant policies, because access and quota are MaaS concepts.
- AGC writes the payload processing workloads, the `EnvoyFilter` objects and the external model objects, because it renders the Praxis configuration.
- The KServe controllers write the service status, routes and pools, and depend on neither of the others.

| Object | Writers | What keeps them apart | Judgement |
|---|---|---|---|
| `AITenant` status | `maas-controller`, and AGC for the portal URL and one condition | A rule in an [RBAC comment](https://github.com/opendatahub-io/ai-gateway-controller/blob/59c8aa03ab306f0bd3882700669d3d02fbb2dff4/config/self/rbac/clusterrole.yaml#L32-L40) and one [merge function](https://github.com/opendatahub-io/models-as-a-service/blob/4e7bcfe4e3d34e71e26b3b2ece3ea7512b2837d7/maas-controller/pkg/controller/maas/aitenant_controller.go#L2163-L2191) in MaaS that restores the fields it knows by name. AGC patches under an [optimistic lock with a UID and generation check](https://github.com/opendatahub-io/ai-gateway-controller/blob/59c8aa03ab306f0bd3882700669d3d02fbb2dff4/pkg/consumerportal/portalstatus.go#L90-L129). | Works for two named fields. A field MaaS does not name is replaced on its next write. |
| `MaasTenantConfig` metadata | `maas-controller` and AGC | An annotation protocol with compare-and-swap claims. A tenant admin [may update the object](https://github.com/opendatahub-io/models-as-a-service/blob/4e7bcfe4e3d34e71e26b3b2ece3ea7512b2837d7/maas-controller/pkg/controller/maas/aitenant_controller.go#L1134-L1139). | Works. It has no schema, and it is deleted by the 3.7 plan. |
| `ExternalModel` status | AGC, or the payload processor while it serves the tenant | The selection annotation and the handover state. | Works. The object does not show which controller wrote the status. |
| Envoy filter chain of the Gateway | Istio, Kuadrant, AGC, `odh-model-controller` | Patch priorities and filter names. | Checked by none of the four. Described in the [assessment](assessment.md#objects-with-more-than-one-writer). |
| `AIGateway` | `opendatahub-operator` writes the spec, AGO the status | The spec and status split of the API. | Sound. |

AGC reports nothing for a tenant, and that follows from the split. Its tenant reconciler reconciles `MaasTenantConfig`, which MaaS owns, and its design states that it [never writes `AITenant`](https://github.com/opendatahub-io/ai-gateway-controller/blob/59c8aa03ab306f0bd3882700669d3d02fbb2dff4/pkg/tenant/reconciler.go#L55-L74) apart from the portal fields. The result of the largest set of objects AGC creates is visible in annotations, logs and two Events.

## What reacts to what

A controller reacts to another one through an object the other writes. Most of these reactions are watched. Two rest on a weak signal today, and the two that the 3.7 plan depends on have no reader yet.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/control-plane-reactions-dark.svg"><img src="figs/control-plane-reactions.svg" alt="Which controller reconciles on a change written by another one, and the object that carries the change."></picture>

The object that carries each change from its writer to the controller that reconciles on it.

### Explicit contracts

- The platform operator and AGO exchange the `AIGateway` spec, its conditions and a release.
- MaaS reads the route reference in `ExternalModel` status, a typed field AGC writes.

### Weak or missing

- AGO reads one aggregate from MaaS and treats missing data as healthy.
- MaaS reads that Kuadrant accepted a policy, not that it is enforced.
- KServe has no read of `AITenant`, and AGC has no read of `Proxy` or `Policy` status.

| Reader | Reads | From | Starts a reconcile | Weakness |
|---|---|---|---|---|
| `opendatahub-operator` | `AIGateway` conditions and release | AGO | Yes | The DSC [mirrors the conditions](https://github.com/opendatahub-io/opendatahub-operator/blob/fb533adf79cc3fc775a92497c1a471780e72e51a/internal/controller/modules/modules_controller_actions.go#L617-L655) and never compares the module release. |
| AGO | `Config/default`: `Ready`, `TenantsHealthy` | `maas-controller` | Yes | A missing object, CRD or condition [counts as healthy](https://github.com/opendatahub-io/ai-gateway-operator/blob/75c03df51b2c2612c52595affd9e7fe1d3560043/internal/controller/aigateway/aigateway.go#L571-L653). AGO watches no tenant kind. |
| AGC | `MaasTenantConfig` annotations | `maas-controller` | Yes | The handover protocol. Reversible by design, removed in 3.7. |
| AGC | `AITenant` status | `maas-controller` | Partly | The [predicate](https://github.com/opendatahub-io/ai-gateway-controller/blob/59c8aa03ab306f0bd3882700669d3d02fbb2dff4/pkg/tenant/reconciler.go#L149-L171) admits `gatewayRef` and [deploy readiness](https://github.com/opendatahub-io/ai-gateway-controller/blob/59c8aa03ab306f0bd3882700669d3d02fbb2dff4/pkg/tenant/aitenant.go#L54-L86) only. A change of `GatewayClaimed` alone is dropped. |
| `maas-controller` | `ExternalModel` `status.gateways[].httpRouteRef` | AGC | Yes | A typed contract. Sound. |
| `maas-controller` | Route labels and parents of a model | KServe | Yes | A convention. The 3.7 plan removes the parent that MaaS reads. |
| `maas-controller` | `Accepted` of each Kuadrant policy | Kuadrant | Yes | [Accepted](https://github.com/opendatahub-io/models-as-a-service/blob/4e7bcfe4e3d34e71e26b3b2ece3ea7512b2837d7/maas-controller/pkg/controller/maas/maassubscription_controller.go#L397-L424) is read, `Enforced` is not. |
| `maas-api` | `MaaSSubscription` status | `maas-controller` | Informer | [Authorizes inference](https://github.com/opendatahub-io/models-as-a-service/blob/4e7bcfe4e3d34e71e26b3b2ece3ea7512b2837d7/maas-api/internal/subscription/selector.go#L1404-L1433) from it, without a generation. |
| KServe | `AITenant` status | MaaS and AGC | Planned | Optional watches are [registered at start only](https://github.com/opendatahub-io/kserve/blob/671e867f8f399c40dfc2ea1219036ba32b5f8103/pkg/controller/v1alpha2/llmisvc/controller_setup_odh.go#L49-L105), and KServe is deployed [one runlevel before](https://github.com/opendatahub-io/opendatahub-operator/blob/fb533adf79cc3fc775a92497c1a471780e72e51a/internal/controller/modules/builtin/handlers.go#L74-L84) AI Gateway. |
| AGC | `Proxy` and `Policy` status | Praxis controller | Planned | No reader exists. `Ready` reports the rollout and [explicitly not](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/docs/status-reference.md?plain=1#L247-L285) what each proxy loaded. |

## Status reporting

Status exists at three levels, and only the tenant level is aggregated upwards. An administrator who reads the `DataScienceCluster` sees whether tenants are ready. Whether a model is served, and whether its policy is enforced, has to be read on the model kinds one by one.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/status-reporting-dark.svg"><img src="figs/status-reporting.svg" alt="Where each controller reports status, which status another one reads, and what no status reports."></picture>

Status by level, the reads between levels, and what no status reports.

### Upwards

- `Config/default` reads the `Ready` condition of each tenant and names at most five tenants in a message.
- AGO builds the `AIGateway` conditions from that aggregate and from the operand Deployments.
- The platform operator mirrors those conditions into the `DataScienceCluster`.

### Not reported

- Enforcement: MaaS reads `Accepted`, and `maas-api` authorizes from the result.
- Each serving pod: a rollout is checked, not what each pod loaded. External models are the exception, AGC reads the overlay revision from each pod.
- The tenant data plane of AGC, and the models of a tenant as a whole.

## Changes for 3.7

The plan keeps the split and moves the request path: MaaS writes the Praxis `Policy`, AGC the `Proxy` and one forwarding route, and KServe stops attaching model routes to the tenant Gateway. Each control plane gains work, and the hold is new work in the platform operator. The tiles marked red need a design answer first.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/control-plane-changes-dark.svg"><img src="figs/control-plane-changes.svg" alt="What each control plane adds, changes and deletes for the upgrade to standalone Praxis."></picture>

Additions, changes and deletions by control plane. The note in each header says which.

### New responsibilities

- The platform operator holds one module and reports why. It has no such input today.
- AGO runs the tenant checks. It watches no tenant kind today.
- AGC decides the delegation and proves that each proxy serves the policy.
- KServe reads a MaaS kind for the first time.

### Contracts to agree first

- Which fields of `AITenant` status AGC owns, and how the MaaS writer preserves them.
- Where the delegation is recorded outside status.
- What `Ready` means on Praxis and what `maas-api` reads.

| Stage | Owner in the plan | What says it is done | Exists today |
|---|---|---|---|
| Preflight | `opendatahub-operator` holds, the check code is undecided | An eligibility condition and a list of findings | No. The only input that defers a module is the [runlevel check](https://github.com/opendatahub-io/opendatahub-operator/blob/fb533adf79cc3fc775a92497c1a471780e72e51a/internal/controller/platformmodules/platformmodule_controller_actions.go#L83-L111). |
| Prepare Praxis | `maas-controller` writes the `Policy`, AGC the `Proxy` and the forwarding route | Tenant conditions written by AGC, proof from each proxy pod | Draft [AGC 312](https://github.com/opendatahub-io/ai-gateway-controller/pull/312) creates a placeholder `Proxy`. No tenant status. |
| Delegate routing | AGC decides, KServe acts | `status.dataPlane.mode: Praxis` with a current Gateway claim | No field, no writer, no reader. |
| Switch and drain | KServe detaches parents, Envoy drains | No route but the forwarding route has the tenant Gateway as parent | No. KServe [does not detect a removed parent](https://github.com/opendatahub-io/kserve/blob/671e867f8f399c40dfc2ea1219036ba32b5f8103/pkg/controller/v1alpha2/llmisvc/router.go#L641-L653). |
| Verify completion | AGC | A second fact that detachment was verified | No. The proposed API has one value, set before detachment. |
| Cleanup | Each controller deletes the 3.6 objects it owns | Leftovers reported per tenant | Ownership checks exist. AGC [stops at the first error](https://github.com/opendatahub-io/ai-gateway-controller/blob/59c8aa03ab306f0bd3882700669d3d02fbb2dff4/pkg/tenant/reconciler.go#L1713-L1728). |

## Gaps

Gaps one to three have one cause: the signal that authorizes an irreversible step lives in a status that has two writers and no memory. Four and five follow from removing the Kuadrant logic in one release. Seven is the hold.

| | Gap | Applies to | Smallest change | Basis |
|---|---|---|---|---|
| 1 | **The delegation decision is stored only in status.** `status.dataPlane.mode` records a decision. The `Proxy` and the forwarding route exist before it, so nothing on the cluster lets a controller recompute it. An absent value has to mean both "held on 3.6" and "delegated, status lost". After a restore or an overwritten write, KServe would attach model routes again after the 3.6 policies are gone. | 3.7 plan | AGC records the decision on an object it owns and that a restore returns, such as a label on the forwarding `HTTPRoute`. The status field becomes a projection of that record, with an explicit value for "not delegated". | Three reviews agree. [Type read](https://github.com/opendatahub-io/models-as-a-service/blob/4e7bcfe4e3d34e71e26b3b2ece3ea7512b2837d7/maas-controller/api/maas/v1alpha1/aitenant_types.go#L168-L194), consequence inferred. |
| 2 | **The MaaS status writer removes fields it does not name.** [`updateAITenantStatus`](https://github.com/opendatahub-io/models-as-a-service/blob/4e7bcfe4e3d34e71e26b3b2ece3ea7512b2837d7/maas-controller/pkg/controller/maas/aitenant_controller.go#L2163-L2191) assigns the whole status and restores `consumerPortal` and foreign conditions. AGO applies both operands in [one action](https://github.com/opendatahub-io/ai-gateway-operator/blob/75c03df51b2c2612c52595affd9e7fe1d3560043/internal/controller/aigateway/aigateway_controller.go#L257-L260), so a 3.6 `maas-controller` can still hold its lease while AGC 3.7 writes the mode, and each of its writes would drop it. | 3.7 plan, mechanism in code today | Start from the live read and copy only MaaS-owned fields onto it. Mark `conditions` as a map list. Add a transition rule that keeps `Praxis` one-way. AGC writes only when a condition that only a 3.7 MaaS writes is current. | Read in code, reread by us. The rollout sequence is inferred. |
| 3 | **The KServe trigger joins two facts that share no version.** `GatewayClaimed` carries the tenant generation. The mode carries neither a generation nor a Gateway. After a tenant moves to another Gateway both can be true about different Gateways, and KServe would detach routes before a forwarding route exists. AGC gates on [`Ready`](https://github.com/opendatahub-io/ai-gateway-controller/blob/59c8aa03ab306f0bd3882700669d3d02fbb2dff4/pkg/tenant/aitenant.go#L54-L86), KServe on the claim. | 3.7 plan | `status.dataPlane` carries `observedGeneration` and the namespace, name and UID of the Gateway. The writer of the mode uses the predicate KServe uses. | Read in code, consequence inferred. |
| 4 | **The 3.6 request path has no reconciler before delegation.** The plan keeps the 3.6 routes serving until every tenant passes readiness and removes the Kuadrant writers from the 3.7 controllers. In that period a lowered limit or a revoked group does not reach the path that serves requests, and one tenant that cannot finish preparation keeps the whole cluster there. | 3.7 plan | Keep the 3.6 writers active per tenant until that tenant is delegated and delete the code one release later. Otherwise report such edits as not enforced, set a deadline with an alert and document the manual action. | Inferred from the decision. No 3.7 code exists. |
| 5 | **No controller owns the default deny on the tenant Gateway after cleanup.** In 3.6 [`gateway-default-deny`](https://github.com/opendatahub-io/models-as-a-service/blob/4e7bcfe4e3d34e71e26b3b2ece3ea7512b2837d7/deployment/base/maas-controller/policies/gateway-default-deny.yaml#L28-L50) and the Gateway `AuthPolicy` cover every route. After cleanup enforcement exists only behind the forwarding route. Any other route on the Gateway, from KServe after a lost status or from a user, would reach a model without identity or quota. | 3.7 plan | `maas-controller` keeps one static Gateway-level deny policy, and the forwarding and portal routes carry their own policy. | Inferred. That such a route is served unauthenticated was not run. |
| 6 | **No step of the removal is reported as complete.** Three controllers delete 3.6 objects. Each can prove that it owns what it deletes. None can prove that the step before it finished, because KServe has read-only access and reports nothing, and the mode is set before detachment. | 3.7 plan | Each deleting controller lists the routes on the tenant Gateway immediately before its delete. AGC publishes a second fact, "detachment verified", and the Gateway policy goes last. | Read in code for the ownership checks, the sequence is inferred. |
| 7 | **The hold has no decider and no place to report.** The platform operator has [no input that holds one module](https://github.com/opendatahub-io/opendatahub-operator/blob/fb533adf79cc3fc775a92497c1a471780e72e51a/internal/controller/platformmodules/platformmodule_controller_actions.go#L83-L111) and no read access to tenant kinds. The AI Gateway module is [configured from the DSC](https://github.com/opendatahub-io/opendatahub-operator/blob/fb533adf79cc3fc775a92497c1a471780e72e51a/internal/controller/modules/types.go#L328-L339), not the DSCI. While held only 3.6 pods run, and they cannot run 3.7 checks or write a 3.7 status schema. The DSCI would [report release 3.7](https://github.com/opendatahub-io/opendatahub-operator/blob/fb533adf79cc3fc775a92497c1a471780e72e51a/internal/controller/dscinitialization/dscinitialization_controller.go#L192-L204). | 3.7 plan | The module tracker controller runs the 3.7 AGO image as a check-only Job and reads the result. Findings and an eligibility condition go on `PlatformModule/aigateway`, with a "held" reason mirrored to `Platform`, DSCI and DSC. Missing or unknown means held. | Read in code, reread by us. |
| 8 | **KServe cannot act on the signal reliably.** Optional watches are [registered at start](https://github.com/opendatahub-io/kserve/blob/671e867f8f399c40dfc2ea1219036ba32b5f8103/pkg/controller/v1alpha2/llmisvc/controller_setup_odh.go#L49-L105), so on a fresh install or when AI Gateway is enabled later KServe has no informer for `AITenant`. Route parents are compared with [`DeepDerivative`](https://github.com/opendatahub-io/kserve/blob/671e867f8f399c40dfc2ea1219036ba32b5f8103/pkg/controller/v1alpha2/llmisvc/router.go#L641-L653), so a removed parent is not a change. | 3.7 plan, mechanism in code today | A watch that does not depend on the CRD at start. An exact comparison of managed parents and a delete path for a route with no parent left. | Read in code, reread by us. |
| 9 | **`Ready` means accepted, and `maas-api` authorizes from it.** `MaaSSubscription` is active when its limits are [accepted](https://github.com/opendatahub-io/models-as-a-service/blob/4e7bcfe4e3d34e71e26b3b2ece3ea7512b2837d7/maas-controller/pkg/controller/maas/maassubscription_controller.go#L397-L424), and `MaaSAuthPolicy` stays active after enforcement is lost. The Praxis conditions prove publication and rollout, so mapping them onto `Ready` would carry the gap into 3.7. | Today | [MaaS 2010](https://github.com/opendatahub-io/models-as-a-service/pull/2010) for access. Condition types that name what was observed, with enforcement `Unknown` until each proxy reports. | Read in code. |
| 10 | **AGC cleanup can leave a fail-closed filter without a server.** The cleanup deletes [workloads before filters](https://github.com/opendatahub-io/ai-gateway-controller/blob/59c8aa03ab306f0bd3882700669d3d02fbb2dff4/pkg/tenant/reconciler.go#L1739-L1775) and [stops at the first error](https://github.com/opendatahub-io/ai-gateway-controller/blob/59c8aa03ab306f0bd3882700669d3d02fbb2dff4/pkg/tenant/reconciler.go#L1713-L1728). In 3.7 it runs for every tenant in the same period. | Today, larger in 3.7 | Delete the filters first, continue past an error and report leftovers per tenant. | Read in code, reread by us. |

The API review proposes one further step for the first three gaps: `maas-controller` writes `status.dataPlane` in the same update as `GatewayClaimed`, copying the record from AGC's route. Every 3.7 status write would then carry an explicit mode, and gap three would not arise. This changes the writer named in the decision, so it is listed here as an open choice.

## Risks

These work as designed and fail under a condition the plan can meet.

| Risk | Detail | Basis |
|---|---|---|
| The cleanup of 3.6 operator objects cannot tell modules apart | The one-time migration [deletes every 3.6 object of 18 kinds](https://github.com/opendatahub-io/opendatahub-operator/blob/fb533adf79cc3fc775a92497c1a471780e72e51a/internal/controller/modules/modules_controller_actions_legacy.go#L64-L130) once [every tracker reports 3.7](https://github.com/opendatahub-io/opendatahub-operator/blob/fb533adf79cc3fc775a92497c1a471780e72e51a/internal/controller/modules/modules_controller_actions_legacy_gate.go#L18-L55). Under a hold it waits, which is safe. A hold that lets the held module count as done would delete the 3.6 `ai-gateway-operator`. | Read in code, reread by us |
| Nothing bounds a hold | Without OLM `Upgradeable` the next minor can be installed on a held cluster, and the 3.6 cleanup is marked for removal once upgrades from 3.6 end. | Read in code, consequence inferred |
| The proxy image is not in the related image chain | The Praxis controller reads [`RELATED_IMAGE_PRAXIS`](https://github.com/praxis-proxy/gateway-controller/blob/500718ebf0b44a7f7a08218de9b3289714e4838e/pkg/controller/aigateway/image.go#L17-L31) and falls back to a public registry. The platform operator does not pass it. A disconnected cluster would not finish preparation. | Read in code |
| Handover annotations are an API without a schema | Names and values are defined in both repositories, and an unrecognized value selects Praxis. The 3.7 plan deletes the protocol. No new signal between controllers should go into an annotation on the other controller's object. | Read in code |
| Aggregates are read without a generation and open on missing data | [`TenantsHealthy`](https://github.com/opendatahub-io/models-as-a-service/blob/4e7bcfe4e3d34e71e26b3b2ece3ea7512b2837d7/maas-controller/pkg/controller/maas/self_deployment_controller.go#L1324-L1392) reads tenant `Ready` without a generation and names tenants only in a message. Acceptable for health, wrong as an upgrade gate. | Read in code |
| AGC tests against a copy of the MaaS CRD | The copy lacks `consumerPortal`, the field AGC writes. With a mismatch in the pinned pair the API server would accept a mode write and store nothing. | From the API review, not reread by us |
| `maas-controller` reads the parent KServe removes | Model readiness and the tenant of a model without a tenant reference come from the route parent. The replacement has to run before the first mode write. | From the controller review, not reread by us |
| The stages can be followed in logs only | AGC has no tenant status, and none of the three controllers that execute the switch registers a metric of its own. | Read in code |
| A restore brings back tenants that never passed the checks | Preflight runs before the module rollout. The recheck in AGC before each mode write is the only gate for a restored tenant. | Inferred |

## Sound parts of the design

The criticism above does not apply to these, and the fixes build on them.

| Property | Why it holds |
|---|---|
| One writer per object | Every generated object has one controller that writes its spec. The exceptions are status and metadata of two tenant kinds, and both are documented. |
| The platform operator and AGO have an explicit contract | `AIGateway` spec and status, a release echo and a tracker per module. The platform operator compares generations. |
| KServe does not depend on MaaS or AGC today | It watches none of their kinds. The 3.7 plan adds the first dependency, and it is read-only. |
| Deletes prove ownership | MaaS and AGC delete by derived name, label, field manager and a UID or resourceVersion precondition. |
| The pattern for a second status writer exists | AGC's portal writer [checks UID and generation and patches under a lock](https://github.com/opendatahub-io/ai-gateway-controller/blob/59c8aa03ab306f0bd3882700669d3d02fbb2dff4/pkg/consumerportal/portalstatus.go#L90-L129). The same pattern fits tenant conditions. |

## Not verified

- Nothing was run. No 3.7 code exists for the Praxis `Policy` writer, the forwarding route, the mode write, the hold or the KServe read, in any repository or open pull request we found.
- That a route on the tenant Gateway without a policy is served unauthenticated after cleanup.
- That the 3.6 MaaS branch has no `GatewayClaimed` condition, which the API review reports for the downstream branch.
- How a restore tool treats status on these kinds.
- Whether the 3.6 AGO service account can read everything a check-only run needs.
