"""The figures, one function each.

A function returns a `Fig` and registers under a name with `@figure`. A page source
places the figure with `<!-- figure: NAME -->`, and the standalone files are
`docs/figs/NAME.svg` and `docs/figs/NAME-dark.svg`.

Encoding of the relationship maps: a tile's colour and header label name who writes the
object, a tile indented under another is owned by it (ownerReference), a solid edge is a
reference held in a field, a dashed edge is a controller acting without a reference, and
red marks a relationship listed as a shortcoming.
"""
from typing import Callable, NamedTuple

from errors import require
from figkit import Fig, Lane, RelFig, left, right


class Figure(NamedTuple):
    build: Callable[[], Fig]
    alt: str


FIGURES = {}


def figure(name, alt):
    """Register the decorated function as the figure `name`. `alt` is the short
    alternative text of the image in Markdown."""
    def register(build):
        require(name not in FIGURES, f"figure {name} is registered twice")
        FIGURES[name] = Figure(build, alt)
        return build
    return register


# --- ingress-paths ---------------------------------------------------------------

@figure("request-path", "Request path today and with Praxis")
def request_path():
    f = Fig(
        "f1", 1040, 502,
        "Request path today and with Praxis, as stacks of layers. Today the request goes through an Istio "
        "Gateway that stacks payload processing, Kuadrant, a per-model HTTPRoute and an ext_proc filter. In the "
        "target setup the platform ingress only forwards to a Praxis proxy that stacks a policy slot and a routing "
        "slot. The per-model routing decision moves from the HTTPRoute to the routing slot.",
    )
    W, TW = 476, 452
    L, R = 16, 548

    # left column: today
    f.title(L, 20, "TODAY: GATEWAY API ON ISTIO", "gw")
    cx = L + W / 2
    f.plain(cx - 60, 36, 120, 36, "Client")
    f.edge([(cx, 72), (cx, 104)])
    f.group(L, 104, W, 278, "Gateway (Envoy, Istio)", "gw")
    x = L + 12
    f.tile(x, 128, TW, 54, "Payload processing", "MaaS gateways only",
           ["praxis-extproc as an ext_proc server, before and after Kuadrant"], icon="ext")
    f.tile(x, 190, TW, 54, "Kuadrant", "MaaS writes the policies",
           ["Authorino for auth, Limitador for token limits per HTTPRoute"], icon="shield")
    f.tile(x, 252, TW, 54, "HTTPRoute, one per model", "KServe writes it",
           ["path, header and weight, to a pool or a Service"], accent="warn", icon="route")
    f.tile(x, 314, TW, 54, "ext_proc filter", "per rule that targets a pool",
           ["asks the EPP which pod to use"], icon="ext")

    # right column: proposal
    f.title(R, 20, "WITH PRAXIS: PROXY BEHIND THE PLATFORM INGRESS", "px")
    cx = R + W / 2
    f.plain(cx - 60, 36, 120, 36, "Client")
    f.edge([(cx, 72), (cx, 104)])
    x = R + 12
    f.tile(x, 104, TW, 54, "Platform ingress", "forwards only",
           ["any Gateway API provider, or a LoadBalancer Service"], icon="hex")
    f.edge([(cx, 158), (cx, 190)])
    f.group(R, 190, W, 192, "Praxis proxy, one per tenant", "px")
    f.tile(x, 214, TW, 70, "Policy slot (PPE)", "MaaS creates the Policy",
           ["auth and token limits", "rendered by gateway-controller into the policy filter"], icon="shield")
    f.tile(x, 292, TW, 70, "Routing slot", "MaaS writes it",
           ["pick by published model name", "then the EPP call, over ext_proc"], accent="warn", icon="route")

    # the piece that moves
    f.edge([(L + 12 + TW, 279), (520, 279), (520, 327), (R + 12, 327)], accent="warn", dash=True)
    f.pill(520, 303, "moves", "warn")

    # backends, same in both columns
    for x0, req in ((L, "to the picked pod, or the Service"), (R, "to the picked pod")):
        f.edge([(x0 + 85, 382), (x0 + 85, 436)], both=True)
        f.pill(x0 + 85, 409, "ext_proc")
        f.edge([(x0 + 338, 382), (x0 + 338, 436)])
        f.pill(x0 + 338, 409, req)
        f.tile(x0, 436, 170, 54, "EPP", "KServe", ["picks the pod"], icon="ext")
        f.tile(x0 + 200, 436, 276, 54, "vLLM pods", "created by KServe",
               ["behind an InferencePool or a Service"], icon="pool")
    f.legend([
        ("tile", "warn", "carries the per-model routing decision"),
        ("line", "", "request"),
        ("dash", "warn", "where that decision moves"),
        ("group", "", "one proxy and the layers inside it"),
        (None, "", "label on the right of a tile: who writes it, or where it applies"),
    ])
    return f


# --- external-models -------------------------------------------------------------

@figure("external-request-path", "Request path of an external model on 3.6 and with standalone Praxis")
def external_request_path():
    f = Fig(
        "f4", 1040, 588,
        "Request path of an external model, as stacks of layers. On 3.6 the request goes through the Istio "
        "Gateway, where two ext_proc filters call Praxis servers around Kuadrant, the per-model route matches the selected "
        "provider, and Envoy connects to the provider with a ServiceEntry and a DestinationRule. With standalone "
        "Praxis, the tenant Gateway forwards to the tenant proxy, which selects the provider, adds the credential and "
        "connects to the provider through an upstream cluster.",
    )
    W, TW = 476, 452
    L, R = 16, 548

    # left column: today
    f.title(L, 20, "ON 3.6: ENVOY CONNECTS TO THE PROVIDER", "gw")
    cx = L + W / 2
    f.plain(cx - 60, 36, 120, 36, "Client")
    f.edge([(cx, 72), (cx, 104)])
    f.group(L, 104, W, 340, "Gateway (Envoy, Istio)", "gw")
    x = L + 12
    f.tile(x, 128, TW, 54, "ext_proc filter, before Kuadrant", "calls Praxis",
           ["reads the model name from the request body"], icon="ext")
    f.tile(x, 190, TW, 54, "Kuadrant", "maas-controller writes them",
           ["auth on the Gateway, token limits on the per-model route"], icon="shield")
    f.tile(x, 252, TW, 54, "ext_proc filter, after Kuadrant", "calls Praxis",
           ["selects the provider and adds the credential"], icon="ext")
    f.tile(x, 314, TW, 54, "HTTPRoute, one per model", "AGC writes it",
           ["matches the selected provider, to an ExternalName Service"], icon="route")
    f.tile(x, 376, TW, 54, "ServiceEntry, DestinationRule", "AGC writes them",
           ["host, TLS, SNI and CA of the provider"], accent="warn", icon="hex")

    # right column: standalone Praxis
    f.title(R, 20, "WITH STANDALONE PRAXIS: THE TENANT PROXY CONNECTS", "px")
    cx = R + W / 2
    f.plain(cx - 60, 36, 120, 36, "Client")
    f.edge([(cx, 72), (cx, 104)])
    x = R + 12
    f.tile(x, 104, TW, 54, "Tenant Gateway", "forwards only",
           ["one forwarding route to the tenant proxy"], icon="hex")
    f.edge([(cx, 158), (cx, 190)])
    f.group(R, 190, W, 278, "Tenant proxy, one per tenant", "px")
    f.tile(x, 214, TW, 54, "Policy", "maas-controller writes it",
           ["auth and token limits"], icon="shield")
    f.tile(x, 276, TW, 54, "intelligent_route", "AGC writes it",
           ["selects the provider by model name and weight"], icon="route")
    f.tile(x, 338, TW, 54, "Credential and translation", "in-process",
           ["PPE adds the credential, filters translate the API format"], icon="ext")
    f.tile(x, 400, TW, 54, "Upstream cluster, one per provider", "AGC writes it",
           ["host, TLS, SNI and CA of the provider"], accent="warn", icon="hex")

    # the piece that moves
    f.edge([(L + 12 + TW, 403), (520, 403), (520, 427), (R + 12, 427)], accent="warn", dash=True)
    f.pill(520, 415, "moves", "warn")

    # what is called from the Gateway or the proxy
    f.edge([(L + 85, 444), (L + 85, 522)], both=True)
    f.pill(L + 85, 483, "ext_proc")
    f.tile(L, 522, 200, 54, "Praxis ext_proc", "AGC", ["two servers per tenant"], icon="ext")
    for x0, top in ((L, 444), (R, 468)):
        f.edge([(x0 + 348, top), (x0 + 348, 522)])
        f.pill(x0 + 348, (top + 522) / 2 - 4, "TLS to the provider")
        f.tile(x0 + 220, 522, 256, 54, "Provider", "outside the cluster",
               ["such as OpenAI or Anthropic"], icon="pool")
    f.legend([
        ("tile", "warn", "connects to the provider"),
        ("line", "", "request"),
        ("dash", "warn", "where that moves"),
        ("group", "", "one proxy and the layers inside it"),
        (None, "", "label on the right of a tile: who writes it, or its state"),
    ])
    return f


