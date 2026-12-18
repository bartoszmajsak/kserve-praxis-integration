"""Request paths, controller ownership and experiments for the migration proposal."""
from figures import FIGURES, figure
from layout import Column, FlowFig, bottom, lanes

KS, MAAS, AGC, ODH = "w1", "w2", "w3", "w4"

@figure("same-listener", "An exact POST match changes the winning route for both models on one HTTPS listener.")
def same_listener():
    f = FlowFig("one", "Both requests use the same URL on acme-gw, port 443. Before promotion the model header "
            "selects the local pool or provider. After promotion the exact POST rule wins for both. "
            "Removing the method restores the original order for these two models.")
    for x, title, accent, first, second, outcome in (
        (16, "DIRECT    /    BEFORE AND AFTER ROLLBACK", "now",
         ("1   Model routes", "Exact path and model header"),
         ("2   Forwarding route", "Exact path only"),
         ("Two direct backends", "llama uses the picker, orca uses a Service")),
        (548, "FORWARDED    /    AFTER PROMOTION", "next",
         ("1   Forwarding route", "Exact path and POST method"),
         ("2   Model routes", "Exact path and model header"),
         ("One proxy Service", "Both models reach the candidate")),
    ):
        c = Column(f, x, 476, title, accent)
        c.box("POST   /v1/chat/completions", w=304)
        c.arrow("same host and port")
        c.begin("acme-gw   /   serve   /   HTTPS 443", accent)
        c.tile(first[0], "wins", [first[1]], accent, icon="route")
        c.tile(second[0], "available", [second[1]], icon="route")
        c.end()
        c.arrow("first match")
        c.tile(outcome[0], None, [outcome[1]], accent)
    f.fit(c)
    return f


@figure("requests", "The RHOAI 3.6 and proposed MaaS data planes use the same Gateway, endpoint picker and workers.")
def requests():
    f = FlowFig("rq", "In RHOAI 3.6, Envoy uses external processing and Kuadrant policies, calls the endpoint picker and contacts a worker. "
            "In the proposed data plane, Envoy forwards to standalone Praxis, which checks policy, calls the same picker and sends the request to the chosen worker.")
    direct = Column(f, 16, 476, "RHOAI 3.6 DATA PLANE    /    ENVOY + EXTPROC", "now")
    delegated = Column(f, 548, 476, "PROPOSED DATA PLANE    /    STANDALONE PRAXIS", "next")
    for col in (direct, delegated):
        col.box("Client    /    model = llama", w=244)
        col.arrow("same public URL")
    direct.begin("Tenant Gateway   /   Envoy", "now")
    direct.tile("Model HTTPRoute", "KServe", ["matches the request and names the pool"], icon="route")
    direct.tile("Authorization and limits", "MaaS", ["Kuadrant applies Gateway and route policies"], icon="shield")
    caller = direct.tile("Endpoint selection", "Istio", ["Envoy asks the picker for a worker"], "warn", icon="ext")
    direct.end()
    delegated.begin("Tenant Gateway   /   Envoy", "next")
    delegated.tile("Forwarding HTTPRoute", "AGC", ["sends inference requests to the proxy Service"], icon="route")
    delegated.end()
    delegated.arrow()
    delegated.begin("Praxis   /   standalone proxy", "next")
    delegated.tile("Authorization and limits", "MaaS", ["PPE applies the tenant policy for this model"], icon="shield")
    other = delegated.tile("Endpoint selection", "Praxis", ["Praxis asks the picker for a worker"], "warn", icon="ext")
    delegated.end()
    f.connect(caller, other, "moves", "warn", dash=True)
    y = delegated.y + 60
    for col in (direct, delegated):
        picker, worker = col.split(221, 225)
        picker.arrow("1   gRPC", gap=y-col.y, both=True)
        picker.tile("EPP", "KServe", ["selects a pod from the pool"], icon="ext")
        worker.arrow("2   HTTP request", gap=y-col.y)
        worker.tile("Worker", "KServe", ["serves the model"], icon="pool")
    f.fit(direct, delegated)
    f.legend([("tile", "warn", "caller of the picker"), ("line", "", "request or picker call"),
              ("group", "", "one proxy"), (None, "", "right label identifies the controller")])
    return f


@figure("ownership", "Who verifies the claim, assigns routing and confirms the changes to model routes.")
def ownership():
    f = FlowFig("ow", "The model owner publishes a service through a tenant. MaaS reads backend status, validates "
            "the Gateway claim and writes policy. AGC verifies the proxy and records routing delegation "
            "on AITenant. ODH KServe detaches matching parents and AGC checks the result.")
    model, maas, agc = lanes(f, "Service and direct routing", "Publication and policy", "Tenant and ingress")
    svc = model.add("LLMInferenceService", "owner", ["Gateway reference, model ID"])
    ref = maas.add("MaaSModelRef", "owner", ["published model, tenant name"])
    tenant = agc.add("AITenant", "admin", ["Requested Gateway", "Tenant identity"])
    status = model.add("Service status", "KServe", ["pool, EPP, port and paths", "workload readiness"], KS)
    resolved = maas.add("Publication check", "MaaS", ["GatewayClaimed is true", "verified backend and model IDs"], MAAS)
    proxy = agc.add("Proxy", "AGC", ["model, paths and EPP target", "tenant policy reference"], AGC)
    model.skip(24)
    maas.skip(24)
    agc.skip(24)
    signal = model.add("Route delegation", "AGC", ["AITenant status", "dataPlane.mode: Praxis"], AGC)
    receipt = maas.add("Runtime check", "AGC", ["Current routes and policy", "on every serving process"], AGC)
    rule = agc.add("Policy", "MaaS", ["access, guardrails and", "token budgets"], MAAS)
    state = model.add("Managed routes", "ODH KServe", ["matching parents detached"], KS)
    ready = maas.add("Route verification", "AGC", ["check live Gateway parents"], AGC)
    agc.add("Gateway auth", "ODH", ["skip ODH auth for MaaS"], ODH)
    floor = max(model.close(), maas.close(), agc.close())
    f.connect(ref,svc,"modelRef")
    f.connect(ref,tenant,"tenantRef")
    f.connect(resolved,status,"reads",MAAS,dash=True)
    f.connect(proxy,resolved,"reads",AGC,dash=True)
    f.connect(receipt,rule,"checks",AGC,dash=True)
    f.connect(receipt,signal,"verified",AGC,dash=True)
    f.connect(ready,state,"checks",AGC,dash=True)
    f.fit(floor)
    f.legend([("tile","","admin or model owner"),("tile",KS,"KServe"),("tile",MAAS,"MaaS"),("tile",AGC,"AGC"),
              ("tile",ODH,"ODH controller"),("line","","object reference"),("dash","","reconciliation")])
    return f


