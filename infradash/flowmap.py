"""Carte des flux : nœuds, ports, flux mesurés et pistes, calculés à partir des relevés réseau déjà collectés.

@author : Jeff Pomponne

Module PUR : `build(inp)` ne lit ni `STATE`, ni l'horloge, ni le réseau, et ne lève jamais d'exception, quelle que soit
l'entrée (toute lecture passe par les petites fonctions tolérantes `_num`, `_dict`, `_list`). Règles : spec du
2026-12-11 (flux live), § 6.1.

- Nœuds : les machines dessinées (Internet, routeur, trois serveurs, Home Assistant, VPS, mobiles, réseau local).
  Aucune adresse IP dans la carte.
- Ports : l'interface de chaque serveur (arêtes `box → serveur` de la topologie) contre sa capacité ; la fibre contre
  le dernier test de débit.
- Flux : sockets des serveurs (mesurés, octets par port) et liens repris de la topologie (Home Assistant, Tailscale).
- Pistes : les 12 conversations dessinées ; chacune additionne, par protocole (« brins »), les flux qui l'empruntent,
  et hérite de la charge de ses bouts.
"""
import ipaddress
import math

from .config import HOSTS, KNOWN_IPS, LAN_PREFIX, LOAD_BUSY, LOAD_SAT, PORT_CAPACITY, PORT_PROTO
from .util import is_private, is_tailscale

SERVERS = ("homelab", "nas", "clawhost")
NODES = ("internet", "box", "homelab", "nas", "clawhost", "ha", "vps", "mobile", "lan")
TRACKS = (("internet", "box"), ("box", "homelab"), ("box", "nas"), ("box", "clawhost"), ("homelab", "nas"),
          ("homelab", "clawhost"), ("nas", "clawhost"), ("nas", "ha"), ("homelab", "vps"), ("homelab", "mobile"),
          ("homelab", "lan"), ("nas", "lan"))

LABELS = {"internet": "Internet", "box": "Routeur", "homelab": "Homelab", "nas": "NAS Unraid", "clawhost": "clawhost",
          "ha": "Home Assistant", "vps": "VPS", "mobile": "Mobiles", "lan": "Appareils du réseau local"}
KINDS = {"internet": "net", "box": "net", "homelab": "server", "nas": "server", "clawhost": "server", "ha": "vm",
         "vps": "remote", "mobile": "remote", "lan": "islet"}
TUNNEL = ("vps", "mobile")          # joints par Tailscale : leurs pistes n'ont pas de capacité propre
PINGED = ("box", "nas", "clawhost", "internet")
_SEGMENTS = set(TRACKS) | {(b, a) for a, b in TRACKS}


# --------------------------------------------------------------------------- lectures tolérantes
def _num(x):
    """Nombre fini et positif, ou 0."""
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        return 0
    return max(0, x)


def _numornone(x):
    """Nombre fini, ou None."""
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        return None
    return x


def _dict(x):
    return x if isinstance(x, dict) else {}


def _list(x):
    return x if isinstance(x, list) else []


def _proto(port):
    """Protocole d'un port (clé entière, ou chaîne après un passage par JSON) ; « tcp » s'il est inconnu."""
    try:
        return PORT_PROTO.get(int(port), "tcp")
    except (TypeError, ValueError):
        return "tcp"


def _port_key(port):
    try:
        return int(port)
    except (TypeError, ValueError):
        return str(port)


# --------------------------------------------------------------------------- règles élémentaires
def load_state(load):
    """« ok » (fluide), « busy » (chargé, strictement au-delà de 60 %), « sat » (saturé, au-delà de 85 %), None sans charge."""
    load = _numornone(load)
    if load is None:
        return None
    if load > LOAD_SAT:
        return "sat"
    if load > LOAD_BUSY:
        return "busy"
    return "ok"


def node_of(ip, host):
    """Nœud de la carte où se trouve l'adresse `ip`, vue depuis la machine `host`."""
    if not isinstance(ip, str) or not ip:
        return "autre"
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return "autre"
    if is_tailscale(ip):
        return "autre"
    if ip == _dict(HOSTS.get(host)).get("ip"):
        return "voisins"
    for name in SERVERS:
        if ip == HOSTS[name]["ip"]:
            return name
    known = KNOWN_IPS.get(ip, ("",))[0]
    if known in ("box", "ha"):
        return known
    if ip.startswith(LAN_PREFIX):
        return "lan"
    if is_private(ip) or addr.is_loopback or addr.is_link_local or addr.is_unspecified or addr.is_multicast:
        return "voisins"
    return "internet"