@figure("external-steps-today", "The five steps of a request to an external model on 3.6 and the objects each step needs")
def external_steps_today():
    from layout import Column, FlowFig
    f = FlowFig("xs", "A request to an external model on 3.6 passes five steps in the Gateway. First a Praxis ext_proc "
                "server reads the model name. Kuadrant then enforces access at the Gateway and token limits on the per-model "
                "route. A second ext_proc server selects the provider and adds the credential. Envoy selects the route "
                "again by a header, and then opens the TLS connection to the provider. The EnvoyFilter objects, the "
                "Kuadrant policies, the HTTPRoute, the ExternalName Service, the ServiceEntry and the DestinationRule "
                "are not used by standalone Praxis. The per-model route has five functions: provider selection, "
                "policy target, readiness, consent and the request timeout.")
    gone = "warn"
    steps = [
        ("1 Model name", [
            ("ext_proc server", "Praxis", ["reads the model from the", "body into a header"], ""),
            ("EnvoyFilter", "AGC", ["inserts the filter before", "Kuadrant"], gone)]),
        ("2 Access and limits", [
            ("Authorino, Limitador", None, ["enforce access and", "token limits"], ""),
            ("Policies", "maas-controller", ["token limit on the route,", "AuthPolicy on the Gateway"], gone)]),
        ("3 Provider selection", [
            ("ext_proc server", "Praxis", ["selects the provider,", "translates, adds the", "credential"], ""),
            ("Routing overlay", "AGC", ["ConfigMap with providers", "and weights"], ""),
            ("Credential copy", "AGC", ["Secret mounted as a file"], ""),
            ("EnvoyFilter", "AGC", ["inserts the filter after", "Kuadrant"], gone)]),
        ("4 Route to the provider", [
            ("Envoy", None, ["selects the route again", "by the header"], ""),
            ("HTTPRoute", "AGC", ["one per model, matches", "the selected provider"], gone),
            ("Service", "AGC", ["ExternalName, a backend", "for the route"], gone)]),
        ("5 Connection", [
            ("Envoy", None, ["opens TLS to the provider"], ""),
            ("ServiceEntry", "AGC", ["makes the host reachable"], gone),
            ("DestinationRule", "AGC", ["TLS mode, SNI and an", "optional CA"], gone)]),
    ]
    f.edge([(16, 22), (1024, 22)])
    f.pill(520, 22, "one request, left to right")
    floors = []
    for i, (title, tiles) in enumerate(steps):
        col = Column(f, 16 + i * 204, 192, top=48, inset=8)
        col.begin(title)
        for kind, owner, subs, accent in tiles:
            col.tile(kind, owner, subs, accent)
        col.end()
        floors.append(col.floor())
    y = max(floors) + 30
    carried = [
        ("Provider selection", "step 4", ["the header match returns the", "selection to Envoy"]),
        ("Policy target", "step 2", ["maas-controller attaches the", "token limit to it"]),
        ("Readiness", "maas-controller", ["a model is ready when the Gateway", "accepted its per-model route"]),
        ("Timeout and consent", "AGC", ["300 s request timeout, consent by", "the listener allowedRoutes"]),
    ]
    f.group(16, y, 1008, 108, "Functions of the per-model route")
    for i, (kind, owner, subs) in enumerate(carried):
        f.tile(30 + i * 250, y + 24, 236, 70, kind, owner, subs, gone)
    f.fit(y + 108)
    f.legend([
        ("tile", gone, "not used by standalone Praxis"),
        ("tile", "", "stays or runs in the tenant proxy"),
        ("group", "", "step of the request"),
        (None, "", "label on the right of a tile: who writes or runs it"),
    ])
    return f


@figure("external-steps-praxis", "The five steps of a request to an external model with standalone Praxis, and what each step still needs")
def external_steps_praxis():
    from layout import Column, FlowFig
    f = FlowFig("xp", "A request to an external model with standalone Praxis passes five steps. The tenant Gateway "
                "forwards it to the tenant proxy. Inside the tenant proxy, the policy engine checks access and limits, "
                "intelligent_route selects the provider, filters add the credential and translate the format, and an "
                "upstream cluster opens the TLS connection to the provider. Praxis has these filters and the cluster "
                "settings at the reviewed revisions. The provider configuration, the credential copy, the readiness "
                "conditions and the tenant Policy are assigned to AGC and maas-controller and have no code yet. Final "
                "usage, the policy target and credential injection depend on PPE. The object that carries the "
                "credential reference, a private CA, egress through a cluster-wide proxy and the request timeout are "
                "pending decisions.")
    plan, gap, dep = "next", "warn", "now"
    steps = [
        ("1 To the tenant proxy", [
            ("Tenant Gateway", None, ["Envoy forwards every", "request of the tenant"], ""),
            ("Forwarding route", "AGC", ["one per tenant, to the", "tenant proxy"], plan)]),
        ("2 Access and limits", [
            ("Policy engine", "Praxis", ["checks the key, the", "subscription and limits"], ""),
            ("Policy", "maas-controller", ["one per tenant, no", "route as target"], plan),
            ("Final usage", "PPE", ["one debit per request", "is not verified"], dep)]),
        ("3 Provider selection", [
            ("Route filter", "Praxis", ["intelligent_route selects", "the provider by weight"], ""),
            ("Provider routing", "AGC", ["in the tenant Proxy,", "weights in a mounted file"], plan)]),
        ("4 Credential and format", [
            ("Filters", "Praxis", ["PPE adds the credential,", "filters translate formats"], ""),
            ("Credential copy", "AGC", ["Secret in the tenant", "namespace, as a file"], plan),
            ("Credential reference", None, ["in the Proxy or in the", "Policy: pending"], gap)]),
        ("5 Connection", [
            ("Upstream cluster", "AGC", ["one per provider: host,", "TLS and SNI"], plan),
            ("Private CA", None, ["no field on the typed", "upstream cluster"], gap),
            ("Cluster-wide proxy", None, ["no CONNECT client in", "Praxis"], gap),
            ("Allowed hosts", "AGC", ["only the upstream", "clusters that AGC writes"], plan)]),
    ]
    f.edge([(16, 22), (1024, 22)])
    f.pill(520, 22, "one request, left to right")
    floors = []
    for i, (title, tiles) in enumerate(steps):
        col = Column(f, 16 + i * 204, 192, top=48, inset=8)
        col.begin(title, "next" if i else "")
        for kind, owner, subs, accent in tiles:
            col.tile(kind, owner, subs, accent)
        col.end()
        floors.append(col.floor())
    y = max(floors) + 30
    replaced = [
        ("Provider selection", "step 3", ["stays in the tenant proxy, no", "header match is needed"], ""),
        ("Policy target", "step 2", ["PPE has to apply the subscription", "to the published model ID"], dep),
        ("Readiness", "AGC", ["conditions per Gateway in the", "ExternalModel status"], plan),
        ("Timeout and consent", "pending", ["consent: field on the AITenant,", "timeout: no owner yet"], gap),
    ]
    f.group(16, y, 1008, 108, "What replaces the per-model route")
    for i, (kind, owner, subs, accent) in enumerate(replaced):
        f.tile(30 + i * 250, y + 24, 236, 70, kind, owner, subs, accent)
    f.fit(y + 108)
    f.legend([
        ("tile", "", "exists at the reviewed revisions"),
        ("tile", plan, "assigned, no code yet"),
        ("tile", dep, "depends on another project"),
        ("tile", gap, "pending decision"),
        ("group", plan, "step in the tenant proxy"),
    ])
    return f


