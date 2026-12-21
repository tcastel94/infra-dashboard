#!/usr/bin/env python3
"""Tests de la carte des flux (infradash/flowmap.py) et de l'agrégation des pairs TCP (infradash/procfs.py : agg_peers),
sur des exemples écrits à la main. Aucune machine contactée.

@author : Jeff Pomponne

Lancer :  python3 -I tools/test-flowmap.py          (vérifie aussi que les jeux d'exemple de static/demo sont à jour)
          python3 -I tools/test-flowmap.py --demo   (réécrit les deux jeux d'exemple)
Sortie :  une ligne par test, code retour 1 au premier échec (utilisable comme test de non-régression).
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from infradash import flowmap, procfs, vm  # noqa: E402
from infradash.state import STATE  # noqa: E402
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


def dev(mac, name=None, room="", cat="Autres", ip=None, alive=True, icon="unknown", infra=None, conn="", ms=None, last_seen=None, ap=""):
    """Appareil du réseau local, au format de lan.roster()."""
    return {"mac": mac, "ip": ip, "name": name if name is not None else mac, "icon": icon, "cat": cat, "room": room, "alive": alive,
            "infra": infra, "conn": conn, "ms": ms, "last_seen": last_seen, "ap": ap}


def base():
    """Situation calme. Débits en octets par seconde. Les deux adresses du réseau local (D1, D2) sont portées par deux
    appareils du Salon : un seul îlot, `lan1`, où aboutissent les échanges des serveurs avec eux."""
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
            "speedtest": {"download": 800e6, "upload": 400e6},
            "devices": [dev("ex-tele", "Télé", "Salon", "Multimédia", D1, icon="tv"),
                        dev("ex-portable", "Portable", "Salon", "Ordinateurs & serveurs", D2, icon="laptop")],
            "links": [{"url": "http://tcastelnas:8096/", "host": "tcastelnas", "port": 8096, "ok": True}]}


def nu():
    """base() sans conteneur : seuls les sockets des serveurs et la topologie parlent."""
    return dict(base(), nas_containers=[], homelab_containers=[], conntrack=[])


def by_id(fm):
    return {f["id"]: f for f in fm["flows"]}, {t["id"]: t for t in fm["tracks"]}


def ab(x, a, b):
    return x["ab"] == a and x["ba"] == b


MACHINES8 = ["internet", "box", "homelab", "nas", "clawhost", "ha", "vps", "mobile"]
FIXED_TRACKS = ["internet-box", "box-homelab", "box-nas", "box-clawhost", "homelab-nas", "homelab-clawhost", "nas-clawhost",
                "nas-ha", "homelab-vps", "homelab-mobile"]
TRACK_IDS = FIXED_TRACKS + ["homelab-lan1", "nas-lan1"]   # les 10 pistes fixes, puis les deux de l'îlot du Salon de base()
NAS_TRACKS = ("box-nas", "homelab-nas", "nas-clawhost", "nas-ha", "nas-lan1")
check("un seul chemin : les 8 machines, les 10 pistes fixes, ni nœud « lan » ni libellé ni genre « lan »",
      list(flowmap.NODES) == MACHINES8 and [f"{a}-{b}" for a, b in flowmap.TRACKS] == FIXED_TRACKS
      and "lan" not in flowmap.LABELS and "lan" not in flowmap.KINDS)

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
check("adresse de Home Assistant : ha", flowmap.node_of("192.168.2.243", "nas") == "ha")
check("ancienne adresse de la VM : lan", flowmap.node_of("192.168.2.240", "nas") == "lan")
check("appareil du réseau local : lan", flowmap.node_of(D1, "homelab") == "lan")
check("PC fixe : lan (plus d'adresse en dur)", flowmap.node_of("192.168.2.208", "nas") == "lan")
check("adresse Tailscale : autre", flowmap.node_of("100.100.1.1", "nas") == "autre")
check("adresse vide ou absente : autre", flowmap.node_of("", "nas") == "autre" and flowmap.node_of(None, "nas") == "autre")

fm = flowmap.build(nu())
F, T = by_id(fm)
nodes, ports = fm["nodes"], fm["ports"]
check("les 8 machines puis l'îlot, dans l'ordre", list(nodes) == MACHINES8 + ["lan1"])
check("les 10 pistes fixes puis les 2 de l'îlot, dans l'ordre", [t["id"] for t in fm["tracks"]] == TRACK_IDS)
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
check("NAS ⇄ îlot du réseau local en SMB", ab(F["h:nas>lan1:smb"], 30_000_000, 100_000))
check("homelab ⇄ îlot du réseau local en HTTPS", ab(F["h:homelab>lan1:https"], 200_000, 10_000))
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
check("îlot du réseau local : présents et débit des flux qui y aboutissent",
      nodes["lan1"]["present"] == 2 and fm["present"] == 2 and nodes["lan1"]["rate"] == 30_310_000)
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
      ab(FX["h:homelab>lan1:tcp"], 200_000, 10_000) and "h:homelab>lan1:https" not in FX)

# Tailscale vers le PC fixe : dessiné vers l'îlot de l'appareil qui le représente
x = nu()
x["topology"]["edges"].append(ts("pc", 800, 200))
x["devices"].append(dev("ex-pc", "PC fixe", "Salon", "Ordinateurs & serveurs", icon="pc", infra="pc"))
FX, _ = by_id(flowmap.build(x))
check("Tailscale vers le PC fixe : flux vers l'îlot de son appareil", ab(FX["l:homelab>lan1:tailscale"], 800, 200))

# serveurs injoignables
check("NAS en panne : injoignable", flowmap.build(dict(nu(), nas={"down": True}))["nodes"]["nas"]["up"] is False)
check("clawhost sans état : injoignable", flowmap.build(dict(nu(), clawhost={}))["nodes"]["clawhost"]["up"] is False)

# entrées abîmées : jamais d'exception
for name, inp in (("vide", {}), ("seulement l'heure", {"t": 5}), ("None", None)):
    e = flowmap.build(inp)
    check(f"entrée {name} : 8 machines, 10 pistes, aucun appareil ni présent, aucun flux, en attente, fibre sans charge",
          list(e["nodes"]) == MACHINES8 and len(e["tracks"]) == 10 and e["devices"] == [] and e["present"] == 0
          and e["flows"] == [] and e["waiting"] is True and e["ports"]["fibre"]["load"] is None)
check("clés de port devenues chaînes (JSON) : mêmes flux", flowmap.build(json.loads(json.dumps(nu())))["flows"] == fm["flows"])
try:
    e = flowmap.build({"nas_peers": {N: None, "x": {"pbytes": {"abc": [1, 2], 445: "zz"}}}, "homelab_peers": [],
                       "topology": {"edges": [None, {"from": "box"}, {"from": "box", "to": "nas", "ab": "x", "kind": "uplink"}]},
                       "speedtest": {"download": "x"}, "latency": {"nas": None}, "nas": "?"})
    ok = len(e["tracks"]) == 10
except Exception:   # noqa: BLE001 — le contrôle porte justement sur l'absence d'exception
    ok = False
check("entrée abîmée : pas d'exception, 10 pistes", ok)

# --------------------------------------------------------------------------- applications, Internet, fibre (avec conteneurs)
fm = flowmap.build(base())
F, T = by_id(fm)
A = {a["id"]: a for a in fm["apps"]}
nodes, fib = fm["nodes"], fm["ports"]["fibre"]
peer_of = lambda node, proto, rate, est: {"node": node, "proto": proto, "rate": rate, "est": est}
check("applications : conteneurs en marche du NAS puis du homelab, dans l'ordre (arret absent)",
      [a["id"] for a in fm["apps"]] == ["nas:jellyfin", "nas:delugevpn", "nas:immich", "nas:plex-host", "nas:muet",
                                         "homelab:adguardhome", "homelab:unbound", "homelab:speedtest-tracker", "homelab:grafana"])
j = A["nas:jellyfin"]
check("jellyfin : en marche, débit, sortie de la machine, estimé",
      j["state"] == "on" and j["rate"] == 8_200_000 and j["out"] == 8_200_000 and j["est"] is True and j["host"] == "nas" and j["name"] == "jellyfin")
check("jellyfin : pairs îlot du réseau local (média) puis Internet (HTTPS), au prorata des connexions",
      j["peers"] == [peer_of("lan1", "media", 6_150_000, True), peer_of("internet", "https", 2_050_000, True)])
check("jellyfin : adresse du lien publié", j["url"] == "http://tcastelnas:8096/")
fj = F["a:nas:jellyfin>lan1:media"]
check("flux jellyfin → îlot du réseau local : part des connexions, estimé",
      ab(fj, 6_000_000, 150_000) and fj["est"] is True and fj["kind"] == "app" and fj["host"] == "nas" and fj["app"] == "jellyfin")
check("flux jellyfin → Internet : par le routeur",
      ab(F["a:nas:jellyfin>internet:https"], 2_000_000, 50_000) and F["a:nas:jellyfin>internet:https"]["path"] == ["nas", "box", "internet"])
im = A["nas:immich"]
check("immich : la part des conteneurs voisins ne quitte pas la machine",
      im["out"] == 300_000 and im["peers"] == [peer_of("lan1", "tcp", 300_000, True), peer_of("voisins", "db", 100_000, True)])
check("flux immich → îlot du réseau local, port inconnu : TCP", ab(F["a:nas:immich>lan1:tcp"], 225_000, 75_000))
check("aucun flux vers les conteneurs voisins", not any(f["b"] == "voisins" for f in fm["flows"]))
dv = A["nas:delugevpn"]
check("delugevpn sans connexion vue : 100 % Internet",
      dv["out"] == 5_000_000 and dv["est"] is True and [p["node"] for p in dv["peers"]] == ["internet"])
check("flux delugevpn → Internet", ab(F["a:nas:delugevpn>internet:tcp"], 1_000_000, 4_000_000))
px = A["nas:plex-host"]
check("plex-host non mesuré : pas de chiffre, pas de pair",
      px["state"] == "unmeasured" and px["rate"] is None and px["rx"] is None and px["tx"] is None and px["out"] is None and px["peers"] == [])
x = base()
x["nas_containers"][3] = cont("plex-host", 0, 0, "172.18.0.5", net_measured=False)
x["conntrack"].append(ct(4, D1, N, 32400, "172.18.0.5"))
fx = flowmap.build(x)
AX = {a["id"]: a for a in fx["apps"]}
check("non mesuré avec des connexions vues : toujours non mesuré, aucun flux",
      AX["nas:plex-host"]["state"] == "unmeasured" and AX["nas:plex-host"]["peers"] == [] and not any(f["app"] == "plex-host" for f in fx["flows"]))
check("muet : au repos, débit nul", A["nas:muet"]["state"] == "idle" and A["nas:muet"]["rate"] == 0)
ag = A["homelab:adguardhome"]
check("adguardhome : le DNS de la maison, vers le routeur, estimé",
      ag["peers"] == [peer_of("box", "dns", 100_000, True)] and ag["est"] is True and ag["out"] == 100_000 and ab(F["a:homelab:adguardhome>box:dns"], 60_000, 40_000))
check("unbound : 100 % Internet en DNS", A["homelab:unbound"]["peers"] == [peer_of("internet", "dns", 20_000, True)])
check("speedtest-tracker à l'arrêt réseau : au repos, aucun flux",
      A["homelab:speedtest-tracker"]["state"] == "idle" and not any(f["app"] == "speedtest-tracker" for f in fm["flows"]))
x = base()
x["homelab_containers"][2] = hc("speedtest-tracker", 9_000_000, 500_000)
fx = flowmap.build(x)
FX, _ = by_id(fx)
check("test de débit en cours : flux HTTPS vers Internet compté par la fibre",
      ab(FX["a:homelab:speedtest-tracker>internet:https"], 500_000, 9_000_000) and fx["ports"]["fibre"]["rx"] == 4_095_000 + 9_000_000)
gr = A["homelab:grafana"]
check("grafana : en marche, destinataire inconnu, aucun flux",
      gr["state"] == "on" and gr["rate"] == 10_000 and gr["out"] is None and gr["peers"] == [] and not any(f["app"] == "grafana" for f in fm["flows"]))
check("aucune application du homelab n'a d'adresse", all(a["url"] is None for a in fm["apps"] if a["host"] == "homelab"))

# un seul pair : pas estimé ; conteneur vpn avec connexions vues : réparti selon elles
x = base()
x["nas_containers"].append(cont("solo", 1_000, 9_000, "172.18.0.8"))
x["conntrack"].append(ct(2, D1, N, 8096, "172.18.0.8"))
fx = flowmap.build(x)
FX, _ = by_id(fx)
so = {a["id"]: a for a in fx["apps"]}["nas:solo"]
check("un seul pair : application, pair et flux non estimés",
      so["est"] is False and so["peers"] == [peer_of("lan1", "media", 10_000, False)] and FX["a:nas:solo>lan1:media"]["est"] is False)
x = base()
x["conntrack"] += [ct(1, D1, N, 8112, "172.18.0.3"), ct(1, "172.18.0.3", PUB1, 6881, PUB1)]
fx = flowmap.build(x)
FX, _ = by_id(fx)
dv = {a["id"]: a for a in fx["apps"]}["nas:delugevpn"]
check("delugevpn avec connexions vues : réparti selon elles, plus de 100 % Internet",
      dv["peers"] == [peer_of("lan1", "torrent", 2_500_000, True), peer_of("internet", "tcp", 2_500_000, True)]
      and ab(FX["a:nas:delugevpn>internet:tcp"], 500_000, 2_000_000))

# adresse de l'application : lien http(s) de la machine, sur un port publié par le conteneur
link = lambda url, host="tcastelnas", port=8096: {"url": url, "host": host, "port": port, "ok": True}
url_with = lambda links: {a["id"]: a for a in flowmap.build(dict(base(), links=links))["apps"]}["nas:jellyfin"]["url"]
check("lien en javascript: sur le bon port : refusé", url_with([link("javascript:alert(1)")]) is None)
check("lien sur un port non publié : refusé", url_with([link("http://tcastelnas:8097/", port=8097)]) is None)
check("lien dont l'hôte est l'adresse du NAS : accepté", url_with([link(f"https://{N}:8096/", host=N)]) == f"https://{N}:8096/")
check("lien d'une autre machine : refusé", url_with([link("http://clawhost:8096/", host="clawhost")]) is None)

# fibre
check("fibre : ce qui part vers Internet et en vient, applications comprises", fib["rx"] == 4_095_000 and fib["tx"] == 3_007_000)
check("fibre : charge (le plus fort des deux sens), fluide", abs(fib["load"] - 0.06014) < 1e-9 and fib["state"] == "ok")
fx = flowmap.build(dict(base(), speedtest={}))
check("fibre sans test de débit : pas de charge",
      fx["ports"]["fibre"]["load"] is None and fx["ports"]["fibre"]["state"] is None and fx["ports"]["fibre"]["cap_rx"] is None
      and by_id(fx)[1]["internet-box"]["load"] is None)
fx = flowmap.build(dict(base(), speedtest={"download": 40e6, "upload": 20e6}))
check("fibre lente : saturée, et la piste Internet aussi",
      abs(fx["ports"]["fibre"]["load"] - 1.2028) < 1e-9 and fx["ports"]["fibre"]["state"] == "sat" and by_id(fx)[1]["internet-box"]["state"] == "sat")

# pistes
st = lambda t: [(s["proto"], s["ab"], s["ba"], s["est"]) for s in t["strands"]]
bn = T["box-nas"]
check("box-nas : brins TCP puis HTTPS, estimée",
      st(bn) == [("tcp", 4_000_000, 1_000_000, True), ("https", 50_000, 2_000_000, True)] and bn["est"] is True and bn["rate"] == 7_050_000)
bh = T["box-homelab"]
check("box-homelab : brin DNS estimé puis HTTPS mesuré",
      st(bh) == [("dns", 55_000, 65_000, True), ("https", 30_000, 2_000, False)] and bh["est"] is True)
ib = T["internet-box"]
check("internet-box : TCP, HTTPS (mesuré et estimé mélangés : estimé), DNS",
      st(ib) == [("tcp", 4_000_000, 1_000_000, True), ("https", 80_000, 2_002_000, True), ("dns", 15_000, 5_000, True)])
check("internet-box : débit égal à celui de la fibre", ib["rate"] == 7_102_000 == fib["rx"] + fib["tx"])
check("nas-lan1 : SMB mesuré, média et TCP estimés",
      st(T["nas-lan1"]) == [("smb", 30_000_000, 100_000, False), ("media", 6_000_000, 150_000, True), ("tcp", 225_000, 75_000, True)])

# nœuds
check("Internet : débit des flux qui y passent, estimé", nodes["internet"]["rate"] == 7_102_000 and nodes["internet"]["est"] is True)
check("routeur : Internet plus le DNS de la maison", nodes["box"]["rate"] == 7_202_000)
check("conteneurs en marche : 5 sur le NAS, 4 sur le homelab", nodes["nas"]["containers"] == 5 and nodes["homelab"]["containers"] == 4)
check("aucune adresse IP dans la carte avec applications", "192.168." not in json.dumps(fm) and "172.18." not in json.dumps(fm))

# entrées abîmées : jamais d'exception
try:
    e = flowmap.build(dict(base(), conntrack=[{"n": 1}, None, "x", ct("z", D1, N, "p", "172.18.0.2"), ct(1, D1, N, float("inf"), "172.18.0.2")],
                           nas_containers=[None, {"name": "c"}, {"name": "d", "state": "running", "rx": None, "tx": "x", "ips": None}],
                           homelab_containers=[None, 3, {"name": 5, "state": "running"}],
                           links=[None, {"url": 5}, {"url": "http://x/", "host": "TCASTELNAS", "port": float("inf")}]))
    ok = [a["id"] for a in e["apps"]] == ["nas:d"]
except Exception:   # noqa: BLE001 — le contrôle porte justement sur l'absence d'exception
    ok = False
check("applications, entrée abîmée : pas d'exception", ok)
try:
    e = flowmap.build({"nas": {"cpu": 1}, "nas_peers": {PUB1: {"pbytes": {float("inf"): [1, 2], float("nan"): [3, 4]}}}})
    ok = len(e["tracks"]) == 10 and e["ports"]["fibre"]["rx"] == 6
except Exception:   # noqa: BLE001
    ok = False
check("clé de port flottante infinie ou NaN : pas d'exception, port inconnu", ok)

# --------------------------------------------------------------------------- synthèses : non attribué, total, protocoles, classement, plus gros contributeur
fm = flowmap.build(base())
check("non attribué par serveur : port moins les flux qui y passent",
      fm["unattributed"] == {"homelab": 3_551_500, "nas": 2_045_500, "clawhost": 98_000})
x = base()
x["topology"]["edges"][0] = up("homelab", 1_000, 1_000)
check("port plus petit que ses flux : non attribué à 0, jamais négatif", flowmap.build(x)["unattributed"]["homelab"] == 0)
check("débit total : ports moins les échanges entre serveurs comptés une fois", fm["total"] == {"rate": 54_073_500, "est": True})
check("entrée vide : aucun port mesuré, ni total ni non attribué",
      flowmap.build({})["total"] == {"rate": None, "est": True} and flowmap.build({})["unattributed"] == {"homelab": None, "nas": None, "clawhost": None})
x = base()
x["topology"]["edges"] = [e for e in x["topology"]["edges"] if not (e.get("kind") == "uplink" and e["to"] == "nas")]
fx = flowmap.build(x)
check("serveur sans port : pas de non attribué, total entier des ports mesurés",
      fx["unattributed"]["nas"] is None and fx["total"]["rate"] == 8_400_000 - 2_000 and isinstance(fx["total"]["rate"], int))
check("répartition par protocole : dans l'ordre, na en dernier",
      [(p["proto"], p["rate"], p["est"]) for p in fm["protos"]] ==
      [("smb", 34_420_000, False), ("media", 6_150_000, True), ("tcp", 5_300_000, True), ("https", 2_292_000, True),
       ("dns", 120_000, True), ("tailscale", 60_000, False), ("domotique", 30_000, False), ("ssh", 6_500, False),
       ("na", 5_695_000, False)])
check("entrée vide : aucun protocole, aucun classement", flowmap.build({})["protos"] == [] and flowmap.build({})["rank"] == [])
check("classement : 12 entrées, par débit puis identifiant",
      [r["id"] for r in fm["rank"]] == ["h:nas>lan1:smb", "nas:jellyfin", "nas:delugevpn", "h:homelab>nas:smb", "h:nas>clawhost:smb",
                                         "nas:immich", "h:homelab>lan1:https", "homelab:adguardhome", "l:homelab>mobile:tailscale",
                                         "h:homelab>internet:https", "l:nas>ha:domotique", "homelab:unbound"])
R = {r["id"]: r for r in fm["rank"]}
jr = R["nas:jellyfin"]
check("classement : jellyfin, plus gros pair hors voisins",
      jr["kind"] == "app" and jr["rate"] == 8_200_000 and jr["est"] is True and jr["b"] == "lan1" and jr["proto"] == "media"
      and jr["inner"] is False and jr["a"] == "nas" and jr["host"] == "nas" and jr["name"] == "jellyfin")
check("classement : immich compte ce qui quitte la machine", R["nas:immich"]["rate"] == 300_000)
check("classement : un flux mesuré",
      R["h:nas>lan1:smb"] == {"kind": "flux", "id": "h:nas>lan1:smb", "name": None, "host": None, "a": "nas", "b": "lan1",
                             "proto": "smb", "rate": 30_100_000, "est": False, "inner": False})
check("classement : ni non mesuré ni muet", "nas:plex-host" not in R and "nas:muet" not in R and "homelab:speedtest-tracker" not in R)
x = base()
x["homelab_containers"][3] = hc("grafana", 500_000, 500_000)
gr = {r["id"]: r for r in flowmap.build(x)["rank"]}["homelab:grafana"]
check("classement : application sans destinataire connu, échanges entre conteneurs compris",
      gr["rate"] == 1_000_000 and gr["est"] is False and gr["inner"] is True and gr["b"] is None and gr["proto"] is None)
x = base()
x["nas_containers"][3] = cont("plex-host", 0, 0, "", net_measured=False)
check("classement : les non mesurés n'y figurent jamais", "nas:plex-host" not in {r["id"] for r in flowmap.build(x)["rank"]})

# plus gros contributeur de chaque port
check("port du NAS : SMB, tous flux confondus par protocole",
      fm["ports"]["nas"]["top"] == {"kind": "proto", "name": None, "host": None, "proto": "smb", "rate": 34_420_000, "est": False})
check("port du homelab : SMB", fm["ports"]["homelab"]["top"]["proto"] == "smb" and fm["ports"]["homelab"]["top"]["rate"] == 4_020_000)
check("fibre : delugevpn, flux d'une application additionnés",
      fm["ports"]["fibre"]["top"] == {"kind": "app", "name": "delugevpn", "host": "nas", "proto": "tcp", "rate": 5_000_000, "est": True})
check("sans flux : pas de plus gros contributeur", flowmap.build({})["ports"]["nas"]["top"] is None)
x = nu()
x["nas_peers"] = {}
x["homelab_peers"] = {}
x["topology"]["edges"] = x["topology"]["edges"][:3]
check("sans flux ni lien : plus gros contributeur absent", flowmap.build(x)["ports"]["clawhost"]["top"] is None)

# deux points laissés ouverts par la relecture de la tâche 3
x = base()
x["nas_containers"] = [cont("abime", None, "x", "172.18.0.8")]
x["conntrack"] = []
try:
    ab_ = {a["id"]: a for a in flowmap.build(x)["apps"]}["nas:abime"]
    ok = ab_["rate"] == 0 and ab_["state"] == "idle"
except Exception:   # noqa: BLE001 — le contrôle porte justement sur l'absence d'exception
    ok = False
check("conteneur du NAS mesuré au débit abîmé : au repos, débit nul", ok)
x = base()
x["homelab_containers"][0] = dict(hc("adguardhome", 40_000, 60_000), net_measured=False)
ax = {a["id"]: a for a in flowmap.build(x)["apps"]}["homelab:adguardhome"]
check("conteneur du homelab explicitement non mesuré : sans chiffre", ax["state"] == "unmeasured" and ax["rate"] is None)

# --------------------------------------------------------------------------- serveur injoignable : ses relevés restés en mémoire sont ignorés
def nas_tombe():
    """base() avec le NAS injoignable : son arête montante à 0/0 (ce que produit la topologie), mais ses anciens conteneurs,
    pairs et lignes `conntrack` encore en mémoire."""
    x = base()
    x["nas"] = {"down": True}
    x["topology"]["edges"][1] = up("nas", 0, 0)
    return x


fd = flowmap.build(nas_tombe())
FD, TD = by_id(fd)
check("NAS injoignable : aucune application du NAS", not any(a["host"] == "nas" for a in fd["apps"]))
check("NAS injoignable : aucun flux parti du NAS (ni hôte, ni lien, ni application)", not any(f["a"] == "nas" for f in fd["flows"]))
check("NAS injoignable : seuls restent les flux que le homelab mesure lui-même vers le NAS",
      sorted(f["id"] for f in fd["flows"] if "nas" in f["path"]) == ["h:homelab>nas:smb", "h:homelab>nas:ssh"]
      and ab(FD["h:homelab>nas:smb"], 4_000_000, 20_000) and ab(FD["h:homelab>nas:ssh"], 1_000, 3_000))
check("NAS injoignable : port sans débit, sans charge, sans état, sans contributeur",
      all(fd["ports"]["nas"][k] is None for k in ("rx", "tx", "load", "state", "top")))
nd = fd["nodes"]["nas"]
check("NAS injoignable : nœud sans débit, ni processeur, ni mémoire, ni conteneurs",
      nd["up"] is False and nd["rate"] is None and not any(k in nd for k in ("cpu", "mem", "containers")))
check("NAS injoignable : pistes du NAS vides, sauf celle que le homelab mesure",
      all(TD[k]["rate"] == 0 for k in ("box-nas", "nas-clawhost", "nas-ha", "nas-lan1")) and TD["homelab-nas"]["rate"] == 4_024_000)
check("NAS injoignable : aucune ligne du classement venant du NAS ni allant vers lui (pas de chiffre pour une machine injoignable)",
      fd["rank"] and not any("nas" in (r["a"], r["b"], r["host"]) for r in fd["rank"]))
check("NAS injoignable : protocoles sans reste du NAS",
      [(p["proto"], p["rate"]) for p in fd["protos"] if p["proto"] != "na"] ==
      [("smb", 4_020_000), ("https", 242_000), ("dns", 120_000), ("tailscale", 60_000), ("ssh", 6_000)])
check("NAS injoignable : fibre nourrie du seul homelab", fd["ports"]["fibre"]["rx"] == 45_000 and fd["ports"]["fibre"]["tx"] == 7_000
      and fd["ports"]["fibre"]["top"]["host"] != "nas")
check("NAS injoignable : total = ports mesurés restants, sans retrancher ce que le port du NAS n'a pas compté",
      fd["total"] == {"rate": 8_398_000, "est": True})
check("NAS injoignable : pas de non attribué pour lui", fd["unattributed"]["nas"] is None)
sd = vm.flowmap_series(fd)
# « nas-lan » : nom sous lequel les pistes d'îlot du NAS (nas-lan1 …) sont enregistrées
check("NAS injoignable : aucune série du NAS",
      not any(l.get("port") == "nas" or l.get("host") == "nas" for _, _, l in sd)
      and not any(m == "fm_strand_bytes" and l["track"] in ("box-nas", "nas-clawhost", "nas-ha", "nas-lan") for m, _, l in sd))
check("NAS injoignable : la vue fraîche du homelab est gardée",
      fd["ports"]["homelab"]["load"] == 0.048 and any(a["id"] == "homelab:adguardhome" and a["state"] == "on" for a in fd["apps"]))
x = nu()
x["clawhost"] = {"up": False}
fx = flowmap.build(x)
check("clawhost injoignable : port sans charge ni état, flux mesurés par les autres gardés",
      fx["ports"]["clawhost"]["load"] is None and fx["ports"]["clawhost"]["state"] is None and fx["nodes"]["clawhost"]["rate"] is None
      and "cpu" not in fx["nodes"]["clawhost"] and ab(by_id(fx)[0]["h:homelab>clawhost:ssh"], 500, 1_500))
x = nu()
x["homelab"] = {"down": True, "cpu": 6, "temps": {"cpu": 47}}
fx = flowmap.build(x)
check("homelab injoignable : ni sockets, ni liens Tailscale, ni température ; la vue du NAS (dans le sens homelab → NAS) est gardée",
      sorted(f["id"] for f in fx["flows"] if "homelab" in f["path"]) == ["h:homelab>nas:smb", "h:homelab>nas:ssh"]
      and "temp" not in fx["nodes"]["homelab"] and "cpu" not in fx["nodes"]["homelab"]
      and ab(by_id(fx)[0]["h:homelab>nas:ssh"], 900, 3_500) and fx["ports"]["nas"]["load"] == 0.36)
check("aucun port mesuré : pas de débit total", flowmap.build({})["total"] == {"rate": None, "est": True})
check("séries : rien d'écrit pour un total ou un non attribué absents",
      vm.flowmap_series({"total": {"rate": None}, "unattributed": {"nas": None}}) == [])

# --------------------------------------------------------------------------- double compte homelab ⇄ conteneur du NAS
def double():
    """Une seule conversation de 1,01 Mo/s : le homelab lit un port publié de jellyfin sur le NAS. Elle est vue par les
    sockets du homelab et par le `conntrack` du NAS."""
    return {"t": 1.0, "homelab": {"cpu": 1}, "nas": {"cpu": 1}, "clawhost": {"up": True},
            "topology": {"edges": [up("homelab", 1_000_000, 10_000), up("nas", 10_000, 1_000_000)]},
            "homelab_peers": {N: peer({8096: [10_000, 1_000_000]})},
            "nas_containers": [cont("jellyfin", 10_000, 1_000_000, "172.18.0.2", ports="0.0.0.0:8096->8096/tcp")],
            "conntrack": [ct(1, H, N, 8096, "172.18.0.2")]}


fx = flowmap.build(double())
FX, TX = by_id(fx)
check("double compte : piste homelab-nas à 1,01 Mo/s, une seule fois",
      TX["homelab-nas"]["rate"] == 1_010_000 and st(TX["homelab-nas"]) == [("media", 10_000, 1_000_000, False)])
check("double compte : pas de flux d'application vers le homelab", not any(f["app"] == "jellyfin" for f in fx["flows"]))
check("double compte : le homelab reste un pair de l'application, avec sa part",
      {a["id"]: a for a in fx["apps"]}["nas:jellyfin"]["peers"] == [peer_of("homelab", "media", 1_010_000, False)])
check("double compte : protocole compté une fois", [(p["proto"], p["rate"]) for p in fx["protos"]] == [("media", 1_010_000)])
check("double compte : total et non attribué comptés une fois",
      fx["total"]["rate"] == 1_010_000 and fx["unattributed"]["homelab"] == 0 and fx["unattributed"]["nas"] == 0)

# --------------------------------------------------------------------------- grandeurs absurdes : jamais d'exception
check("_num : entier trop grand pour un flottant, lu comme 0", flowmap._num(10 ** 400) == 0 and flowmap._numornone(10 ** 400) is None)
check("vm._num : entier trop grand pour un flottant, absent", vm._num(10 ** 400) is None)
try:
    x = base()
    x["topology"]["edges"][1] = up("nas", 10 ** 400, 1e308)
    x["nas_containers"] = [cont("jellyfin", 1e308, 1e308, "172.18.0.2"), cont("geant", 10 ** 400, 10 ** 400, "172.18.0.3")]
    x["conntrack"] = [ct(1e308, D1, N, 8096, "172.18.0.2"), ct(1e308, "172.18.0.2", PUB2, 443, PUB2), ct(10 ** 400, D1, N, 80, "172.18.0.3")]
    x["homelab_containers"] = [hc("adguardhome", 10 ** 400, 1e308)]
    x["devices"][0]["ms"] = 10 ** 400
    x["devices"].append(dev("ex-absurde", alive=False, last_seen=10 ** 400))
    e = flowmap.build(x)
    ok = len(e["tracks"]) == 10 + 2 and isinstance(vm.flowmap_series(e), list)
except OverflowError:
    ok = False
check("grandeurs absurdes : ni la carte ni les séries ne lèvent d'exception", ok)

# --------------------------------------------------------------------------- publication, séries enregistrées, jeux d'exemple
def sature():
    """base() avec le port du NAS et la fibre saturés, clawhost injoignable et un conteneur au nom hostile."""
    x = base()
    x["topology"]["edges"][1] = up("nas", 5_000_000, 110_000_000)
    x["nas_peers"][D2] = peer({445: [90_000_000, 100_000]})
    x["speedtest"] = {"download": 40e6, "upload": 20e6}
    x["clawhost"] = {"up": False}
    x["nas_containers"] = x["nas_containers"] + [cont('a<b>&"c', 1_000, 2_000, "172.18.0.8")]
    return x


# lecture de l'état (en mémoire : aucun fichier écrit)
# inputs() fournit toujours la clé `devices` (lan.roster()) : la carte publiée a la forme « îlots ». `lan` lit le registre réel
# (data/devices.json) en se chargeant : rien n'y est écrit, et les contrôles ci-dessous ne dépendent pas de son contenu
# (8 machines, 10 pistes fixes, deux pistes par îlot, quel que soit le nombre d'îlots ; un appareil du seul registre est hors
# ligne et sans adresse : il ne compte jamais parmi les présents).


def forme_ilots(fm):
    nb = len(fm["nodes"]) - 8
    return (list(fm["nodes"])[:8] == MACHINES8 and list(fm["nodes"])[8:] == [f"lan{i}" for i in range(1, nb + 1)] and nb <= 6
            and len(fm["tracks"]) == 10 + 2 * nb and isinstance(fm["devices"], list) and isinstance(fm["present"], int))


fm0 = flowmap.build(flowmap.inputs())
check("état vide : carte sans exception, en attente, forme « îlots » (8 machines, 10 pistes fixes, 2 par îlot)",
      fm0["waiting"] is True and forme_ilots(fm0))
check("inputs() fournit la liste des appareils à ranger", isinstance(flowmap.inputs().get("devices"), list))
STATE.set("live", "nas_peers", base()["nas_peers"])
check("inputs() relit les pairs du NAS publiés dans l'état", flowmap.inputs()["nas_peers"] == base()["nas_peers"])
STATE.set("live", "nas_conntrack", base()["conntrack"])
STATE.set("slow", "lan_inventory", {"devices": [{"mac": "ex-p1", "alive": True, "infra": None}, {"mac": "ex-p2", "alive": True, "infra": "nas"},
                                                {"mac": "ex-p3", "alive": False, "infra": None}]})
check("inputs() : conntrack du NAS ; présents de la carte, hors machines déjà dessinées (plus de lan_present)",
      flowmap.inputs()["conntrack"] == base()["conntrack"] and "lan_present" not in flowmap.inputs()
      and flowmap.build(flowmap.inputs())["present"] == 1)
# état abîmé : clés absentes, None, mauvais types
for sec, key, val in (("slow", "lan_inventory", {"devices": "x"}), ("slow", "homepage_links", ["x"]), ("slow", "speedtest", "x"),
                      ("live", "nas_peers", [1, 2]), ("live", "homelab_peers", None), ("live", "nas_containers", {"a": 1}),
                      ("live", "homelab_containers", [None, 3, "x"]), ("live", "nas_conntrack", "x"), ("live", "latency", 5),
                      ("live", "nas", [1]), ("live", "homelab", "x"), ("live", "clawhost", None), ("derived", "topology", 5)):
    STATE.set(sec, key, val)
try:
    e = flowmap.build(flowmap.inputs())
    ok = forme_ilots(e) and e["waiting"] is True
except Exception:   # noqa: BLE001 — le contrôle porte justement sur l'absence d'exception
    ok = False
check("inputs() sur un état abîmé : aucune exception, build(inputs()) rend une carte", ok)
STATE.set("slow", "lan_inventory", [None, 3])
try:
    e = flowmap.build(flowmap.inputs())
    ok = e["present"] == 0 and isinstance(flowmap.inputs()["devices"], list) and forme_ilots(e)
except Exception:   # noqa: BLE001
    ok = False
check("inputs() : inventaire du réseau local qui n'est pas un dictionnaire, zéro présent, carte sans exception", ok)
# un appareil de l'inventaire publié arrive dans la carte, rangé dans un îlot, sans son adresse
STATE.set("slow", "lan_inventory", {"devices": [
    {"mac": "ex-inv-1", "ip": D1, "name": "Télé d'essai", "icon": "tv", "cat": "Multimédia", "room": "Pièce d'essai", "alive": True, "infra": None,
     "link": {"type": "wifi"}, "rtt": {"avg": 4.2}, "last_seen": 20.0},
    {"mac": "ex-inv-2", "ip": N, "name": "NAS", "icon": "nas", "cat": "Ordinateurs & serveurs", "room": "", "alive": True, "infra": "nas"}, None, "x"]})
inp = flowmap.inputs()
one = [d for d in inp["devices"] if isinstance(d, dict) and d.get("mac") == "ex-inv-1"]
check("inputs() : l'appareil de l'inventaire est dans la liste, au format de lan.roster()",
      len(one) == 1 and one[0]["room"] == "Pièce d'essai" and one[0]["conn"] == "wifi" and one[0]["ms"] == 4.2 and one[0]["alive"] is True)
e = flowmap.build(inp)
got = {d["id"]: d for d in e["devices"]}
check("inputs() : l'appareil est dans la carte, présent, dans un îlot ; la machine déjà dessinée n'y est pas",
      forme_ilots(e) and "ex-inv-1" in got and got["ex-inv-1"]["present"] is True and got["ex-inv-1"]["islet"] in e["nodes"]
      and got["ex-inv-1"]["name"] == "Télé d'essai" and "ex-inv-2" not in got and D1 not in json.dumps(e))
STATE.set("slow", "lan_inventory", None)

# lignes de métriques
check("_line : nombre sans étiquette", vm._line("fm_total_bytes", 5, {}) == "infradash_fm_total_bytes 5.0")
check("_line : valeur absente", vm._line("x", None, {}) is None)
check("_line : valeur non numérique", vm._line("x", "abc", {}) is None)
check("_line : nom hostile assaini", vm._line("fm_app_bytes", 1, {"app": 'a<b>&"c'}) == 'infradash_fm_app_bytes{app="a_b___c"} 1.0')
check("_line : étiquettes multiples", vm._line("m", 2, {"a": "x", "b": "y"}) == 'infradash_m{a="x",b="y"} 2.0')

s = vm.flowmap_series(flowmap.build(base()))
check("série : débit total", ("fm_total_bytes", 54_073_500, {}) in s)
check("série : charge du port du NAS", ("fm_port_load", 0.36, {"port": "nas"}) in s)
check("série : brin SMB du NAS vers le réseau local", ("fm_strand_bytes", 30_000_000, {"track": "nas-lan", "proto": "smb", "dir": "ab", "est": "0"}) in s)
check("série : brin média estimé", ("fm_strand_bytes", 6_000_000, {"track": "nas-lan", "proto": "media", "dir": "ab", "est": "1"}) in s)
check("série : émission de jellyfin", ("fm_app_bytes", 8_000_000, {"host": "nas", "app": "jellyfin", "dir": "tx"}) in s)
check("série : part de jellyfin vers le réseau local", ("fm_app_peer_bytes", 6_150_000, {"host": "nas", "app": "jellyfin", "peer": "lan", "proto": "media"}) in s)
check("série : part d'immich vers les voisins", ("fm_app_peer_bytes", 100_000, {"host": "nas", "app": "immich", "peer": "voisins", "proto": "db"}) in s)
check("série : non attribué du NAS", ("fm_unattributed_bytes", 2_045_500, {"host": "nas"}) in s)
check("séries : 4 charges de port", sum(1 for m, _, _ in s if m == "fm_port_load") == 4)
x = base()
x["speedtest"] = {}
check("séries : 3 charges de port sans test de débit", sum(1 for m, _, _ in vm.flowmap_series(flowmap.build(x)) if m == "fm_port_load") == 3)
check("séries : ni application non mesurée ni au repos",
      not any(l.get("app") in ("plex-host", "muet") for _, _, l in s))
check("séries : toutes numériques", all(isinstance(v, (int, float)) for _, v, _ in s))
check("séries : carte absente ou vide", vm.flowmap_series(None) == [] and vm.flowmap_series({}) == [])

# situation saturée
fs = flowmap.build(sature())
check("saturé : port du NAS saturé", fs["ports"]["nas"]["state"] == "sat")
check("saturé : fibre saturée", fs["ports"]["fibre"]["state"] == "sat")
check("saturé : clawhost injoignable", fs["nodes"]["clawhost"]["up"] is False)
check("saturé : application au nom hostile présente", any(a["name"] == 'a<b>&"c' for a in fs["apps"]))
check("saturé : flux mesuré par le NAS vers clawhost injoignable gardé, mais hors du classement",
      "h:nas>clawhost:smb" in by_id(fs)[0] and not any("clawhost" in (r["a"], r["b"]) for r in fs["rank"]))
check("saturé : clawhost injoignable, son port sans charge ni état",
      fs["ports"]["clawhost"]["load"] is None and fs["ports"]["clawhost"]["state"] is None and fs["ports"]["clawhost"]["top"] is None)

# envoi vers VictoriaMetrics : carte récente seulement, et une erreur dans ses séries ne fait rien perdre d'autre
# (l'envoi HTTP est remplacé en mémoire : rien ne part)
SENT = []


class _Rep:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return b""


def _urlopen(req, timeout=None):
    SENT.append(req.data.decode())
    return _Rep()


for sec, key, val in (("live", "nas", {"down": True}), ("live", "homelab", {"down": True}), ("live", "nas_containers", []),
                      ("live", "clawhost", {}), ("live", "latency", {"box": {"ms": 0.4, "loss": 0}}), ("live", "dns", {}),
                      ("slow", "nas", {}), ("slow", "public", {}), ("derived", "backups", {}),
                      ("derived", "topology", {"edges": [up("nas", 1_000, 2_000)]})):
    STATE.set(sec, key, val)
vm_urlopen, vm_series = vm.urllib.request.urlopen, vm.flowmap_series
vm.urllib.request.urlopen = _urlopen
try:
    STATE.set("derived", "flowmap", dict(flowmap.build(base()), t=vm.time.time() - 60))
    vm.push()
    check("envoi : carte de plus de 30 s, aucune série de la carte", "fm_" not in SENT[-1] and "infradash_flow_bytes" in SENT[-1])
    STATE.set("derived", "flowmap", dict(flowmap.build(base()), t=vm.time.time()))
    vm.push()
    check("envoi : carte récente, ses séries partent", "infradash_fm_total_bytes 54073500.0" in SENT[-1])

    def _casse(fm):
        raise RuntimeError("série cassée")
    vm.flowmap_series = _casse
    vm.push()
    check("envoi : séries de la carte en erreur, les séries historiques partent quand même",
          "fm_" not in SENT[-1] and "infradash_flow_bytes" in SENT[-1] and "infradash_ping_ms" in SENT[-1])
finally:
    vm.urllib.request.urlopen, vm.flowmap_series = vm_urlopen, vm_series

# ---------------------------------------------------------------------------------------- registre : pièce
# (fonctions pures seulement : set_meta écrit dans data/, elle n'est jamais appelée ici)
from infradash import lan  # noqa: E402

check("pièce : espaces et tabulation retirés", lan.clean_room("  Salon\t") == "Salon")
check("pièce : None donne une chaîne vide", lan.clean_room(None) == "")
check("pièce : un nombre devient du texte", lan.clean_room(12) == "12")
check("pièce : 32 caractères au plus", len(lan.clean_room("x" * 40)) == 32 and lan.ROOM_MAX == 32)
check("pièce : coupée à 32 caractères, sans espace finale", lan.clean_room("a" * 31 + " suite") == "a" * 31)
check("pièce : pas de chevrons", "<" not in lan.clean_room('a<b>&"c') and ">" not in lan.clean_room('a<b>&"c'))
inv_ex = [{"mac": "ex-02", "ip": "ip-2", "name": "Prise", "icon": "plug", "cat": "Maison connectée", "room": "Salon", "alive": True, "infra": None,
           "link": {"type": "unknown"}, "rtt": None, "last_seen": 10.0},
          {"mac": "ex-01", "ip": "ip-1", "name": "Télé", "icon": "tv", "cat": "Multimédia", "room": "Salon", "alive": True, "infra": None,
           "link": {"type": "wifi"}, "rtt": {"avg": 4.2}, "last_seen": 20.0}]
reg_ex = {"ex-01": {"name": "Télé"}, "ex-02": {"name": "Prise"},
          "ex-03": {"name": "Congélateur", "room": "Cave", "last_seen": 500.0}, "ex-04": {"name": "Sans pièce"}}
ro = lan._roster(inv_ex, reg_ex)
check("pièce : trois éléments, le registre sans pièce est absent", len(ro) == 3 and [r["mac"] for r in ro] == ["ex-01", "ex-02", "ex-03"])
check("pièce : liaison wifi et temps de réponse recopiés", ro[0]["conn"] == "wifi" and ro[0]["ms"] == 4.2)
check("pièce : liaison inconnue donne une chaîne vide, pas de temps", ro[1]["conn"] == "" and ro[1]["ms"] is None)
check("pièce : appareil absent de l'inventaire, hors ligne", ro[2]["alive"] is False and ro[2]["ip"] is None and ro[2]["room"] == "Cave")
check("pièce : appareil absent, nom et dernière vue du registre", ro[2]["name"] == "Congélateur" and ro[2]["last_seen"] == 500.0)
check("pièce : registre vide", lan._roster([], {}) == [] and lan._roster(None, None) == [])
check("pièce : entrées abîmées ignorées (ligne qui n'est pas un dictionnaire, registre qui n'en est pas un), appareil réduit aux valeurs par défaut",
      lan._roster(["x", {"mac": "aa"}], {"bb": "y"}) == [{"mac": "aa", "ip": None, "name": "Appareil inconnu", "icon": "unknown", "cat": "Autres", "room": "",
                                                          "alive": False, "infra": None, "conn": "", "ap": "", "ms": None, "last_seen": None}])
inv_ap = [{"mac": "ap-1", "ap": {"node": "Répéteur", "band": "5 GHz", "rssi": -62, "t": 1.0}}, {"mac": "ap-2", "ap": {"node": None}},
          {"mac": "ap-3", "ap": None}, {"mac": "ap-4"}, {"mac": "ap-5", "ap": {"node": ""}}, {"mac": "ap-6", "ap": "Box"}]
ro_ap = {r["mac"]: r["ap"] for r in lan._roster(inv_ap, {"ap-7": {"room": "Cave"}})}
check("pièce : ap, nom du nœud / « ? » à confirmer / vide", ro_ap["ap-1"] == "Répéteur" and ro_ap["ap-2"] == "?" and ro_ap["ap-3"] == "" and ro_ap["ap-4"] == "")
check("pièce : ap, nœud vide à confirmer, valeur non dictionnaire ignorée, registre seul vide",
      ro_ap["ap-5"] == "?" and ro_ap["ap-6"] == "" and ro_ap["ap-7"] == "")

# --------------------------------------------------------------------------- îlots du réseau local (pièces, familles, fusions)
NOW = 1_000_000.0


def isl(devs, now=NOW):
    return [(i["id"], i["label"], i["group"], [d["id"] for d in i["devices"]]) for i in flowmap.islets(devs, now)]


def labels(devs):
    return [i["label"] for i in flowmap.islets(devs, NOW)]


check("familles de flowmap = catégories de lan", list(flowmap.FAMILIES) == lan.CATS)
check("aucun appareil, aucun îlot", flowmap.islets([], NOW) == [])
check("une pièce : présents et absents ensemble, quelle que soit l'ancienneté",
      isl([dev("a", room="Salon"), dev("b", room="Salon", alive=False, last_seen=NOW - 10 * 86400)]) == [("lan1", "Salon", "room", ["a", "b"])])
check("sans pièce : une famille par îlot, dans l'ordre des familles",
      isl([dev("m", cat="Mobiles"), dev("t", cat="Multimédia")]) == [("lan1", "Multimédia", "family", ["t"]), ("lan2", "Mobiles", "family", ["m"])])
check("sans pièce absent, vu il y a 24 h pile : gardé", isl([dev("a", alive=False, last_seen=NOW - 86400)]) == [("lan1", "Autres", "family", ["a"])])
check("sans pièce absent, vu il y a 24 h et 1 s : absent", isl([dev("a", alive=False, last_seen=NOW - 86401)]) == [])
check("sans pièce absent, jamais vu : absent", isl([dev("a", alive=False, last_seen=None)]) == [])
check("sans pièce absent, heure courante absente : absent", isl([dev("a", alive=False, last_seen=NOW)], None) == [])
check("machines exclues, même rangées dans une pièce",
      isl([dev(m, room="Salon", infra=m) for m in flowmap.MACHINES]) == [])
check("le PC fixe est un appareil comme les autres", isl([dev("pc", room="Salon", infra="pc")]) == [("lan1", "Salon", "room", ["pc"])])
check("ordre des appareils : nom sans la casse, puis identifiant",
      [d["id"] for d in flowmap.islets([dev("z", name="bob", room="S"), dev("y", name="Alice", room="S"), dev("x", name="bob", room="S")], NOW)[0]["devices"]]
      == ["y", "x", "z"])

P3 = [dev("p1", room="Salon"), dev("p2", room="bureau"), dev("p3", room="Écurie")]
F3 = [dev("f1", cat="Réseau"), dev("f2", cat="Mobiles"), dev("f3", cat="Autres")]
check("fusion 1 : trois pièces et trois familles, six îlots",
      labels(P3 + F3) == ["bureau", "Écurie", "Salon", "Réseau", "Mobiles", "Autres"])
check("fusion 2 : trois pièces et quatre familles, une seule dalle « Sans pièce »",
      isl(P3 + F3 + [dev("f4", cat="Multimédia")])[3:] == [("lan4", "Sans pièce", "none", ["f1", "f2", "f3", "f4"])]
      and len(isl(P3 + F3 + [dev("f4", cat="Multimédia")])) == 4)
SEVEN = ([dev("a1", room="A")] + [dev(f"b{i}", room="B") for i in range(3)] + [dev(f"c{i}", room="C") for i in range(2)]
         + [dev(f"d{i}", room="D") for i in range(2)] + [dev("e1", room="E"), dev("f1x", room="F")] + [dev(f"g{i}", room="G") for i in range(4)])
r3 = isl(SEVEN + [dev("s1")])
check("fusion 3 : les cinq pièces les plus fournies (égalité : ordre alphabétique), puis « Le reste de la maison »",
      [x[1] for x in r3] == ["A", "B", "C", "D", "G", "Le reste de la maison"] and r3[-1][2] == "rest")
check("fusion 3 : le reste contient les appareils des pièces écartées et l'appareil sans pièce", r3[-1][3] == ["e1", "f1x", "s1"])
SIX = [dev(f"r{i}", room=n) for i, n in enumerate("ABCDEF")]
r6 = isl(SIX + [dev("s1")])
check("six pièces et un appareil sans pièce : cinq pièces et « Le reste de la maison »",
      [x[1] for x in r6] == ["A", "B", "C", "D", "E", "Le reste de la maison"] and r6[-1][3] == ["r5", "s1"])
check("six pièces, rien d'autre : les six pièces", [x[1] for x in isl(SIX)] == list("ABCDEF"))
check("identifiants lan1 à lan6 dans l'ordre", [x[0] for x in r6] == [f"lan{n}" for n in range(1, 7)])
base_ = P3 + F3 + [dev("f4", cat="Multimédia")] + SEVEN
swap = [dict(d, alive=not d["alive"]) if d["room"] else d for d in base_]
check("l'ordre ne dépend pas de la présence des appareils rangés", [x[:3] for x in isl(swap)] == [x[:3] for x in isl(base_)])
check("l'ordre ne dépend pas de l'ordre des entrées", isl(list(reversed(base_))) == isl(base_))
check("casse : « Salon » et « salon » forment une seule pièce, libellé « Salon »",
      isl([dev("a", room="salon"), dev("b", room="Salon")]) == [("lan1", "Salon", "room", ["a", "b"])])
check("espace de bord : « Salon » et « Salon␠ » forment une seule pièce",
      isl([dev("a", room="Salon "), dev("b", room="Salon")]) == [("lan1", "Salon", "room", ["a", "b"])])
check("accents et casse ignorés pour l'ordre des pièces", labels([dev("a", room="fête"), dev("b", room="Écurie"), dev("c", room="Bureau")]) == ["Bureau", "Écurie", "fête"])
check("pièce faite d'espaces : sans pièce", isl([dev("a", room="   ")]) == [("lan1", "Autres", "family", ["a"])])
check("pièce « Autres » et famille « Autres » : deux îlots distincts",
      isl([dev("a", room="Autres"), dev("b")]) == [("lan1", "Autres", "room", ["a"]), ("lan2", "Autres", "family", ["b"])])
check("nom de pièce hostile rendu tel quel", labels([dev("a", room='a<b>&"c')]) == ['a<b>&"c'])
check("islets(None, None) : aucun îlot", flowmap.islets(None, None) == [])
junk = flowmap.islets(["x", 3, {"mac": 3}, {"mac": "a", "room": 5, "cat": 7, "last_seen": "hier"}], "x")
check("entrées abîmées : ignorées ou normalisées, sans exception", junk == [])
junk = flowmap.islets(["x", 3, {"mac": 3}, {"mac": "a", "room": 5, "cat": 7, "alive": True, "ms": "x", "conn": 9, "name": 4}], "x")
check("entrée abîmée présente : valeurs par défaut",
      junk == [{"id": "lan1", "label": "Autres", "group": "family",
                "devices": [{"id": "a", "ip": "", "name": "Appareil inconnu", "icon": "unknown", "cat": "Autres", "room": "", "alive": True,
                             "infra": None, "conn": "", "ms": None, "ap": ""}]}])
check("doublon d'identifiant : le premier gagne", isl([dev("a", name="un", room="X"), dev("a", name="deux", room="Y")]) == [("lan1", "X", "room", ["a"])])
check("alive : seul True compte", isl([dev("a", alive=1, last_seen=None)]) == [])
check("infra qui n'est pas un texte : ramené à None, appareil rangé normalement",
      isl([dev("a", room="Salon", infra=["nas"])]) == [("lan1", "Salon", "room", ["a"])]
      and flowmap.islets([dev("a", room="Salon", infra=["nas"])], NOW)[0]["devices"][0]["infra"] is None)

# --------------------------------------------------------------------------- carte des flux : appareils et flux par îlot
D3, D4 = "192.168.2.52", "192.168.2.53"


def maison(**plus):
    """Deux serveurs joignables, cinq appareils : Salon (télé, téléphone), Bureau (PC, prise éteinte), une enceinte sans pièce."""
    inp = {"t": NOW, "homelab": {"cpu": 1}, "nas": {"cpu": 1},
           "topology": {"nodes": {}, "edges": [up("homelab", 1000, 1000), up("nas", 1000, 1000)]},
           "devices": [dev("ex-tv", "Télé", "Salon", "Multimédia", D1, icon="tv", conn="wired", ms=1.5),
                       dev("ex-tel", "Téléphone", "Salon", "Mobiles", D2, icon="phone", conn="wifi"),
                       dev("ex-pc", "PC fixe", "Bureau", "Ordinateurs & serveurs", D3, icon="pc", infra="pc"),
                       dev("ex-prise", "Prise", "Bureau", "Maison connectée", alive=False, icon="plug"),
                       dev("ex-enceinte", "Enceinte", "", "Multimédia", D4, icon="speaker")]}
    inp.update(plus)
    return inp


DV = lambda fm: {d["id"]: d for d in fm["devices"]}   # noqa: E731
link_of = lambda host, proto, app, a, b, est: {"host": host, "proto": proto, "app": app, "ab": a, "ba": b, "rate": a + b, "est": est}  # noqa: E731

# forme
fm = flowmap.build(maison())
check("îlots : les 8 machines, sans « lan », puis Bureau, Salon, Multimédia",
      "lan" not in fm["nodes"] and len(fm["nodes"]) == 11
      and list(fm["nodes"]) == MACHINES8 + ["lan1", "lan2", "lan3"]
      and [fm["nodes"][k]["label"] for k in ("lan1", "lan2", "lan3")] == ["Bureau", "Salon", "Multimédia"])
check("îlots : les 10 pistes fixes, puis deux pistes par îlot",
      [t["id"] for t in fm["tracks"]][:10] == FIXED_TRACKS
      and [t["id"] for t in fm["tracks"]][10:] == ["homelab-lan1", "nas-lan1", "homelab-lan2", "nas-lan2", "homelab-lan3", "nas-lan3"])
n1 = fm["nodes"]["lan1"]
check("îlot Bureau : 1 présent sur 2, pièce, sans état ni débit",
      n1["present"] == 1 and n1["total"] == 2 and n1["group"] == "room" and n1["kind"] == "islet" and n1["up"] is None
      and n1["rate"] == 0 and n1["est"] is False)
check("îlot Multimédia : famille", fm["nodes"]["lan3"]["group"] == "family")
check("présents : somme des îlots", fm["present"] == 4 and isinstance(fm["present"], int))
check("appareils : dans l'ordre des îlots puis de leurs appareils",
      [d["id"] for d in fm["devices"]] == ["ex-pc", "ex-prise", "ex-tv", "ex-tel", "ex-enceinte"])
check("appareil : clés publiées, sans adresse",
      all(sorted(d) == sorted(["id", "name", "icon", "cat", "room", "islet", "present", "conn", "ap", "ms", "rate", "est", "links"]) for d in fm["devices"]))
check("appareil : ap vide par défaut", all(d["ap"] == "" for d in fm["devices"]))
tv = DV(fm)["ex-tv"]
check("appareil : fiche recopiée de l'inventaire",
      tv["name"] == "Télé" and tv["icon"] == "tv" and tv["cat"] == "Multimédia" and tv["room"] == "Salon" and tv["islet"] == "lan2"
      and tv["conn"] == "wired" and tv["ms"] == 1.5)

ap_in = maison()
ap_in["devices"][1]["ap"] = "Répéteur"
ap_in["devices"][0]["ap"] = "?"
ap_in["devices"][2]["ap"] = 12
ap_in["devices"][3]["ap"] = "x" * 33
ap_in["devices"][4]["ap"] = "y" * 32
ap_fm = DV(flowmap.build(ap_in))
check("appareil : ap recopié (nom du nœud, « ? »)", ap_fm["ex-tel"]["ap"] == "Répéteur" and ap_fm["ex-tv"]["ap"] == "?")
check("appareil : ap non chaîne ou de plus de 32 caractères devient vide, 32 caractères admis",
      ap_fm["ex-pc"]["ap"] == "" and ap_fm["ex-prise"]["ap"] == "" and ap_fm["ex-enceinte"]["ap"] == "y" * 32)

# sockets des serveurs
SOCK = {D1: peer({445: [100.0, 10.0]}), D2: peer({445: [50.0, 5.0]})}
fm = flowmap.build(maison(nas_peers=dict(SOCK)))
F, T = by_id(fm)
f = F.get("h:nas>lan2:smb")
check("sockets : flux NAS → Salon en SMB, somme des appareils, mesuré",
      f is not None and ab(f, 150, 15) and f["est"] is False and f["path"] == ["nas", "lan2"] and f["kind"] == "hote")
check("sockets : lien de la télé",
      DV(fm)["ex-tv"]["links"] == [link_of("nas", "smb", None, 100, 10, False)] and DV(fm)["ex-tv"]["rate"] == 110 and DV(fm)["ex-tv"]["est"] is False)
check("sockets : lien du téléphone", DV(fm)["ex-tel"]["links"] == [link_of("nas", "smb", None, 50, 5, False)])
check("sockets : piste nas-lan2 à 165", T["nas-lan2"]["rate"] == 165 and st(T["nas-lan2"]) == [("smb", 150, 15, False)])
check("sockets : îlot Salon à 165, mesuré", fm["nodes"]["lan2"]["rate"] == 165 and fm["nodes"]["lan2"]["est"] is False)
check("sockets : la piste d'îlot hérite de la charge du port du NAS", T["nas-lan2"]["load"] == fm["ports"]["nas"]["load"] == 1000 / 125_000_000)
check("sockets : l'îlot sans échange reste à zéro", T["nas-lan1"]["rate"] == 0 and T["homelab-lan2"]["rate"] == 0)
check("classement : flux vers un îlot", any(r["id"] == "h:nas>lan2:smb" and r["b"] == "lan2" for r in fm["rank"]))
flows_ref = fm["flows"]

# adresse du réseau local qu'aucun appareil ne porte
try:
    fx = flowmap.build(maison(nas_peers=dict(SOCK, **{"192.168.2.99": peer({445: [900.0, 0.0]})})))
    ok = fx["flows"] == flows_ref and not any(f["b"] in ("lan", "autre") for f in fx["flows"])
except Exception:   # noqa: BLE001 — le contrôle porte justement sur l'absence d'exception
    ok = False
check("adresse inconnue : mêmes flux, rien vers « lan » ni « autre »", ok)
check("adresse inconnue : son trafic reste non attribué au NAS", fx["unattributed"]["nas"] == 2000 - 165)

# application du NAS, un seul îlot
J = [cont("jellyfin", 300, 900, "172.18.0.5")]
fm = flowmap.build(maison(nas_containers=J, conntrack=[ct(3, D1, "172.18.0.5", 443, "172.18.0.5"), ct(1, D2, "172.18.0.5", 443, "172.18.0.5")]))
F, T = by_id(fm)
ja = [f for f in fm["flows"] if f["app"] == "jellyfin"]
check("application, un îlot : un seul flux vers le Salon, mesuré",
      len(ja) == 1 and ja[0]["id"] == "a:nas:jellyfin>lan2:https" and ja[0]["rate"] == 1200 and ja[0]["est"] is False and ab(ja[0], 900, 300))
check("application, un îlot : part de la télé estimée",
      DV(fm)["ex-tv"]["links"] == [link_of("nas", "https", "jellyfin", 675, 225, True)] and DV(fm)["ex-tv"]["est"] is True)
check("application, un îlot : part du téléphone estimée", DV(fm)["ex-tel"]["links"] == [link_of("nas", "https", "jellyfin", 225, 75, True)])
jp = {a["id"]: a for a in fm["apps"]}["nas:jellyfin"]
check("application, un îlot : son pair est l'îlot, mesuré", jp["peers"] == [peer_of("lan2", "https", 1200, False)] and jp["est"] is False)
check("application, un îlot : îlot mesuré", fm["nodes"]["lan2"]["rate"] == 1200 and fm["nodes"]["lan2"]["est"] is False)
check("classement : l'application pointe vers l'îlot", any(r["id"] == "nas:jellyfin" and r["b"] == "lan2" for r in fm["rank"]))

# arbitrage 4, applications : une adresse du réseau local qu'aucun appareil connu ne porte est « autre » (ni flux, ni lien
# d'appareil, ni îlot) ; le conteneur a alors deux couples (pair, protocole) : la part de l'îlot devient estimée
fm = flowmap.build(maison(nas_containers=J, conntrack=[ct(3, D1, "172.18.0.5", 443, "172.18.0.5"), ct(1, D2, "172.18.0.5", 443, "172.18.0.5"),
                                                       ct(1, "192.168.2.99", "172.18.0.5", 443, "172.18.0.5")]))
jp = {a["id"]: a for a in fm["apps"]}["nas:jellyfin"]
ja = [f for f in fm["flows"] if f["app"] == "jellyfin"]
check("application, adresse locale inconnue : pair « autre », part de l'îlot estimée (4 connexions sur 5)",
      jp["peers"] == [peer_of("lan2", "https", 960, True), peer_of("autre", "https", 240, True)] and jp["est"] is True)
check("application, adresse locale inconnue : un seul flux, vers le Salon, estimé ; rien vers « autre » ni « lan » ; îlot estimé",
      [f["id"] for f in ja] == ["a:nas:jellyfin>lan2:https"] and ja[0]["est"] is True and ab(ja[0], 720, 240)
      and fm["nodes"]["lan2"]["rate"] == 960 and fm["nodes"]["lan2"]["est"] is True)
check("application, adresse locale inconnue : aucun lien d'appareil pour elle ; télé et téléphone au prorata des cinq connexions",
      DV(fm)["ex-tv"]["links"] == [link_of("nas", "https", "jellyfin", 540, 180, True)]
      and DV(fm)["ex-tel"]["links"] == [link_of("nas", "https", "jellyfin", 180, 60, True)] and sum(len(d["links"]) for d in fm["devices"]) == 2)

# application du NAS, un îlot et Internet
fm = flowmap.build(maison(nas_containers=J, conntrack=[ct(3, D1, "172.18.0.5", 443, "172.18.0.5"), ct(1, PUB1, "172.18.0.5", 443, "172.18.0.5")]))
F, T = by_id(fm)
check("application, îlot et Internet : deux flux estimés",
      F["a:nas:jellyfin>lan2:https"]["est"] is True and F["a:nas:jellyfin>internet:https"]["est"] is True
      and ab(F["a:nas:jellyfin>lan2:https"], 675, 225))
check("application, îlot et Internet : îlot estimé", fm["nodes"]["lan2"]["est"] is True)
check("application, îlot et Internet : lien de la télé estimé", DV(fm)["ex-tv"]["links"] == [link_of("nas", "https", "jellyfin", 675, 225, True)])

# application et sockets mêlés : liens d'un appareil triés par débit décroissant
fm = flowmap.build(maison(nas_peers={D1: peer({445: [100.0, 10.0]})}, nas_containers=J,
                          conntrack=[ct(3, D1, "172.18.0.5", 443, "172.18.0.5"), ct(1, PUB1, "172.18.0.5", 443, "172.18.0.5")]))
tv = DV(fm)["ex-tv"]
check("appareil : liens par débit décroissant, total, estimé dès qu'un lien l'est",
      [(l["proto"], l["app"]) for l in tv["links"]] == [("https", "jellyfin"), ("smb", None)] and tv["rate"] == 1010 and tv["est"] is True)
check("îlot : somme des flux qui y aboutissent, estimé", fm["nodes"]["lan2"]["rate"] == 1010 and fm["nodes"]["lan2"]["est"] is True)

# Tailscale du PC
fm = flowmap.build(maison(topology={"nodes": {}, "edges": [up("homelab", 1000, 1000), up("nas", 1000, 1000), ts("pc", 40, 60)]}))
F, _ = by_id(fm)
check("Tailscale du PC : flux homelab → Bureau",
      "l:homelab>lan1:tailscale" in F and F["l:homelab>lan1:tailscale"]["rate"] == 100 and ab(F["l:homelab>lan1:tailscale"], 40, 60))
check("Tailscale du PC : lien du PC", DV(fm)["ex-pc"]["links"] == [link_of("homelab", "tailscale", None, 40, 60, False)])
x = maison(topology={"nodes": {}, "edges": [up("homelab", 1000, 1000), up("nas", 1000, 1000), ts("pc", 40, 60)]})
x["devices"] = [d for d in x["devices"] if d["mac"] != "ex-pc"]
fx = flowmap.build(x)
check("Tailscale du PC sans appareil PC : rien vers un îlot",
      not any(f["proto"] == "tailscale" and f["b"].startswith("lan") for f in fx["flows"]))

# présence
x = maison(nas_peers={"192.168.2.54": peer({445: [7.0, 3.0]})})
x["devices"][3]["ip"] = "192.168.2.54"
fm = flowmap.build(x)
check("présence : un appareil vu en train d'échanger est présent", DV(fm)["ex-prise"]["present"] is True and fm["nodes"]["lan1"]["present"] == 2)
en = DV(fm)["ex-enceinte"]
check("présence : présent sans échange, débit nul, aucun lien", en["rate"] == 0 and en["links"] == [] and en["present"] is True and en["est"] is False)
check("présence : absent sans échange", DV(flowmap.build(maison()))["ex-prise"]["present"] is False)

# même adresse
x = maison(nas_peers={D1: peer({445: [100.0, 10.0]})})
x["devices"].append(dev("ex-aa", "Ancienne télé", "Salon", ip=D1, alive=False))
fm = flowmap.build(x)
check("même adresse : les liens vont à l'appareil présent",
      DV(fm)["ex-tv"]["rate"] == 110 and DV(fm)["ex-aa"]["links"] == [] and DV(fm)["ex-aa"]["present"] is False)
x = maison(nas_peers={D1: peer({445: [100.0, 10.0]})})
x["devices"][0]["mac"] = "ex-zz"
x["devices"].append(dev("ex-aa", "Autre télé", "Salon", ip=D1))
fm = flowmap.build(x)
check("même adresse, tous deux présents : le plus petit identifiant", DV(fm)["ex-aa"]["rate"] == 110 and DV(fm)["ex-zz"]["rate"] == 0)

# NAS injoignable
fm = flowmap.build(maison(nas={"down": True}, nas_peers=dict(SOCK), nas_containers=J,
                          conntrack=[ct(3, D1, "172.18.0.5", 443, "172.18.0.5")]))
check("NAS injoignable : aucun flux partant du NAS, appareils toujours listés",
      not any(f["a"] == "nas" for f in fm["flows"]) and len(fm["devices"]) == 5 and all(d["links"] == [] for d in fm["devices"]))
# Ce que la carte publie quand le NAS est injoignable, et sur quoi le navigateur s'appuie pour écrire « à confirmer » (jamais
# « rien vers les serveurs ») sous un appareil présent sans débit : le nœud du NAS à up = False, le homelab à up = True ; des
# îlots sans état propre (up = None), présents comptés d'après l'inventaire ; des appareils sans aucun lien avec le NAS, et
# seulement ce que le homelab mesure lui-même (îlot et appareil mesurés, débit du seul homelab).
fm = flowmap.build(maison(nas={"down": True}, nas_peers=dict(SOCK), homelab_peers={D2: peer({443: [40.0, 20.0]})}, nas_containers=J,
                          conntrack=[ct(3, D1, "172.18.0.5", 443, "172.18.0.5")]))
NI = {k: (n["up"], n["present"], n["total"], n["rate"], n["est"]) for k, n in fm["nodes"].items() if n["kind"] == "islet"}
check("NAS injoignable : nœuds publiés (NAS up = False, homelab up = True) ; îlots sans état propre, présents d'après l'inventaire, débit du homelab",
      fm["nodes"]["nas"]["up"] is False and fm["nodes"]["homelab"]["up"] is True and fm["nodes"]["nas"]["rate"] is None
      and NI == {"lan1": (None, 1, 2, 0, False), "lan2": (None, 2, 2, 60, False), "lan3": (None, 1, 1, 0, False)})
check("NAS injoignable : appareils présents, aucun lien avec le NAS ; le téléphone garde son échange mesuré avec le homelab, la télé et l'enceinte n'ont rien",
      not any(lk["host"] == "nas" for d in fm["devices"] for lk in d["links"])
      and DV(fm)["ex-tel"]["links"] == [link_of("homelab", "https", None, 40, 20, False)] and DV(fm)["ex-tel"]["present"] is True
      and all(DV(fm)[k]["present"] is True and DV(fm)[k]["rate"] == 0 and DV(fm)[k]["links"] == [] for k in ("ex-tv", "ex-enceinte"))
      and DV(fm)["ex-prise"]["present"] is False)

# aucune adresse dans la carte
fm = flowmap.build(maison(nas_peers=dict(SOCK, **{"192.168.2.99": peer({445: [900.0, 0.0]})}), nas_containers=J,
                          conntrack=[ct(3, D1, "172.18.0.5", 443, "172.18.0.5"), ct(1, PUB1, "172.18.0.5", 443, "172.18.0.5")],
                          topology={"nodes": {}, "edges": [up("homelab", 1000, 1000), up("nas", 1000, 1000), ts("pc", 40, 60)]}))
txt = json.dumps(fm)
check("aucune adresse IP ni MAC dans la carte des appareils",
      not re.search(r"\d+\.\d+\.\d+\.\d+", txt) and not re.search(r"([0-9a-f]{2}:){5}", txt))

# robustesse
for name, inp in (("devices n'est pas une liste", {"devices": "x"}),
                  ("devices abîmés", {"devices": [None, 3, {"mac": "a", "ip": 7}], "nas_peers": {D1: "x"}}),
                  ("devices abîmés, NAS joignable", {"nas": {"cpu": 1}, "devices": [None, {"mac": "a", "ip": 7, "room": "X"}, {"mac": 5}],
                                                     "nas_peers": {D1: "x", 7: None}, "conntrack": [ct(1, D1, "172.18.0.5", 443, "172.18.0.5")],
                                                     "nas_containers": J})):
    try:
        e = flowmap.build(inp)
        ok = (list(e["nodes"])[:8] == MACHINES8 and all(not k.startswith("lan") or k[3:].isdigit() for k in e["nodes"])
              and isinstance(e["devices"], list) and isinstance(e["present"], int))
    except Exception:   # noqa: BLE001 — le contrôle porte justement sur l'absence d'exception
        ok = False
    check(f"robustesse ({name}) : pas d'exception, 8 machines, liste d'appareils", ok)
e = flowmap.build({"devices": "x"})
check("devices n'est pas une liste : aucun îlot, 10 pistes, aucun présent",
      len(e["nodes"]) == 8 and len(e["tracks"]) == 10 and e["devices"] == [] and e["present"] == 0)

# un seul chemin : sans la clé devices, comme une liste vide (les échanges avec le réseau local restent non attribués)
sans = {k: v for k, v in base().items() if k != "devices"}
e = flowmap.build(sans)
check("sans la clé devices : comme une liste vide (8 machines, ni îlot ni nœud lan, ni appareil ni présent, rien vers le réseau local)",
      e == flowmap.build(dict(sans, devices=[])) and list(e["nodes"]) == MACHINES8 and e["devices"] == [] and e["present"] == 0
      and not any(f["b"].startswith("lan") for f in e["flows"]))

# enregistrement par appareil, rien par îlot
fm = flowmap.build(maison(nas_peers=dict(SOCK, **{D3: peer({445: [7.0, 3.0]})}), nas_containers=J,
                          conntrack=[ct(3, D1, "172.18.0.5", 443, "172.18.0.5"), ct(1, PUB1, "172.18.0.5", 443, "172.18.0.5")]))
s = vm.flowmap_series(fm)
_, T = by_id(fm)
etiq = [v for _, _, lb in s for v in lb.values()]
check("séries d'appareils : aucune étiquette ne porte un îlot ni un nom de pièce",
      not any(isinstance(v, str) and (re.search(r"(^|-)lan[1-6]$", v) or v in ("Salon", "Bureau")) for v in etiq))
check("séries d'appareils : le pair d'îlot s'écrit « lan »",
      any(m == "fm_app_peer_bytes" and lb["peer"] == "lan" for m, _, lb in s))
tot_nas = sum(st_[1] + st_[2] for k, t in T.items() if re.match(r"nas-lan\d$", k) for st_ in st(t))
check("séries d'appareils : brins « nas-lan » = somme des pistes nas-lanN",
      tot_nas > 0 and sum(v for m, v, lb in s if m == "fm_strand_bytes" and lb["track"] == "nas-lan") == tot_nas)
check("séries d'appareils : somme des fm_dev_bytes = somme des débits d'appareils",
      sum(v for m, v, _ in s if m == "fm_dev_bytes") == sum(dv["rate"] for dv in fm["devices"]))
fm1 = flowmap.build(maison(nas_peers={D1: peer({445: [100.0, 10.0]})}))
s1 = vm.flowmap_series(fm1)
check("séries d'appareils : la télé avec le NAS en SMB, dans les deux sens, mesurée",
      ("fm_dev_bytes", 100, {"dev": "ex-tv", "host": "nas", "proto": "smb", "dir": "ab", "est": "0"}) in s1
      and ("fm_dev_bytes", 10, {"dev": "ex-tv", "host": "nas", "proto": "smb", "dir": "ba", "est": "0"}) in s1)
pr = {lb["dev"]: v for m, v, lb in s1 if m == "fm_dev_present"}
check("séries d'appareils : un fm_dev_present par appareil, 0 ou 1, la prise éteinte à 0",
      len(pr) == len(fm1["devices"]) == 5 and set(pr.values()) <= {0, 1} and pr["ex-prise"] == 0 and pr["ex-tv"] == 1)
check("séries d'appareils : jamais de fm_dev_bytes à zéro", all(v > 0 for m, v, _ in s if m == "fm_dev_bytes"))
check("séries d'appareils : les liens d'une même clé sont additionnés, estimé si l'un l'est",
      vm.flowmap_series({"devices": [{"id": "ex-a", "present": True, "links": [
          {"host": "nas", "proto": "smb", "ab": 1, "ba": 0, "est": False}, {"host": "nas", "proto": "smb", "ab": 2, "ba": 4, "est": True}]}]})
      == [("fm_dev_present", 1, {"dev": "ex-a"}),
          ("fm_dev_bytes", 3, {"dev": "ex-a", "host": "nas", "proto": "smb", "dir": "ab", "est": "1"}),
          ("fm_dev_bytes", 4, {"dev": "ex-a", "host": "nas", "proto": "smb", "dir": "ba", "est": "1"})])
sb, ids_dev = vm.flowmap_series(flowmap.build(base())), {d["id"] for d in flowmap.build(base())["devices"]}
check("séries : seules les séries fm_dev_* portent l'étiquette dev ; aucune autre étiquette ne porte un identifiant d'appareil",
      len(ids_dev) == 2 and any(m.startswith("fm_dev_") for m, _, _ in sb) and all(("dev" in lb) == m.startswith("fm_dev_") for m, _, lb in sb)
      and not any(v in ids_dev for m, _, lb in sb if not m.startswith("fm_dev_") for v in lb.values()))
# ces séries entrent dans l'historique et ne se réécrivent pas : leur découpage est fixé ici, sur des cartes écrites à la main
carte = {"tracks": [
    {"id": "nas-lan1", "a": "nas", "b": "lan1", "strands": [{"proto": "smb", "ab": 100, "ba": 10, "est": False}, {"proto": "media", "ab": 50, "ba": 0, "est": True}]},
    {"id": "nas-lan2", "a": "nas", "b": "lan2", "strands": [{"proto": "smb", "ab": 200, "ba": 20, "est": True}]},
    {"id": "homelab-lan2", "a": "homelab", "b": "lan2", "strands": [{"proto": "https", "ab": 7, "ba": 3, "est": False}]},
    {"id": "box-nas", "a": "box", "b": "nas", "strands": [{"proto": "smb", "ab": 1, "ba": 2, "est": False}]}]}
check("séries : pistes d'îlot additionnées sous « <machine>-lan » par protocole et par sens, estimées dès qu'un brin l'est ; aucune piste lanN sous son nom",
      sorted((v, lb["track"], lb["proto"], lb["dir"], lb["est"]) for m, v, lb in vm.flowmap_series(carte) if m == "fm_strand_bytes")
      == sorted([(300, "nas-lan", "smb", "ab", "1"), (30, "nas-lan", "smb", "ba", "1"), (50, "nas-lan", "media", "ab", "1"),
                 (7, "homelab-lan", "https", "ab", "0"), (3, "homelab-lan", "https", "ba", "0"),
                 (1, "box-nas", "smb", "ab", "0"), (2, "box-nas", "smb", "ba", "0")]))
carte = {"devices": [{"id": "ex-a", "present": True, "links": [
    {"host": "nas", "proto": "smb", "app": None, "ab": 100, "ba": 10, "est": False},
    {"host": "nas", "proto": "https", "app": "jellyfin", "ab": 30, "ba": 0, "est": True},
    {"host": "homelab", "proto": "https", "app": None, "ab": 5, "ba": 7, "est": False}]}]}
check("séries : fm_dev_bytes réparti par serveur, protocole et sens, « est » propre à chaque clé, aucun zéro écrit",
      sorted((m, v, lb.get("host"), lb.get("proto"), lb.get("dir"), lb.get("est")) for m, v, lb in vm.flowmap_series(carte))
      == sorted([("fm_dev_present", 1, None, None, None, None),
                 ("fm_dev_bytes", 100, "nas", "smb", "ab", "0"), ("fm_dev_bytes", 10, "nas", "smb", "ba", "0"),
                 ("fm_dev_bytes", 30, "nas", "https", "ab", "1"),
                 ("fm_dev_bytes", 5, "homelab", "https", "ab", "0"), ("fm_dev_bytes", 7, "homelab", "https", "ba", "0")]))
for nom, carte in (("devices n'est pas une liste", {"devices": "x", "tracks": [{"b": "lan1", "strands": "y"}]}),
                   ("appareils abîmés", {"devices": [None, 3, {"links": "z"}, {"id": 5, "links": []}, {"id": "ex-b", "links": [None, 4, {"ab": "x"}]}]}),
                   ("proto en liste, piste d'îlot", {"tracks": [{"a": "nas", "b": "lan1", "strands": [{"proto": ["x"], "ab": 1}]}]}),
                   ("proto en dictionnaire, pair d'îlot", {"apps": [{"state": "on", "peers": [{"node": "lan1", "rate": 1, "proto": {}}]}]}),
                   ("host en liste, lien d'appareil", {"devices": [{"id": "a", "links": [{"host": [1], "ab": 1}]}]}),
                   ("host en dictionnaire, lien d'appareil", {"devices": [{"id": "a", "links": [{"host": {"x": 1}, "proto": ["p"], "ba": 2}]}]}),
                   ("apps abîmées", {"apps": [{"state": "on", "peers": [{"node": "lan2", "rate": 5}, None, {"node": 7, "rate": 1}]}]})):
    try:
        ok = isinstance(vm.flowmap_series(carte), list)
    except Exception:   # noqa: BLE001 — le contrôle porte justement sur l'absence d'exception
        ok = False
    check(f"séries d'appareils : carte abîmée sans exception ({nom})", ok)

# classement : destinataire hors serveurs injoignables
SY = [cont("sync", 100, 900, "172.18.0.5")]
fm = flowmap.build(maison(clawhost={"up": False}, nas_containers=SY,
                          conntrack=[ct(3, "172.18.0.5", C, 22000, C), ct(1, "172.18.0.5", PUB1, 443, PUB1)]))
r = {r["id"]: r for r in fm["rank"]}.get("nas:sync")
check("classement : pair principal injoignable, la ligne pointe vers le pair joignable le plus fort",
      r is not None and r["b"] == "internet" and r["proto"] == "https" and r["rate"] == 1000)
fm = flowmap.build(maison(clawhost={"up": False}, nas_containers=SY, conntrack=[ct(3, "172.18.0.5", C, 22000, C)]))
r = {r["id"]: r for r in fm["rank"]}.get("nas:sync")
check("classement : seul pair injoignable, la ligne reste sans destinataire", r is not None and r["b"] is None and r["proto"] is None)

# --------------------------------------------------------------------------- jeux d'exemple : une maison inventée, en îlots
MM, MC, MOB, ORDI = "Multimédia", "Maison connectée", "Mobiles", "Ordinateurs & serveurs"
D5, D6 = "192.168.2.54", "192.168.2.55"


def maison_calme():
    """base() et 29 appareils inventés, en six îlots : quatre pièces (Bureau, Chambre, Salle de cinéma, Salon) et deux familles
    d'appareils sans pièce (Maison connectée, Mobiles). Le Salon compte 11 appareils ; la Chambre est entièrement hors ligne.
    Les adresses ne servent qu'en entrée (attribuer un échange à un appareil) : la carte n'en contient aucune."""
    x = base()
    x["devices"] = [
        # Bureau : le PC fixe (Tailscale avec le homelab, partage du NAS) et ses voisins
        dev("ex-bureau-borne", "Borne Wi-Fi", "Bureau", "Réseau", icon="wifi", conn="wired", ms=0.5),
        dev("ex-bureau-imprimante", "Imprimante", "Bureau", "Autres", icon="printer", conn="wifi", ms=6.0),
        dev("ex-bureau-pc", "PC fixe", "Bureau", ORDI, D3, icon="pc", infra="pc", conn="wired", ms=0.4),
        dev("ex-bureau-portable", "Portable du bureau", "Bureau", ORDI, icon="laptop", conn="wifi", ms=3.1),
        # Chambre : tout est éteint
        dev("ex-chambre-liseuse", "Liseuse", "Chambre", MOB, alive=False, icon="tablet", conn="wifi"),
        dev("ex-chambre-reveil", "Réveil connecté", "Chambre", MM, alive=False, icon="speaker", conn="wifi"),
        dev("ex-chambre-tele", "Télé de la chambre", "Chambre", MM, alive=False, icon="tv", conn="wifi"),
        # Salle de cinéma : le lecteur regarde un film de jellyfin
        dev("ex-cine-ampli", "Ampli", "Salle de cinéma", MM, icon="speaker", conn="wired", ms=0.6),
        dev("ex-cine-console", "Console de jeux", "Salle de cinéma", MM, icon="gamepad", conn="wired", ms=0.7),
        dev("ex-cine-lecteur", "Lecteur multimédia", "Salle de cinéma", MM, D5, conn="wired", ms=0.5),
        dev("ex-cine-projecteur", "Vidéoprojecteur", "Salle de cinéma", MM, icon="tv", conn="wifi", ms=4.4),
        # Salon : 11 appareils dont 3 prises et 2 ampoules ; la console est éteinte ; la télé (jellyfin, immich) et le portable
        # (partage du NAS) échangent avec le NAS
        dev("ex-salon-ampoule-1", "Ampoule d'angle", "Salon", MC, icon="bulb", conn="wifi", ms=9.0, ap="Box"),
        dev("ex-salon-ampoule-2", "Ampoule du plafond", "Salon", MC, icon="bulb", conn="wifi", ms=11.0, ap="Box"),
        dev("ex-salon-console", "Console", "Salon", MM, alive=False, icon="gamepad", conn="wired"),
        dev("ex-salon-enceinte", "Enceinte", "Salon", MM, icon="speaker", conn="wifi", ms=5.2, ap="Box"),
        dev("ex-salon-tele", "Grande télé", "Salon", MM, D1, icon="tv", conn="wired", ms=0.6),
        dev("ex-salon-portable", "Ordinateur portable", "Salon", ORDI, D2, icon="laptop", conn="wifi", ms=3.4, ap="Répéteur"),
        dev("ex-salon-prise-1", "Prise de la lampe", "Salon", MC, icon="plug", conn="wifi", ms=8.0, ap="Répéteur"),
        dev("ex-salon-prise-2", "Prise de la télé", "Salon", MC, icon="plug", conn="wifi", ms=7.5, ap="Répéteur"),
        dev("ex-salon-prise-3", "Prise du sapin", "Salon", MC, icon="plug", conn="wifi", ms=12.0, ap="Répéteur"),
        dev("ex-salon-tablette", "Tablette", "Salon", MOB, icon="tablet", conn="wifi", ms=4.8, ap="?"),
        dev("ex-salon-thermostat", "Thermostat", "Salon", MC, icon="thermo", conn="wifi", ms=10.0, ap="Répéteur"),
        # sans pièce, famille « Maison connectée » : la prise du garage est éteinte, mais vue il y a moins de 24 h
        dev("ex-camera", "Caméra du jardin", "", MC, icon="camera", conn="wifi", ms=15.0),
        dev("ex-pont", "Pont domotique", "", MC, icon="home", conn="wired", ms=0.8),
        dev("ex-prise-garage", "Prise du garage", "", MC, alive=False, icon="plug", conn="wifi", last_seen=400.0),
        dev("ex-serrure", "Serrure de l'entrée", "", MC, icon="lock", conn="wifi", ms=20.0),
        # sans pièce, famille « Mobiles » : un téléphone consulte un service du homelab
        dev("ex-montre", "Montre", "", MOB, icon="watch", conn="wifi", ms=18.0),
        dev("ex-tel-1", "Téléphone d'Alex", "", MOB, D6, icon="phone", conn="wifi", ms=6.5),
        dev("ex-tel-2", "Téléphone de Camille", "", MOB, icon="phone", conn="wifi", ms=7.0)]
    x["topology"]["edges"].append(ts("pc", 60_000, 20_000))
    x["nas_peers"][D3] = peer({445: [900_000, 30_000]})
    x["homelab_peers"][D6] = peer({443: [50_000, 4_000]})
    x["conntrack"].append(ct(2, D5, N, 8096, "172.18.0.2"))
    return x


def maison_sature():
    """sature() et 9 appareils inventés, en trois îlots : deux pièces (dont une au nom hostile, comme un appareil) et cinq
    familles d'appareils sans pièce, qui ne tiennent pas dans les emplacements restants : une seule dalle « Sans pièce »."""
    x = sature()
    x["devices"] = [
        dev("ex-h-tele", "<i>x</i>", 'a<b>&"c', MM, D1, icon="tv", conn="wired", ms=0.8),
        dev("ex-h-enceinte", "Enceinte", 'a<b>&"c', MM, alive=False, icon="speaker", conn="wifi"),
        dev("ex-s-portable", "Ordinateur portable", "Salon", ORDI, D2, icon="laptop", conn="wifi", ms=14.0),
        dev("ex-s-ampoule", "Ampoule", "Salon", MC, icon="bulb", conn="wifi", ms=9.0),
        dev("ex-sp-borne", "Borne Wi-Fi", "", "Réseau", icon="wifi", conn="wired", ms=0.5),
        dev("ex-sp-console", "Console", "", MM, icon="gamepad", conn="wired", ms=0.7),
        dev("ex-sp-prise", "Prise", "", MC, icon="plug", conn="wifi", ms=8.0),
        dev("ex-sp-tel", "Téléphone", "", MOB, icon="phone", conn="wifi", ms=6.5),
        dev("ex-sp-serveur", "Mini-serveur", "", ORDI, alive=False, icon="server", conn="wired", last_seen=900.0)]
    return x