def _pbytes(peer):
    """{port: [sortant, entrant]} d'un pair ; un pair sans octets par port donne un seul port inconnu (« tcp »)."""
    peer = _dict(peer)
    pb = peer.get("pbytes")
    if not isinstance(pb, dict):
        return {None: [_num(peer.get("out")), _num(peer.get("in"))]}
    out = {}
    for port, v in pb.items():
        v = _list(v)
        k = _port_key(port) if port is not None else None
        cur = out.setdefault(k, [0, 0])
        cur[0] += _num(v[0]) if len(v) > 0 else 0
        cur[1] += _num(v[1]) if len(v) > 1 else 0
    return out


def _by_proto(pairs, into):
    """Additionne dans `into` ({proto: [ab, ba]}) des couples {port: [ab, ba]}."""
    for port, (a, b) in pairs.items():
        cur = into.setdefault(_proto(port), [0, 0])
        cur[0] += a
        cur[1] += b
    return into


# --------------------------------------------------------------------------- carte
def build(inp):
    """Carte des flux à partir des relevés (toutes les clés de `inp` sont facultatives). Voir l'en-tête du module."""
    inp = _dict(inp)
    topo = _dict(inp.get("topology"))
    edges = [e for e in _list(topo.get("edges")) if isinstance(e, dict)]
    live = {h: _dict(inp.get(h)) for h in SERVERS}

    # ports des serveurs
    ports = {}
    for h in SERVERS:
        e = next((e for e in edges if e.get("from") == "box" and e.get("to") == h and e.get("kind") == "uplink"), None)
        if e is None:
            ports[h] = {"rx": None, "tx": None, "cap": PORT_CAPACITY, "load": None, "state": None, "est": False}
            continue
        rx, tx = round(_num(e.get("ab"))), round(_num(e.get("ba")))
        load = max(rx, tx) / PORT_CAPACITY
        ports[h] = {"rx": rx, "tx": tx, "cap": PORT_CAPACITY, "load": load, "state": load_state(load), "est": bool(e.get("estimated"))}

    # flux des sockets hôte : {(a, b): {proto: [ab, ba]}}
    acc = {}
    peers = {h: _dict(inp.get(h + "_peers")) for h in ("homelab", "nas")}
    h_nas = n_hl = None
    for host, plist in peers.items():
        for ip, peer in plist.items():
            node = node_of(ip, host)
            if node in ("ha", "voisins", "autre"):
                continue
            if host == "homelab" and node == "nas":
                h_nas = _pbytes(peer)
                continue
            if host == "nas" and node == "homelab":
                n_hl = _pbytes(peer)
                continue
            _by_proto(_pbytes(peer), acc.setdefault((host, node), {}))
    if h_nas is not None or n_hl is not None:
        # homelab ⇄ NAS vu des deux côtés : par port, le plus fort des deux relevés
        h_nas, n_hl = h_nas or {}, n_hl or {}
        merged = {}
        for port in list(h_nas) + [p for p in n_hl if p not in h_nas]:
            ho, hi = h_nas.get(port, [0, 0])
            no, ni = n_hl.get(port, [0, 0])
            merged[port] = [max(ho, ni), max(hi, no)]
        _by_proto(merged, acc.setdefault(("homelab", "nas"), {}))

    flows = []

    def add(kind, a, b, proto, fab, fba, est):
        fab, fba = round(_num(fab)), round(_num(fba))
        if fab + fba <= 0:
            return
        path = [a, "box", "internet"] if b == "internet" else [a, b]
        if any((p, q) not in _SEGMENTS for p, q in zip(path, path[1:])):
            return
        flows.append({"id": f"{kind[0]}:{a}>{b}:{proto}", "kind": kind, "host": None, "app": None, "a": a, "b": b,
                      "path": path, "proto": proto, "ab": fab, "ba": fba, "rate": fab + fba, "est": est})

    for (a, b), protos in acc.items():
        for proto, (fab, fba) in protos.items():
            add("hote", a, b, proto, fab, fba, False)
    # liens repris de la topologie : NAS → Home Assistant, Tailscale vu du homelab
    links = {}
    for e in edges:
        if e.get("from") == "nas" and e.get("to") == "ha":
            b = "ha"
        elif e.get("from") == "homelab" and e.get("kind") == "tailscale" and isinstance(e.get("to"), str):
            b = "lan" if e["to"] == "pc" else e["to"]
        else:
            continue
        proto = e.get("proto") if isinstance(e.get("proto"), str) and e.get("proto") else "tcp"
        cur = links.setdefault((e["from"], b, proto), [0, 0, False])
        cur[0] += _num(e.get("ab"))
        cur[1] += _num(e.get("ba"))
        cur[2] = cur[2] or bool(e.get("estimated"))
    for (a, b, proto), (fab, fba, est) in links.items():
        add("lien", a, b, proto, fab, fba, est)
    flows.sort(key=lambda f: f["id"])

    # fibre : ce qui va vers Internet ou en vient, contre le dernier test de débit
    rx = sum(f["ba"] for f in flows if f["b"] == "internet")
    tx = sum(f["ab"] for f in flows if f["b"] == "internet")
    st = _dict(inp.get("speedtest"))
    down, upl = _num(st.get("download")), _num(st.get("upload"))
    fibre = {"rx": rx, "tx": tx, "cap_rx": None, "cap_tx": None, "load": None, "state": None, "est": True}
    if down > 0 and upl > 0:
        fibre["cap_rx"], fibre["cap_tx"] = down / 8, upl / 8
        fibre["load"] = max(rx / fibre["cap_rx"], tx / fibre["cap_tx"])
        fibre["state"] = load_state(fibre["load"])
    ports["fibre"] = fibre

    # pistes : brins par protocole, dans le sens de la piste
    tracks = []
    for a, b in TRACKS:
        strands = {}
        for f in flows:
            for p, q in zip(f["path"], f["path"][1:]):
                if (p, q) == (a, b):
                    sab, sba = f["ab"], f["ba"]
                elif (q, p) == (a, b):
                    sab, sba = f["ba"], f["ab"]
                else:
                    continue
                s = strands.setdefault(f["proto"], {"proto": f["proto"], "ab": 0, "ba": 0, "est": False})
                s["ab"] += sab
                s["ba"] += sba
                s["est"] = s["est"] or f["est"]
        sl = sorted(strands.values(), key=lambda s: (-(s["ab"] + s["ba"]), s["proto"]))
        tab, tba = sum(s["ab"] for s in sl), sum(s["ba"] for s in sl)
        loads = []
        if a not in TUNNEL and b not in TUNNEL:
            for end in (a, b):
                if end in SERVERS and ports[end]["load"] is not None:
                    loads.append(ports[end]["load"])
                elif end == "internet" and fibre["load"] is not None:
                    loads.append(fibre["load"])
        load = max(loads) if loads else None
        tracks.append({"id": f"{a}-{b}", "a": a, "b": b, "ab": tab, "ba": tba, "rate": tab + tba,
                       "est": any(s["est"] for s in sl), "load": load, "state": load_state(load), "strands": sl})

    # nœuds
    hl, nas, claw = live["homelab"], live["nas"], live["clawhost"]
    vps_up = _dict(_dict(topo.get("nodes")).get("vps")).get("up")
    ups = {"homelab": bool(hl) and not hl.get("down"), "nas": bool(nas) and not nas.get("down"),
           "clawhost": claw.get("up") is True, "vps": vps_up if isinstance(vps_up, bool) else None}
    latency = _dict(inp.get("latency"))
    nodes = {}
    for nid in NODES:
        n = {"label": LABELS[nid], "kind": KINDS[nid], "up": ups.get(nid)}
        if nid in SERVERS:
            p = ports[nid]
            n["rate"] = None if p["rx"] is None else p["rx"] + p["tx"]
            n["est"] = p["est"]
        else:
            through = [f for f in flows if nid in f["path"]]
            n["rate"] = sum(f["rate"] for f in through)
            n["est"] = any(f["est"] for f in through)
        if nid in SERVERS:
            src = live[nid] if nid != "clawhost" else _dict(claw.get("metrics"))
            for k in ("cpu", "mem"):
                v = _numornone(src.get(k))
                if v is not None:
                    n[k] = v
        if nid == "homelab":
            temp = _numornone(_dict(hl.get("temps")).get("cpu"))
            if temp is not None and temp > 0:
                n["temp"] = temp
        if nid in ("homelab", "nas"):
            conts = [c for c in _list(inp.get(nid + "_containers")) if isinstance(c, dict)]
            if conts:
                n["containers"] = sum(1 for c in conts if c.get("state") == "running")
        if nid in PINGED:
            lat = _dict(latency.get(nid))
            for k in ("ms", "loss"):
                v = _numornone(lat.get(k))
                if v is not None:
                    n[k] = v
        if nid == "lan":
            v = _numornone(inp.get("lan_present"))
            if v is not None:
                n["present"] = v
        nodes[nid] = n

    waiting = not any((ports[h]["rx"] or 0) + (ports[h]["tx"] or 0) > 0 for h in SERVERS)
    t = _numornone(inp.get("t"))
    return {"t": float(t) if t is not None else 0.0, "waiting": waiting, "nodes": nodes, "ports": ports, "flows": flows, "tracks": tracks}