@figure("scopes", "Optional policy with service selection, one Gateway section and a result per target.")
def scopes():
    f = FlowFig("sc", "AGC selects local services by name, label or namespace and specifies one existing Gateway section. "
            "KServe validates each match and reports actual route state.")
    f.title(18,26,"01   SERVICES IN RESEARCH")
    f.title(386,26,"02   EXISTING ATTACHMENT","w3")
    f.title(754,26,"03   STATUS PER SERVICE","now")
    left = f.tile(18,44,268,88,"Select one method","AGC",
                  ["targetRefs · named services","targetSelector · labels","allInNamespace · all services"])
    mid = f.tile(386,44,268,88,"gatewayRef","AGC",
                 ["openshift-ingress / acme-gw","sectionName: serve","routing: Delegated"], AGC)
    right = f.tile(754,44,268,88,"Conditions","KServe",
                   ["Accepted confirms the match","Reconciled confirms removal","Other parents stay intact"], KS)
    f.connect(left,mid,"intersect",AGC)
    f.connect(mid,right,"verify",KS)
    start, end = bottom(right),bottom(left)
    f.edge([start,(start[0],184),(end[0],184),end],AGC,dash=True)
    f.pill(520,184,"AGC checks every target before cleanup",AGC)
    f.h = 212
    return f


class PolicyOverview(FlowFig):
    """Keep the object references and the runtime calls distinct on small screens."""

    def inline(self, indent=""):
        f = FlowFig("ppsm", self.label, w=360)
        f.title(12, 23, "01   CONFIGURATION")
        f.tile(12, 38, 336, 88, "Policy and Proxy", "Controllers",
               ["MaaS writes access rules and limits.", "AGC references the Policy in the Proxy.",
                "The Praxis controller renders both."], AGC)
        f.title(12, 158, "02   INFERENCE")
        gateway = f.tile(12, 172, 336, 54, "Tenant Gateway", "Envoy",
                         ["Forward requests to standalone Praxis."], "now")
        proxy = f.tile(12, 256, 336, 120, "Tenant proxy", "Praxis and PPE",
                       ["Resolve the model and verify identity.", "Call maas-api for the subscription.",
                        "Check the shared Redis allowance.", "Remove credentials and select a backend.",
                        "PPE charges final usage once in Redis."], "next")
        f.connect(gateway, proxy)
        target = f.tile(12, 420, 336, 72, "Worker or provider", None,
                        ["Receives only authorized requests.", "Returns the response through Praxis."])
        f.connect(proxy, target, "allowed", "next")
        f.fit(target)
        return super().inline(indent) + "\n" + f.inline(indent)


@figure("mode-policy-engine", "MaaS owns Policy, AGC owns Proxy and the Praxis Gateway Controller renders both. "
                              "PPE calls maas-api for the subscription and uses Redis for the shared allowance.")
def mode_policy_engine():
    f = PolicyOverview("pp", "The Praxis Gateway Controller renders the Proxy and its referenced Policy. "
                       "Envoy forwards inference to the tenant proxy. PPE checks identity, subscription and quota. "
                       "Only admitted requests reach a worker or provider. PPE debits the shared Redis counter.")
    f.title(16, 25, "01   CONFIGURATION")
    policy = f.tile(16, 43, 252, 72, "Policy", "maas-controller",
                    ["Model access and subscription limits", "Derived from MaaS resources"], MAAS)
    proxy = f.tile(376, 43, 288, 72, "Proxy", "AGC",
                   ["Model routes and backend targets", "Reference to the tenant Policy"], AGC)
    config = f.tile(772, 43, 252, 72, "Runtime files", "gateway-controller",
                    ["Proxy and policy documents", "Loaded by each serving process"], "next")
    f.connect(proxy, policy, "references", AGC)
    f.connect(proxy, config, "render both", "next", dash=True)
    f.rule(16, 139, 1024, 139)
    f.title(16, 167, "02   INFERENCE")
    ingress = f.tile(16, 235, 252, 72, "Tenant Gateway", "Envoy",
                     ["Same public URL and model ID", "One forwarding HTTPRoute"], "now")
    host = f.tile(376, 219, 288, 104, "Standalone Praxis", "Tenant proxy",
                  ["Resolve the model from the request", "PPE verifies access and quota",
                   "Remove caller credentials", "Select a backend, using the EPP if set"], "next")
    api = f.tile(772, 182, 252, 72, "maas-api", "MaaS",
                 ["Validate API keys", "Select the subscription"], MAAS)
    store = f.tile(772, 288, 252, 72, "Redis", "Shared counters",
                   ["Check the remaining allowance", "Debit final usage once"], MAAS)
    f.connect(ingress, host, "HTTPS", "now")
    f.connect(host, api, "internal API", MAAS, ya=252, both=True)
    f.connect(host, store, "quota", MAAS, ya=292, both=True)
    target = f.tile(376, 376, 288, 72, "Worker or provider", None,
                    ["Receives only authorized requests", "Returns the response through Praxis"])
    f.connect(host, target, "allowed", "next")
    f.fit(target)
    return f