@figure("external-control-plane", "Custom resources of an external model with ai-gateway-controller as the writer of the Proxy")
def external_control_plane():
    f = RelFig("r5", 1040, 520,
               "Custom resources of an external model with AGC as the writer of the tenant Proxy. The model owner writes the "
               "MaaSModelRef, the ExternalModel, the ExternalProvider and the credential Secret. AGC resolves the "
               "providers into the status of the ExternalModel, copies the Secret into the tenant namespace, and "
               "writes the provider configuration into the tenant Proxy, which "
               "gateway-controller renders. maas-controller writes the Policy.")
    t = Lane(f, "T", "Tenant namespace")
    ten = t.add("AITenant", "platform admin", ["maps the tenant to its Proxy"])
    sub = t.add("MaaSSubscription", "admin", ["token limits per model"])
    auth = t.add("MaaSAuthPolicy", "admin", ["who may call which model"])
    proxy = t.add("Proxy", "AGC", ["policy slot: the Policy", "routing, one cluster per provider", "credential copy, as a file"], "agc")
    t.add("Policy", "maas-controller", ["from subscriptions, auth policies"], "maas")
    copy = t.add("Secret, copy", "AGC", ["credential for the tenant proxy"], "agc")
    t_bottom = t.close()

    m = Lane(f, "M", "Model namespace")
    ref = m.add("MaaSModelRef", "model owner", ["modelRef: ExternalModel", "publishes the model to a tenant"])
    model = m.add("ExternalModel", "model owner", ["externalProviderRefs, weights", "status: resolved providers,", "written by AGC"])
    prov = m.add("ExternalProvider", "model owner", ["host of the provider, TLS config", "auth.secretRef: the Secret"])
    sec = m.add("Secret", "model owner", ["the provider credential"])
    bottom = max(t_bottom, m.close())

    g = Lane(f, "G", "Praxis data plane")
    g.add("Tenant Gateway", "platform", ["forwards to the Praxis Service"])
    g.add("Tenant proxy", "gateway-controller", ["rendered from Proxy and Policy,", "connects to the provider"], "gc")
    g.add("Provider", "outside the cluster", ["such as OpenAI or Anthropic"])
    g.close()

    f.line([left(ref, 92), right(ten, 92)])
    f.pill(330, 92, "tenantRef")
    f.line([right(sub), (292, sub[1] + sub[3] / 2)], head=False)
    f.line([right(auth), (292, auth[1] + auth[3] / 2), (292, 116), left(ref, 116)])
    f.pill(350, 116, "modelRefs")
    # AGC writes the resolved providers into the Proxy.
    f.line([left(model, model[1] + 66), (330, model[1] + 66), (330, proxy[1] + 16), right(proxy, proxy[1] + 16)], dash=True)
    f.pill(330, (model[1] + 66 + proxy[1] + 16) / 2 + 22, "AGC writes routing")
    # AGC resolves the providers into the status of the model, and copies the credential.
    py = prov[1] + prov[3] / 2
    f.line([right(prov, py), (705, py), (705, model[1] + 50), right(model, model[1] + 50)], dash=True)
    f.pill(705, (py + model[1] + 50) / 2, "AGC resolves")
    sy, cy = sec[1] + sec[3] / 2, copy[1] + copy[3] / 2
    f.line([left(sec, sy), (350, sy), (350, cy), right(copy, cy)], dash=True)
    f.pill(350, (sy + cy) / 2, "AGC copies")
    f.h = bottom + 16
    f.legend([
        ("tile", "", "model owner or admin"),
        ("tile", "maas", "maas-controller"),
        ("tile", "agc", "AGC"),
        ("tile", "gc", "gateway-controller"),
        ("line", "", "reference held in a field"),
        ("dash", "", "controller action, no reference"),
        ("group", "", "namespace"),
    ])
    return f


# --- modes -----------------------------------------------------------------------

EPP = ("ext_proc", "EPP", "KServe creates it", "picks the pod", "", "ext")
MODE_LEGEND = (
    ("line", "", "request, or a call made while it is processed"),
    (None, "", "label on the right of a tile: who writes or installs it"),
)


def request_path_of_mode(pfx, label, title, accent, layers, to_pods, legend):
    """The request path of one mode. The layers a request passes are stacked on the left in
    the order it passes them, and a process that a layer calls is on the right of it.

    A layer is (group label, accent, rows, label of the hop that leaves it). A row is
    (kind, owner, text, accent, icon, side), and a row without a kind is a line of text
    in an empty slot. A side is (label of the call, kind, owner, text, accent, icon). A
    side without a label is called by the process above it and not by the row."""
    L, GW, TW, SX, SW, ROW, TH = 16, 560, 536, 692, 332, 62, 54
    # The request runs down a line right of the group labels, which would cover an arrowhead.
    cx, edge_x = L + GW - 120, L + 12 + TW
    f = Fig(pfx, 1040, 0, label)
    f.title(L, 20, title, accent)
    f.plain(cx - 60, 36, 120, 36, "Client")
    y, prev, hop = 104, 72, None
    for name, group_accent, rows, leaves in layers:
        f.edge([(cx, prev), (cx, y)])
        if hop:
            f.pill(cx, (prev + y) / 2, hop)
        h = len(rows) * ROW + 30
        f.group(L, y, GW, h, name, group_accent)
        for i, (kind, owner, text, tile_accent, icon, side) in enumerate(rows):
            ty = y + 24 + i * ROW
            mid = ty + TH / 2
            if kind:
                f.tile(L + 12, ty, TW, TH, kind, owner, [text], accent=tile_accent, icon=icon)
            else:
                f.text(L + GW / 2, mid + 4, text, anchor="middle")
            if side:
                call, side_kind, side_owner, side_text, side_accent, side_icon = side
                f.tile(SX, ty, SW, TH, side_kind, side_owner, [side_text], accent=side_accent, icon=side_icon)
                if call:
                    f.edge([(edge_x, mid), (SX, mid)], both=True)
                    f.pill((edge_x + SX) / 2, mid, call)
                else:
                    f.edge([(SX + SW / 2, ty - (ROW - TH)), (SX + SW / 2, ty)])
        prev, hop = y + h, leaves
        y = prev + 48
    f.edge([(cx, prev), (cx, y)])
    f.pill(cx, (prev + y) / 2, to_pods)
    f.tile(L, y, GW, TH, "vLLM pods", "KServe creates them", ["behind an InferencePool and a Service"], icon="pool")
    f.h = y + TH + 8
    f.legend(legend)
    return f