IP_RE, MAC_RE = r"\d+\.\d+\.\d+\.\d+", r"([0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}"
fmc = flowmap.build(maison_calme())
ILO = {k: n for k, n in fmc["nodes"].items() if n["kind"] == "islet"}
check("jeu « calme » : six îlots, quatre pièces puis deux familles",
      len(flowmap.islets(maison_calme()["devices"], maison_calme()["t"])) == 6
      and [(k, n["label"], n["group"]) for k, n in ILO.items()] ==
      [("lan1", "Bureau", "room"), ("lan2", "Chambre", "room"), ("lan3", "Salle de cinéma", "room"), ("lan4", "Salon", "room"),
       ("lan5", "Maison connectée", "family"), ("lan6", "Mobiles", "family")])
check("jeu « calme » : 8 machines, 6 îlots, 22 pistes", len(fmc["nodes"]) == 14 and len(fmc["tracks"]) == 22)
check("jeu « calme » : aucun libellé en double (la machine « Mobiles (Tailscale) » n'est pas la famille « Mobiles »)",
      len({n["label"] for n in fmc["nodes"].values()}) == 14 and fmc["nodes"]["mobile"]["label"] == "Mobiles (Tailscale)"
      and ILO["lan6"]["label"] == "Mobiles")
salon = [d for d in fmc["devices"] if d["islet"] == "lan4"]
check("jeu « calme » : le Salon compte 11 appareils dont 3 prises et 2 ampoules, un seul hors ligne",
      len(salon) == 11 and sum(d["icon"] == "plug" for d in salon) == 3 and sum(d["icon"] == "bulb" for d in salon) == 2
      and [d["id"] for d in salon if not d["present"]] == ["ex-salon-console"] and ILO["lan4"]["present"] == 10 and ILO["lan4"]["total"] == 11)