class UpgradePreflight(FlowFig):
    """On narrow screens, label each outcome instead of linking alternative branches."""

    def inline(self, indent=""):
        f = FlowFig("pfsm", self.label, w=360)
        f.tile(12, 12, 336, 54, "RHOAI Operator", None, ["Check every AITenant on the cluster."])
        f.tile(12, 88, 336, 88, "Any tenant blocked or unverified", None,
               ["Keep MaaS and AI Gateway on 3.6.", "Continue serving. Report blockers", "and check again after corrections."], "warn")
        f.tile(12, 190, 336, 88, "All tenants eligible", None,
               ["Verify Praxis for every tenant.", "Route new requests to Praxis.", "Drain 3.6 requests and record usage."], "next")
        f.rule(12, 296, 348, 296)
        last = f.tile(12, 314, 336, 72, "KServe can upgrade independently", None,
                      ["Keep direct routes on a 3.6 hold.", "Read tenant status for delegation."], KS)
        f.fit(last)
        return super().inline(indent) + "\n" + f.inline(indent)


@figure("upgrade-preflight", "One blocked tenant keeps MaaS and AI Gateway on 3.6. Once all tenants qualify, they move together. KServe upgrades independently.")
def upgrade_preflight():
    f = UpgradePreflight("pf", "The RHOAI Operator checks every AITenant. If one is blocked or unverified, "
                         "keep both control planes on 3.6 and report corrections. When all qualify, upgrade all tenants "
                         "to standalone Praxis automatically. ODH KServe reads the tenant claim and routing assignment.")
    check = f.tile(16, 66, 236, 72, "RHOAI Operator", None,
                   ["Check every AITenant", "before replacing controllers"])
    hold = f.tile(404, 16, 273, 72, "Stay on 3.6", None,
                  ["Keep MaaS and AI Gateway running", "Continue serving every tenant"], "warn")
    fix = f.tile(749, 16, 275, 72, "Report blockers", None,
                 ["Identify each tenant and resource", "Recheck after corrections"], "warn")
    go = f.tile(404, 116, 273, 72, "Prepare all tenants", None,
                ["Upgrade MaaS and AI Gateway", "Verify Praxis on every replica"], "next")
    switch = f.tile(749, 116, 275, 72, "Switch traffic", None,
                    ["Route new requests to Praxis", "Drain 3.6 requests and record usage"], "next")
    f.connect(check, hold, "Any blocked", "warn", ya=86)
    f.connect(check, go, "All eligible", "next", ya=118)
    f.connect(hold, fix, accent="warn")
    f.connect(go, switch, accent="next")
    f.rule(16, 208, 1024, 208)
    f.title(16, 236, "KSERVE   /   INDEPENDENT UPGRADE", KS)
    f.text(404, 236, "ODH KServe keeps direct routes on a 3.6 hold and reads tenant status for delegation.")
    f.h = 256
    return f


@figure("migration-stages", "The 3.6 routes serve traffic through preparation. New requests move to Praxis as each replica switches. Cleanup follows the last 3.6 charge.")
def migration():
    f = FlowFig("mg", "The Operator checks all tenants. While 3.6 serves requests, prepare and verify Praxis. "
            "New calls reach Praxis as each Envoy applies the change. Keep the old processors and counters "
            "until earlier requests finish and their usage is recorded. Recover only on Praxis.")
    for i, (title, public, direct, proxy, quota, signal) in enumerate([
        ("1    PREFLIGHT", "3.6 routes", "Serving", "Check prerequisites", "Limitador", "Check all tenants"),
        ("2    PREPARE", "3.6 routes", "Serving", "Verify each replica", "Limitador · test PPE separately", "Verify all tenants"),
        ("3    SWITCH", "Varies by replica", "Detach direct parents", "Accept new requests", "Count each charge once", "Check remaining 3.6 work"),
        ("4    CLEAN UP", "Praxis", "Detached", "Serving", "Verify balance and expiry", "Remove unused resources")]):
        accent = ("now", "now", "warn", "next")[i]
        col = Column(f, 8+i*258, 250, title, accent, inset=5)
        col.tile("New requests", "Envoy", [public], accent=accent, icon="hex")
        col.skip(10)
        col.tile("Model route", "KServe", [direct], accent="now" if i<2 else "")
        col.tile("Direct API route", "MaaS", [direct], accent="now" if i<2 else "")
        col.tile("Forwarding", "AGC", [proxy], accent="next" if i>=2 else "")
        col.skip(10)
        col.tile("Inference quota", "MaaS", [quota], accent=accent)
        col.tile("Upgrade", "Platform", [signal])
        f.fit(col)
    f.legend([("tile","now","3.6"),("tile","warn","overlap during convergence"),("tile","next","3.7"),
              (None,"","the client URL stays the same")])
    return f