@figure("mode-gateway-api", "Request path on Gateway API with Istio, for a service that is not published through MaaS")
def mode_gateway_api():
    return request_path_of_mode(
        "m1",
        "Request path of a KServe service on Gateway API with Istio, without MaaS. The request passes the Envoy "
        "of the Gateway, where a Kuadrant filter authenticates it in the ODH build, an ext_proc filter that "
        "Istio adds asks the EPP for a pod, and the router follows the HTTPRoute of the service to the picked "
        "pod or to the workload Service.",
        "GATEWAY API ON ISTIO, WITHOUT MAAS", "gw",
        [("Gateway (Envoy, deployed by Istio)", "gw", [
            ("Kuadrant filter", "ODH build: odh-model-controller",
             "one AuthPolicy on the Gateway, with Kubernetes token and access review", "", "shield",
             ("gRPC", "Authorino", "Kuadrant", "asks the Kubernetes API", "", "shield")),
            ("ext_proc filter of the pool", "Istio adds it",
             "active on the route rules that target an InferencePool", "", "ext", EPP),
            ("Router and the HTTPRoute of the service", "KServe writes the route",
             "path and model header rules, to the InferencePool or the Service", "", "route", None),
        ], None)],
        "to the picked pod, or the Service",
        [("group", "gw", "the Envoy of the Gateway and its filters, in the order a request passes them"), *MODE_LEGEND],
    )


@figure("mode-maas-extproc", "Request path on a MaaS tenant Gateway, with the payload processor or Praxis as ext_proc servers")
def mode_maas_extproc():
    return request_path_of_mode(
        "m2",
        "Request path on a MaaS tenant Gateway. The Envoy of the Gateway runs five steps in order: an ext_proc "
        "filter that calls a server which reads the model name from the body, the Kuadrant filter that calls "
        "Authorino and Limitador, a second ext_proc filter that calls a server which removes credentials, the "
        "ext_proc filter that asks the EPP, and the router that follows the HTTPRoute of the model. The two "
        "servers are the payload processor or Praxis.",
        "MAAS TENANT GATEWAY: PAYLOAD PROCESSING AS EXT_PROC", "gw",
        [("Gateway (Envoy, deployed by Istio)", "gw", [
            ("ext_proc filter ipp-pre", "EnvoyFilter payload-processing",
             "request headers and the buffered body, before authentication", "", "ext",
             ("ext_proc, TLS", "payload-pre-processing", "IPP or Praxis",
              "sets X-Gateway-Model-Name from the body", "px", "ext")),
            ("Kuadrant filter", "Kuadrant, from the MaaS policies",
             "one AuthPolicy on the Gateway, one token limit per model HTTPRoute", "", "shield",
             ("gRPC", "Authorino, Limitador", "Kuadrant",
              "Authorino asks maas-api: key, subscription", "", "shield")),
            ("ext_proc filter ipp", "EnvoyFilter payload-processing",
             "request and response, after authentication", "", "ext",
             ("ext_proc, TLS", "payload-processing", "IPP or Praxis",
              "removes credentials and MaaS headers", "px", "ext")),
            ("ext_proc filter of the pool", "Istio's, re-inserted by the EnvoyFilter",
             "moved in front of the router, so it runs after the model header is set", "", "ext", EPP),
            ("Router and the HTTPRoute of the model", "KServe writes the route",
             "matches the model header, to the InferencePool or the Service", "", "route", None),
        ], None)],
        "to the picked pod, or the Service",
        [("tile", "px", "Praxis, or the payload processor it replaces"),
         ("group", "gw", "the Envoy of the Gateway and its filters, in order"), *MODE_LEGEND],
    )


@figure("mode-proxy", "Request path with Praxis as the proxy behind the tenant Gateway")
def mode_proxy():
    return request_path_of_mode(
        "m4",
        "Request path with Praxis as the proxy behind the tenant Gateway. The Envoy of the Gateway has one "
        "forwarding route to the Service of the tenant proxy. Praxis resolves the requested model, "
        "checks access and quota, asks the EPP for a worker and connects to the picked pod.",
        "DECIDED: PRAXIS AS THE PROXY BEHIND THE TENANT GATEWAY", "px",
        [("Tenant Gateway (Envoy, deployed by Istio)", "gw", [
            ("Router and one forwarding route", "ai-gateway-controller writes the route",
             "every model request of the tenant, to the Service of the proxy", "", "route", None),
        ], "HTTPS to the proxy Service"),
         ("Praxis proxy of the tenant (deployed by gateway-controller)", "px", [
            ("Model resolution", "ai-gateway-controller configures routing",
             "resolve the published model name from the request body", "px", "route", None),
            ("Policy filter", "maas-controller writes the Policy",
             "PPE verifies identity, model access and quota before worker selection", "px", "shield", None),
            ("EPP client", "a Praxis filter",
             "for the request paths that KServe reports as going through the EPP", "px", "ext", EPP),
            ("Upstream connection", "Praxis",
             "to the picked pod or the workload Service, with TLS from the proxy config", "px", "hex", None),
         ], None)],
        "to the picked pod, or the Service",
        [("tile", "px", "Praxis"), ("group", "gw", "the Envoy of the Gateway"),
         ("group", "px", "the Praxis proxy and its filters, in order"), *MODE_LEGEND],
    )


# --- cr-relationships ------------------------------------------------------------