check("jeu « calme » : deux appareils du Salon échangent avec le NAS, l'un vu par ses sockets, l'autre par conntrack",
      DV(fmc)["ex-salon-portable"]["links"] == [link_of("nas", "smb", None, 30_000_000, 100_000, False)]
      and [(k["host"], k["app"], k["est"]) for k in DV(fmc)["ex-salon-tele"]["links"]] ==
      [("nas", "jellyfin", True), ("nas", "immich", True), ("homelab", None, False)])
check("jeu « calme » : la Chambre est entièrement hors ligne",
      ILO["lan2"]["present"] == 0 and ILO["lan2"]["total"] == 3 and ILO["lan2"]["rate"] == 0
      and not any(d["present"] for d in fmc["devices"] if d["islet"] == "lan2"))
check("jeu « calme » : le PC fixe est dans le Bureau, avec son lien Tailscale",
      DV(fmc)["ex-bureau-pc"]["islet"] == "lan1" and link_of("homelab", "tailscale", None, 60_000, 20_000, False) in DV(fmc)["ex-bureau-pc"]["links"])
check("jeu « calme » : îlot mesuré sans « ≈ » (Bureau), îlot estimé (Salon), îlot sans échange (Maison connectée)",
      ILO["lan1"]["rate"] == 1_010_000 and ILO["lan1"]["est"] is False and ILO["lan4"]["est"] is True and ILO["lan4"]["rate"] > 30_000_000
      and ILO["lan5"]["rate"] == 0 and ILO["lan5"]["present"] == 3 and ILO["lan5"]["total"] == 4)
