"""Ownership of objects and status across the operators and controllers of MaaS and AI Gateway.

The accents name the writer: neutral for opendatahub-operator, w4 for ai-gateway-operator,
w2 for maas-controller, w3 for ai-gateway-controller and w1 for the KServe controllers.
Red marks a shortcoming.
"""
from figures import figure
from layout import Column, FlowFig, lanes

OP, AGO, MAAS, AGC, KS, BAD = "", "w4", "w2", "w3", "w1", "warn"
PLANES = (("opendatahub-operator", OP), ("ai-gateway-operator", AGO), ("maas-controller", MAAS),
          ("ai-gateway-controller", AGC), ("KServe controllers", KS))
WRITERS = [("tile", OP, "opendatahub-operator"), ("tile", AGO, "ai-gateway-operator"), ("tile", MAAS, "maas-controller"),
           ("tile", AGC, "ai-gateway-controller"), ("tile", KS, "KServe and odh-model-controller")]


def planes(f, content, top=26):
    """One column per control plane. content[i] lists (kind, header note, lines, accent or None)."""
    floors = []
    for i, ((name, accent), tiles) in enumerate(zip(PLANES, content)):
        col = Column(f, 16 + i * 204, 192, top=top, inset=8)
        col.begin(name, accent)
        for kind, note, subs, colour in tiles:
            col.tile(kind, note, subs, accent if colour is None else colour)
        col.end()
        floors.append(col.floor())
    return max(floors)


def band(f, y, title, tiles):
    """A row of four tiles across the figure, for what belongs to no single column."""
    h = 38 + 16 * max(len(subs) for _, _, subs in tiles)
    f.group(16, y, 1008, h + 38, title)
    for i, (kind, note, subs) in enumerate(tiles):
        f.tile(30 + i * 250, y + 24, 236, h, kind, note, subs, BAD)
    return y + h + 38


@figure("control-plane-owners", "Objects and status that each operator and controller writes in 3.6, and the four with more than one writer.")
def owners():
    f = FlowFig("co", "Five control planes and what each writes. opendatahub-operator writes the Platform object, the "
                "module trackers and the AIGateway spec. ai-gateway-operator writes the AIGateway status and installs "
                "maas-controller and ai-gateway-controller. maas-controller writes the tenant and model status and the "
                "Kuadrant policies. ai-gateway-controller writes the ext_proc workloads, the EnvoyFilter objects and the "
                "external model status. The KServe controllers write the service status, routes and pools. Four objects "
                "have more than one writer.")
    floor = planes(f, [
        [("DSCI and DSC status", None, ["one condition per module"], None),
         ("Platform", None, ["modules, runlevels,", "upgrade gates"], None),
         ("PlatformModule", None, ["one tracker per module,", "new in 3.7"], None),
         ("AIGateway spec", None, ["built from the DSC"], None),
         ("Module operators", None, ["Deployment, RBAC and CRD", "of ai-gateway-operator"], None)],
        [("AIGateway status", None, ["Ready, one condition per", "sub-module, release"], None),
         ("MaaS and AGC CRDs", None, ["from vendored manifests"], None),
         ("Operand Deployments", None, ["maas-controller, AGC,", "Grid, batch, metering"], None),
         ("Operand RBAC", None, ["roles, webhooks, monitors"], None)],
        [("AITenant status", None, ["phase, gatewayRef, Ready,", "GatewayClaimed"], None),
         ("MaasTenantConfig", None, ["created for each tenant"], None),
         ("Config/default", None, ["Ready, TenantsHealthy"], None),
         ("Model status", None, ["MaaSModelRef, AuthPolicy,", "Subscription"], None),
         ("Kuadrant policies", None, ["AuthPolicy per Gateway,", "token limit per model"], None),
         ("maas-api", None, ["Deployment and route"], None)],
        [("ext_proc workloads", None, ["two or three per tenant"], None),
         ("EnvoyFilter", None, ["Gateway-wide, fail closed"], None),
         ("External model status", None, ["ExternalModel, Provider,", "AIGuardrail"], None),
         ("External model routes", None, ["HTTPRoute, credentials,", "routing overlay"], None),
         ("Consumer portal", None, ["auth proxy, portal URL"], None)],
        [("LLMInferenceService", None, ["status: URL, readiness"], None),
         ("HTTPRoute", None, ["parents on the tenant", "Gateway"], None),
         ("InferencePool, EPP", None, ["and the workload"], None),
         ("DestinationRule", None, ["TLS to the pool and EPP"], None),
         ("Per-model policies", None, ["odh-model-controller:", "auth and EnvoyFilter"], "")],
    ])
    floor = band(f, floor + 30, "Written by more than one controller", [
        ("AITenant status", "MaaS, AGC", ["AGC: portal URL and one condition", "MaaS: every other field"]),
        ("MaasTenantConfig", "MaaS, AGC", ["AGC: finalizers and the handover", "annotations"]),
        ("ExternalModel status", "two writers", ["AGC, or the payload processor", "while it serves the tenant"]),
        ("Gateway filter chain", "four writers", ["Istio, Kuadrant, AGC and", "odh-model-controller"]),
    ])
    f.fit(floor)
    f.legend(WRITERS + [("tile", BAD, "more than one writer"), ("group", "", "control plane")])
    return f


