# MaaS upgrade and recovery

Operator guide / Proposed procedure.

All MaaS tenants on a cluster upgrade together. Traffic moves as the Gateways apply route changes. Cleanup waits for every 3.6 request to finish and every billable request to have one confirmed charge.

| Topic | Summary | Detail |
|---|---|---|
| Preflight | Check every tenant | One blocker keeps both control planes on 3.6 for the entire cluster. Other components can upgrade independently. |
| Cutover | Verify Praxis first | Keep serving on 3.6 during preparation. Delegate routing only when every tenant passes its checks. |
| Recovery | Repair on Praxis | After the upgrade starts, retry incomplete work and preserve completed assignments and charges. |

## Upgrade boundary

The [cluster upgrade](migration-adr.md#decision) moves MaaS and AI Gateway to 3.7 together. Keep their 3.6 controllers and dependencies running until every existing `AITenant`, including the default tenant, qualifies. How ODH KServe distinguishes a 3.6 hold from an upgrade in progress after a restart or restore remains open.

Engineering and QE [qualify the supported configurations](acceptance.md#release-qualification). Preflight compares each installation with that set. Report every affected tenant, resource, reason and remedy. Hold the upgrade if a configuration is unsupported or cannot be verified.

> [!WARNING]
> **The live switch still needs validation.** The platform must keep the installed 3.6 processors and counters available for outstanding requests. The 3.7 release cannot recreate that path. How to retain those dependencies through controller replacement remains open.

## Final preflight

The RHOAI Operator checks every tenant. The AI Gateway Operator deploys both `maas-controller` and AGC, so it could run the final check before replacing either controller. Compare each tenant’s Gateway, model publications, authentication settings and subscriptions with the [eligibility criteria](migration-adr.md#upgrade-eligibility). Include external providers and shared allowances.

| Finding | Who acts | Required response |
|---|---|---|
| Unqualified deployment | Release engineering and QE | Report the missing capability or unverified build. Keep MaaS and AI Gateway on 3.6. An admin cannot correct a missing product feature by editing a tenant. |
| Custom or locally modified `EnvoyFilter` on a tenant Gateway | Gateway administrator | Remove the custom filter or restore the modified platform filter to the configuration the 3.6 controller generates for this tenant. Leave unchanged platform filters in place. |
| Planned [usage reset](#when-balances-cannot-transfer) | RHOAI Operator | Warn admins during preflight. Identify affected subscriptions and explain that resetting usage can increase the remaining allowance until the current window expires. |

### Candidate checks

These findings come from a review of controller code and the 3.6 guidance. They still need validation on an upgrade.

| Finding under review | Why it matters | How it can be detected |
|---|---|---|
| Custom or locally modified Kuadrant `AuthPolicy`, `TokenRateLimitPolicy` or `RateLimitPolicy` | Rules defined only in Kuadrant may be missing from the Praxis policy generated from MaaS resources. | Review policies targeting the tenant Gateway or its inference routes, including policies without a management annotation. Compare their rules with the access and limits configured in MaaS. |
| Resources marked `opendatahub.io/managed=false` | The controller may have skipped updates to a filter or policy. Some resources, such as the `payload-processing-plugins` ConfigMap, carry this annotation by default. | Compare the live configuration with what the 3.6 controller generates for the tenant. |
| `payload-processing-type: ipp` on a `MaasTenantConfig` | The tenant may rely on a legacy processor feature that Praxis handles differently. | The annotation on `MaasTenantConfig`. |
| Dashboards and alerts that use the Prometheus `subscription` label | Queries for [token usage or Gateway latency by subscription](policy-parity.md#usage-metrics-and-logs) may return no data. The default MaaS and Portal dashboards use Loki usage logs. | Check `Config.spec.usageMetricsDashboard` for the optional legacy dashboard. Review custom PromQL queries in the cluster. Administrators can identify external dashboards and alerts. |
| Restrictive `NetworkPolicy` | A rule that admits the Gateway may exclude the tenant proxy. The upgrade may need an administrator to change the policy. | A heuristic over the policies that select model and `maas-api` pods. |
| Manually installed `batch-auth` and `batch-ratelimit` policies | These policies from the 3.6 Batch guide may still apply to Gateway traffic. Batch stays on its existing path. | By name. The 3.6 Batch path still needs them, so they cannot be removed before the upgrade. |
| External provider on a cluster with a cluster-wide proxy | Praxis cannot connect to a provider [through an HTTP proxy](external-models-plan.md#egress-and-the-cluster-wide-proxy). | The status of `proxies.config.openshift.io/cluster` and the `ExternalProvider` endpoints. A transparent proxy is not visible there. |

### Changes during preflight

The AI Gateway Operator reconciles the cluster-scoped `AIGateway/default-aigateway` resource. It can watch `AITenant` but currently reads aggregate tenant health from MaaS `Config`. A healthy tenant can still use an unsupported configuration.

A tenant, Gateway, publication or grant can change after the last scan. A watch event may arrive too late. Until cutover, recheck affected configurations or temporarily refuse conflicting writes. Before upgrade start, a new blocker keeps both components on 3.6. During preparation, it delays delegation while the issue is corrected on 3.7. Apply stops and revocations immediately.

The platform’s shared upgrade gates require admin acknowledgment and can block other modules. A [hold](#blocked-preflight) must let KServe upgrade while both 3.6 controllers continue reconciling. Verify how to retain those controllers and their dependencies before relying on the hold. [Preflight and hold in the operators](#preflight-and-hold-in-the-operators) describes what the operator code provides today.

## Preflight and hold in the operators

The hold belongs to the platform operator: it leaves the AI Gateway module on 3.6 while a tenant is blocked, and the other modules upgrade. We read the platform operator and the AI Gateway Operator (AGO) at the linked commits to see what a hold and a preflight can build on. Neither exists today, and nothing was run.

| Component | Exists today | Missing for the hold |
|---|---|---|
| Platform operator, module rollout | A tracker per module. The tracker controller [defers a module](https://github.com/opendatahub-io/opendatahub-operator/blob/fb533adf79cc3fc775a92497c1a471780e72e51a/internal/controller/platformmodules/platformmodule_controller_actions.go#L83-L111) until the earlier runlevels are ready. KServe is at runlevel 31 and AI Gateway at [runlevel 32](https://github.com/opendatahub-io/opendatahub-operator/blob/fb533adf79cc3fc775a92497c1a471780e72e51a/internal/controller/modules/builtin/handlers.go#L74-L84). | An input that defers one module for another reason, and a rule that the runlevels after it treat a held module as settled. |
| Platform operator, upgrade gates | An administrator acknowledges a gate in the [`odh-upgrade-acks`](https://github.com/opendatahub-io/opendatahub-operator/blob/fb533adf79cc3fc775a92497c1a471780e72e51a/pkg/controller/gates/gates.go#L24-L33) ConfigMap. An open gate [blocks provisioning for every module](https://github.com/opendatahub-io/opendatahub-operator/blob/fb533adf79cc3fc775a92497c1a471780e72e51a/pkg/controller/provision/gates_action.go#L86-L136). | It cannot hold MaaS and AI Gateway alone, so it does not fit this hold. |
| Platform operator, reporting | The `DataScienceCluster` [mirrors the `AIGateway` conditions](https://github.com/opendatahub-io/opendatahub-operator/blob/fb533adf79cc3fc775a92497c1a471780e72e51a/internal/controller/modules/modules_controller_actions.go#L617-L655). The `DSCInitialization` [records the operator release](https://github.com/opendatahub-io/opendatahub-operator/blob/fb533adf79cc3fc775a92497c1a471780e72e51a/internal/controller/dscinitialization/dscinitialization_controller.go#L192-L204). | A reason that says the module is held. A held cluster would report release 3.7. The operator also has no read access to tenant kinds. |
| AGO | It reconciles `AIGateway/default-aigateway`. Its role may read [tenants](https://github.com/opendatahub-io/ai-gateway-operator/blob/75c03df51b2c2612c52595affd9e7fe1d3560043/config/rbac/role.yaml#L555-L565) and [`EnvoyFilter` objects](https://github.com/opendatahub-io/ai-gateway-operator/blob/75c03df51b2c2612c52595affd9e7fe1d3560043/config/rbac/role.yaml#L615-L625). Its upgrade step [calls an empty function](https://github.com/opendatahub-io/ai-gateway-operator/blob/75c03df51b2c2612c52595affd9e7fe1d3560043/internal/controller/aigateway/aigateway_upgrade.go#L27-L53). | A set of checks, [watches](https://github.com/opendatahub-io/ai-gateway-operator/blob/75c03df51b2c2612c52595affd9e7fe1d3560043/internal/controller/aigateway/aigateway_controller.go#L192-L233) on tenant kinds, and a step in front of the apply of MaaS and AGC. |

### How the hold would work

With the module deferred, the 3.6 AGO Deployment stays in place with its 3.6 manifests, so it keeps reconciling the 3.6 `maas-controller` and AGC. We infer this from the deferral, which leaves the Deployment untouched. An AGO image carries [one set of operand manifests](https://github.com/opendatahub-io/ai-gateway-operator/blob/75c03df51b2c2612c52595affd9e7fe1d3560043/Dockerfile#L31-L53), which is why the hold has to be decided outside AGO.

A 3.6 pod cannot run 3.7 checks. The checks can run in the platform operator, in a check-only run of the 3.7 AGO image that the tracker controller starts before it rolls the Deployment, or in a 3.6 z-stream that publishes a condition. The second keeps the tenant checks with the team that owns the tenant kinds. The findings then belong on the module tracker, because the `AIGateway` status keeps its 3.6 schema while the module is held.

The AI Gateway module is [configured from the `DataScienceCluster`](https://github.com/opendatahub-io/opendatahub-operator/blob/fb533adf79cc3fc775a92497c1a471780e72e51a/internal/controller/modules/types.go#L328-L339), and its rollout is decided by the tracker controller, so the input for the hold belongs there. The [ownership analysis](control-planes.md#gaps) lists the hold as a gap.

### Version skew during a hold

KServe 3.7 runs next to MaaS and AI Gateway 3.6 for as long as the hold lasts. We compared the 3.6 and 3.7 branches of the downstream platform operator.

- The `AIGateway` type is the same on [3.6](https://github.com/red-hat-data-services/rhods-operator/blob/bd3cfeba0fe572ecb1d49e63933650c5ba5b508a/api/components/v1alpha1/aigateway_types.go) and [3.7](https://github.com/red-hat-data-services/rhods-operator/blob/13842b63e4289ecb7ef66217f42c53a6f138ea8e/api/components/v1alpha1/aigateway_types.go), so the 3.7 platform operator writes a spec the 3.6 AGO understands.
- The install mechanism differs. In 3.6 the `Platform` controller [renders and applies](https://github.com/red-hat-data-services/rhods-operator/blob/bd3cfeba0fe572ecb1d49e63933650c5ba5b508a/internal/controller/modules/modules_controller.go#L51-L76) the module operators itself. In 3.7 it creates trackers, and a one-time step [deletes the 3.6 operator objects](https://github.com/opendatahub-io/opendatahub-operator/blob/fb533adf79cc3fc775a92497c1a471780e72e51a/internal/controller/modules/modules_controller_actions_legacy.go#L64-L130) once [every tracker reports 3.7](https://github.com/opendatahub-io/opendatahub-operator/blob/fb533adf79cc3fc775a92497c1a471780e72e51a/internal/controller/modules/modules_controller_actions_legacy_gate.go#L18-L55).
- Under a hold the AI Gateway tracker does not report 3.7, so that step waits and the 3.6 operator objects of all modules stay. This is safe, and administrators should be told.
- A hold that lets the held module count as upgraded would delete the 3.6 AGO Deployment and its RBAC. The hold has to keep that step waiting, or exclude the module from it.
- While the module is held, no controller renders the 3.6 operator manifests, so the AGO Deployment and its RBAC are not restored if someone changes them (inferred).
- Not checked: the 3.7 dashboard against the 3.6 `maas-api`, and a cluster that is still held when the next minor release arrives.

## Prerequisites

While 3.6 is serving, move legacy clients to the shared tenant URL and verify that no callers depend on per-model paths. Keep hostnames, credentials and model IDs unchanged. Record known good routing, access, quota and telemetry for comparison.

Use a [qualified deployment and build](acceptance.md#release-qualification). Test every KServe publication and [external provider](external-models.md#provider-checks-before-delegation) in the tenant. Include the configured identity providers, guardrails, weighted groups, LoRA and models with and without an endpoint picker.

Rehearse the target builds with the Praxis Policy Engine (PPE), shared Redis, multiple replicas and the deployed certificate chain. Include a failed preflight and a restart during a partial switch. The [kind experiments](cutover.md) identify failure modes to reproduce on the supported platform.

| Owner | Prerequisite | Evidence required |
|---|---|---|
| RHOAI Operator | Check all tenants and identify which components still require RHCL. | Verify both versions remain pinned during a hold. Retain RHCL for the 3.6 stack, the portal and any other consumers. Report only applicable dependencies. |
| KServe | Publish backend and scheduler details independently of the route. Honor [routing delegation](api.md#agc-and-kserve) across reconciles and restarts. | Verify 3.6 routing during the hold and suppression of delegated parents after migration. Retain Gateway identity, pool and EPP. |
| Platform and ODH | Verify that ODH KServe can read tenant status in the platform namespace. Only trusted controllers may update status. | Withhold claim information and restart KServe. No affected parent may appear or disappear until the claim is resolved. |
| MaaS | Define API paths, rewrites, access rules and the treatment of each shared allowance. | Verify API and model access independently. Confirm policy isolation with AI Gateway. Warn admins before any planned usage reset. |
| AGC and Praxis | Verify the forwarding route, policy and backend selection for each tenant. | Require evidence of what [each process loaded](api.md#where-the-revisions-come-from) before automatic delegation. Recheck after a reload or scale-up. |
| AGC and MaaS for external models | Prove [provider admission and parity](external-models.md) without the old per-model route. | Verify provider selection, conversion, credentials, grant withdrawal and accounting on every affected attachment. An unsupported publication blocks upgrade start. |
| AI Gateway | Verify route precedence, policy isolation and the [effective listener drain](#listener-drain-decision). | Rehearse route creation, detachment and cleanup under load. Include delayed responses, reused connections and other routes on the Gateway. |

### Listener attachment and filter changes

`sectionName` controls route attachment. A filter change can reach other listeners on the same Gateway. Identify which Envoy pods carry live traffic before changing the last pool attachment.

A parent without `sectionName` can attach to every compatible listener. Check all current attachments. If a test listener would attract existing routes, use an isolated target for rehearsal. Model owners keep their references.

- On a shared listener, allow the required model, MaaS API and AGC route namespaces. Restrict competing matches and validate publication separately. A dedicated forwarding listener can limit `allowedRoutes` to AGC.
- Check the actual namespace, listener, hostname, protocol and permissions for each route. MaaS currently compares Gateway name and namespace.
- Inspect the rules loaded by every Envoy. AGC filters target Gateway workloads and Kuadrant derives predicates from request matches. If using two listeners, test the same host and path on both.

## Upgrade sequence

The RHOAI Operator repeats [preflight](#final-preflight) against the current inventory. Notify tenant admins of any planned [usage reset](#when-balances-cannot-transfer) before starting.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/migration-stages-dark.svg"><img src="figs/migration-stages.svg" alt="The 3.6 routes serve traffic through preparation. New requests move to Praxis as each replica switches. Cleanup follows the last 3.6 charge."></picture>

All tenants must qualify before the upgrade starts. Each Gateway replica can apply the new routes at a different time.

### Before delegation

- The Operator upgrades MaaS and AI Gateway automatically once every tenant qualifies.
- `maas-controller` creates each tenant’s `Policy`. AGC creates the `Proxy` and forwarding route. Each `NetworkPolicy` owner allows the required proxy traffic. Check the [forwarding path](#verifying-the-candidate) and current reports from every serving process before moving any tenant.

### Delegation and cleanup

- AGC sets `status.dataPlane.mode: Praxis` on each tenant. ODH KServe detaches matching model parents. AGC removes direct provider routes. MaaS removes the direct public API route.
- Verify that all serving Envoy replicas forward to Praxis, earlier requests have finished and charges are final before [removing obsolete resources](migration-adr.md#cleanup-of-obsolete-resources).

### Blocked preflight

Keep MaaS and AI Gateway on 3.6 for all tenants. Distinguish a missing product capability from a configuration an administrator can change. Repeat preflight after corrections.

For example, a preflight report for tenant `acme` could read “Custom `EnvoyFilter` `acme-headers` modifies Gateway `openshift-ingress/acme-gw`. Remove this filter to proceed with the upgrade to 3.7.”

### Recovery on Praxis

Once the upgrade starts, recovery proceeds on 3.7. Identify which resources changed and where new requests actually go.

1. Before delegation, retain direct routes while repairing the candidate configuration. Recheck changed claims, grants, backends and policy.
2. During a partial switch, preserve completed assignments. Compare live parents and Gateway replicas with the intended configuration. Retry only incomplete changes. A pending deletion still counts as an attachment.
3. After delegation, repair affected Praxis replicas. Prevent stale access while restoring service. A missing tenant status or an unhealthy proxy cannot authorize a return to 3.6.
4. Before cleanup, verify requests, balances, expiry and portal access. Never replay inference, repeat a quota reset or restore an older balance over newer charges.

## Draining the old path

Check each Gateway replica for new requests that still use 3.6. Then account for every request that started there. A successful response from Praxis says nothing about an earlier stream on the same connection.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/drain-dark.svg"><img src="figs/drain.svg" alt="One HTTP/2 connection carries an old stream and a new request to different listeners."></picture>

In a [two-listener transport experiment](cutover.md#what-survived-the-switch), a new request reached the second backend at 2.292 s. An earlier stream on the same HTTP/2 connection finished at 95.033 s. The measurements illustrate overlap. The drain deadline remains open.

### Routing on each replica

- Observe the selected target at every edge replica. Check new and reused HTTP/1.1 and HTTP/2 connections. A TCP port change alone left old connections sending new requests to the previous listener.

### Outstanding requests and usage

- Correlate outstanding requests and usage with the old tenant attachment. Include queued work, streaming and delayed responses, cancellations and provider calls. Keep the old policy effective through settlement.

### Cleanup criteria

These examples show how the cleanup decision depends on traffic and usage. How to collect this evidence across replicas and restarts, and who reports it, remain open.

| Observation | All new requests use Praxis | Earlier requests and charges complete | Operator decision |
|---|---|---|---|
| Replica still on 3.6 | False | Unknown | Reconcile the remaining direct matches. Include any requests this replica still accepts in the 3.6 total. |
| Open stream | True | False | Keep the original processors and counters available until the response finishes and usage arrives. |
| Usage pending | True | False | The response finished. Keep its counter until the final debit is confirmed. |
| Missing evidence | Unknown | Unknown | Defer cleanup. Recover the last verified assignment and check the current routes, requests and charges. |
| Settled | True | True | Remove obsolete 3.6 resources. Verify that balances, expiry and portal protection survive cleanup. |

Include queued requests, cancellations, delayed usage and provider calls. Check routing on fresh and reused connections. A [shared filter change](cutover.md#kuadrant-on-the-direct-listener-only) can also affect streams that already use Praxis.

### Orphaned resources

Compare the 3.6 inventory with the resources still in use. Each 3.7 controller removes obsolete objects it can identify as its own. Leave customer-managed objects and shared dependencies in place. Report any uncertain ownership or remaining dependencies for review. After reconciliation, verify that retired resources stay absent and that the portal and tenant proxy still work.

## Token limits during a tenant switch

A model’s 3.6 token policy depends on its `HTTPRoute`. Detaching a parent can remove the policy and its counter before usage arrives. Deferring the controller’s cleanup step alone cannot protect a counter that disappears with the route.

Preserve each configured limit and charge each billable request once on the path that accepted it. During overlap, Limitador and PPE must account for the same allowance. [Reusing Redis counters](policy-parity.md#reusing-limitador-counters) is under investigation.

### One subscription, one model, one user

Consider a 1,000-token hourly allowance. A 3.6 stream starts before the switch but reports its usage after the first Praxis request. The table shows the expected remaining balance if both paths share the original window.

| Event | Debit | Remaining | Check |
|---|---|---|---|
| Prior usage on 3.6 | 800 | 200 | Record the original expiry. |
| Another 3.6 request completes | 50 | 150 | A different stream is still open. |
| Praxis serves a new request | 30 | 120 | PPE uses the existing allowance. |
| The earlier stream reports final usage | 20 | 100 | Apply the late charge once. Preserve the 30 tokens already spent on Praxis. |
| Cleanup and a controller restart | 0 | 100 | Keep the same expiry. Never restore a previous balance. |

### When balances cannot transfer

If reuse proves infeasible, identify affected subscriptions and warn admins before a one-time reset. Resetting at 150 tokens remaining would make 850 extra tokens available. Historical usage still belongs to the original requests.

Product and MaaS will decide how a reset treats late 3.6 charges once the Redis investigation concludes. Retrying an upgrade must preserve subsequent charges. An unavailable store or missing counter cannot authorize a reset.

## The production switch

The proposed topology keeps one Gateway and listener. A catch-all forwards inference and the public API to Praxis once the more specific matches disappear. Use it only after the [shared listener checks](acceptance.md#shared-listener-qualification) pass.

### Before attaching a route

- AGC checks hostnames, paths, headers, aliases and API rewrites. A tenant-specific catch-all can take precedence over hostless routes. Verify the effective matches before exposing the route.
- MaaS and AI Gateway check that the portal stays protected and that requests to Praxis reach it with the intended identity and no 3.6 inference charge.
- The network operator checks [listener changes](#listener-drain-decision) during attachment, detachment and cleanup. Even adding an unused route can affect existing streams.
- **Publication owners.** Check stopped, revoked and unknown models on the candidate before exposing it. A stopped service can lose its direct route at any time. The catch-all must not serve it.

### Verifying the candidate

While the direct match wins, a successful request to the public URL can exercise only the 3.6 path. A probe to a Praxis replica tests its policy and backend selection but skips Envoy. Neither observation establishes the full forwarding path.

Compare two approaches during rehearsal. Production cutover still requires current reports from every serving Praxis process.

- Send restricted test traffic through Envoy to Praxis. Verify that the test uses the same TLS, routing and policy as the production path.
- Inspect the configuration on each Gateway replica and probe each Praxis replica directly. Identify failures that only an end-to-end request can reveal.

In both cases, exercise the tenant URL on every Gateway replica after detachment.

### Ingress choices

A second listener can serve test requests if the network operator restricts access to test clients. In the example below, `serve` and `trial` use distinct ports. A separate selector preserves the public URL. Both listeners can still share Envoy filters.

| Exposure | How clients reach the new path | When to use it |
|---|---|---|
| HTTP-aware selector | Switch between `serve` and `trial` per request. Verify host, identity, paths and upstream TLS. | Use when an existing HTTP edge can select the listener. Verify new requests on reused HTTP/2 connections. |
| Port or TCP pool switch | Change the target for new connections. Existing connections can continue sending new requests to the old listener. | Only with verified connection retirement. Do not remove a parent based on a successful probe from a new connection. |
| Existing OpenShift Route | Where a Route already fronts a multi-port Service, select the candidate Service port through [`spec.port.targetPort`](https://docs.redhat.com/en/documentation/openshift_container_platform/4.19/html/network_apis/route-route-openshift-io-v1). | Optional adapter. Verify termination, port mapping, route ownership, convergence and reused connections. Endpoint discovery in [MaaS #1936](https://github.com/opendatahub-io/models-as-a-service/pull/1936) does not perform the switch. |
| One Gateway and one listener | Detach the direct matches after verifying Praxis. The catch-all becomes the winning route. | Preferred if active streams, quota and other routes remain protected throughout the change. |

In the [two-listener experiment](cutover.md), 24 long responses finished across preparation, promotion and rollback. A separate early-retirement exercise returned 17 HTTP 404s on reused connections through the port switch. The separate HTTP edge Gateway moved reused connections to the new path before detachment and returned no errors in that exercise. Repeat the same checks on the installed ingress.

> [!WARNING]
> In the two-listener alternative, an API route without a listener name may attach to both listeners. Verify which match wins for every API path before exposing a second listener.

## Policy continuity

MaaS and AI Gateway must qualify the shared listener on the supported Red Hat Connectivity Link (RHCL) build. Verify the transition as well as the final configuration. During convergence, both paths can accept requests from the same subscription.

Keep the dependencies of outstanding 3.6 requests available. A request sent to Praxis must bypass the old payload processors, Authorino and the Limitador service. Verify that the 3.7 controllers retain portal protection when they stop reconciling RHCL inference policies.

**Operator dependencies.** Platform engineering updates DataScienceCluster installation checks and RHOAI Operator warnings to reflect remaining RHCL consumers. Removing the old inference policies must preserve the portal and other users. Document optional RHCL removal only for clusters with no remaining dependency. The migration never uninstalls RHCL.

With a `TokenRateLimitPolicy` that specifies no rates, Kuadrant can still send checks and reports to Limitador. A successful request or an unchanged counter alone cannot demonstrate isolation.

| Traffic | Owner | Required behavior |
|---|---|---|
| 3.6 inference | MaaS | Let active requests finish on 3.6. Keep Limitador available until all charges settle. |
| 3.7 inference | Praxis and MaaS | PPE enforces the subscription using shared Redis. Deny unknown or revoked models and exhausted subscriptions before inference. |
| Public MaaS API | MaaS and AGC | Move with inference. Retain endpoint permissions, rewrites and the health exception. Skip the picker and inference token charges. |
| Portal and OAuth callbacks | AGC | Keep `/maas-portal` on RHCL. Verify sign-in, callbacks and protected pages. Test portal calls to the migrated MaaS API separately. |
| Other routes | AI Gateway and route owners | Preserve protection on new or edited routes from the first request, including overlapping matches, reconciliation and recovery. |

### If isolation fails

If migrated requests still call RHCL services or sibling protections fail, MaaS and AI Gateway must qualify a different attachment or Gateway topology. Block upgrade start until it passes. If the failure appears after start, [keep traffic isolated](#recovery-on-praxis) and correct the configuration on 3.7.

If another route can serve before its protection applies, exclude that Gateway from the shared-listener design. Narrower matches alone cannot protect future routes. Moving policies to individual routes would require a way to prevent traffic until each route is protected.

## Listener drain decision

With [Gateway-level Kuadrant policies](cutover.md#gateway-level-kuadrant-policies), both attaching the forwarding route and detaching a model route triggered an Envoy listener drain. Streams still active when the timer expired were interrupted. Check every route on the same proxies, including traffic already on Praxis.

| Check | Required evidence |
|---|---|
| Bound the requests | Enforce a maximum request lifetime across affected paths, including queueing, delayed first bytes and streaming. Require an effective listener drain longer than that maximum plus a safety margin. Verify that the draining chain stops admitting new work. |
| Confirm platform support | Use a sufficient default or a supported configuration. The [managed OpenShift Gateway controller](#gateway-support-on-openshift) does not support tuning this value through Gateway infrastructure annotations. |
| Rehearse on the target platform | Change the route under load. Include streaming, delayed responses, reused HTTP/2 connections and unrelated models. Check full responses, usage and accounting on every replica. |
| If the bound is unavailable | Establish that the change leaves active streams intact or qualify [independent proxies](#deferred-cleanup-or-independent-proxies). If neither approach works, assess a [planned pause](#planned-pause) before the upgrade starts. |

The [longer drain experiment](cutover.md#longer-drain-on-one-listener) preserved responses while a counter disappeared before final usage. Verify [accounting](#token-limits-during-a-tenant-switch) separately.

### Planned pause

If the shared Gateway and independent proxies cannot preserve active requests, evaluate a planned interruption. Before starting the upgrade, stop admitting new requests on all affected paths, let existing requests finish and confirm final charges. Reopen only after verifying routing, access and accounting on Praxis.

This alternative needs a tested way to stop admission without interrupting active streams. Until one is available, an installation that cannot switch live stays on 3.6.

## Who configures drain?

Envoy starts its drain timer when the listener changes. Waiting longer before cleanup leaves the timer unchanged. Check the deployed value on each replica.

| Change | Owner | What protects active calls? |
|---|---|---|
| Change model and API routes | Route owners and AGC | Test the exact attachment, removal and cleanup under load. Keep the serving path and accounting for earlier requests available. |
| Change an Istio listener or its filters | Network operator | Verify the [effective listener drain](#listener-drain-decision) on every replica. Account for active streams on sibling routes. |
| Replace a Praxis replica | Platform operator and Praxis | Stop sending new work to the outgoing instance. Confirm active calls and usage have finished before terminating it. |
| Upgrade exceeds the window | Platform operator | Escalate the incomplete step. Preserve active requests and charges while repairing the 3.7 configuration. |

### What needs to drain on Praxis?

Test ordinary configuration reloads separately from process restarts. During restart, the reviewed Pingora runtime allows **at most five seconds** after graceful connection shutdown begins, regardless of the overall timeout. Drain before `SIGTERM`. Verify usage delivery and HTTP/2 reuse on the deployed build.

## Gateway support on OpenShift

Confirm the supported settings for the customer’s Gateway controller before planning a change. An effective default may already cover bounded requests.

| Gateway owner | Support status | What to verify |
|---|---|---|
| Mesh administrator · OpenShift Service Mesh 3.3 | Red Hat lists [Gateway API ingress and ProxyConfig](https://docs.redhat.com/en/documentation/red_hat_openshift_service_mesh/3.3/html/release_notes/ossm-release-notes-feature-support-tables) as generally available. The Red Hat Istio 1.28.10 implementation can pass the annotation to Envoy. | The [workload annotation](https://istio.io/latest/docs/reference/config/annotations/#ProxyConfig) and the [ProxyConfig resource](https://istio.io/latest/docs/reference/config/networking/proxy-config/) have different fields. Confirm support for the exact override and verify its effective value on each proxy. |
| Ingress Operator · OCP 4.22 `openshift-default` | The [OpenShift Gateway API guide](https://docs.redhat.com/en/documentation/openshift_container_platform/4.22/pdf/ingress_and_load_balancing/configuring-ingress-cluster-traffic) documents infrastructure annotations for load balancers. The Ingress Operator team confirmed that setting `proxy.istio.io/config` through Gateway infrastructure annotations to tune `drainDuration` is unsupported for `openshift.io/gateway-controller/v1`. | Measure the deployed default. Test cleanup with requests that outlast that window. If any live path would break, isolate it or defer the change. Leave managed resources under operator control. |

### Upstream Istio experiment

The same [Gateway infrastructure](https://istio.io/latest/docs/tasks/traffic-management/ingress/gateway-api/) annotation reached both Envoys in the Istio 1.30.5 transport test and the 1.32.1 integrated test. It required a rollout. The managed OpenShift controller does not support this override.

```yaml
spec:
  infrastructure:
    annotations:
      proxy.istio.io/config: '{"drainDuration":"120s"}'
```

**Where supported, configure listener drain before migration.** Changing [Istio proxy configuration](https://istio.io/latest/docs/reference/config/istio.mesh.v1alpha1/#ProxyConfig) requires a rollout. Verify the effective duration on every serving replica. Pod shutdown has a separate setting, `terminationDrainDuration`. Rehearse that rollout independently.

### Choosing a value

Derive the value from the enforced request lifetime plus operational margin. Include streamed responses and time before the first byte. A workload percentile or idle timeout cannot bound a request that keeps producing tokens.

A finite timer cannot guarantee completion for unbounded streams. A new stream can start just before a listener update. Isolate the change from live traffic or defer the change.

## What changes at the edge

In the two-listener alternative, an existing HTTP edge can preserve `https://tenant.test/v1/chat/completions` while changing the destination port. The proposed single-listener switch requires no edge port change.

The [retirement test](cutover.md#retirement-with-the-maas-api) sent all paths to Praxis through one edge rule. This example scopes the switch to explicit public paths.

### 1 · Select one backend for the tenant

One edge rule switches inference and the public MaaS API together. This example shows two paths. Include every supported public path and alias in the deployment. Send internal API calls directly to the `maas-api` Service.

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata: {name: public}
spec:
  parentRefs: [{name: edge, sectionName: public}]
  hostnames: [tenant.test]
  rules:
  - matches:
    - path: {type: Exact, value: /v1/chat/completions}
    - path: {type: Exact, value: /v1/models}
    backendRefs:
    - {name: acme-gw-istio, port: 9443}
```

| Stage | Tenant listener | What to verify |
|---|---|---|
| 3.6 baseline | Direct · 443 | Verify model and API paths. Check the original charge and expiry. |
| 3.7 target | Praxis · 9443 | Verify the destination on fresh and reused connections. Confirm existing streams finish on the original path. |

Edge replicas can update at different times. A [transport experiment](cutover.md) reached different backends on consecutive requests over one connection. Check all replicas before cleanup.

### 2 · Keep the tenant listeners in place

Istio exposes `acme-gw-istio` on both ports. The 120-second override below illustrates the upstream experiment. **Omit it on managed OpenShift.** The two-listener AGC test used 45 seconds.

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata:
  name: acme-gw
  annotations:
    networking.istio.io/service-type: ClusterIP
spec:
  gatewayClassName: istio
  infrastructure:
    annotations:
      proxy.istio.io/config: '{"drainDuration":"120s"}'
  listeners:
  - name: serve
    hostname: tenant.test
    protocol: HTTPS
    port: 443
    tls: {mode: Terminate, certificateRefs: [{name: tenant}]}
    allowedRoutes:
      namespaces:
        from: Selector
        selector:
          matchExpressions:
          - key: kubernetes.io/metadata.name
            operator: In
            values: [default, models, providers]
  - name: trial
    hostname: tenant.test
    protocol: HTTPS
    port: 9443
    tls: {mode: Terminate, certificateRefs: [{name: tenant}]}
    allowedRoutes:
      namespaces: {from: Same}
```

Only AGC’s forwarding route attaches to `trial` for this hostname. The example puts it in the Gateway namespace. On `serve`, KServe manages model routes and MaaS manages the [direct API route](flows.md#maas-api-requests).

### Direct · KServe

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata: {name: llama, namespace: models}
spec:
  parentRefs: [{name: acme-gw, namespace: default, sectionName: serve}]
  hostnames: [tenant.test]
  rules:
  - matches:
    - path: {type: Exact, value: /v1/chat/completions}
      headers: [{type: Exact, name: x-gateway-model-name, value: llama}]
    backendRefs: [{group: inference.networking.k8s.io, kind: InferencePool, name: llama}]
```

### Forwarding · AGC

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata: {name: forward, namespace: default}
spec:
  parentRefs: [{name: acme-gw, sectionName: trial}]
  hostnames: [tenant.test]
  rules:
  - backendRefs: [{name: acme-proxy, port: 8080}]
```

The [forwarding rule](https://gateway-api.sigs.k8s.io/reference/api-types/httproute/) covers every path on the tenant hostname. Praxis selects the API or inference backend and rejects unknown paths. Verify the active configuration on each replica. Restrict access to internal ports and derive model identity from trusted inputs.

### 3 · Keep the public edge and upstream TLS stable

Both Gateway Services are internal in this lab. The client connects to the edge Service using the public hostname. The platform supplies the TLS Secret `tenant` and the CA ConfigMap `tenant-ca`. The [BackendTLSPolicy](https://gateway-api.sigs.k8s.io/guides/user-guides/tls/) makes the edge validate the tenant Gateway for both upstream ports.

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata:
  name: edge
  annotations:
    networking.istio.io/service-type: ClusterIP
spec:
  gatewayClassName: istio
  listeners:
  - name: public
    hostname: tenant.test
    protocol: HTTPS
    port: 443
    tls: {mode: Terminate, certificateRefs: [{name: tenant}]}
---
apiVersion: gateway.networking.k8s.io/v1
kind: BackendTLSPolicy
metadata: {name: acme-gw}
spec:
  targetRefs:
  - {group: "", kind: Service, name: acme-gw-istio}
  validation:
    caCertificateRefs:
    - {group: "", kind: ConfigMap, name: tenant-ca}
    hostname: tenant.test
```

### If the client connects directly to the tenant Gateway

Keep the existing public listener. Verify every inference and API match. The [single-listener test](cutover.md#single-listener-fallback) showed that a competing header match can split traffic.

## Deferred cleanup or independent proxies?

With a separate edge, traffic can switch before direct routes are removed. With a single listener and a catch-all, removing the winning match is itself the switch. Only the remaining processors, policies and related resources can be retained for outstanding work.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/retirement-dark.svg"><img src="figs/retirement.svg" alt="Two alternatives with a separate edge. Only a path through independent proxies avoids the old Gateway’s listener updates."></picture>

Both [comparison runs](cutover.md) used one HTTP edge and a stand-in Service for Praxis. Changing a listener can affect traffic on other listeners of the same Envoy process.

### 1 · Deferred cleanup

- The network operator moves new requests at the edge. Route owners retain the original dependencies until earlier requests and charges finish.
- Changing the shared Envoy configuration later can still interrupt Praxis streams. Check the effect of the final removal.

### 2 · Independent proxies

- The network operator keeps the public endpoint on an independent edge and forwards new requests directly to the Praxis Service.
- AGC and MaaS verify TLS identity, access, limits and accounting on the new path. Confirm that requests cannot bypass policy when the old Gateway leaves the path.
- A separate edge requires additional capacity. Both paths still need a consistent allowance during the transition.

In the transport control, all 16 long calls failed at a 45-second drain when the edge forwarded through the original Gateway’s second listener. All 16 completed when the edge bypassed those pods. A second listener can still serve rehearsal traffic.

## Migration acceptance tests

Run the [acceptance tests](acceptance.md) on the target platform. Compare each publication against its own 3.6 baseline. Include incomplete responses, time to first token, access decisions and final charges across both paths.