@figure("relationships-today", "Custom resources today, on Gateway API with Kuadrant")
def relationships_today():
    f = RelFig("r1", 1040, 550,
               "Custom resources today. The LLMInferenceService owns the HTTPRoute, the InferencePool and the EPP. "
               "The HTTPRoute references the tenant Gateway and owns the per-model TokenRateLimitPolicy that MaaS "
               "writes. MaaSModelRef references the service and the AITenant and takes its status from the "
               "HTTPRoute. The AITenant references the Gateway, which owns the AuthPolicy.")
    t = Lane(f, "T", "Tenant namespaces")
    ten = t.add("AITenant", "platform admin", ["spec.gateway: the tenant Gateway"])
    sub = t.add("MaaSSubscription", "admin", ["token limits per model"])
    auth = t.add("MaaSAuthPolicy", "admin", ["who may call which model"])
    t.add("maas-api, HTTPRoute", "MaaS", ["route attached to the Gateway"], "maas")
    t.close()

    m = Lane(f, "M", "Model namespace")
    ref = m.add("MaaSModelRef", "user", ["modelRef: LLMInferenceService", "status derived from the HTTPRoute"])
    svc = m.add("LLMInferenceService", "user", ["gateway.refs: the tenant Gateway"])
    route = m.add("HTTPRoute", "KServe", ["backendRefs: pool, Service"], "ks", 1)
    trlp = m.add("TokenRateLimitPolicy", "MaaS", ["targetRef: the HTTPRoute"], "maas", 2)
    pool = m.add("InferencePool", "KServe", ["endpointPickerRef: EPP Service"], "ks", 1)
    epp = m.add("EPP, workload", "KServe", ["Deployments and Services"], "ks", 1)
    m.add("InferenceObjective", "MaaS", ["poolRef: InferencePool"], "maas")
    bottom = m.close()
    f.rail(svc, [route, pool, epp])
    f.rail(route, [trlp], "warn")

    g = Lane(f, "G", "Gateway namespace")
    gw = g.add("Gateway", "network admin", ["implemented by Istio"])
    ap = g.add("AuthPolicy", "MaaS", ["targetRef: the Gateway"], "maas", 1)
    g.add("TokenRateLimitPolicy", "MaaS", ["default deny, targetRef: Gateway"], "maas")
    g.add("praxis-extproc", "AGC", ["placed by status.gatewayRef"], "agc")
    g.close()
    f.rail(gw, [ap])

    # references
    f.line([left(ref, 92), right(ten, 92)])
    f.pill(330, 92, "tenantRef")
    f.line([right(sub), (300, sub[1] + sub[3] / 2)], head=False)
    f.line([right(auth), (300, auth[1] + auth[3] / 2), (300, 124), left(ref, 124)])
    f.pill(352, 124, "modelRefs")
    f.line([(200, 78), (200, 30), (960, 30), (960, 78)])
    f.pill(580, 30, "spec.gateway")
    f.line([right(route, route[1] + 38), (745, route[1] + 38), (745, 105), left(gw, 105)])
    f.pill(689, route[1] + 38, "parentRefs")
    # MaaS resolves the MaaSModelRef from the route, without a reference between the two
    f.line([right(ref, 113), (692, 113), (692, route[1] + 14), right(route, route[1] + 14)], "warn", dash=True)
    f.pill(692, 176, "MaaS reads", "warn")
    f.h = bottom + 16
    f.legend([
        ("tile", "", "user or admin"),
        ("tile", "ks", "KServe"),
        ("tile", "maas", "MaaS"),
        ("tile", "agc", "AGC"),
        ("rail", "", "owned through an ownerReference"),
        ("line", "", "reference held in a field"),
        ("dash", "", "controller action, no reference"),
        ("line", "warn", "red: listed as a shortcoming"),
        ("group", "", "namespace"),
    ])
    return f


def praxis_lane(f):
    """The right lane of both options. Returns the box of the Praxis proxy tile."""
    g = Lane(f, "G", "Praxis data plane")
    g.add("Platform ingress", "platform", ["forwards to the Praxis Service"])
    px = g.add("Praxis proxy", "gateway-controller", ["rendered from Proxy and Policy"], "gc")
    g.add("Routing config", "gateway-controller", ["from the ModelProviders,", "grouped by publishedName"], "gc")
    g.close()
    return px


@figure("relationships-option-1", "Custom resources in option 1, where KServe creates the ModelProvider")
def relationships_option_1():
    f = RelFig("r2", 1040, 540,
               "Custom resources in option 1. KServe creates the ModelProvider in the tenant namespace, next to "
               "the Proxy and the Policy that MaaS creates. The provider references the AITenant and the "
               "InferencePool, and MaaS sets its status.proxyRef. No ownerReference links the provider to the "
               "LLMInferenceService, and the service needs a reference to the tenant that is not defined.")
    t = Lane(f, "T", "Tenant namespace")
    ten = t.add("AITenant", "platform admin", ["maps the tenant to its Proxy"])
    t.add("MaaSSubscription", "admin", ["input to the Policy, undefined"])
    t.add("MaaSAuthPolicy", "admin", ["input to the Policy, undefined"])
    t.add("Proxy", "MaaS", ["policy slot: the Policy", "routing slot: gateway-controller"], "maas")
    t.add("Policy", "MaaS", ["auth and token limits"], "maas")
    mp = t.add("ModelProvider", "KServe",
               ["aiTenantRef: AITenant", "backend.inferencePoolRef: pool", "status.proxyRef: set by MaaS"], "ks")
    bottom = t.close()

    m = Lane(f, "M", "Model namespace")
    m.add("MaaSModelRef", "user", ["not used to create the provider"])
    svc = m.add("LLMInferenceService", "user", ["needs a reference to the tenant"])
    pool = m.add("InferencePool", "KServe", ["endpointPickerRef: EPP Service"], "ks", 1)
    epp = m.add("EPP, workload", "KServe", ["Deployments and Services"], "ks", 1)
    m.close()
    f.rail(svc, [pool, epp])

    px = praxis_lane(f)

    sy = svc[1]
    f.line([left(svc, sy + 20), (360, sy + 20), (360, 105), right(ten, 105)], "warn", dash=True)
    f.pill(307, 105, "tenant", "warn")
    f.line([left(svc, sy + 38), (314, sy + 38), (314, mp[1] + 16), right(mp, mp[1] + 16)], "warn", dash=True)
    f.pill(314, 300, "KServe creates", "warn")
    py = pool[1] + pool[3] / 2
    f.line([right(mp, mp[1] + 60), (352, mp[1] + 60), (352, py), left(pool, py)])
    f.pill(352, 380, "backend")
    f.line([left(px), (710, px[1] + px[3] / 2), (710, py + 8), right(pool, py + 8)], dash=True)
    f.pill(710, 205, "routes to")
    f.h = bottom + 16
    f.legend([
        ("tile", "", "user or admin"),
        ("tile", "ks", "KServe"),
        ("tile", "maas", "MaaS"),
        ("tile", "gc", "gateway-controller"),
        ("rail", "", "owned through an ownerReference"),
        ("line", "", "reference held in a field"),
        ("dash", "", "controller action, no reference"),
        ("line", "warn", "red: listed as a shortcoming"),
        ("group", "", "namespace"),
    ])
    return f


