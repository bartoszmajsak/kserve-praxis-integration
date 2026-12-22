# Request routing and reconciliation

Worked example / Proposed behavior.

Tenant `acme` publishes `research/llama`. The client keeps the same URL and model ID. In this example, `llama` uses an endpoint picker (EPP).

## One inference request

A client sends `POST /v1/chat/completions` with `model: llama`. The same Gateway serves both releases. During the [switch](migration.md#the-production-switch), a new request can reach Praxis while an earlier one finishes through the 3.6 processors.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/standalone-dark.svg"><img src="figs/standalone.svg" alt="Praxis checks model access, consults the picker and sends the request to a worker."></picture>

The picker returns a worker address. The response streams through Praxis and Envoy.

### What moves to Praxis

- Praxis enforces MaaS policy and calls the picker. The AI Gateway Controller (AGC) configures the proxy and forwarding route.

### What stays in KServe

- KServe manages the workload, `InferencePool` and EPP.

| Step | RHOAI 3.6 · Envoy + ExtProc | RHOAI 3.7 · Standalone Praxis |
|---|---|---|
| 1 · Ingress | Envoy selects a direct model route on `serve`. | The catch-all on `serve` forwards inference to Praxis. |
| 2 · Access | Kuadrant enforces MaaS authorization and limits. | Praxis reads the model ID from the body. The Praxis Policy Engine (PPE) checks identity, model access and the subscription balance. |
| 3 · Worker selection | Envoy calls the EPP. | Praxis sends the verified priority and fairness ID to the authenticated EPP and requests a worker. |
| 4 · Serving | Envoy connects to the worker. | Praxis verifies worker identity and relays the response through Envoy. Caller credentials never reach the worker. |
| 5 · Completion | Limitador records usage against the subscription’s model limit. | PPE charges once against the shared Redis balance. Praxis reports final usage for telemetry. |

For services without a picker, the proxy sends requests to the workload Service. An ordinary ODH model uses a separate Gateway. The two publication paths are mutually exclusive.

## MaaS API requests

For `GET /v1/models`, the same tenant API Service returns the catalog on both paths. The routing decision moves to Praxis.

| Step | Direct route | Praxis route |
|---|---|---|
| Gateway | Envoy matches the MaaS API `HTTPRoute`. | One AGC route forwards both API and inference requests to Praxis. |
| API access | Kuadrant enforces the MaaS API rules. | Praxis identifies the public API path and enforces its access rules before rewriting the path. |
| Destination | Envoy calls the tenant’s `maas-api` Service. | Praxis calls the same Service over verified TLS. API requests skip model selection, the EPP and token accounting. |

MaaS defines the paths, rewrites, permissions and Service identity. AGC configures the tenant proxy. Praxis authenticates to `maas-api` with its tenant’s workload identity. KServe has no role in API routing.

Preserve the public `GET /maas-api/health` exception and the `/maas-api/v1` rewrite to `/v1`. Reject unknown paths and client-supplied identity headers. Send internal validation requests to the `maas-api` Service without traversing the Gateway.

> [!WARNING]
> **Check anonymous requests.** In the [API rehearsal](cutover.md#retirement-with-the-maas-api), the direct catalog returned HTTP 401. The test proxy lacked MaaS authorization and returned HTTP 200 with an empty list. Verify permissions on each public path before the switch.

## Model publication

KServe can report a Gateway while waiting for pool acceptance. Evaluate backend readiness and publication readiness separately.

1. **KServe** reports the service identity, pool, picker and workload.
2. **MaaS** resolves the claim and served IDs. It generates the tenant [`Policy`](policy-parity.md#policy-ownership) from access rules and subscriptions.
3. **AGC** configures routing in the tenant `Proxy` and references the policy. The Praxis Gateway Controller renders both. The platform still needs evidence of what each process loaded.
4. **MaaS** verifies the active path and policy before reporting availability.

### Policy updates

Suppose a tenant revokes access to `llama`. The policy can change while the [published proxy revision](api.md#where-the-revisions-come-from) stays the same. Confirm that every replica enforces the change and that a denied call reaches no worker and incurs no charge.

Ordinary policy changes should take effect without restarting Pods. During [one scale-up test](cutover.md#controller-rehearsal), ready replicas returned different access decisions. The mechanism for confirming each process and excluding a stale replica remains open.

## Automatic cutover

The RHOAI Operator starts the upgrade when every tenant passes preflight. Route owners reconcile independently. Even on one Gateway, model and API traffic can move at different times.

| When | Who acts | What changes for requests |
|---|---|---|
| One tenant fails [preflight](migration.md#blocked-preflight) | The Operator keeps MaaS and AI Gateway on 3.6 and reports the affected resources. | All direct routes and current allowances remain in use. KServe can upgrade independently. |
| All tenants qualify | `maas-controller` creates each tenant’s `Policy`. AGC creates the `Proxy` and forwarding route. Verify runtime configuration, routing, permissions and quota for every tenant. | The existing model and API routes continue serving. Test the candidate separately. |
| All tenants are ready to switch | AGC sets [`status.dataPlane.mode: Praxis`](api.md#delegation-signal) on each tenant. KServe removes the matching route parents. AGC removes provider routes and MaaS removes the direct API route. | Each Envoy forwards new requests to Praxis as it applies the route changes. Keep earlier streams and their usage reporting on 3.6. |
| All replicas have switched | Verify that earlier requests finished and each final charge was recorded once. Only then may controllers remove their obsolete resources. | Praxis serves inference and the public API. Verify balances and expiry after cleanup. The portal still uses RHCL. |

### Example while AGC waits for Praxis

If a policy update reaches only one of two serving replicas, keep direct routes in place before delegation. After delegation, keep the assignment, prevent the stale process from serving affected requests and [repair Praxis](migration.md#recovery-on-praxis). A later readiness failure cannot restore 3.6 routing.

## Watches and fan-out

These are proposed reconciliation responsibilities. The scope of a change determines which resources need another check. One tenant’s policy edit should leave other tenants and unrelated Gateways alone.

| Event | Who reacts | Bound on work |
|---|---|---|
| Tenant inventory or eligibility changes | The AI Gateway Operator could watch tenants and their dependencies, then repeat the affected checks. | Recheck the inventory during [final preflight](migration.md#final-preflight). A publication or policy can change without an `AITenant` update. |
| Tenant claim or routing assignment changes | ODH KServe watches `AITenant` in the platform namespace. Compare the previous and current `gatewayRef`, `GatewayClaimed`, generation, identity and the delegation signal. | Queue services and shared groups indexed by either Gateway. Ignore unrelated updates such as a portal URL change. |
| Upgrade starts or a controller restarts | Verify the durable Operator decision and synchronize the tenant and service indexes before changing parents. Treat incomplete evidence as [unknown](api.md#dedicated-gateway). | Recheck all affected MaaS Gateways on a cluster transition. Leave unrelated ODH traffic alone. |
| Gateway, listener or UID changes | AGC revalidates the claim, active path and authorized set. KServe indexes effective Gateway references. | Enqueue publications and services on the old and new attachments. Discard observations tied to the previous UID. |
| Ownership metadata changes | ODH reconciles the Gateway and its affected services. | Recheck services on both the previous and current Gateway when the authorization owner changes, even if no model changed. |
| Preset, default or namespace admission changes | Recompute the effective parent and the tenant's authority. | Require admission on the selected listener. Permission on a sibling listener is insufficient. |
| Publication revoked, stopped or deleted | MaaS denies further access. AGC withdraws the entry and confirms the new revision. | Recompute affected aliases and groups. Block stale access even if cleanup is delayed. A replacement object must qualify again. |
| External provider, grant, credential or trust change | AGC reconciles the provider configuration and the status of the affected models. [External models](external-models.md#open-questions) lists the decisions that are still pending. | Recheck affected publications and attachments. Provider changes require no KServe reconciliation. |
| Worker endpoint changes | The EPP updates worker eligibility. | A worker Pod change alone does not rewrite tenant policy. |
| Proxy, policy or serving process changes | Recheck the [active configuration](api.md#where-the-revisions-come-from) for the affected tenant. The runtime reporting mechanism remains open. | Recheck on restarts, scaling and stale observations. A worker endpoint change alone does not change the Praxis replicas. |

### What happens on a fresh publication

Once the tenant has delegated routing, a new model uses the existing forwarding route. KServe publishes the backend, MaaS authorizes the publication and AGC updates the proxy. A model that reuses a deleted model’s name must qualify again.

## Withdrawal and recovery

Revocations must take effect on every path that still admits requests. The platform needs a way to keep a stale process from serving affected traffic while the new policy takes effect. How to enforce this during the transition remains open.

| Event | Required reaction | Completion signal |
|---|---|---|
| A publication is withdrawn. | MaaS denies new access. AGC removes the affected entry, including aliases, and checks replicas. Preserve intentional routing for other group members. | The serving set confirms removal and a new request cannot reach a worker. |
| A model or Gateway is recreated under the old name. | Reject the stale UID. Resolve ownership and revalidate the publication. Never detach the replacement on the old instruction. | Current identities and generations match the new observation. |
| A controller restarts during cutover. | Read the actual ingress target, active revisions, route and policy status. Resume the first incomplete action. Hold destructive cleanup on disagreement. | A repeated reconcile makes no further changes once the intended state is observed. |

See the [API and status fields](api.md) and the [recovery procedure](migration.md#recovery-on-praxis).

## Controller responsibilities

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/ownership-dark.svg"><img src="figs/ownership.svg" alt="Who verifies the claim, assigns routing and confirms the changes to model routes."></picture>

MaaS reports the Gateway claim. AGC records delegation after verifying Praxis, then checks the resulting routes.

### Publication and scheduling

- The model owner publishes the service. The tenant admin checks the scope. The network operator verifies route precedence and the effect of listener changes on active streams.
- ODH KServe reports the backend, preserves direct routing during a confirmed 3.6 hold and omits parents on each Gateway assigned to Praxis.
- MaaS records the exclusive Gateway claim, validates publications and writes the tenant policy.

### Ingress and enforcement

- AGC writes the proxy configuration and forwarding route. The platform operator checks the live path on each Gateway replica.
- The ODH model controller skips tenant inference auth while preserving separately requested Authorino connectivity.
- Istiod continues to program the Gateway. Praxis applies tenant policy and returns usage for accounting.

### Benefits

- **Model configuration survives the upgrade.** The same Gateway ref identifies the tenant and the route spec retains grouping and weights.
- **Upstream KServe stays independent of MaaS.** The ODH distribution translates the verified tenant assignment into a decision for each managed route parent.
- **ODH ownership stays constant.** MaaS owns authorization in both releases. A proxy rollout does not require each ODH controller to identify the proxy.

### Why keep the pool

For services with a picker, the `InferencePool` remains the source for endpoint discovery and scheduling priority. The llm-d picker can discover pods from a selector, but that mode skips the controllers that read `InferenceObjective` and model rewrites. MaaS uses a pool for priority. Consider selector discovery only for deployments that can replace or explicitly forgo those features.

### Changes in KServe

Reconcile the requested parent set independently of workload or scheduler failures. Today those errors can stop reconciliation before route handling. Preserve unrelated parents and report a blocked operation if the desired set cannot be resolved safely. Compare the complete normalized parent list, including removal of a trailing entry.

| Change | Today | Scope |
|---|---|---|
| Read the verified [tenant assignment](api.md#dedicated-gateway) before rendering each managed parent. Keep parents on other Gateways. | KServe copies `sectionName` into a parent reference. | ODH integration with read-only access to `AITenant`. Upstream stays independent of MaaS. |
| Use the same effective parents when reconciling Istio `DestinationRule` resources. | ODH KServe checks [referenced routes and the route it expects to create](https://github.com/opendatahub-io/kserve/blob/671e867f8f399c40dfc2ea1219036ba32b5f8103/pkg/controller/v1alpha2/llmisvc/router_platform_networking_odh.go#L85-L158). | Retain rules required by remaining Istio parents. Remove obsolete rules only after the last dependency is gone. |
| Report actual detachment separately from acceptance. | For a readable pool without a route, KServe leaves the pool condition unset without Gateway refs. With refs it waits for pool acceptance. | Readiness and status |

### Changes in MaaS

MaaS and AI Gateway define the eligibility checks for the RHOAI Operator. `maas-controller` translates access rules and subscriptions into the tenant `Policy`. `maas-api` retains key issuance, key validation and subscription selection. The [delegation field and writer](api.md#delegation-signal) remain open.

| Owner | Current dependency | Required behavior |
|---|---|---|
| `maas-controller` | Publication can become pending when the [model route disappears](https://github.com/opendatahub-io/models-as-a-service/blob/129dd820801f130fa8ee22656f2e2c634d232b6a/maas-controller/pkg/controller/maas/providers_llmisvc.go#L50-L67). A missing route can also remove the `InferenceObjective`. | Resolve the tenant and backend from the validated publication and service status. Preserve priority and the tenant identity sent to the picker. |
| `maas-controller` and `maas-api` | Missing routes can cause `BackendNotReady`, failed subscription selection and rejected API keys. | Use readiness of the active policy for subscription health, catalog visibility, selection and key issuance. Verify each after retirement. |
| `maas-controller` | V2 token limits target model routes. | Report conflicting user-managed routes. Clean up superseded MaaS resources once. Remove RHCL reconciliation for inference and the public API in 3.7. Verify that restarts and new publications cannot recreate retired policies. |
| Praxis and MaaS | Usage logs rely on V2 identity metadata. Usage dashboards read Limitador metrics. | Praxis supplies authenticated identity and final usage. MaaS owns collection, tenant attribution, the usage schema and dashboard compatibility. Keep V2 telemetry for unaffected routes. |

### Changes in AGC

AGC owns the tenant `Proxy` and forwarding `HTTPRoute`. It checks how traffic reaches Praxis before delegation and verifies the active path as each Gateway replica updates.

| Change | Today | Scope |
|---|---|---|
| Reconcile and verify the tenant proxy and forwarding route. | The current selection controls the payload processor. | Proxy and route reconciliation |
| Remove dependencies on V2 payload callbacks. Verify the original credential reaches Praxis and streams include final usage. | The V2 preprocessor reads the model from the body. The postprocessor removes credentials and requests streaming usage. | AGC and MaaS verify Praxis performs these functions for the tenant. |
| Verify every affected publication and the forwarding route. Report when removal is safe. Confirm the result from live parents. | Gateway access is read-only. | AGC supplies evidence to MaaS and retains read-only Gateway access. |
| Keep the portal on RHCL. | AGC reconciles portal routes and their AuthPolicies. | Preserve sign-in and verify portal calls to the migrated API. |

### Changes in the ODH model controller

Respect the authorization owner for each Gateway, even when routing changes without a model edit.

| Change | Today | Scope |
|---|---|---|
| Skip ODH anonymous policies on MaaS attachments and reconcile stale owned exceptions. | Gateway auth and TLS bootstrap are separate. The anonymous path still fetches a route. | Ownership check |
| Requeue affected services when effective authorization ownership changes. | A Gateway owner can change without a service edit. | Ownership changes |

### Dependencies

Rollout depends on controller contracts and runtime checks. The [migration prerequisites](migration.md#prerequisites) cover PPE, TLS, the shared store and revision reporting.

- [`kserve#6694`](https://github.com/kserve/kserve/issues/6694) covers standalone readiness. The referenced forwarding Gateway still needs an explicit contract.
- [`architecture-decision-records#195`](https://github.com/opendatahub-io/architecture-decision-records/pull/195) and [`architecture-decision-records#191`](https://github.com/opendatahub-io/architecture-decision-records/pull/191) need the same tenant switch and a single proxy writer.
- [`ai#2015`](https://github.com/praxis-proxy/ai/issues/2015#issuecomment-7103003997) and [`ai#2468`](https://github.com/praxis-proxy/ai/pull/2468) are relevant to picker connectivity and failure recovery. Verify private CA support, server identity and certificate rotation with the real picker.

## Controller dependencies

Publication, authorization and readiness must remain observable after direct routes disappear.

| Current dependency | Consequence | Required change |
|---|---|---|
| KServe checks pool parents when Gateway refs remain. | The service can stay in `WaitingForGateway` behind a forwarding Gateway. | KServe excludes delegated parents from the pool acceptance check. Direct parents still require acceptance. |
| MaaS looks up the first labeled route. | Publication stalls when that route disappears. | MaaS resolves the tenant from effective references and the backend from service status. |
| A model route owns its token policy. | Removing the route can delete a counter while earlier requests still need it. | MaaS needs a way to preserve the counter through detachment and apply late charges once. Verify the balance and expiry after cleanup. |
| ODH derives a model route name for anonymous access. | A missing route can cause retries. An exception on a shared route could affect the whole tenant. | ODH checks authorization ownership before deriving a route name. |

## Controller work by stage

We mapped what each reconciler has to do for the switch and for the removal of the 3.6 objects, from the code at the linked commits. None of it exists yet. AGC still treats `ext_proc` as the data plane, and no controller writes a tenant `Policy`, a forwarding route or `status.dataPlane`. Nothing was run.

| Stage | `maas-controller` | AGC | ODH KServe | ODH model controller |
|---|---|---|---|---|
| Before the upgrade, safe on 3.6 | Add `status.dataPlane` to `AITenant` and keep AGC's value across status writes. Compute model, subscription, access policy and tenant readiness without the per-model route and the `ext_proc` filter. | Add a durable stage input that replaces the `ext_proc` selection. Register the Praxis types. | Compare the complete parent list. Report status for delegated parents. Add the `AITenant` watch with read-only access. | Stop failing the anonymous route `AuthPolicy` reconcile when the route is gone. |
| Prepare | Write the tenant `Policy`. Exempt the forwarding route from the Gateway `AuthPolicy` and the zero-token default. Admit the proxy to `maas-api`. | Write the tenant `Proxy`, its `NetworkPolicy` and the forwarding route. Exempt the forwarding route from the Gateway-wide `ext_proc` filters. | Admit the proxy in strict `NetworkPolicy` objects. | Treat a claimed tenant Gateway as not managed for its Gateway `AuthPolicy`. |
| Delegate | Delete the direct `maas-api` route. Stop creating per-model `TokenRateLimitPolicy` objects. Keep `InferenceObjective` objects without the route. | Evaluate readiness over all tenants. Set `status.dataPlane`. Detach external model routes. | Omit the delegated Gateway from the managed route. Delete the route when no parent remains. Keep live parents when the evidence is missing or stale. | None. |
| Drain and verify | Keep the 3.6 objects. | Keep the `ext_proc` path with a recorded drain start. Verify each Gateway replica. | Keep the three `DestinationRule` objects. | None. |
| Cleanup | Delete the payload processor objects, the telemetry objects, leftover per-model policies and the `maas-api` backend TLS policy. Delete the Gateway policies last. Record completion per tenant. | Delete listener-level filters first, then the route-level filter, then the `ext_proc` workloads. Keep the credential copies the proxy reads and the portal objects. | Delete the three `DestinationRule` objects. Narrow `NetworkPolicy` peers. | Delete owned route policies whose route is gone. Keep the Authorino TLS `EnvoyFilter`. |

### Findings that cross controllers

- Readiness is computed from objects the switch removes. MaaS tenant readiness requires the [`payload-processing` `EnvoyFilter`](https://github.com/opendatahub-io/models-as-a-service/blob/129dd820801f130fa8ee22656f2e2c634d232b6a/maas-controller/pkg/platform/tenantreconcile/pipeline.go#L648-L700), and model readiness requires the per-model route. This rework has to ship before delegation, and it is safe on 3.6.
- The forwarding route needs two exemptions before it carries a request. The Gateway `AuthPolicy` and the zero-token default apply to every route on the Gateway, and the `ext_proc` filters are inserted for the whole Gateway and [fail closed](https://github.com/opendatahub-io/ai-gateway-controller/blob/59c8aa03ab306f0bd3882700669d3d02fbb2dff4/config/manifests/praxis-extproc/overlays/odh/envoy-filter.yaml#L21-L36). MaaS owns the first exemption and AGC the second.
- The per-model `TokenRateLimitPolicy` is deleted at delegation, not at cleanup, because the model route owns it. Keeping the counters through the drain needs another owner before the detach, or the [reset](migration.md#token-limits-during-a-tenant-switch) is taken at the detach.
- The [`DestinationRule` reconcile](https://github.com/opendatahub-io/kserve/blob/671e867f8f399c40dfc2ea1219036ba32b5f8103/pkg/controller/v1alpha2/llmisvc/router_platform_networking_odh.go#L85-L158) in ODH KServe follows the same parents as the route. Filtering the parents for the route would delete the three rules in the same reconcile, during the drain, so it needs the unfiltered parents until verification.
- Cleanup deletes listener-level `EnvoyFilter` objects on a Gateway that carries Praxis traffic by then. That is a listener change and starts the [listener drain](migration.md#listener-drain-decision), so MaaS and AGC should delete in one window.
- The [ownership analysis](control-planes.md#gaps) covers the findings about the delegation record, the status writer, the KServe parent comparison and the order of AGC's deletes.

### Irreversible steps

The upgrade only moves forward, so each of these steps needs its evidence before it runs.

| Step | Controller | Why the 3.6 state cannot be restored |
|---|---|---|
| Set `status.dataPlane.mode: Praxis` | AGC | KServe detaches on it, and the route and its token policy are deleted. |
| Delete the managed route | KServe | The token policy and its counters are deleted with it. |
| Detach external model routes | AGC | Provider traffic moves to the proxy. |
| Delete listener-level filters | AGC and MaaS | The listener is rebuilt. The `ext_proc` workloads must still exist at that moment. |
| Delete the Gateway `AuthPolicy` | MaaS | A route left on the Gateway would be unauthenticated. It is the last Kuadrant step. |

### Release order

Each release has to be safe if the next one never ships: status first, writers second, destructive steps last.

| Order | Content | Depends on |
|---|---|---|
| 1. Status that reports what is observed | MaaS: `status.dataPlane` in the type and CRD and kept across writes, skipped objects reported, eligibility per tenant. AGC: tenant conditions, cleanup in a safe order with leftovers reported. KServe: exact parent comparison and the `AITenant` watch. AGO: the checks in report-only mode. | Nothing. It changes no behaviour and can ship in a 3.6 z-stream. |
| 2. Praxis writers | MaaS: the tenant `Policy` and its status, the forwarding route exempt from Gateway policies, readiness by mode. AGC: the `Proxy`, the forwarding route, its `NetworkPolicy` and the `ext_proc` exemption. | The status contract on `AITenant`. |
| 3. Delegation | Readiness over all tenants, a recheck of the blockers per tenant, proof that each proxy serves the policy, the durable record, then the mode. KServe detaches. | The KServe comparison fix and watch. Proof per proxy pod from Praxis. |
| 4. Verification and cleanup | A fact that detachment was verified, deletes in a safe order, leftovers reported per tenant. | Delegation. |
| 5. Removal of reversible paths | The selection of the earlier payload processor and its handover fallback, AGC's cleanup when a tenant stops selecting Praxis, and route creation for the older `ExternalModel` kind. | Ships with the Praxis writers. |

### Open pull requests that change this work

States as of 2026-12-18.

- [MaaS 2021](https://github.com/opendatahub-io/models-as-a-service/pull/2021) reverts the Batch path exemption and the Batch creation limit. If it merges, Batch is no longer served on tenant Gateways in 3.7.
- [AGC 312](https://github.com/opendatahub-io/ai-gateway-controller/pull/312), a draft, embeds the Praxis core and creates a placeholder `Proxy` with a static response.
- [ODH KServe 2162](https://github.com/opendatahub-io/kserve/pull/2162) edits the precondition and `DestinationRule` code that the detach uses.
- [KServe 6391](https://github.com/kserve/kserve/pull/6391) splits the managed route into several, so the detach would have to cover each of them.

## Security and privacy considerations

Verify the Praxis server identity using the trust configuration for the deployed Gateway. Praxis applies the [MaaS identity rules](policy-parity.md#identity-and-trust) before routing. Authenticate internal `maas-api` calls using the tenant proxy’s workload identity. Keep them separate from the public API routes.

- Restrict tenant status writes and changes to ownership metadata to trusted controllers. Validate tenant, model and Gateway identities independently of labels.
- Discard client-supplied identity headers. Authorize the model before calling the EPP. Keep caller credentials out of worker and provider requests. Deny new inference if authorization or the active quota store is unavailable.
- Verify TLS to the picker and worker independently. Restrict worker ingress and distribute trusted certificates without copying private keys into status. Never place credentials, prompts or completions in routing metadata.

## References

The [integration decision](decision.md), [API contract](api.md), [request and controller flows](flows.md) and [migration plan](migration.md) cover the topology, proposed interfaces, controller behavior and operator actions.

- The [Gateway API policy attachment pattern](https://gateway-api.sigs.k8s.io/geps/gep-713/) and [Kuadrant policy inheritance](https://docs.kuadrant.io/latest/kuadrant-operator/doc/overviews/auth/) distinguish a policy target from a Gateway listener.
- The [llm-d standalone architecture](https://llm-d.ai/docs/architecture/router/proxy#standalone-mode) explains the separation between a proxy and a picker.
