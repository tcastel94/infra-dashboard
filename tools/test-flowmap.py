#!/usr/bin/env python3
"""Tests de la carte des flux (infradash/flowmap.py) et de l'agrégation des pairs TCP (infradash/procfs.py : agg_peers),
sur des exemples écrits à la main. Aucune machine contactée.

@author : Jeff Pomponne

Lancer :  python3 -I tools/test-flowmap.py
Sortie :  une ligne par test, code retour 1 au premier échec (utilisable comme test de non-régression).
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from infradash import flowmap, procfs  # noqa: E402
from infradash.config import HOSTS  # noqa: E402

NB = [0]   # nombre de contrôles passés


def check(name, cond):
    NB[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + name)
    if not cond:
        sys.exit(1)


a = procfs.agg_peers([("10.0.0.1", 445, 51000, 100.0, 10.0),
                      ("10.0.0.1", 52000, 445, 50.0, 5.0),
                      ("10.0.0.1", 22, 40000, 1.0, 2.0)])["10.0.0.1"]
check("débit sortant cumulé par pair", a["out"] == 151.0)
check("débit entrant cumulé par pair", a["in"] == 17.0)
check("nombre de connexions par pair", a["conns"] == 3)
check("connexions par port de service (le plus petit des deux ports)", a["ports"] == {445: 2, 22: 1})
check("octets par port de service", a["pbytes"] == {445: [150.0, 15.0], 22: [1.0, 2.0]})
check("aucune ligne, aucun pair", procfs.agg_peers([]) == {})
b = procfs.agg_peers([("10.0.0.1", 80, 50000, 1.0, 1.0), ("10.0.0.2", 80, 50001, 2.0, 2.0)])
check("deux pairs distincts, deux entrées", sorted(b) == ["10.0.0.1", "10.0.0.2"] and b["10.0.0.2"]["out"] == 2.0)

# --------------------------------------------------------------------------- carte des flux : exemples écrits à la main
H, N, C = (HOSTS[k]["ip"] for k in ("homelab", "nas", "clawhost"))
BOX, D1, D2, PUB1, PUB2 = "192.168.2.1", "192.168.2.50", "192.168.2.51", "203.0.113.7", "198.51.100.9"
peer = lambda pb: {"out": sum(v[0] for v in pb.values()), "in": sum(v[1] for v in pb.values()), "conns": len(pb), "ports": {p: 1 for p in pb}, "pbytes": pb}
cont = lambda name, rx, tx, ip, state="running", net_measured=True, ports="": {"name": name, "state": state, "rx": rx, "tx": tx, "ips": ["br=" + ip] if ip else [], "net_measured": net_measured, "ports": ports}
hc = lambda name, rx, tx: {"name": name, "state": "running", "rx": rx, "tx": tx}
ct = lambda n, src, dst, dport, rsrc: {"n": n, "proto": "tcp", "src": src, "dst": dst, "dport": dport, "rsrc": rsrc}
up = lambda to, rx, tx: {"from": "box", "to": to, "ab": rx, "ba": tx, "proto": "lan", "kind": "uplink", "estimated": False}
ts = lambda to, ab, ba: {"from": "homelab", "to": to, "ab": ab, "ba": ba, "proto": "tailscale", "kind": "tailscale", "estimated": False}


def base():
    """Situation calme. Débits en octets par seconde."""
    return {"t": 1000.0, "homelab": {"cpu": 6, "mem": 41, "temps": {"cpu": 47}}, "nas": {"cpu": 16, "mem": 63},
            "clawhost": {"up": True, "metrics": {"cpu": 29, "mem": 52}},
            "topology": {"nodes": {"vps": {"up": True}}, "edges": [
                up("homelab", 2_000_000, 6_000_000), up("nas", 5_000_000, 45_000_000), up("clawhost", 300_000, 100_000),
                {"from": "nas", "to": "ha", "ab": 20_000, "ba": 10_000, "proto": "domotique", "kind": "lan", "estimated": False},
                ts("vps", 4_000, 1_000), ts("mobile", 50_000, 5_000),
                {"from": "lan", "to": "nas", "ab": 7, "ba": 7, "proto": "http", "kind": "lan", "estimated": True}]},   # ignorée : recalculée ici
            "homelab_peers": {N: peer({22: [1_000, 3_000], 445: [4_000_000, 20_000]}), C: peer({2211: [500, 1_500]}),
                              D1: peer({443: [200_000, 10_000]}), PUB1: peer({443: [2_000, 30_000]}), "100.100.1.1": peer({22: [9_999, 9_999]})},
            "nas_peers": {H: peer({22: [3_500, 900], 445: [18_000, 3_900_000]}), C: peer({445: [250_000, 50_000]}), D2: peer({445: [30_000_000, 100_000]})},
            "nas_containers": [cont("jellyfin", 200_000, 8_000_000, "172.18.0.2", ports="0.0.0.0:8096->8096/tcp"), cont("delugevpn", 4_000_000, 1_000_000, "172.18.0.3"),
                               cont("immich", 100_000, 300_000, "172.18.0.4"), cont("plex-host", 0, 0, "", net_measured=False),
                               cont("muet", 0, 0, "172.18.0.6"), cont("arret", 0, 0, "172.18.0.7", state="exited")],
            "conntrack": [ct(3, D1, N, 8096, "172.18.0.2"), ct(1, "172.18.0.2", PUB2, 443, PUB2),
                          ct(3, D1, N, 2283, "172.18.0.4"), ct(1, "172.18.0.4", "172.18.0.9", 5432, "172.18.0.9")],
            "homelab_containers": [hc("adguardhome", 40_000, 60_000), hc("unbound", 15_000, 5_000), hc("speedtest-tracker", 0, 0), hc("grafana", 2_000, 8_000)],
            "latency": {"internet": {"ms": 9.0, "loss": 0}, "box": {"ms": 0.4, "loss": 0}, "nas": {"ms": 0.4, "loss": 0}, "clawhost": {"ms": 0.5, "loss": 0}},
            "speedtest": {"download": 800e6, "upload": 400e6}, "lan_present": 23,
            "links": [{"url": "http://tcastelnas:8096/", "host": "tcastelnas", "port": 8096, "ok": True}]}


def nu():
    """base() sans conteneur : seuls les sockets des serveurs et la topologie parlent."""
    return dict(base(), nas_containers=[], homelab_containers=[], conntrack=[])


def by_id(fm):
    return {f["id"]: f for f in fm["flows"]}, {t["id"]: t for t in fm["tracks"]}


def ab(x, a, b):
    return x["ab"] == a and x["ba"] == b


TRACK_IDS = ["internet-box", "box-homelab", "box-nas", "box-clawhost", "homelab-nas", "homelab-clawhost", "nas-clawhost",
             "nas-ha", "homelab-vps", "homelab-mobile", "homelab-lan", "nas-lan"]
NAS_TRACKS = ("box-nas", "homelab-nas", "nas-clawhost", "nas-ha", "nas-lan")

# états de charge : « chargé » strictement au-delà de 60 %, « saturé » strictement au-delà de 85 %
check("charge 0,60 : fluide", flowmap.load_state(0.60) == "ok")
check("charge 0,6000001 : chargé", flowmap.load_state(0.6000001) == "busy")
check("charge 0,85 : chargé", flowmap.load_state(0.85) == "busy")
check("charge 0,8500001 : saturé", flowmap.load_state(0.8500001) == "sat")
check("charge inconnue : pas d'état", flowmap.load_state(None) is None)

# nœud d'une adresse, vu d'une machine
check("adresse publique : Internet", flowmap.node_of(PUB1, "nas") == "internet")
check("adresse d'un autre serveur : ce serveur", flowmap.node_of(H, "nas") == "homelab")
check("adresse de la machine elle-même : voisins", flowmap.node_of(N, "nas") == "voisins")
check("adresse de conteneur : voisins", flowmap.node_of("172.18.0.9", "nas") == "voisins")
check("adresse du routeur : box", flowmap.node_of(BOX, "nas") == "box")
check("adresse de Home Assistant : ha", flowmap.node_of("192.168.2.240", "nas") == "ha")
check("appareil du réseau local : lan", flowmap.node_of(D1, "homelab") == "lan")
check("PC fixe : lan (plus d'adresse en dur)", flowmap.node_of("192.168.2.208", "nas") == "lan")
check("adresse Tailscale : autre", flowmap.node_of("100.100.1.1", "nas") == "autre")
check("adresse vide ou absente : autre", flowmap.node_of("", "nas") == "autre" and flowmap.node_of(None, "nas") == "autre")

fm = flowmap.build(nu())
F, T = by_id(fm)
nodes, ports = fm["nodes"], fm["ports"]
check("les 9 nœuds, dans l'ordre", list(nodes) == list(flowmap.NODES) and len(nodes) == 9)
check("les 12 pistes, dans l'ordre", [t["id"] for t in fm["tracks"]] == TRACK_IDS)
check("aucune adresse IP dans la carte", "192.168." not in json.dumps(fm))

# ports
check("port du NAS : débits, charge 0,36, fluide",
      ports["nas"]["rx"] == 5_000_000 and ports["nas"]["tx"] == 45_000_000 and ports["nas"]["load"] == 0.36 and ports["nas"]["state"] == "ok")
check("port du homelab : charge 0,048", ports["homelab"]["load"] == 0.048)
fib = ports["fibre"]
check("fibre : ce qui vient d'Internet et ce qui y part", fib["rx"] == 30_000 and fib["tx"] == 2_000)
check("fibre : capacités tirées du test de débit, fluide, estimée",
      fib["cap_rx"] == 100_000_000 and fib["cap_tx"] == 50_000_000 and fib["state"] == "ok" and fib["est"] is True)
check("des ports rapportent un débit : pas en attente", fm["waiting"] is False)

# flux mesurés
check("homelab ⇄ NAS en SSH : le plus fort des deux vues", ab(F["h:homelab>nas:ssh"], 1_000, 3_500))
check("homelab ⇄ NAS en SMB", ab(F["h:homelab>nas:smb"], 4_000_000, 20_000))
check("homelab ⇄ clawhost en SSH (vue du homelab)", ab(F["h:homelab>clawhost:ssh"], 500, 1_500))
check("NAS ⇄ clawhost en SMB (vue du NAS)", ab(F["h:nas>clawhost:smb"], 250_000, 50_000))
check("NAS ⇄ réseau local en SMB", ab(F["h:nas>lan:smb"], 30_000_000, 100_000))
check("homelab ⇄ réseau local en HTTPS", ab(F["h:homelab>lan:https"], 200_000, 10_000))
check("homelab ⇄ Internet en HTTPS, par le routeur",
      ab(F["h:homelab>internet:https"], 2_000, 30_000) and F["h:homelab>internet:https"]["path"] == ["homelab", "box", "internet"])
check("NAS ⇄ Home Assistant repris de la topologie", ab(F["l:nas>ha:domotique"], 20_000, 10_000))
check("homelab ⇄ mobiles (Tailscale) repris de la topologie", ab(F["l:homelab>mobile:tailscale"], 50_000, 5_000))
check("aucun flux pour le pair Tailscale", not any(f["ab"] == 9_999 or f["ba"] == 9_999 for f in fm["flows"]))
check("tous les flux sont mesurés", all(f["est"] is False for f in fm["flows"]))
check("10 flux en tout", len(fm["flows"]) == 10)
check("débit d'un flux = somme des deux sens", all(f["rate"] == f["ab"] + f["ba"] for f in fm["flows"]))

# pistes
hn = T["homelab-nas"]
check("homelab-nas : brins SMB puis SSH",
      [s["proto"] for s in hn["strands"]] == ["smb", "ssh"] and ab(hn["strands"][0], 4_000_000, 20_000) and ab(hn["strands"][1], 1_000, 3_500))
check("homelab-nas : charge du plus chargé de ses deux ports", hn["load"] == 0.36)
bh = T["box-homelab"]
check("box-homelab : brin HTTPS dans le sens de la piste",
      [s["proto"] for s in bh["strands"]] == ["https"] and ab(bh["strands"][0], 30_000, 2_000))
check("internet-box : du côté d'Internet", ab(T["internet-box"], 30_000, 2_000))
check("homelab-vps : pas de charge (Tailscale)", T["homelab-vps"]["load"] is None)
check("box-clawhost : piste présente mais vide", T["box-clawhost"]["rate"] == 0 and T["box-clawhost"]["strands"] == [])

# nœuds
check("NAS : joignable, débit du port, CPU, latence",
      nodes["nas"]["up"] is True and nodes["nas"]["rate"] == 50_000_000 and nodes["nas"]["cpu"] == 16 and nodes["nas"]["ms"] == 0.4)
check("homelab : température CPU", nodes["homelab"]["temp"] == 47)
check("réseau local : présents et débit des flux qui y passent", nodes["lan"]["present"] == 23 and nodes["lan"]["rate"] == 30_310_000)
check("routeur : pas de CPU", "cpu" not in nodes["box"])
check("VPS : état repris de la topologie", nodes["vps"]["up"] is True)

# port partagé : la piste hérite de la charge de son port, même si aucun flux ne la sature seul
x = nu()
x["topology"]["edges"][1] = up("nas", 5_000_000, 110_000_000)
x["nas_peers"][D2] = peer({445: [90_000_000, 100_000]})
fx = flowmap.build(x)
_, TX = by_id(fx)
check("port partagé : NAS saturé", fx["ports"]["nas"]["load"] == 0.88 and fx["ports"]["nas"]["state"] == "sat")
check("port partagé : les cinq pistes du NAS saturées", all(TX[k]["load"] == 0.88 and TX[k]["state"] == "sat" for k in NAS_TRACKS))
check("port partagé : aucun flux ne sature seul", all(f["rate"] <= 0.85 * 125_000_000 for f in fx["flows"]))

# une seule vue, pair sans octets par port
x = nu()
x["nas_peers"] = {}
FX, _ = by_id(flowmap.build(x))
check("une seule vue : SMB du homelab", ab(FX["h:homelab>nas:smb"], 4_000_000, 20_000))
check("une seule vue : SSH du homelab", ab(FX["h:homelab>nas:ssh"], 1_000, 3_000))
x = nu()
x["homelab_peers"][D1] = {"out": 200_000, "in": 10_000, "conns": 1, "ports": {443: 1}}
FX, _ = by_id(flowmap.build(x))
check("pair sans octets par port : un seul flux TCP",
      ab(FX["h:homelab>lan:tcp"], 200_000, 10_000) and "h:homelab>lan:https" not in FX)

# Tailscale vers le PC fixe : dessiné vers le réseau local
x = nu()
x["topology"]["edges"].append(ts("pc", 800, 200))
FX, _ = by_id(flowmap.build(x))
check("Tailscale vers le PC fixe : flux vers le réseau local", ab(FX["l:homelab>lan:tailscale"], 800, 200))

# serveurs injoignables
check("NAS en panne : injoignable", flowmap.build(dict(nu(), nas={"down": True}))["nodes"]["nas"]["up"] is False)
check("clawhost sans état : injoignable", flowmap.build(dict(nu(), clawhost={}))["nodes"]["clawhost"]["up"] is False)

# entrées abîmées : jamais d'exception
for name, inp in (("vide", {}), ("seulement l'heure", {"t": 5})):
    e = flowmap.build(inp)
    check(f"entrée {name} : 9 nœuds, 12 pistes, aucun flux, en attente, fibre sans charge",
          len(e["nodes"]) == 9 and len(e["tracks"]) == 12 and e["flows"] == [] and e["waiting"] is True and e["ports"]["fibre"]["load"] is None)
check("clés de port devenues chaînes (JSON) : mêmes flux", flowmap.build(json.loads(json.dumps(nu())))["flows"] == fm["flows"])
try:
    e = flowmap.build({"nas_peers": {N: None, "x": {"pbytes": {"abc": [1, 2], 445: "zz"}}}, "homelab_peers": [],
                       "topology": {"edges": [None, {"from": "box"}, {"from": "box", "to": "nas", "ab": "x", "kind": "uplink"}]},
                       "speedtest": {"download": "x"}, "latency": {"nas": None}, "nas": "?", "lan_present": None})
    ok = len(e["tracks"]) == 12
except Exception:   # noqa: BLE001 — le contrôle porte justement sur l'absence d'exception
    ok = False
check("entrée abîmée : pas d'exception, 12 pistes", ok)

print(f"{NB[0]} tests passés.")