@figure("relationships-option-2", "Custom resources in option 2, where MaaS creates the ModelProvider")
def relationships_option_2():
    f = RelFig("r3", 1040, 540,
               "Custom resources in option 2. KServe writes only in the model namespace and publishes the backend "
               "in the LLMInferenceService status. MaaS creates the ModelProvider for each MaaSModelRef in the "
               "tenant namespace, next to the Proxy and the Policy. The provider references its backend in the "
               "model namespace.")
    t = Lane(f, "T", "Tenant namespace")
    ten = t.add("AITenant", "platform admin", ["maps the tenant to its Proxy"])
    sub = t.add("MaaSSubscription", "admin", ["token limits per model"])
    auth = t.add("MaaSAuthPolicy", "admin", ["who may call which model"])
    t.add("Proxy", "MaaS", ["policy slot: the Policy", "routing slot: gateway-controller"], "maas")
    t.add("Policy", "MaaS", ["from subscriptions, auth policies"], "maas")
    mp = t.add("ModelProvider", "MaaS", ["backend: pool or Service", "tenant and model ID from MaaS"], "maas")
    bottom = t.close()

    m = Lane(f, "M", "Model namespace")
    ref = m.add("MaaSModelRef", "user", ["modelRef: LLMInferenceService", "cleanup finalizer already exists"])
    svc = m.add("LLMInferenceService", "user", ["status: backend, port,", "model names, Ready"])
    pool = m.add("InferencePool", "KServe", ["endpointPickerRef: EPP Service"], "ks", 1)
    epp = m.add("EPP, workload", "KServe", ["Deployments and Services"], "ks", 1)
    m.add("InferenceObjective", "MaaS", ["poolRef: InferencePool"], "maas")
    m.close()
    f.rail(svc, [pool, epp])

    px = praxis_lane(f)

    f.line([left(ref, 92), right(ten, 92)])
    f.pill(330, 92, "tenantRef")
    f.line([right(sub), (292, sub[1] + sub[3] / 2)], head=False)
    f.line([right(auth), (292, auth[1] + auth[3] / 2), (292, 116), left(ref, 116)])
    f.pill(350, 116, "modelRefs")
    f.line([left(ref, 140), (320, 140), (320, mp[1] + 16), right(mp, mp[1] + 16)], "maas", dash=True)
    f.pill(320, 330, "MaaS creates", "maas")
    py = pool[1] + pool[3] / 2
    f.line([right(mp, mp[1] + 52), (374, mp[1] + 52), (374, py), left(pool, py)])
    f.pill(374, 390, "backend")
    f.line([left(px), (710, px[1] + px[3] / 2), (710, py + 8), right(pool, py + 8)], dash=True)
    f.pill(710, 222, "routes to")
    f.h = bottom + 16
    f.legend([
        ("tile", "", "user or admin"),
        ("tile", "ks", "KServe"),
        ("tile", "maas", "MaaS"),
        ("tile", "gc", "gateway-controller"),
        ("rail", "", "owned through an ownerReference"),
        ("line", "", "reference held in a field"),
        ("dash", "", "controller action, no reference"),
        ("line", "warn", "red: listed as a shortcoming"),
        ("group", "", "namespace"),
    ])
    return f


@figure("relationships-option-3", "Custom resources in the preferred option, where MaaS writes the routing and no ModelProvider exists")
def relationships_option_3():
    f = RelFig("r4", 1040, 540,
               "Custom resources in the preferred option. There is no ModelProvider. maas-controller reads the "
               "LLMInferenceService status and publishes the backend and the model ID in the status of each "
               "MaaSModelRef. ai-gateway-controller (AGC) writes the routing of each MaaSModelRef inline in the Proxy "
               "of the tenant, which gateway-controller renders. KServe writes only in the model namespace.")
    t = Lane(f, "T", "Tenant namespace")
    ten = t.add("AITenant", "platform admin", ["maps the tenant to its Proxy"])
    sub = t.add("MaaSSubscription", "admin", ["token limits per model"])
    auth = t.add("MaaSAuthPolicy", "admin", ["who may call which model"])
    proxy = t.add("Proxy", "AGC", ["policy slot: the Policy", "routing: inline, for all models"], "agc")
    t.add("Policy", "MaaS", ["from subscriptions, auth policies"], "maas")
    t_bottom = t.close()

    m = Lane(f, "M", "Model namespace")
    ref = m.add("MaaSModelRef", "user", ["modelRef: LLMInferenceService", "the only object per published model", "status: backend, model ID, by MaaS"])
    svc = m.add("LLMInferenceService", "user", ["status: backend, port,", "model names, Ready"])
    pool = m.add("InferencePool", "KServe", ["endpointPickerRef: EPP Service"], "ks", 1)
    epp = m.add("EPP, workload", "KServe", ["Deployments and Services"], "ks", 1)
    m.add("InferenceObjective", "MaaS", ["poolRef: InferencePool"], "maas")
    bottom = max(t_bottom, m.close())
    f.rail(svc, [pool, epp])

    g = Lane(f, "G", "Praxis data plane")
    g.add("Platform ingress", "platform", ["forwards to the Praxis Service"])
    px = g.add("Praxis proxy", "gateway-controller", ["rendered from Proxy and Policy,", "reloads a routing change"], "gc")
    g.close()

    f.line([left(ref, 92), right(ten, 92)])
    f.pill(330, 92, "tenantRef")
    f.line([right(sub), (292, sub[1] + sub[3] / 2)], head=False)
    f.line([right(auth), (292, auth[1] + auth[3] / 2), (292, 116), left(ref, 116)])
    f.pill(350, 116, "modelRefs")
    f.line([left(ref, 140), (330, 140), (330, proxy[1] + 16), right(proxy, proxy[1] + 16)], dash=True)
    f.pill(330, 240, "AGC writes routing")
    py = pool[1] + pool[3] / 2
    f.line([right(proxy, proxy[1] + 56), (374, proxy[1] + 56), (374, py), left(pool, py)])
    f.pill(374, 292, "backend")
    f.line([left(px), (710, px[1] + px[3] / 2), (710, py + 8), right(pool, py + 8)], dash=True)
    f.pill(710, 225, "routes to")
    f.h = bottom + 16
    f.legend([
        ("tile", "", "user or admin"),
        ("tile", "ks", "KServe"),
        ("tile", "maas", "MaaS"),
        ("tile", "agc", "AGC"),
        ("tile", "gc", "gateway-controller"),
        ("rail", "", "owned through an ownerReference"),
        ("line", "", "reference held in a field"),
        ("dash", "", "controller action, no reference"),
        ("group", "", "namespace"),
    ])
    return f


# --- component map ---------------------------------------------------------------

WRITERS = [
    ("tile", "", "user or admin"),
    ("tile", "ks", "KServe"),
    ("tile", "maas", "MaaS"),
    ("tile", "agc", "AGC"),
    ("tile", "gc", "odh-model-controller"),
]


@figure("resources-tenant", "Custom resources of a MaaS tenant and the operands each controller applies for it")
def resources_tenant():
    f = RelFig("t1", 1040, 520,
               "Custom resources of a MaaS tenant. The platform admin writes the AITenant, which names the Gateway. "
               "maas-controller creates the tenant namespace and the MaasTenantConfig in it. From the "
               "MaasTenantConfig maas-controller applies maas-api, the AuthPolicy and the default token limit on "
               "the Gateway, and AGC applies the Praxis ext_proc servers and their EnvoyFilter. "
               "odh-model-controller adds an EnvoyFilter for the connection to Authorino.")
    t = Lane(f, "T", "ai-tenants and cluster scope")
    ait = t.add("AITenant", "platform admin", ["spec.gateway.name", "status.gatewayRef", "status.tenantNamespace"])
    t.add("Config", "MaaS", ["named default, cluster scoped", "owner of what MaaS applies"], "maas")
    t.add("AIGateway", "opendatahub-operator", ["modelsAsAService: Managed", "installs MaaS and AGC"])
    t_bottom = t.close()

    m = Lane(f, "M", "Tenant namespace")
    mtc = m.add("MaasTenantConfig", "MaaS", ["annotation payload-processing-type", "annotation payload-processing-status",
                                              "spec: maas-api, guardrails, scaling"], "maas")
    m.add("MaaSSubscription", "admin", ["token limits per model"])
    m.add("MaaSAuthPolicy", "admin", ["who may call which model"])
    m.add("Praxis ext_proc", "AGC", ["payload-processing-external-model,", "only with an external model"], "agc")
    m_bottom = m.close()

    g = Lane(f, "G", "Gateway and infra namespaces")
    gw = g.add("Gateway", "network admin", ["opendatahub.io/managed: false"])
    ap = g.add("AuthPolicy", "MaaS", ["<gateway>-maas-auth", "owner: the Gateway"], "maas", 1)
    g.add("TokenRateLimitPolicy", "MaaS", ["gateway-default-deny-<tenant>"], "maas")
    api = g.add("maas-api", "MaaS", ["Deployment, Service, HTTPRoute", "in the infra namespace"], "maas")
    ef = g.add("EnvoyFilter", "AGC", ["payload-processing: ipp-pre", "and ipp around Kuadrant"], "agc")
    g.add("Praxis ext_proc", "AGC", ["payload-pre-processing and", "payload-processing"], "agc")
    g.add("EnvoyFilter", "odh-model-ctrl", ["<gateway>-authn-ssl, when", "Authorino has TLS enabled"], "gc")
    bottom = max(t_bottom, m_bottom, g.close())
    f.rail(gw, [ap])

    f.line([(141, 78), (141, 30), (899, 30), (899, 78)])
    f.pill(520, 30, "spec.gateway")
    ay, my = ait[1] + 52, mtc[1] + 20
    f.line([right(ait, ay), (325, ay), (325, my), left(mtc, my)], dash=True)
    f.pill(325, ay + 22, "MaaS creates")
    y1, y2 = mtc[1] + 46, mtc[1] + 70
    f.line([right(mtc, y1), (742, y1), (742, api[1] + 20), left(api, api[1] + 20)], dash=True)
    f.pill(742, y1 + 110, "MaaS")
    f.line([right(mtc, y2), (690, y2), (690, ef[1] + 20), left(ef, ef[1] + 20)], dash=True)
    f.pill(690, ef[1] - 30, "AGC")
    f.h = bottom + 16
    f.legend(WRITERS[:1] + WRITERS[2:] + [
        ("rail", "", "owned through an ownerReference"),
        ("line", "", "reference held in a field"),
        ("dash", "", "applied by that controller"),
        ("group", "", "namespace"),
    ])
    return f