class RequestOverview(FlowFig):
    """Stack the same path on narrow screens so the picker and worker stay visible."""
    def inline(self, indent=""):
        mobile = FlowFig("solomobile", self.label, w=360)
        col = Column(mobile, 10, 340, top=14, inset=0)
        col.box("Client   /   model = llama", w=235)
        col.arrow()
        col.tile("Tenant Gateway", "Istiod", ["Envoy forwards to the proxy Service"], icon="hex")
        col.arrow()
        col.tile("Praxis", "AGC and MaaS", ["Checks model access and budget"], "next", icon="shield")
        epp, worker = col.split(162, 162, gap=16)
        epp.arrow("1   gRPC", both=True, dash=True)
        worker.arrow("2   HTTP")
        epp.tile("EPP", "KServe", ["Selects a worker", "from the pool"], icon="ext")
        worker.tile("Worker", "KServe", ["Serves the request", "for llama"], icon="pool")
        mobile.fit(col)
        return super().inline(indent) + "\n" + mobile.inline(indent)


@figure("standalone", "Praxis checks model access, consults the picker and sends the request to a worker.")
def standalone():
    f = RequestOverview("solo", "A client asks the tenant Gateway for llama. Envoy forwards the request to Praxis. "
            "Praxis authorizes it, asks the KServe endpoint picker for a worker, then sends the request "
            "to that worker. The picker never carries the inference stream.")
    client = f.tile(18, 28, 155, 72, "Client", "user",
                    ["Same public URL", "model = llama"], icon="user")
    gateway = f.tile(220, 28, 230, 72, "Tenant Gateway", "Istiod",
                     ["Envoy forwards inference", "to the proxy Service"], icon="hex")
    praxis = f.tile(503, 28, 247, 72, "Praxis", "AGC and MaaS",
                    ["Checks model access and budget", "then asks the EPP for a worker"], "next", icon="shield")
    worker = f.tile(835, 28, 187, 72, "Worker", "KServe",
                    ["Serves the request", "for llama"], icon="pool")
    picker = f.tile(503, 157, 247, 56, "Endpoint picker", "KServe",
                    ["Selects a pod from the pool"], icon="ext")
    f.connect(client, gateway)
    f.connect(gateway, praxis)
    f.connect(praxis, picker, "1   gRPC", dash=True, both=True)
    f.connect(praxis, worker, "2   HTTP")
    f.fit(picker)
    f.legend([("line", "", "inference request"), ("dash", "", "picker call and response"),
              ("tile", "next", "standalone proxy"), (None, "", "right label names the owner")])
    return f

# Text shared by the horizontal and narrow layouts of the design overview.
INPUTS = [
    ("Publish model", "Model owner", ["LLMInferenceService llama", "MaaSModelRef for acme"]),
    ("Backend", "KServe", ["Reports workload and paths", "and any configured picker"]),
    ("Access policy", "MaaS", ["Validates the publication", "and writes tenant Policy"]),
    ("Proxy", "AGC", ["References the tenant Policy", "Configures model routing"]),
]
STAGES = [
    ("Prepare", "All tenants", ["Check eligibility on 3.6", "Verify Praxis on every replica", "Keep serving on 3.6"], "now"),
    ("Switch", "Route owners", ["Detach direct routes", "New calls move to Praxis", "Let earlier calls finish on 3.6"], "warn"),
    ("Clean up", "Controllers", ["Check all Gateway replicas", "Confirm the last 3.6 charge", "Remove obsolete resources"], "next"),
]


def stage_tile(f, index, x, y, w):
    title, owner, lines, accent = STAGES[index]
    f.over.append(f'<g data-step="{index}">')
    box = f.tile(x, y, w, 88, title, owner, lines, accent)
    f.over.append("</g>")
    return box


class TenantOverview(FlowFig):
    """Provide a vertical reading order on phones, with the same stage identifiers."""
    def inline(self, indent=""):
        f = FlowFig("thin", self.label, w=360)
        f.title(14, 23, "01   CONTROLLER INPUTS")
        col = Column(f, 14, 332, top=38, inset=0)
        col.tile("Scope", "Tenant admin", ["AITenant · models and budgets"])
        for title, owner, lines in INPUTS:
            col.tile(title, owner, lines)
        y = col.y + 36
        f.title(14, y, "02   UPGRADE")
        boxes = [stage_tile(f, i, 14, y + 14 + i * 134, 332) for i in range(3)]
        f.connect(boxes[0], boxes[1], "All ready")
        f.connect(boxes[1], boxes[2], "Settled")
        y += 408
        f.title(14, y, "03   ONE PUBLIC URL")
        edge = f.tile(14, y + 14, 332, 54, "Client", None, ["Same hostname, path and model ID"])
        y += 82
        gw = f.tile(14, y + 14, 332, 54, "Tenant Gateway", "Istiod", ["One HTTPS listener · serve"])
        f.connect(edge, gw)
        f.over.append('<g data-branch="0">')
        before = f.tile(14, y+102, 159, 72, "3.6", "Envoy", ["Kuadrant checks", "Model or API"], "now")
        f.over.append('</g><g data-branch="1">')
        after = f.tile(187, y+102, 159, 72, "3.7", "Praxis", ["PPE checks", "Model or API"], "next")
        f.over.append('</g>')
        be = f.tile(14, y+208, 332, 72, "Tenant backends", None,
                    ["Inference · worker or workload Service", "Public API · maas-api Service"])
        for i, route in enumerate((before, after)):
            f.under.append(f'<g data-path="{i}">')
            f.connect(gw, route)
            f.connect(route, be)
            f.under.append("</g>")
        f.fit(be)
        return super().inline(indent) + "\n" + f.inline(indent)