def elbow(f, start, end, y, label, accent="", dash=False):
    """An edge that leaves a box vertically, crosses the gap between two rows and enters the next box."""
    f.edge([start, (start[0], y), (end[0], y), end], accent, dash)
    f.pill((start[0] + end[0]) / 2, y, label, accent)


@figure("control-plane-reactions", "Which controller reconciles on a change written by another one, and the object that carries the change.")
def reactions():
    f = FlowFig("cr", "What each controller reacts to. opendatahub-operator turns the DataScienceCluster into the "
                "AIGateway spec and reads the AIGateway status. ai-gateway-operator reads Config/default from "
                "maas-controller and the operand Deployments. maas-controller and ai-gateway-controller exchange "
                "MaasTenantConfig annotations, AITenant status and ExternalModel status. maas-controller reads the "
                "Accepted condition of Kuadrant policies and the routes of KServe. maas-api reads MaaSSubscription "
                "status. Two reactions are planned for 3.7 and have no reader today: KServe on the AITenant mode, and "
                "ai-gateway-controller on Proxy and Policy status.")
    xs, w = (16, 410, 804), 220
    y1, y2, y3, h, h2 = 36, 196, 388, 70, 102
    dsc = f.tile(xs[0], y1, w, h, "DataScienceCluster", "admin", ["components.aigateway", "and DSCInitialization"])
    op = f.tile(xs[1], y1, w, h, "opendatahub-operator", None, ["Platform, module trackers,", "the AIGateway object"], OP)
    ago = f.tile(xs[2], y1, w, h, "ai-gateway-operator", None, ["operands from vendored", "manifests"], AGO)
    kd = f.tile(xs[0], y2, w, h2, "Kuadrant", None, ["Authorino and Limitador", "report Accepted and Enforced", "on each policy"])
    maas = f.tile(xs[1], y2, w, h2, "maas-controller", None, ["tenants, access, subscriptions,", "Kuadrant policies, maas-api"], MAAS)
    agc = f.tile(xs[2], y2, w, h2, "ai-gateway-controller", None, ["ext_proc, EnvoyFilter,", "external models, portal"], AGC)
    api = f.tile(xs[0], y3, w, h, "maas-api", None, ["authorizes each request", "from subscription status"], MAAS)
    ks = f.tile(xs[1], y3, w, h, "KServe controllers", None, ["routes, pools, workloads"], KS)
    pgc = f.tile(xs[2], y3, w, h, "Praxis gateway-controller", None, ["Proxy and Policy, embedded", "in AGC by draft PR 312"])

    f.connect(dsc, op, "spec")
    f.connect(op, ago, "AIGateway spec", ya=y1 + 22, yb=y1 + 22)
    f.connect(ago, op, "status, release", ya=y1 + 52, yb=y1 + 52)
    f.connect(kd, maas, "Accepted condition", BAD)
    f.connect(maas, agc, "MaasTenantConfig", ya=y2 + 24, yb=y2 + 24, both=True)
    f.connect(maas, agc, "AITenant status", ya=y2 + 52, yb=y2 + 52)
    f.connect(agc, maas, "ExternalModel status", ya=y2 + 80, yb=y2 + 80)
    gap1, gap2 = (y1 + h + y2) / 2, (y2 + h2 + y3) / 2
    elbow(f, (xs[1] + w - 40, y2), (xs[2] + 40, y1 + h), gap1, "Config/default", BAD)
    f.connect(agc, ago, "Deployments")
    f.connect(ks, maas, "routes, labels")
    elbow(f, (xs[1] + 40, y2 + h2), (xs[0] + w - 40, y3), gap2, "MaaSSubscription status")
    elbow(f, (xs[2] + 26, y2 + h2), (xs[1] + w - 40, y3), gap2, "AITenant dataPlane.mode", dash=True)
    f.connect(pgc, agc, "Proxy, Policy status", dash=True)
    f.fit(y3 + h)
    f.legend([("line", "", "a change starts a reconcile in the reader"), ("line", BAD, "the reader trusts a weak signal"),
              ("dash", "", "planned for 3.7, no reader today")] + WRITERS[:4] + [("tile", KS, "KServe")])
    return f