@figure("resources-model-extras", "Objects of odh-model-controller and MaaS next to a KServe model on a tenant Gateway")
def resources_model_extras():
    f = RelFig("t2", 1040, 420,
               "What two more controllers write for a KServe model on a MaaS tenant Gateway. In the model "
               "namespace odh-model-controller writes an anonymous AuthPolicy on the HTTPRoute when the service "
               "turns authentication off, next to the token limit and the InferenceObjective of MaaS. On the "
               "Gateway it writes an EnvoyFilter and leaves the AuthPolicy to MaaS, because the Gateway is marked "
               "as not managed. For Grid it writes a cluster scoped InferenceProvider.")
    t = Lane(f, "T", "Model namespace")
    svc = t.add("LLMInferenceService", "user", ["gateway.refs: the tenant Gateway", "enable-auth annotation"])
    route = t.add("HTTPRoute", "KServe", ["<name>-kserve-route"], "ks", 1)
    t.add("AuthPolicy", "odh-model-ctrl", ["anonymous, targets the route", "only when enable-auth is false"], "gc", 2)
    t.add("TokenRateLimitPolicy", "MaaS", ["maas-trlp-<model>", "targets the route"], "maas", 2)
    t.add("InferenceObjective", "MaaS", ["priority of a subscription", "poolRef: the InferencePool"], "maas")
    t_bottom = t.close()
    f.rail(svc, [route])

    m = Lane(f, "M", "Gateway namespace")
    gw = m.add("Gateway", "network admin", ["opendatahub.io/managed: false", "authorino-tls-bootstrap: true"])
    ap = m.add("AuthPolicy", "MaaS", ["<gateway>-maas-auth", "the only AuthPolicy on the Gateway"], "maas", 1)
    m.add("EnvoyFilter", "odh-model-ctrl", ["<gateway>-authn-ssl", "TLS from Envoy to Authorino"], "gc")
    m.add("AuthPolicy", "odh-model-ctrl", ["<gateway>-authn: not written on", "a Gateway that is not managed"])
    m_bottom = m.close()
    f.rail(gw, [ap])

    g = Lane(f, "G", "Cluster scope")
    ip = g.add("InferenceProvider", "odh-model-ctrl", ["grid.praxis.fast, one per", "service and Gateway"], "gc")
    bottom = max(t_bottom, m_bottom, g.close())

    f.line([right(svc, 100), left(gw, 100)])
    f.pill(325, 100, "gateway.refs")
    f.line([(141, 78), (141, 30), (899, 30), (899, 78)], dash=True)
    f.pill(520, 30, "odh-model-controller writes, when Grid is enabled")
    f.h = bottom + 16
    f.legend(WRITERS[:3] + WRITERS[4:] + [
        ("rail", "", "owned through an ownerReference"),
        ("line", "", "reference held in a field"),
        ("dash", "", "controller action, no reference"),
        ("group", "", "namespace"),
    ])
    return f


@figure("resources-external-status", "Objects of an external model by namespace, with the status AGC writes and MaaS reads")
def resources_external_status():
    f = RelFig("t3", 1040, 560,
               "An external model on a tenant that uses Praxis. The user writes the ExternalModel, the "
               "ExternalProvider and the MaaSModelRef. AGC writes the HTTPRoute next to the model, a Service and "
               "a ServiceEntry next to the provider, a DestinationRule and an EnvoyFilter in the Gateway "
               "namespace, and the routing overlay in the tenant namespace. It then writes the route into the "
               "status of the ExternalModel. MaaS reads it from there and attaches the token limit to the route.")
    t = Lane(f, "T", "Model and provider namespace")
    em = t.add("ExternalModel", "user", ["externalProviderRefs, gatewayRefs", "status.gateways[].httpRouteRef"])
    route = t.add("HTTPRoute", "AGC", ["external-model-<model>", "two rules per provider"], "agc", 1)
    t.add("TokenRateLimitPolicy", "MaaS", ["maas-trlp-<model>", "targets the route"], "maas", 2)
    t.add("MaaSModelRef", "user", ["modelRef: the ExternalModel", "route read from its status"])
    prov = t.add("ExternalProvider", "user", ["endpoint, auth.secretRef", "status written by AGC"])
    svc = t.add("Service, ServiceEntry", "AGC", ["provider-<name>"], "agc", 1)
    t_bottom = t.close()
    f.rail(prov, [svc])

    m = Lane(f, "M", "Tenant namespace")
    m.add("MaasTenantConfig", "MaaS", ["payload-processing-status: steady", "is required by AGC"], "maas")
    ov = m.add("ConfigMap routing-overlay", "AGC", ["providers, weights and", "credential names"], "agc")
    m.add("Praxis ext_proc", "AGC", ["reads the overlay, picks the", "provider, injects the credential"], "agc")
    m.add("AIGuardrail", "admin", ["NeMo reference and checks", "status written by AGC"])
    m_bottom = m.close()

    g = Lane(f, "G", "Gateway namespace")
    g.add("Gateway", "network admin", ["parent of the route"])
    g.add("DestinationRule", "AGC", ["TLS to the provider,", "one per provider"], "agc")
    g.add("EnvoyFilter", "AGC", ["turns the ext_proc filters", "on for this route"], "agc")
    bottom = max(t_bottom, m_bottom, g.close())

    f.line([(141, 78), (141, 30), (899, 30), (899, 78)])
    f.pill(520, 30, "gatewayRefs, or the Gateway of the tenant")
    ey, oy = em[1] + 46, ov[1] + 20
    f.line([right(em, ey), (325, ey), (325, oy), left(ov, oy)], dash=True)
    f.pill(325, oy + 22, "AGC renders")
    f.h = bottom + 16
    f.legend(WRITERS[:1] + WRITERS[2:4] + [
        ("rail", "", "owned through an ownerReference"),
        ("line", "", "reference held in a field"),
        ("dash", "", "controller action, no reference"),
        ("group", "", "namespace"),
    ])
    return f