check("jeu « calme » : appareils présents = somme des îlots", fmc["present"] == 24 and len(fmc["devices"]) == 29)
fms = flowmap.build(maison_sature())
ILS = {k: n for k, n in fms["nodes"].items() if n["kind"] == "islet"}
check("jeu « sature » : trois îlots, « Sans pièce » en dernier",
      len(flowmap.islets(maison_sature()["devices"], maison_sature()["t"])) == 3
      and [(k, n["label"], n["group"]) for k, n in ILS.items()] == [("lan1", 'a<b>&"c', "room"), ("lan2", "Salon", "room"), ("lan3", "Sans pièce", "none")])
check("jeu « sature » : cinq familles sans pièce, toutes dans « Sans pièce »",
      sorted({d["cat"] for d in fms["devices"] if d["islet"] == "lan3"}) == sorted(["Réseau", MM, MC, MOB, ORDI])
      and ILS["lan3"]["present"] == 4 and ILS["lan3"]["total"] == 5)
check("jeu « sature » : un appareil au nom hostile, dans la pièce au nom hostile",
      DV(fms)["ex-h-tele"]["name"] == "<i>x</i>" and DV(fms)["ex-h-tele"]["room"] == 'a<b>&"c' and DV(fms)["ex-h-tele"]["islet"] == "lan1")