@figure("status-reporting", "Where each controller reports status, which status another one reads, and what no status reports.")
def reporting():
    f = FlowFig("sr", "Status by level. The DataScienceCluster and the module trackers report from the AIGateway "
                "status. The AIGateway status is built from Config/default and the operand Deployments. Config/default "
                "reads the Ready condition of each AITenant. Model status is reported on MaaSModelRef, MaaSAuthPolicy, "
                "MaaSSubscription, ExternalModel and LLMInferenceService and is aggregated nowhere. Enforcement, the "
                "state of each serving pod, the filter order and the tenant result of ai-gateway-controller are "
                "reported by no status.")
    cluster, tenant, model = lanes(f, "Cluster", "Tenant", "Model")
    cluster.add("DataScienceCluster", "operator", ["mirrors the AIGateway conditions,", "release of the operator"], OP)
    plat = cluster.add("Platform", "operator", ["ModulesReady from the trackers"], OP)
    cluster.skip()
    track = cluster.add("PlatformModule", "operator", ["module Ready and release"], OP)
    cluster.skip()
    aig = cluster.add("AIGateway", "AGO", ["Ready, ModelsAsAServiceReady,", "release version"], AGO)
    cfg = tenant.add("Config/default", "MaaS", ["Ready, TenantsHealthy,", "names at most five tenants"], MAAS)
    tenant.skip()
    ait = tenant.add("AITenant", "MaaS, AGC", ["phase, Ready, GatewayClaimed", "AGC: portal URL and condition"], MAAS)
    tenant.add("MaasTenantConfig", "MaaS", ["Ready of the tenant workloads", "AGC: handover annotations"], MAAS)
    tenant.add("AGC tenant result", None, ["no status: annotations, logs", "and two Events"], BAD)
    model.add("MaaSModelRef", "MaaS", ["Ready: route found and", "policies accepted"], MAAS)
    model.add("MaaSAuthPolicy", "MaaS", ["Active, kept after enforcement", "is lost (open PR 2010)"], BAD)
    model.add("MaaSSubscription", "MaaS", ["Active when limits are accepted,", "maas-api authorizes from it"], BAD)
    model.add("ExternalModel", "AGC", ["Ready after the pods report", "the overlay revision"], AGC)
    model.add("LLMInferenceService", "KServe", ["Ready, URL, routes"], KS)
    floor = max(cluster.close(), tenant.close(), model.close())
    f.connect(plat, track, "reads")
    f.connect(track, aig, "reads")
    f.connect(aig, cfg, "reads", dash=True)
    f.connect(cfg, ait, "reads Ready")
    floor = band(f, floor + 30, "Reported by no status", [
        ("Enforcement", None, ["Kuadrant Enforced is not read", "by MaaS"]),
        ("Each serving pod", None, ["the rollout is checked, not what", "each pod loaded"]),
        ("Envoy filter order", None, ["four writers, checked by none"]),
        ("Models of a tenant", None, ["no aggregate above the model", "kinds"]),
    ])
    f.fit(floor)
    f.legend([("tile", OP, "opendatahub-operator"), ("tile", AGO, "ai-gateway-operator"), ("tile", MAAS, "maas-controller"),
              ("tile", AGC, "ai-gateway-controller"), ("tile", KS, "KServe"), ("tile", BAD, "a shortcoming"),
              ("line", "", "watched status"), ("dash", "", "missing counts as healthy")])
    return f