@figure("install-chain", "Which operator installs which controller, and what each controller applies per tenant")
def install_chain():
    f = Fig("c1", 1040, 530,
            "Who installs whom. The DataScienceCluster makes opendatahub-operator create the AIGateway resource "
            "and install KServe and odh-model-controller. ai-gateway-operator installs maas-controller and "
            "ai-gateway-controller together, and the Grid operator. Per tenant, maas-controller applies maas-api "
            "and the policies, and ai-gateway-controller applies the Praxis ext_proc servers. Istio, Kuadrant, "
            "Postgres and NeMo Guardrails are installed separately.")
    w, h = 220, 70
    xs = (20, 280, 540, 800)
    f.tile(xs[0], 30, w, h, "DataScienceCluster", "admin", ["components.aigateway: Managed"])
    f.tile(xs[1], 30, w, h, "opendatahub-operator", None, ["creates the AIGateway resource"])
    f.tile(xs[2], 30, w, h, "AIGateway", None, ["modelsAsAService, aiGrid,", "batchGateway"])
    f.tile(xs[3], 30, w, h, "ai-gateway-operator", None, ["applies vendored manifests,", "pinned per branch"])
    for a, b in zip(xs, xs[1:]):
        f.edge([(a + w, 65), (b, 65)])

    f.group(8, 150, 244, 240, "Model serving")
    f.tile(xs[0], 174, w, h, "KServe controller", None, ["LLMInferenceService: route,", "pool, EPP, workload"], "ks")
    f.tile(xs[0], 304, w, h, "odh-model-controller", None, ["gateway auth for KServe,", "Grid InferenceProvider"], "gc")
    f.edge([(xs[1] + 30, 100), (xs[1] + 30, 124), (130, 124), (130, 150)])

    f.group(268, 150, 764, 110, "Installed by ai-gateway-operator")
    f.tile(xs[1], 174, w, h, "maas-controller", "modelsAsAService", ["tenants, policies, model status"], "maas")
    f.tile(xs[2], 174, w, h, "ai-gateway-controller", "same toggle", ["Praxis ext_proc, external models"], "agc")
    f.tile(xs[3], 174, w, h, "Grid operator", "aiGrid", ["grid.praxis.fast resources"])
    f.edge([(xs[3] + 110, 100), (xs[3] + 110, 150)])

    f.group(268, 284, 504, 106, "Applied per tenant")
    f.tile(xs[1], 304, w, h, "maas-api and policies", "MaaS", ["payload processor when the", "tenant selects ipp"], "maas")
    f.tile(xs[2], 304, w, h, "Praxis ext_proc", "AGC", ["two Deployments, a third for", "external models, EnvoyFilters"], "agc")
    f.edge([(xs[1] + 110, 244), (xs[1] + 110, 304)])
    f.edge([(xs[2] + 110, 244), (xs[2] + 110, 304)])

    f.group(8, 420, 1024, 90, "Needed on the cluster, installed separately")
    f.tile(xs[0], 440, w, 54, "Gateway API on Istio", None, ["implements the Gateway"])
    f.tile(xs[1], 440, w, 54, "Kuadrant", None, ["Authorino and Limitador"])
    f.tile(xs[2], 440, w, 54, "Postgres", None, ["API keys of maas-api"])
    f.tile(xs[3], 440, w, 54, "NeMo Guardrails", None, ["only for guardrails"])
    f.h = 520
    f.legend([
        ("tile", "ks", "KServe"),
        ("tile", "gc", "odh-model-controller"),
        ("tile", "maas", "MaaS, and what it applies"),
        ("tile", "agc", "AGC, and what it applies"),
        ("line", "", "creates, installs or applies"),
    ])
    return f


@figure("runtime-deps", "Processes behind one request on a MaaS tenant Gateway and what each of them needs")
def runtime_deps():
    f = Fig("c2", 1040, 580,
            "The processes behind one request. The Envoy of the Gateway runs up to six steps. Five of them "
            "call another process: the two shared Praxis ext_proc servers, Authorino and "
            "Limitador, the Praxis server for external models and the EPP. Authorino calls maas-api, which "
            "needs Postgres and the Kubernetes API. The Praxis servers need NeMo Guardrails and the files AGC "
            "renders. The last step connects to the pod or to the provider.")
    c1, c2, c3, w, w3, h, pitch, y0 = 28, 384, 740, 296, 272, 66, 82, 68
    rows = [
        ("ext_proc ipp-pre", ["fails closed, body buffered"], "",
         "payload-pre-processing", "Praxis", ["model name from the body", "into a header"], "agc"),
        ("Kuadrant filter", ["authentication, then token limit"], "",
         "Authorino, Limitador", "Kuadrant", ["one AuthPolicy per Gateway,", "one token limit per model"], ""),
        ("ext_proc ipp", ["fails closed, response streamed"], "",
         "payload-processing", "Praxis", ["strips MaaS headers, usage,", "guardrails, API translation"], "agc"),
        ("ext_proc external-model", ["two filters, only on routes", "of external models"], "",
         "external-model ext_proc", "Praxis", ["picks the provider,", "injects its credential"], "agc"),
        ("ext_proc of the pool", ["only on routes to an InferencePool"], "",
         "EPP", "KServe", ["picks the pod, fails open"], "ks"),
        ("Router", ["HTTPRoute of the model"], "",
         "vLLM pod, or the provider", None, ["Envoy opens this connection"], ""),
    ]
    for i, (k1, s1, a1, k2, o2, s2, a2) in enumerate(rows):
        y = y0 + i * pitch
        f.tile(c1, y, w, h, k1, None, s1, a1)
        f.tile(c2, y, w, h, k2, o2, s2, a2)
        f.edge([(c1 + w, y + 33), (c2, y + 33)])
    bottom = y0 + 6 * pitch - (pitch - h) + 12
    f.group(16, 44, 320, bottom - 44, "Envoy of the Gateway")
    f.group(372, 44, 320, bottom - 44, "Called for each request")
    f.group(728, 44, 296, bottom - 44, "What those need")

    def need(row, kind, owner, subs, accent=""):
        y = y0 + row * pitch
        f.tile(c3, y, w3, h, kind, owner, subs, accent)
        return y

    pg = need(0, "Postgres", None, ["API key lookup by hash"])
    api = need(1, "maas-api", "MaaS", ["validates the key, selects the", "subscription, cached 60 s"], "maas")
    need(2, "NeMo Guardrails", None, ["when a guardrail is attached"])
    need(3, "Overlay and credentials", "AGC", ["a ConfigMap and the Secrets", "of the providers, mounted"], "agc")
    need(4, "Kubernetes API", None, ["EPP and maas-api informers,", "token review by Authorino"])
    for row in (1, 2, 3, 4):
        y = y0 + row * pitch + 33
        f.edge([(c2 + w, y), (c3, y)])
    f.edge([(c3 + w3 / 2, api), (c3 + w3 / 2, pg + h)])
    f.h = bottom + 12
    f.legend([
        ("tile", "agc", "applied by AGC"),
        ("tile", "ks", "applied by KServe"),
        ("tile", "maas", "applied by maas-controller"),
        ("line", "", "calls or reads"),
        ("group", "", "where it runs in the path"),
    ])
    return f