@figure("tenant-handoff", "Who configures the tenant Proxy, switches traffic and removes direct routes.")
def tenant_handoff():
    f = TenantOverview("handoff", "The owner publishes a KServe model. The admin confirms which models share a budget. "
        "When all tenants qualify, the RHOAI Operator upgrades MaaS and AI Gateway automatically. "
        "The 3.6 path serves while Praxis is verified. New requests move as each direct route is detached. "
        "Cleanup waits for all 3.6 responses and charges. Both paths use the same public URL and model ID.")
    f.title(18, 25, "01   CONTROLLER INPUTS")
    f.text(1020, 25, "The tenant keeps its Gateway claim.", anchor="end")
    tiles = [f.tile(18 + i*261, 42, 221, 72, title, owner, lines)
             for i, (title, owner, lines) in enumerate(INPUTS)]
    for a, b in zip(tiles, tiles[1:]):
        f.connect(a, b, dash=True)
    # MaaSModelRef goes straight to MaaS. Only the service is an input to KServe.
    start, end = bottom(tiles[0]), bottom(tiles[2])
    f.edge([start,(start[0],140),(end[0],140),end],dash=True)
    f.pill((start[0]+end[0])/2,140,"MaaSModelRef")
    f.rule(18, 164, 1022, 164)
    f.title(18, 189, "02   UPGRADE")
    f.text(1020, 189, "One ineligible tenant keeps MaaS and AI Gateway on 3.6.", anchor="end")
    stages = [stage_tile(f, i, 18+i*375, 208, 254) for i in range(3)]
    f.connect(stages[0], stages[1], "All ready")
    f.connect(stages[1], stages[2], "Settled")
    f.rule(18, 318, 1022, 318)
    f.title(18, 346, "03   ONE PUBLIC URL")
    f.text(1020, 346, "Each request must finish on the path that accepted it.", anchor="end")
    client = f.tile(18, 418, 92, 54, "Client", None, ["Same URL"], icon="user")
    edge = f.tile(136, 409, 131, 72, "Tenant Gateway", None, ["acme-gw", "HTTPS 443"])
    gateway = f.tile(293, 409, 139, 72, "Listener", "serve",
                     ["Matches host", "and request"])
    f.over.append('<g data-branch="0">')
    direct = f.tile(473, 365, 246, 72, "3.6 · Model routes", "Envoy",
                    ["Kuadrant enforces MaaS policy", "Envoy selects model or API"], "now")
    f.over.append('</g><g data-branch="1">')
    proxy = f.tile(473, 453, 246, 72, "3.7 · Catch-all", "Praxis",
                   ["PPE enforces MaaS policy", "Praxis selects model or API"], "next")
    f.over.append('</g>')
    backend = f.tile(795, 401, 227, 88, "Tenant backends", None,
                     ["Inference · KServe worker", "or workload Service", "API · maas-api Service"], icon="pool")
    f.connect(client, edge)
    f.connect(edge, gateway)
    for i, (box, color) in enumerate([(direct,"now"), (proxy,"next")]):
        f.under.append(f'<g data-path="{i}">')
        f.connect(gateway, box, accent=color, ya=426+38*i)
        f.connect(box, backend, accent=color, yb=426+38*i)
        f.under.append("</g>")
    f.fit(proxy)
    f.legend([("tile","now","3.6 path"),("tile","warn","both paths active"),("tile","next","Praxis path"),("dash","","configuration inputs"),
              (None,"","the right label names the responsible actor")])
    return f


@figure("bindings", "Tenant claim, 3.6 model routes and 3.7 forwarding on one Gateway listener.")
def bindings():
    f = FlowFig("binding", "Each MaaSModelRef names a local model and tenant acme. The tenant claims Gateway acme-gw. "
            "The service names the Gateway. AGC resolves the provider attachment on the same Gateway. "
            "MaaS reports the Gateway claim. After verification AGC sets dataPlane.mode to Praxis on AITenant. ODH KServe detaches matching parents.")
    def box(key, x, y, title, owner, lines, accent=""):
        f.over.append(f'<g data-ref="{key}">')
        b=f.tile(x,y,268,72,title,owner,lines,accent)
        f.over.append('</g>')
        return b
    def link(keys, a,b, label, accent="",**opts):
        f.under.append(f'<g data-refs="{keys}">')
        f.connect(a,b,label,accent,**opts)
        f.under.append('</g>')
    ref=box("publication",14,22,"MaaSModelRef","Owner",["research/llama or research/orca","One publication per model"])
    tenant=box("tenant",386,22,"AITenant","Admin",["ai-tenants/acme","Requests the tenant Gateway"])
    gw=box("gateway",758,22,"Gateway","Platform",["openshift-ingress/acme-gw","One HTTPS listener on port 443"])
    link("publication tenant",ref,tenant,"tenantRef")
    link("tenant gateway",tenant,gw,"gateway")
    f.rule(14,119,1026,119)
    f.title(14,150,"3.6   DIRECT ATTACHMENTS", "now")
    f.title(758,150,"ONE LISTENER ON ACME-GW")
    local=box("local",14,167,"LLMInferenceService","Owner",["research/llama","References acme-gw"],"now")
    direct=box("serve",758,167,"serve","Platform",["Specific model routes","Win over the catch-all"],"now")
    link("local serve",local,direct,"router.gateway.refs · acme-gw","now")
    external=box("external",14,277,"ExternalModel","Owner",["research/orca","Names acme-gw without a listener"],"now")
    route=box("external",386,277,"Provider HTTPRoute","AGC",["Direct route for orca","on the tenant Gateway"],"now")
    link("external",external,route,"gatewayRefs","now",dash=True)
    link("external serve",route,direct,"serve","now",yb=222,via=705)
    f.title(14,388,"3.7   PRAXIS CATCH-ALL","next")
    proxy=box("forward",14,405,"Proxy Service","Praxis",["acme-proxy in the route namespace","Routes API and model requests"],"next")
    forward=box("forward",386,405,"Forwarding HTTPRoute","AGC",["Host · tenant.test","PathPrefix /"],"next")
    fallback=box("forward",758,405,"serve","Platform",["Same listener on acme-gw","Forwards unmatched requests"],"next")
    link("forward",forward,proxy,"backendRefs","next")
    link("forward",forward,fallback,"parentRefs","next")
    f.rule(14,500,1026,500)
    operation=box("handoff",14,526,"Before delegation","AGC",["Check the forwarding path,", "loaded policy and isolation"],"w3")
    signal=box("handoff",386,526,"AITenant status",None,["MaaS · GatewayClaimed is true", "AGC · dataPlane.mode: Praxis"],"w3")
    old=box("handoff",758,526,"Model route","ODH KServe",["Detach the matching parent","Keep the pool and picker"],"w3")
    link("handoff",operation,signal,"checks pass","w3",dash=True)
    link("handoff",signal,old,"assignment","w3",dash=True)
    f.fit(old)
    f.legend([("tile","now","direct"),("tile","next","standalone"),("tile","w3","proposed handoff"),("line","","object reference"),("dash","","controller action")])
    return f

