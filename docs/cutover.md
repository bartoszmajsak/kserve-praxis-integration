# Stream completion during migration

Migration spike / kind.

A longer Envoy drain let 95-second streams finish during a route change. The direct token counter still disappeared while requests were active.

| Topic | Summary | Detail |
|---|---|---|
| Route deletion · 45 s drain | 0 of 4 finished | Both models lost streams after HTTP 200. |
| Route deletion · 120 s drain | 4 of 4 finished | Every stream delivered usage, `[DONE]` and a complete HTTP response. |
| Rollback · both settings | New quota window | The direct counter restarted before the previous hour expired. |

**Scope.** The rollback experiments kept both data planes available. The [3.7 upgrade proposal](migration-adr.md#decision) requires recovery on Praxis once the upgrade starts.

## Longer drain on one listener

One Gateway served the same hostname and HTTPS port on two Envoys. Each had two streams open, one for `llama` and one for `orca`. Removing the direct `llama` route sent new calls to the Praxis catch-all. `orca` stayed direct.

| Change | Active llama path | 45 s drain | 120 s drain |
|---|---|---|---|
| No change | Direct | 4 of 4 | Not run |
| Remove the direct route | Direct | **0 of 4** | **4 of 4** |
| Restore the direct route | Praxis | **0 of 4** | **4 of 4** |
| Retire the route after a separate switch | Praxis | Not run at 95 s | **4 of 4** |

Each removal or restoration changed the shared Kuadrant rule set. Both Envoys drained one filter chain. With a 45-second drain, each stream stopped after the first event. With 120 seconds, every stream finished on its original path. All 40 short calls sampled around each change finished.

> [!WARNING]
> **Accounting needs a separate solution.** The direct `llama` counter disappeared before usage arrived. On rollback its window restarted. At 120 seconds the balance read 880 before deletion and after rollback, yet the expiry moved forward.

**Separate short-stream failure.** Before retirement, a one-second Praxis response delivered usage and ended cleanly without `[DONE]`. All 48 repeats included it. The cause remains open.

Upstream Istio 1.32.1 on kind ran shipped AGC filters, stock Kuadrant, standalone Praxis and the PPE token quota plugin. The test used HTTP/1.1, synthetic workers and separate route limits. It excluded shared subscriptions and Gateway authorization. [Choose a supported drain](migration.md#listener-drain-decision) from the enforced request lifetime. The 120-second setting was experimental.

## Gateway-level Kuadrant policies

With an `AuthPolicy` and a `TokenRateLimitPolicy` on the Gateway, attaching the forwarding route and detaching a model route each changed the Kuadrant Wasm configuration on both Envoy replicas. At the default 45-second drain, 0 of 4 active 65-second streams finished in each test. The tests used Istio 1.32.1, Kuadrant 1.5.5 and Service backends.

With Kuadrant 1.6.2, adding a POST match interrupted all four streams with the Gateway policies in place. Without those policies, all four finished. Changing only the `backendRef` left the listener unchanged and all four streams finished in each direction.

## Single listener fallback

In the earlier 65-second test at the default 45-second drain, the direct routes matched the exact chat path and model header. The Praxis route matched `PathPrefix /`. A separate, more specific POST match let the operator switch traffic before retiring the direct route.

| Action | New llama calls | Active streams finished | Direct llama counter |
|---|---|---|---|
| Leave both direct routes in place | Direct | 4 of 4 | Charged 12 tokens |
| Switch by deleting the direct route | Praxis | **0 of 4** | Disappeared |
| Switch by adding a more specific POST match for llama | Praxis | **4 of 4** | Charged 12 tokens |
| Retire the direct route with llama already on Praxis | Praxis | **0 of 4** | Disappeared |

**Switching first.** The POST match kept the listener intact, but Kuadrant still matched the path and model. Two six-token Praxis calls reduced the direct balance from 988 to 976. The longer-drain run reproduced this debit. Retiring the old route then changed the listener.

**Rollback experiment.** Withdrawing the POST match preserved all four streams. Recreating a deleted route interrupted all four at the 45-second drain.

## Policy selection on one listener

Envoy can forward a request to Praxis while Kuadrant still selects the model route’s policy. For equal paths, [Kuadrant sorts matches without a method first](https://github.com/Kuadrant/kuadrant-operator/blob/v1.6.2/internal/gatewayapi/types.go#L80-L92). The [Wasm filter](https://github.com/Kuadrant/wasm-shim/blob/v0.14.2/src/kuadrant/pipeline/factory.rs#L175-L200) uses the first matching entry.

A unit simulation of Kuadrant 1.4.7, 1.5.3, 1.6.2 and main at `c75bce89` produced the same selections. It exercised match ordering only.

| Request and routes | Selected policy source |
|---|---|
| `POST /v1/chat/completions` with the model route and an equal-path POST match | Model route |
| Same request after model route removal, with or without the temporary match | Forwarding route |
| `POST /v1/embeddings` with an exact forwarding match and only a model header rule | Forwarding route even before removal |

Without a route limit, inference could inherit the [MaaS zero-token default](https://github.com/opendatahub-io/models-as-a-service/blob/7e975c22e95dfe11f00ab29a9b99191b02adc97b/deployment/base/maas-controller/policies/gateway-default-deny.yaml#L41-L51). HTTP 429 is a prediction. The simulation did not run policy inheritance or Limitador. The two-listener experiment scoped that default to `serve`. Verify the [single listener](acceptance.md#single-listener-rehearsal) after removal.

## Kuadrant on the direct listener only

**A local operator change preserved four active Praxis streams.** Both runs used the same routes and policies. The model and API routes, Gateway authorization and default deny targeted `serve`. The sole route on `trial` forwarded to Praxis.

| Operator | Kuadrant rules on serve | Kuadrant rules on trial | Streams completed |
|---|---|---|---|
| Stock · no change | 7 | 7 | 4 of 4 |
| Stock · remove model route | 7 to 6 | 7 to 6 | **0 of 4** |
| Experimental · no change | 7 | None | 4 of 4 |
| Experimental · remove model route | 7 to 6 | None | **4 of 4** |

The stock operator loaded the same rules on both ports despite `sectionName`. Each Envoy drained two filter chains. All four streams broke after 46.8 seconds.

The experimental build installed Wasm only on the direct port. Each Envoy drained one filter chain. The `trial` configuration stayed unchanged. All four streams finished at 65 seconds. Deleting the API route and then both policies preserved another four streams per step.

### What remained on the Praxis listener?

AGC inserts its preprocessor and postprocessor around Kuadrant. Both disappeared from `trial` with Wasm. The static picker filter remained, but only the direct model route enabled it. Praxis called the picker itself.

Direct anonymous inference returned HTTP 401 on both replicas in both runs. The matched comparison kept the direct port condition. Without that condition, all four streams finished in a repeat with the patch.

A separate test used only the direct model token limit. Two requests on each path charged 12 tokens to the direct counter, then zero through Praxis, then 12 on return. This test omitted MaaS authorization and shared subscription balances.

### Which versions share the behavior?

Kuadrant 1.5.0 through 1.5.5 and 1.6.0 through 1.6.1 share the same Wasm filter builder. Versions 1.5.5 and 1.6.1 both rendered a Gateway match without a port restriction. The live traffic comparison used upstream main and a local patch on Istio 1.32.1.

> [!WARNING]
> **Prepare before cutover.** Installing the patch changed the Praxis listener itself. The test used distinct ports on one hostname. The prototype falls back to shared configuration when policies apply on both ports. Verify the loaded filters before admitting traffic.

## Retirement with the MaaS API

In a separate run with stock Kuadrant, the authorization and default deny policies targeted the entire Gateway. The edge sent all traffic to `trial`. Praxis forwarded API requests to `maas-api` over TLS. The direct listener `serve` retained one model route and the six MaaS API rules.

Each step started four new 65-second inference streams through Praxis. Cleanup was cumulative. The Gateway authorization and default deny policies stayed in place through both route deletions.

| Change on the direct path | Kuadrant rules per listener | Streams completed | Response duration |
|---|---|---|---|
| Keep both routes | 8 | **4 of 4** | 65.01 to 65.05 s |
| Remove the model route, keep the API | 7 | **0 of 4** | 46.98 to 46.99 s |
| Remove the API route | 1 | **0 of 4** | 46.85 s |
| Remove both Gateway policies | Filter removed | **0 of 4** | 46.63 to 46.64 s |

### Why keeping the API did not help

Each route deletion changed the Kuadrant rules on both listeners. Both Envoy replicas updated in place and drained the old filter chains. The Praxis forwarding route stayed unchanged. No pods restarted.

Clients received HTTP 200 and one event, then lost the stream before usage and `[DONE]`. Timing matched the 45-second drain. Fresh inference and API health probes succeeded in every step. The test did not measure continuous availability.

The API route and direct policies applied only to `serve`. This test used the MaaS API, shipped AGC filters, Istio 1.32.1 and a synthetic model. It excluded MaaS and KServe reconciliation.

> [!WARNING]
> **API access still needs verification.** The test Praxis configuration lacked MaaS authorization. Anonymous `GET /v1/models` returned an empty list with HTTP 200 through Praxis and HTTP 401 on the direct path. Verify [equivalent access rules](flows.md#maas-api-requests) before promotion.

## Controller rehearsal

Ready replicas disagreed on whether to allow the same request. The Proxy reported `Ready=True` and the Policy reported `Programmed=True`, but two replicas allowed requests that two others denied.

Two streams started on `serve` before cutover and two on `trial` after cutover. All four survived rollback. Each finished on its original path with usage, `[DONE]` and a complete HTTP response.

### Policy changes during scale-up

After the controller published a deny rule for `llama`, direct probes to both existing Praxis replicas still reached the worker for at least 103 seconds. A separate scale-up repeated the policy change with two existing replicas and added two more.

| Ready replicas | Original pair | New pair |
|---|---|---|
| 2 · before the change | Both allowed | Absent |
| 4 · deny rule published | Both allowed | Both denied with HTTP 403 |
| 2 · allow restored and Pods replaced | Removed from service | Both replacements allowed |

Only the Policy revision changed. The replicas disagreed in both probe rounds. Check [what each replica loaded](api.md#where-the-revisions-come-from) before admitting traffic. The test did not isolate file propagation from runtime reload.

### Scope of the evidence

The spike exercised the Praxis Gateway Controller and shipped AGC filters with two Envoy replicas per Gateway, Istio 1.32.1, an llm-d picker and synthetic workers. It did not cover MaaS or KServe reconciliation. The [optional policy’s service selection](api.md#optional-routing-policy) was a prototype.

## Policy isolation on two listeners

Each stage sent one JSON and one streaming request for `llama`. Together they used 12 tokens. The table shows the tokens charged to the direct Limitador counter. The expected value during the Praxis stage was zero.

| Kuadrant policy target | Direct | Praxis | After rollback |
|---|---|---|---|
| Direct HTTPRoute | 12 | 12 | 12 |
| Gateway listener `serve` | 12 | 12 | 12 |
| Same listener with a destination port condition | 12 | 0 | 12 |

The stock operator scoped the policy attachment to `serve`, but generated request predicates still matched Praxis traffic. The port condition used the port from `serve`. Listeners sharing a port need another way to distinguish requests.

### What needs verification

**Only the direct debit was measured.** The test excluded shared subscription balances. Check denials, usage and [remaining allowance](migration.md#token-limits-during-a-tenant-switch) on the target installation.

### Per-service routing experiment

A separate edge classifier moved `llama` while keeping `orca` direct despite a conflicting client header. Standalone provider routing remains untested.

## Direct streams and filter order

**Earlier control.** A 12-second direct stream overlapped a 17-second Praxis stream. Both finished through rollback. The direct limit applied only to port 443.

Without a switch, all eight concurrent direct streams finished in one second each. The limit was 1,000 tokens with no port condition. Four requests omitted the model header and four supplied a conflicting one. The eight requests produced eight picker calls, eight worker calls and 48 tokens in Limitador.

### What ran on the tenant Gateway?

Upstream AI Gateway Controller (AGC) manifests deployed both processors and configured the Gateway. The kind cluster used a locally built manager image with an adjusted pull policy.

Both listeners on both replicas ran the preprocessor, Kuadrant, postprocessor, picker and router in that order. The direct route enabled the picker. Standalone Praxis called the picker itself.

> [!WARNING]
> **The original lab omitted AGC’s picker placement.** That setup delivered usage and `[DONE]` but left HTTP responses open. The timeout did not reproduce with the shipped order.

### What happens on one listener?

In a separate control without AGC, the client sent the model header directly. Istio 1.32.1 had one HTTPS listener, one pool route and one token policy. With the picker before Kuadrant, **3 of 8** responses finished. Moving just the picker immediately before the router gave **8 of 8**. Restoring the original order gave **4 of 8**. Every batch produced eight picker calls, eight worker calls and 48 charged tokens.

### Would upgrading Istio resolve the timeout?

All three Istio builds reproduced the timeout without AGC’s picker placement. Each case used the same worker and URL, eight concurrent streams and six tokens per response against a 1,000-token limit. With policy enabled, only the backend changed. A second route retained the pool. Counts reflect complete responses.

| Istio / Envoy | Pool with policy | Service with policy | Pool without policy |
|---|---|---|---|
| 1.30.5 / 1.38.5-dev | **2 of 8** | 8 of 8 | 8 of 8 |
| 1.31.2 / 1.39.5-dev | **4 of 8** | 8 of 8 | 8 of 8 |
| 1.32.1 / 1.40.3-dev | **3 of 8** | 8 of 8 | 8 of 8 |

The Kuadrant operator, policy module and picker stayed fixed. Limitador counted 48 tokens per policy-enabled batch. Clients received every event, then waited another ten seconds for HTTP completion.

### Which filter runs first?

The Istio 1.32.1 control varied only picker placement. Each batch ran after listener convergence and included eight requests through the edge and eight directly to the tenant proxies.

| Request order | With port condition | Without port condition |
|---|---|---|
| Picker before Kuadrant | 6 of 16 | 3 of 16 |
| Kuadrant before picker | **16 of 16** | **16 of 16** |
| Original order restored | 5 of 16 | 7 of 16 |

Responses traverse the filters in reverse. With the MaaS order, the picker processes the response before Kuadrant accounts for usage. Every group recorded 16 picker calls, 16 worker calls and 96 charged tokens. The precise cause of the earlier stall remains open.

> [!WARNING]
> **Check picker placement on 3.6.** Verify filter order on every replica and check picker calls, charges and full HTTP completion under concurrency.

### Earlier single-replica test

One standalone Praxis process served traffic alongside the shipped AGC filters. The edge used AGC’s preprocessor configuration for per-model selection.

The picker used plaintext gRPC. [Migration acceptance tests](acceptance.md) include subscriptions, authorization, reconciliation, failover and production TLS.

## Does a second listener protect active streams?

In three earlier runs, deleting the last direct pool route on `serve` updated both listeners in place on both Envoys. Both listeners kept a separate `/v1/models` route to a stand-in. In two runs the Kuadrant limit stayed enforced and the filter names stayed unchanged.

All 12 active Praxis streams ended before usage and `[DONE]`, about 47 seconds into a 65-second response. The timing is consistent with the 45-second [Envoy drain after a filter chain update](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/listeners/listener_filters#filter-chain-only-update). A fresh request succeeded in each run. The probes did not measure continuous availability.

### Earlier control with a single Praxis process

The experiment below compared changing a backend with detaching a route while the policy targeted that route.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/stream-completion-dark.svg"><img src="figs/stream-completion.svg" alt="With the direct route retained all four 65-second Praxis streams finished. Detaching it interrupted all four at 46.6 seconds."></picture>

All eight requests returned HTTP 200. The four interrupted responses ended after 46.6 seconds without usage or the final stream event.

### Backend replacement

- The test Service preserved the route, policy and filters. All four streams finished. Neither listener changed.

### Route detachment

- Each replica updated both listeners. Kuadrant Wasm and both processors disappeared. The picker filter remained.

### Would a placeholder route help?

The earlier backend swap kept the same model route and policy. Leaving it reachable could bypass the picker. A replacement that rejects every request remains untested. Removing it later could still update both listeners.

### Earlier transport controls without AGC

The following tests used a stand-in for Praxis. Without AGC’s picker placement, detaching the last pool route removed the picker filter from both ports. These controls compare proxy placement and drain times. The filter change differs from the AGC run above.

The candidate confirmed all request IDs before pool detachment. Its forwarding route stayed in place. Half the 95-second responses streamed immediately. Half delayed the first byte. Tenant drain changed from 45 to 120 seconds across runs. Edge drain stayed at 45 seconds.

| Path during retirement | Long calls completed | Short calls completed | What the client saw |
|---|---|---|---|
| Tenant Gateway, second HTTPS listener on 9443 | **0 of 16** | 12,044 of 12,044 | Eight truncated streams with HTTP 200 and eight unexpected ends of connection. All 15 persistent clients reconnected. |
| Edge forwarding to 9443, tenant drain 45 seconds | **0 of 16** | 11,938 of 11,938 | Eight truncated streams with HTTP 200 and eight HTTP 503s. All 15 client sockets stayed open. |
| Edge forwarding directly to the candidate Service, bypassing the old pods | **16 of 16** | 12,070 of 12,070 | Every response finished. The old Gateway still updated both listeners. The candidate traffic bypassed those pods. |
| Edge forwarding to 9443, tenant drain 120 seconds | **16 of 16** | 11,935 of 11,935 | Both tenant listeners still changed. Every 95-second call finished and all 15 client sockets stayed open. |

The edge ran on separate Envoy pods. Forwarding to 9443 still took responses through the draining tenant proxies. Routing directly to the candidate Service bypassed them. The longer drain covered this 95-second workload only.

### Switch and rollback with the pool still attached

The edge switched 443 to 9443 and back. All 16 long requests finished on the original backend. All 12,260 short requests succeeded. Fresh and reused HTTP/1.1 and HTTP/2 connections followed both switches. All 15 persistent sockets stayed open. Three management probes retained their backend.

### Weighted routing experiment

The edge split requests across two ports of one Service. All 12,221 short calls and 16 long calls finished. All 15 persistent clients kept their sockets. Long calls started before the first weight change. The [MaaS migration design](migration.md) keeps shared allowances together.

| Requested Praxis share | Observed after both edge replicas converged | What changed |
|---|---|---|
| 10% | 146 of 1,259 · 11.6% | 23 of 24 model request loops reached both paths. |
| 50% | 622 of 1,262 · 49.3% | Every model request loop reached both paths. |
| 100% | 1,267 of 1,267 | All sampled inference requests used the candidate. |
| Rollback · 0% | 0 of 1,266 | All sampled inference requests returned to direct routing. |

These samples exclude the first second of each observation window and management probes. Both edge replicas reported the requested weights. The three management loops stayed on the portal. A client could reach both backends during the split. This test included neither policy engine and measured no token usage.

### Independent check of retirement

An independent test used 8443 for the candidate on a fresh cluster. All eight 96-second streams completed without a change. All eight stopped about 45 seconds after detachment, missing the final event. Four active control streams on the original listener stopped too.

> [!WARNING]
> **Check shared listeners.** Restrict the second listener to test clients. Identify all traffic on the affected proxies before changing filters or retiring routes.

### What the comparison covers

Upstream Istio 1.30.5 on kind, verified client TLS, HTTP/1.1 and HTTP/2, two simulated models, a real llm-d picker and synthetic responses. The edge used a BackendTLSPolicy for the tenant Gateway and HTTP for the test Service. Every test checked full response bodies. The short totals include baseline probes from the timed client and management controls. This comparison starts with a working edge. Moving an existing public address to that edge, managed OpenShift behavior, real Praxis and policy enforcement remain untested.

## One model at a time

The edge switched `llama` to a test responder and back while `orca` stayed direct. Alternating model IDs over four persistent HTTP/1.1 and HTTP/2 connections routed all 160 calls correctly. The [later AGC test](#policy-isolation-on-two-listeners) used standalone Praxis.

| Short calls by publication | Before cutover | After moving llama | After rollback |
|---|---|---|---|
| llama | 831 direct | **1,938 candidate** | 2,373 direct |
| orca | 833 direct | **2,012 direct** | 2,456 direct |
| Management control | 227 portal | 548 portal | 666 portal |

These are the primary client’s stable windows. They exclude startup probes, 218 calls during route changes, long responses and a second client started after the switch. The windows differ in length. Use these counts to check routing. They cannot establish a throughput difference. Each of the 12 primary llama loops moved once and returned once. All 12 orca loops stayed direct.

**All 17,396 timed calls completed.** At rollback, 16 direct requests and eight candidate requests were active. All 24 finished on their original paths after 95 seconds. Half streamed and half delayed the first byte. All 21 persistent connections stayed open.

### Where the model decision happened

An HTTPRoute cannot match a JSON field. In this lab, a separate Envoy in front of each edge replica called a local Praxis ExtProc build. It removed the caller’s routing header and derived a new one from the body. On both replicas and at all three stages, requests with a conflicting header followed the body. Unknown and missing models returned 404 even with a valid model header.

These example rules replace the inference rule on `HTTPRoute/public`. Both edge replicas sent llama to `trial` and orca to `serve`. Rollback restored port 443 on the first rule. The portal stayed in place.

```yaml
rules:
  - matches:
    - path: {type: Exact, value: /v1/chat/completions}
      headers: [{name: X-Gateway-Model-Name, type: Exact, value: llama}]
    backendRefs: [{name: acme-gw-istio, port: 9443}]
  - matches:
    - path: {type: Exact, value: /v1/chat/completions}
      headers: [{name: X-Gateway-Model-Name, type: Exact, value: orca}]
    backendRefs: [{name: acme-gw-istio, port: 443}]
  - matches: [{path: {type: Exact, value: /v1/models}}]
    backendRefs: [{name: portal, port: 8000}]
```

> [!WARNING]
> **Trust only a protected classifier.** Callers can spoof the header if they reach these rules directly. This test covered two IDs and one endpoint with a real picker for llama. It excluded MaaS policy, accounting, route retirement and managed OpenShift.

## One Gateway, one listener

In an earlier test with a synthetic candidate, two Envoy replicas terminated TLS on the tenant Gateway’s `serve` listener, port 443. Changing one field on `HTTPRoute/forward` preserved the hostname, certificate, path and model ID.

<picture><source media="(prefers-color-scheme: dark)" srcset="figs/same-listener-dark.svg"><img src="figs/same-listener.svg" alt="An exact POST match changes the winning route for both models on one HTTPS listener."></picture>

A request for `llama` started a stream on the direct backend at 0.008 s. A new request issued at 2.807 s on the same HTTP/2 socket reached the candidate. The first response completed after 95.019 s with every event and its terminator. Times are relative to probe startup.

### What the operator changes

- Under the proposal, AGC would activate the forwarding match on the same listener once cutover checks pass. Istiod changes the order of routes. Each replica applies its own update.

### What stays available

- KServe keeps its direct route and picker. AGC keeps its direct provider route. Removing the method restored direct traffic for both models in the test.

### Why one field worked

For the same hostname and exact path, the [Gateway API match rules](https://gateway-api.sigs.k8s.io/reference/api-spec/main/spec/#gateway.networking.k8s.io/v1.HTTPRouteRule) rank a method match ahead of the number of matching headers. Method matching is an extended feature. Check support and the actual route order in the deployed implementation.

### Direct match · unchanged

```yaml
matches:
  - path:
      type: Exact
      value: /v1/chat/completions
    headers:
      - type: Exact
        name: x-gateway-model-name
        value: llama
backendRefs:
  - group: inference.networking.k8s.io
    kind: InferencePool
    name: llama
```

The second model used the same match shape with header value `orca` and a Service backend.

### Forwarding match · promoted

```yaml
matches:
  - path:
      type: Exact
      value: /v1/chat/completions
    method: POST
backendRefs:
  - name: trial
    port: 8000
```

All three routes use `sectionName: serve`. Promotion added `method: POST`. Rollback removed it. The listener and Service ports stayed fixed.

> [!WARNING]
> **Test Praxis before attaching the forwarding HTTPRoute to the production listener.** An unmatched control model reached the candidate before promotion. A path-only fallback can outrank existing prefix routes. Activate only approved hosts, paths and methods. Deny unknown models.

## Which changes kept the pool accepted?

Direct llama used an InferencePool and the llm-d picker. An ordinary Service represented orca. The candidate and management endpoints were synthetic. Checks covered acceptance, listener configuration and route order on both replicas.

| Change on the same listener | HTTP results | What the platform could observe |
|---|---|---|
| Add the POST method, then remove it | 13,329 calls during promotion and 13,979 during rollback. All passed, including 16 long responses in each direction. | Both direct routes and the pool stayed accepted. Both replicas retained the picker configuration and the listener. Fresh and reused connections switched. |
| Attach the prepared POST route, then withdraw it | All 12,475 calls passed. Sixteen 95-second direct responses spanned both changes. All 15 persistent clients kept their sockets. | The forwarding route was absent from both proxies before activation and after rollback. The direct routes stayed in place. |
| Add POST to the provider rule as well | All 857 calls returned 200. All 340 local calls reached the candidate. All 338 provider calls stayed direct. The rest were controls. | Every route reported acceptance. The provider match won on header count. Block promotion if another route can win for any published model. |
| Restrict `allowedRoutes` to the platform namespace, then restore it | All 27,317 calls passed with prefix matches, including 32 long responses. | Both model routes reported `NotAllowedByListeners`. The pool reported `Accepted=False` with `HTTPRouteNotAccepted`. The restriction also applies to other routes in excluded namespaces. |
| Detach direct parents individually | 3,101 calls passed. The models used different paths between edits. All 18 persistent clients reconnected twice. | A deliberate pause between writes exposed the interval when both policies could apply to different models. |

**Route acceptance cannot identify the active path.** Istio reported route and pool status. The effect of rejected parents on KServe readiness needs an integrated test.

## When retirement breaks active requests

**Single listener transport control on kind.** All 16 long requests reached a synthetic candidate before removal. Detaching the provider route left the listener unchanged. Detaching the last pool route changed the listener on both Envoy replicas. This experiment excluded AGC, Kuadrant, Praxis and PPE.

| Envoy drain time | 95-second calls on the candidate | Other observations |
|---|---|---|
| 45 seconds | **0 of 16 complete.** Eight streams returned HTTP 200 but lost the end of the body. Eight delayed responses ended with EOF. | All 13,288 short calls passed. Every persistent client reconnected, including the management controls. |
| 120 seconds | **16 of 16 complete.** Both protocols finished the original stream or delayed response. | All 13,289 short calls passed. All 18 persistent clients still reconnected. The same listener update occurred. |

The last probe started at 4.197 s. Eight streams broke between 49.386 and 49.390 s, consistent with the 45-second [Envoy drain](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/operations/draining). Both replacement proxies confirmed the 120-second setting before the repeat. This was a test value for a bounded workload.

> [!WARNING]
> **Draining the old backend alone is insufficient.** A listener update can interrupt traffic using the new backend. Check the impact of the exact cleanup, including filter and policy removal. If the affected connections cannot drain safely, retain the protected direct attachments. Waiting another minute before removal still allows a fresh stream to start on the shared listener.

## What to validate before cutover

Rehearse the [upgrade sequence](migration.md#upgrade-sequence) with real subscription balances. Include delayed first bytes, HTTP/2 streams on reused connections and the longest permitted requests. Test a blocked preflight on 3.6 and recovery on Praxis after migration starts.

- **Route ownership.** KServe emits separate exact paths with and without the trailing slash. AGC also matches trusted provider headers after translation. Inventory aliases, rewrites, publisher paths, methods and domains. Check for conflicting route writes during delegation and after cleanup.
- **Policy.** Prove that the real request processor selects the intended route after rewriting. Check Kuadrant and Praxis authorization, rate limits and accounting on each path. Avoid a second picker call, duplicate charges and bypasses. Verify the management API, unrelated tenants and revoked models.
- **Observation.** Each replica can apply the same edit at a different time. Check every replica, including new ones. Keep traffic isolated until the [final checks](migration.md#recovery-on-praxis) pass.

### Scope of the single-listener test

One kind node ran Kubernetes 1.36.1, Istio 1.30.5, Gateway API 1.5.1, Inference Extension 1.5.0 and llm-d picker 1.1.0. Verified TLS probes through the Service and directly to both replicas checked identity, protocol, first byte, content and socket reuse. Short calls include controls.

A synthetic model header selected test responders. The picker used plaintext gRPC. This run excluded product controllers, model extraction, provider translation, Kuadrant, billing and standalone Praxis.

## Two listeners and a stable URL

Both switches preserved long responses. Only the HTTP-aware switch moved new requests on reused connections. Early retirement after a port switch returned 404s on those connections.

| Topic | Summary | Detail |
|---|---|---|
| Preparation and both directions | 24 of 24 complete | Every 95-second response finished on its original backend, including streams. |
| Before early retirement | 9,149 short probes | Every probe passed the protocol, status, backend and full-body checks. |
| Early retirement | 17 HTTP 404s | All occurred on reused connections through the port switch. |

## What changed at the edge

Both clients posted to `https://tenant.test/v1/chat/completions` with model ID `canary`. Two entry points shared the tenant Gateway, certificate and synthetic backends.

| Selector | Change | Fresh connections | New work on existing connections |
|---|---|---|---|
| Port switch · L4 | One [Service](https://kubernetes.io/docs/concepts/services-networking/service/) on 443 moved its `targetPort` between HTTPS listeners 8443 and 9443. | Reached the new target. | Stayed on the old listener for the entire 99-second observation in both directions. |
| HTTP switch · L7 | A second Istio Gateway terminated TLS. Its `HTTPRoute` switched backend port between HTTP listeners 8080 and 8090 on the tenant Gateway. | Reached the new target. | Both protocols moved to the new backend on the original client sockets. An HTTP/2 stream already in progress finished on the original backend. |

The two variants use different TLS termination points. The extra edge Gateway is a test implementation of the selector. An existing HTTP-aware load balancer could fill that role after the same checks. Confirm upstream TLS, client identity propagation and path preservation on the deployed ingress.

## What survived the switch

Each row covers eight requests active on the original backend before the switch. Each entry point carried one streaming and one delayed response over both HTTP/1.1 and HTTP/2.

| Exercise | Long responses | Port switch · short | HTTP switch · short | Evidence |
|---|---|---|---|---|
| Add the candidate listeners under load | 8 / 8 | 1,521 / 1,521 | 1,523 / 1,523 | The candidate returned its own identity while direct requests continued. Pod identities and restart counts stayed unchanged. |
| Promote to trial | 8 / 8 | 1,534 / 1,534 | 1,494 / 1,494 | New HTTP requests on reused edge connections reached trial. Port-switch keep-alives continued to reach serve. |
| Roll back to serve | 8 / 8 | 1,547 / 1,547 | 1,530 / 1,530 | The reverse switch showed the same difference. Keep the outgoing path protected in both directions. |

Short calls count complete responses with a known backend. Both backends were valid during convergence. Switch verification tracked each protocol and connection strategy independently.

## What failed on early retirement

In a separate short-request run, fresh connections and the HTTP selector had reached `trial`. The test detached and restored the direct parents while existing connections stayed open.

| Connection | Port switch | HTTP switch |
|---|---|---|
| Fresh · both protocols | 0 errors in 227 requests | 0 errors in 225 requests |
| Reused · HTTP/1.1 | 1 error in 116 requests. The client reconnected to trial after the 404. | 0 errors in 114 requests. Same socket throughout. |
| Reused · HTTP/2 | 16 errors in 119 requests. The original socket returned to serve when the route was restored. | 0 errors in 114 requests. Same socket throughout. |

> [!WARNING]
> The test deliberately restored the parent after observing failures. These counts demonstrate the failure mode. They cannot predict an outage rate. An earlier run stopped at an assertion that expected repeated HTTP/1.1 failures. Tracking socket identity exposed the reconnect, which the completed run confirmed.

## What to require in production

The [drain walkthrough](migration.md) follows a single HTTP/2 connection through the switch. Before retiring the old path, prove it can receive no new work on either protocol. Then wait for outstanding calls and usage accounting to finish. A quiet moment, a changed Service and a fresh-connection probe can all coexist with a reusable old connection.

- With an HTTP-aware selector, repeat the test across every serving replica, including parallel streams on the same connection. Verify error rates, latency, enforcement and billing against the tenant baseline.
- With a transport-level selector, verify graceful connection retirement. Preserve active responses and prevent new work on old connections. A time limit alone cannot prove drain.
- Repeat with production filter changes, real Praxis, EPP selection, external provider TLS, token accounting, scale-up and recovery. Test access withdrawal during the upgrade.

### Scope of the earlier port switch test

One kind node on Kubernetes 1.36.1, Istio 1.30.5, Gateway API 1.5.1 and one Envoy pod per Gateway. The client verified TLS and protocol, response identity, the entire expected byte sequence, stream terminator and first-byte timing. It recorded the socket on each request. Synthetic backends identify the path. There was no production load balancer, OpenShift router, policy engine, picker or real model.

The spike demonstrates a viable listener transition under these conditions. It cannot establish zero downtime for an integrated rollout. See the [operator guide](migration.md) for the upgrade and recovery checks.