@figure("control-plane-changes", "What each control plane adds, changes and deletes for the upgrade to standalone Praxis.")
def changes():
    f = FlowFig("cc", "Changes by control plane for 3.7. opendatahub-operator adds a hold of the AI Gateway module and "
                "must keep its cleanup of 3.6 objects away from a held operator. ai-gateway-operator adds the tenant "
                "checks and their findings. maas-controller adds the Praxis Policy, extends the AITenant schema and "
                "changes what readiness means. ai-gateway-controller adds the Proxy, the forwarding route, tenant "
                "conditions and the write of the data plane mode, and deletes the ext_proc objects. KServe adds a "
                "read-only watch of AITenant, detaches route parents and deletes its DestinationRule objects.")
    floor = planes(f, [
        [("Module hold", "new", ["no input holds one module", "today, and no tenant read"], BAD),
         ("Held reason", "new", ["on Platform, DSCI, DSC"], None),
         ("3.6 cleanup", "changed", ["must not delete a held", "3.6 operator"], BAD)],
        [("Tenant checks", "new", ["every AITenant, custom", "EnvoyFilter, opt-outs"], None),
         ("Findings", "new", ["bounded list, the object", "that carries it is open"], None),
         ("Tenant watches", "new", ["AITenant, EnvoyFilter"], None)],
        [("Policy", "new", ["Praxis access and quota", "for each tenant"], None),
         ("AITenant schema", "changed", ["status.dataPlane and AGC", "conditions preserved"], None),
         ("Readiness", "changed", ["from Praxis, not from", "Kuadrant policy status"], None),
         ("Kuadrant writers", "open", ["needed until a tenant is", "delegated"], BAD),
         ("Default deny", "open", ["no owner on the tenant", "Gateway after cleanup"], BAD),
         ("Kuadrant policy", "deleted", ["for models and Gateway,", "portal policies stay"], OP)],
        [("Proxy", "new", ["with its NetworkPolicy"], None),
         ("Forwarding route", "new", ["one HTTPRoute on the", "tenant Gateway"], None),
         ("Tenant conditions", "new", ["stage, blocker, cleanup"], None),
         ("dataPlane.mode", "new", ["a decision recorded in", "status, read by KServe"], BAD),
         ("ext_proc", "deleted", ["workloads, EnvoyFilter,", "handover annotations"], OP)],
        [("AITenant watch", "new", ["read-only, must not need", "the CRD at start"], None),
         ("Route parents", "changed", ["detached when the mode", "is Praxis"], None),
         ("parentRefs diff", "changed", ["a removed parent is not", "detected today"], None),
         ("DestinationRule", "deleted", ["for the tenant Gateway"], OP)],
    ])
    f.fit(floor)
    f.legend(WRITERS + [("tile", BAD, "needs a design answer"), (None, "", "header note: new, changed, deleted or open")])
    return f