class DrainTrace(FlowFig):
    """Keep the timing and socket identity visible at phone widths."""
    def inline(self, indent=""):
        f=FlowFig("drainphone",self.label,w=360)
        f.title(14,24,"ONE URL AND ONE HTTP/2 CONNECTION")
        edge=f.tile(14,41,332,70,"HTTP selector","tenant.test on 443",
                    ["The edge selects a listener for each request.", "The old response stays on its original path."])
        a=f.tile(14,148,159,72,"serve","Direct",["Original stream", "starts at 0.018 s"],"now")
        b=f.tile(187,148,159,72,"trial","Proxy",["New request", "arrives at 2.292 s"],"next")
        f.connect(edge,a,accent="now")
        f.connect(edge,b,accent="next")
        f.title(14,252,"MEASURED REQUESTS")
        for i,(t,body,color) in enumerate([
            ("0.018 s","Stream starts on serve","now"),
            ("2.040 s","A short call still reaches serve","now"),
            ("2.292 s","The next call reaches trial","next"),
            ("95.033 s","The stream finishes on serve","now")]):
            y=282+i*42
            f.pill(56,y,t,color)
            f.text(102,y+4,body,"d-kind "+color)
        f.fit(423)
        return super().inline(indent) + "\n" + f.inline(indent)


@figure("drain", "One HTTP/2 connection carries an old stream and a new request to different listeners.")
def drain():
    f=DrainTrace("drain", "The original stream stays on serve from 0.018 to 95.033 seconds. On the same HTTP/2 "
          "connection a request at 2.040 seconds reaches serve and another at 2.292 reaches trial. "
          "A changed port alone left reused connections sending new work to serve.")
    f.title(18,25,"ONE CLIENT CONNECTION    /    HTTP/2")
    f.text(1020,25,"Measured request times from the start of the probe, in seconds",anchor="end")
    client=f.tile(18,48,218,70,"Client","TLS",["tenant.test on port 443","Same URL and socket"],icon="user")
    edge=f.tile(304,48,244,70,"HTTP selector","Operator",["Chooses a backend for each","new inference request"],icon="route")
    old=f.tile(742,41,280,54,"Direct listener","serve",["Existing response continues here"],"now")
    new=f.tile(742,132,280,54,"Forwarding listener","trial",["New requests arrive here"],"next")
    f.connect(client,edge)
    f.connect(edge,old,"Original stream","now",ya=68)
    f.connect(edge,new,"New request","next",ya=102)
    f.rule(18,207,1022,207)
    f.title(18,233,"REQUESTS ON THAT SOCKET")
    f.text(1020,233,"Event order, with the switch expanded for clarity",anchor="end")
    for x,label in [(238,"0.018 s"),(406,"2.040 s"),(609,"2.292 s"),(906,"95.033 s")]:
        f.text(x,266,label,"d-kind","middle")
        f.rule(x,278,x,398)
    f.text(18,309,"Original stream","d-kind now")
    f.edge([(238,305),(906,305)],"now")
    f.pill(561,305,"serve keeps streaming","now")
    f.text(916,309,"Done","d-kind now")
    f.text(18,363,"New requests","d-kind")
    f.pill(406,359,"serve","now")
    f.pill(609,359,"trial","next")
    f.edge([(651,359),(1007,359)],"next")
    f.pill(816,359,"trial serves new work","next")
    f.text(18,422,"Keep both paths protected until the outgoing path receives no new work, calls finish and usage settles.")
    f.fit(426)
    return f