check("jeu « sature » : port du NAS et fibre saturés, clawhost injoignable, comme sature()",
      fms["ports"]["nas"]["state"] == "sat" and fms["ports"]["fibre"]["state"] == "sat" and fms["nodes"]["clawhost"]["up"] is False)
for nom, carte in (("calme", fmc), ("sature", fms)):
    txt = json.dumps(carte)
    check(f"jeu « {nom} » : ni adresse IP ni adresse MAC dans la carte", not re.search(IP_RE, txt) and not re.search(MAC_RE, txt))
    check(f"jeu « {nom} » : identifiants d'appareil inventés (ex-…)", all(d["id"].startswith("ex-") for d in carte["devices"]))

# jeux d'exemple figés (générés par le code, jamais écrits à la main)
DEMO_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "demo")


def demo_text(name, situation):
    fm = flowmap.build(situation)
    fm["t"] = 0
    fm["demo"] = name
    return json.dumps(fm, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


DEMOS = {"calme": maison_calme, "sature": maison_sature}
if "--demo" in sys.argv:
    os.makedirs(DEMO_DIR, exist_ok=True)
    for name, fn in DEMOS.items():
        with open(os.path.join(DEMO_DIR, f"flowmap-{name}.json"), "w", encoding="utf-8") as f:
            f.write(demo_text(name, fn()))
    print("jeux d'exemple écrits dans static/demo")
for name, fn in DEMOS.items():
    path = os.path.join(DEMO_DIR, f"flowmap-{name}.json")
    try:
        with open(path, encoding="utf-8") as f:
            have = f.read()
    except OSError:
        have = None
    check(f"jeu d'exemple « {name} » présent", have is not None)
    check(f"jeu d'exemple « {name} » à jour (sinon : jeu d'exemple périmé : relancer avec --demo)", have == demo_text(name, fn()))
    check(f"jeu d'exemple « {name} » sans adresse IP ni adresse MAC", not re.search(IP_RE, have) and not re.search(MAC_RE, have))

print(f"{NB[0]} tests passés.")