@figure("retirement", "Two alternatives with a separate edge. Only a path through independent proxies avoids the old Gateway’s listener updates.")
def retirement():
    f = FlowFig("retire", "Both options keep the same client URL. In the first, traffic on 9443 crosses the "
            "Envoy pods that serve 443, so removing the pool on 443 can interrupt Praxis traffic. "
            "In the second, the Praxis traffic bypasses the old pods.")
    for x, shared, heading, accent in (
        (16, True, "1    /    DEFERRED CLEANUP", "warn"),
        (548, False, "2    /    INDEPENDENT PROXIES", "next"),
    ):
        f.title(x, 22, heading, accent)
        f.plain(x + 75, 38, 326, 34, "tenant.test:443/v1/chat/completions")
        f.edge([(x + 238, 72), (x + 238, 100)])
        destination = "Forwards to the tenant Gateway on 9443" if shared else "Forwards directly to the Praxis Service"
        f.tile(x, 100, 476, 56, "Public edge", "HTTPS", [destination], icon="route")
        f.group(x, 213, 476 if shared else 226, 112, "Shared Envoy pods" if shared else "Old Envoy pods", "warn")
        f.tile(x + 12, 237, 202, 74, "Direct route", "443",
               ["Pending cleanup", "Last pool attached"], "warn", "pool")
        cx = x + 363
        if shared:
            f.edge([(cx, 156), (cx, 237)], "next")
            f.tile(x + 262, 237, 202, 74, "Forwarding route", "9443",
                   ["Shares the filter update", "with the direct route"], "next", "route")
            f.edge([(cx, 311), (cx, 357)], "next")
        else:
            f.edge([(cx, 156), (cx, 357)], "next")
            f.pill(cx, 266, "bypasses old pods", "next")
        f.tile(x + 262, 357, 202, 56, "Praxis Service", None, ["Serving new requests"], "next", "hex")
        f.rule(x, 439, x + 476, 439)
        f.text(x, 468, "Wait for a safe window" if shared else "Check the old pods for other traffic", "d-kind " + accent)
        f.text(x, 490, "Cleanup can break live calls on 9443." if shared else "Praxis calls stay clear of the update.")
    f.fit(497)
    f.legend([("line", "next", "new inference traffic"), ("group", "warn", "proxies affected by detaching the last pool route")])
    return f


class StreamComparison(FlowFig):
    """Elapsed HTTP response times, rounded to 0.1 s from the eight saved AGC traces."""

    def draw(self, narrow=False):
        left, right = (20, 332) if narrow else (363, 992)
        width = right - left
        self.title(18, 25, "PRAXIS STREAMS ON PORT 9443")
        if not narrow:
            self.text(1020, 25, "Four requests per run   /   65 s target   /   45 s Envoy drain", anchor="end")
        else:
            self.text(18, 47, "Four requests per run   /   65 s target   /   45 s drain")
        self.rule(18, 60 if narrow else 43, self.w - 18, 60 if narrow else 43)
        for i, (action, effect, elapsed, result, accent) in enumerate([
            ("Replace backend on 443", "Route retained. Neither listener changed.", 65.0, "4 of 4 complete", "next"),
            ("Detach route on 443", "Last policy match lost. Both listeners changed.", 46.6, "0 of 4 complete", "warn")
        ]):
            y = 165 + 142*i if narrow else 103 + 91*i
            top = y - 80 if narrow else y - 24
            self.text(18, top, action, "d-kind")
            self.text(18, top+18, effect)
            self.text(18, top+38, result, "d-kind "+accent)
            end = left + width * elapsed / 65
            self.over.append(f'<rect class="d-track" x="{left}" y="{y-5}" width="{width}" height="10" rx="4"/>')
            self.over.append(f'<rect class="d-ah {accent}" x="{left}" y="{y-5}" width="{end-left:.2f}" height="10" rx="4"/>')
            self.text(left, y-15, "0 s")
            self.text(end, y-15, f"{elapsed:.1f} s", "d-kind "+accent, anchor="end" if not i else "middle")
            if i:
                self.text(right, y-15, "65 s", anchor="end")
                self.text(end+(right-end)/2, y+24, "18.4 s short", anchor="middle")
                self.edge([(end,y-9),(end,y+9)],"warn",head=False)
            else:
                self.rule(18, y+35, self.w - 18, y+35)

    def inline(self, indent=""):
        mobile = StreamComparison("timessmall", self.label, w=360, h=350)
        mobile.draw(narrow=True)
        return super().inline(indent) + "\n" + FlowFig.inline(mobile, indent)


@figure("stream-completion", "With the direct route retained all four 65-second Praxis streams finished. Detaching it interrupted all four at 46.6 seconds.")
def stream_completion():
    chart = StreamComparison("times", FIGURES["stream-completion"].alt, h=240)
    chart.draw()
    return chart


class RequestComparison(FlowFig):
    """Compare policy attachment and routing, keeping picker calls off the HTTP path."""

    ICONS = {**FlowFig.ICONS, "quota": (
        '<path d="M2 13a7 7 0 1 1 14 0M9 12l4-5M3 9l1.6.7M9 4v2"/>'
        '<circle cx="9" cy="12" r="1.5"/>'
    )}

    def __init__(self, compact=False):
        super().__init__("path-small" if compact else "path",
                         "In 3.6, Envoy selects a model HTTPRoute. Kuadrant applies the Gateway AuthPolicy "
                         "and the model route’s TokenRateLimitPolicy. In the proposal, one tenant HTTPRoute "
                         "forwards to Praxis. Praxis selects the model and enforces the tenant policy. "
                         "The endpoint picker returns a worker address to the calling proxy. The response "
                         "streams back through the same proxies to the client.",
                         w=416 if compact else 1040, h=1032 if compact else 516)
        self.compact = compact
        self.width = 264 if compact else 314
        self.center = self.width // 2
        if compact:
            self.rule(12, 516, 404, 516)
        else:
            self.rule(520, 17, 520, 499)
        for index, accent in enumerate(("now", "next")):
            self.accent = accent
            x, y = (12, 516 * index) if compact else (24 + index * 520, 0)
            self.over.append(f'<g data-path="{accent}" transform="translate({x} {y})">')
            self.lane(index == 0)
            self.over.append("</g>")

    def inline(self, indent=""):
        return super().inline(indent) + "\n" + FlowFig.inline(RequestComparison(compact=True), indent)

    def badge(self, x, y, step):
        self.over.append(f'<g class="d-sequence {self.accent}" data-sequence="{step}">'
                         f'<circle cx="{x}" cy="{y}" r="9"/>')
        self.text(x, y + 4, str(step), "d-sequence-n", "middle")
        self.over.append("</g>")

    def node(self, x, y, width, title, focus="", step=None):
        action = f' data-focus="{focus}"' if focus else ""
        self.over.append(f'<g transform="translate({x} {y})"{action}>')
        self.over.append(f'<rect class="d-node" x="{-width/2}" y="-18" width="{width}" height="36" rx="9"/>')
        if step:
            self.badge(-width / 2 + 15, 0, step)
        self.text(9 if step else 0, 5, title, "d-node-name", "middle")
        self.over.append("</g>")

    def arrow(self, start, end, kind, leg):
        accent = self.accent if kind == "request" else ""
        marker = self.p + "-ah" + (f"-{accent}" if accent else "")
        x, y = start
        u, v = end
        self.over.append(f'<path class="d-arrow {kind} {accent}" data-leg="{leg}" d="M{x} {y}L{u} {v}" '
                         f'marker-end="url(#{marker})"/>')

    def exchange(self, top, bottom, request, response):
        self.arrow((self.center - 10, top + 3), (self.center - 10, bottom - 3), "request", request)
        self.arrow((self.center + 10, bottom - 3), (self.center + 10, top + 3), "response", response)

    def frame(self, top, bottom, name, tone, step=False):
        self.over.append('<g data-focus="routing">')
        self.over.append(f'<rect class="d-node {tone}" x="0" y="{top}" width="{self.width}" '
                         f'height="{bottom-top}" rx="12"/>')
        if step:
            self.badge(20, top + 19, 2)
        self.text(self.center, top + 24, name, "d-node-name " + tone, "middle")
        self.over.append("</g>")

    def layer(self, top, icon, title, detail):
        focus = "routing" if icon == "route" else "policy"
        self.over.append(f'<g data-focus="{focus}" data-layer="{icon}" transform="translate(10 {top})">')
        self.over.append(f'<rect class="d-layer {icon}" width="{self.width - 20}" height="46" rx="6"/>')
        self.over.append(f'<use class="d-glyph {icon}" href="#{self.p}-i-{icon}" x="9" y="12" width="22" height="22"/>')
        self.text(40, 19, title, f"d-layer-title {icon}")
        self.text(40, 35, detail, "d-layer-detail")
        self.over.append("</g>")

    def heading(self, title, detail, y):
        self.over.append('<g data-focus="routing">')
        self.text(self.center, y, title, "d-node-name", "middle")
        self.text(self.center, y + 19, detail, "d-node-info", "middle")
        self.over.append("</g>")

    def lane(self, direct):
        c = self.center
        self.text(0, 27, "RHOAI 3.6" if direct else "PROPOSED", "d-path-label " + self.accent)
        self.text(106, 28, "Envoy + ExtProc" if direct else "Standalone Praxis", "d-path-name")
        self.node(c, 66, 114, "Client")
        self.exchange(84, 124, "ingress", "client")
        self.badge(c - 99, 104, 1)
        self.text(c - 84, 108, "Request", "d-path-note")
        self.badge(c + 36, 104, 5)
        self.text(c + 51, 108, "Stream", "d-path-note")

        self.frame(124, 434 if direct else 218, "Gateway · Envoy", "now", step=direct)
        if direct:
            self.heading("ExtProc · two stages", "Extract model ID and prepare payload", 187)
            self.layer(219, "route", "Per-model HTTPRoute", "Model header selects the pool")
        else:
            self.layer(161, "route", "Catch-all HTTPRoute", "Forwards requests to Praxis")
            self.exchange(218, 248, "forward", "relay")
            self.frame(248, 434, "Standalone Praxis", "next", step=True)
            self.over.append('<g data-focus="routing">')
            self.text(c, 292, "Route by model ID in the body", "d-node-info", "middle")
            self.over.append("</g>")

        self.over.append('<g data-focus="policy">')
        self.text(c, 314, "Kuadrant" if direct else "Praxis Policy Engine", "d-node-name", "middle")
        self.over.append("</g>")
        if direct:
            self.layer(324, "shield", "AuthPolicy", "Gateway · Authorino")
            self.layer(377, "quota", "TokenRateLimitPolicy", "Model HTTPRoute · Limitador")
        else:
            self.layer(324, "shield", "Model access", "Check the caller’s subscription")
            self.layer(377, "quota", "Token limit", "Check balance and record usage")

        x = self.width
        end = x + (52 if self.compact else 63)
        self.arrow((x + 3, 278), (end - 3, 278), "lookup", "select")
        self.arrow((end - 3, 294), (x + 3, 294), "lookup", "address")
        self.text((x + end) / 2, 266, "gRPC", "d-path-note", "middle")
        self.text((x + end) / 2, 313, "Address", "d-path-note", "middle")
        picker_width = 76 if self.compact else 92
        self.node(end + picker_width / 2, 286, picker_width, "EPP", "picker", 3)
        self.exchange(434, 463, "dispatch", "reply")
        self.node(c, 481, 164, "KServe worker", "worker", 4)
