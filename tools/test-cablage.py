#!/usr/bin/env python3
"""Tests des règles du câblage (infradash/cablage.py : rattachement, mémoire, câbles des pièces, chemins, mesures des câbles),
sur des exemples écrits à la main. Aucune machine contactée, adresses MAC fictives (02:00:00:00:00:NN).

@author : Jeff Pomponne

Lancer :  python3 -I tools/test-cablage.py
Sortie :  une ligne par test, code retour 1 au premier échec (utilisable comme test de non-régression).
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from infradash import cablage  # noqa: E402

NB = [0]   # nombre de contrôles passés


def check(name, cond):
    NB[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + name)
    if not cond:
        sys.exit(1)


def m(n):
    return "02:00:00:00:00:%02x" % n


def sw(links, configured=True, fresh=True):
    return {"configured": configured, "fresh": fresh, "t": 1000.0, "links": links}


def wf(clients, configured=True, fresh=True):
    return {"configured": configured, "fresh": fresh, "t": 1000.0, "clients": clients}


def lk(port, role, others=0):
    return {"port": port, "role": role, "others": others}


def cl(node, wired=False):
    return {"node": node, "band": None if wired else "5 GHz", "rssi": None if wired else -50, "wired": wired}


# routeur présent sur le port 2 : relevé utilisable
RT = lk(2, "routeur")
SW = sw({m(1): lk(16, "direct"), m(2): lk(8, "partagé", 1), m(3): lk(5, "répéteur"), m(4): RT, m(5): lk(2, "direct")})
WF = wf({m(10): cl("Box"), m(11): cl("Répéteur"), m(12): cl("Répéteur", True), m(13): cl("Box", True)})
A = cablage.attach_one

# constantes
check("constantes : VIAS", cablage.VIAS == ("switch", "box", "repeater"))
check("constantes : PARENT", cablage.PARENT == {"internet": "box", "nas": "box", "switch": "box", "homelab": "switch",
                                                "clawhost": "switch", "ha": "switch", "repeater": "switch"})

# ordre des sources
check("source 1 : direct", A(m(1), "", SW, WF) == {"via": "switch", "port": 16})
check("source 1 : partagé", A(m(2), "", SW, WF) == {"via": "switch", "port": 8})
check("source 2 : répéteur", A(m(3), "", SW, WF) == {"via": "repeater", "port": None})
check("source 3 : Wi-Fi de la box", A(m(10), "", SW, WF) == {"via": "box", "port": None})
check("source 3 : Wi-Fi du répéteur", A(m(11), "", SW, WF) == {"via": "repeater", "port": None})
check("source 3 : câble du répéteur", A(m(12), "", SW, WF) == {"via": "repeater", "port": None})
check("source 3 : câble de la box ignoré", A(m(13), "", SW, WF) is None)
check("source 4 : derrière le routeur", A(m(4), "", SW, WF) == {"via": "box", "port": None})
check("source 5 : ap Box", A(m(20), "Box", SW, WF) == {"via": "box", "port": None})
check("source 5 : ap Répéteur 2", A(m(20), "Répéteur 2", SW, WF) == {"via": "repeater", "port": None})
check("source 5 : ap inconnu", A(m(20), "?", SW, WF) is None and A(m(20), "", SW, WF) is None)
check("direct l'emporte sur Wi-Fi Box", A(m(1), "", SW, wf({m(1): cl("Box")})) == {"via": "switch", "port": 16})
check("câble de la box ignoré aussi par ap sans plus d'info", A(m(13), "?", SW, WF) is None)

# switch inutilisable
SW0 = sw({m(1): lk(2, "partagé", 15), m(2): lk(2, "partagé", 15)})
check("sans port routeur : source 1 ignorée", A(m(1), "", SW0, WF) is None)
check("sans port routeur : sources 3 et 5 restent", A(m(10), "", SW0, WF) == {"via": "box", "port": None}
      and A(m(20), "Box", SW0, wf({})) == {"via": "box", "port": None})
SWP = sw(SW["links"], fresh=False)
check("switch non frais : sources 1, 2 et 4 ignorées", A(m(1), "", SWP, wf({})) is None and A(m(3), "", SWP, wf({})) is None
      and A(m(4), "", SWP, wf({})) is None)
check("switch non configuré : ignoré", A(m(1), "", sw(SW["links"], configured=False), wf({})) is None)
check("switch_usable", cablage.switch_usable(SW) and not cablage.switch_usable(SW0) and not cablage.switch_usable(SWP)
      and not cablage.switch_usable(None) and not cablage.switch_usable({}))
check("routeur non frais : source 3 ignorée", A(m(10), "", SW, wf(WF["clients"], fresh=False)) is None)
check("routeur non configuré : source 3 ignorée", A(m(10), "", SW, wf(WF["clients"], configured=False)) is None)

# attach_all
D = lambda mac, ap="": {"mac": mac, "ap": ap, "room": "Salon", "infra": None}  # noqa: E731
r = cablage.attach_all([D(m(1)), D(m(10)), D(m(21), "?"), 5, None, {"ap": "Box"}, {"mac": ""}, D(m(20), "Box")], SW, WF)
check("attach_all : connus seulement", r == {m(1): {"via": "switch", "port": 16}, m(10): {"via": "box", "port": None},
                                             m(20): {"via": "box", "port": None}})
check("attach_all : snapshots vides", cablage.attach_all([D(m(1), "Box")], None, {}) == {m(1): {"via": "box", "port": None}})
check("attach_all : entrée abîmée", cablage.attach_all(None, SW, WF) == {} and cablage.attach_all([D(m(1))], "x", 3) == {})

# source 5 : câble de la box ignoré
check("ap Box + câble : ignoré", A(m(20), "Box", SW0, wf({}), wired=True) is None)
check("ap Répéteur + câble : répéteur", A(m(20), "Répéteur", SW0, wf({}), wired=True) == {"via": "repeater", "port": None})
check("ap Box + Wi-Fi : box", A(m(20), "Box", SW0, wf({}), wired=False) == {"via": "box", "port": None})
dv = lambda mac, ap, conn: {"mac": mac, "ap": ap, "conn": conn}  # noqa: E731
r = cablage.attach_all([dv(m(30), "Box", "wired"), dv(m(31), "Box", "wifi"), dv(m(32), "Répéteur", "wired")], SW0, wf({}))
check("attach_all : Box filaire absent", m(30) not in r and r[m(31)]["via"] == "box" and r[m(32)]["via"] == "repeater")

# remember
mem = {}
check("remember : ajout", cablage.remember(mem, {m(1): {"via": "box", "port": None}}) is mem and mem[m(1)]["via"] == "box")
cablage.remember(mem, {m(1): {"via": "switch", "port": 8}})
check("remember : plus récent remplace", mem[m(1)] == {"via": "switch", "port": 8})
cablage.remember(mem, {m(1): None, m(2): {"via": "box", "port": None}})
check("remember : None ne remplace rien", mem[m(1)] == {"via": "switch", "port": 8} and m(2) in mem)
cablage.remember(mem, {})
check("remember : rien n'est retiré", len(mem) == 2)
check("remember : entrée abîmée", cablage.remember(mem, None) is mem)

# room_cables
isl = [{"id": "lan1", "devices": [{"id": m(1)}, {"id": m(2)}, {"id": m(3)}]},
       {"id": "lan2", "devices": [{"id": m(4)}]},
       {"id": "lan3", "devices": [{"id": m(5)}, {"id": m(6)}]}]
att = {m(1): {"via": "box", "port": None}, m(2): {"via": "switch", "port": 13}, m(3): {"via": "switch", "port": 8},
       m(5): {"via": "repeater", "port": None}, m(9): {"via": "switch", "port": 1}}
rc = cablage.room_cables(isl, att)
check("room_cables : union, ordre, ports triés", rc["lan1"] == {"vias": ["switch", "box"], "ports": [8, 13], "unsure": False})
check("room_cables : sans rattachement", rc["lan2"] == {"vias": ["box"], "ports": [], "unsure": True})
check("room_cables : répéteur", rc["lan3"] == {"vias": ["repeater"], "ports": [], "unsure": False})
rc2 = cablage.room_cables([{"id": "lan1", "devices": [{"id": m(1)}, {"id": m(2)}]}],
                          {m(1): {"via": "switch", "port": 8}, m(2): {"via": "switch", "port": 8}})
check("room_cables : port sans doublon", rc2["lan1"]["ports"] == [8])
check("room_cables : appareil hors îlot ignoré", 1 not in rc["lan1"]["ports"])
check("room_cables : entrée abîmée", cablage.room_cables(None, att) == {} and cablage.room_cables([5, {"id": "lan1"}], None)["lan1"]["unsure"])

check("room_cables : devices non itérable", cablage.room_cables([{"id": "lan1", "devices": 5}], att)["lan1"]["unsure"])
check("room_cables : id d'appareil en liste", cablage.room_cables([{"id": "lan1", "devices": [{"id": [1]}]}], att)["lan1"]["unsure"])

# route
R = cablage.route
check("route : homelab-nas", R("homelab", "nas") == ["homelab", "switch", "box", "nas"])
check("route : homelab-internet", R("homelab", "internet") == ["homelab", "switch", "box", "internet"])
check("route : nas-internet", R("nas", "internet") == ["nas", "box", "internet"])
check("route : homelab-clawhost", R("homelab", "clawhost") == ["homelab", "switch", "clawhost"])
check("route : homelab-ha", R("homelab", "ha") == ["homelab", "switch", "ha"])
check("route : homelab-box", R("homelab", "box") == ["homelab", "switch", "box"])
check("route : nas vers pièce du répéteur", R("nas", "lan3", "repeater") == ["nas", "box", "switch", "repeater", "lan3"])
check("route : nas vers pièce de la box", R("nas", "lan1", "box") == ["nas", "box", "lan1"])
check("route : homelab vers pièce du switch", R("homelab", "lan1", "switch") == ["homelab", "switch", "lan1"])
check("route : pièce sans via", R("homelab", "lan1") == [])
check("route : via invalide", R("homelab", "lan1", "vps") == [] and R("homelab", "lan1", None) == [])
check("route : nœud inconnu", R("homelab", "vps") == [] and R("zzz", "nas") == [])
check("route : arguments abîmés", R(["x"], "nas") == [] and R("nas", {}) == [] and R(None, None) == [] and R("nas", "lan1", ["x"]) == [])
check("route : même nœud", R("nas", "nas") == ["nas"])

# --------------------------------------------------------------------------- mesures des câbles (spec § 6)
check("constantes : MBPS, STALE_S (égal à switch.STALE_S), DEFAULT_SPEED_MBPS",
      cablage.MBPS == 125_000 and cablage.STALE_S == 45 and cablage.DEFAULT_SPEED_MBPS == 1000)


def pt(n, rx, tx, speed=1000, up=True, role="appareils", macs=(), label="Port"):
    """Port de `STATE slow.switch` (débits en Mb/s, `rx` = reçu par le switch)."""
    return {"n": n, "up": up, "speed_mbps": speed, "rx_mbps": rx, "tx_mbps": tx, "errors_total": 0, "errors_hour": 0,
            "errors_since": None, "role": role, "label": label, "macs": list(macs)}


def st(ports, t=1000.0, status="ok"):
    return {"t": t, "status": status, "error": "", "model": "DGS-1100-16", "fdb_complete": True, "total_mbps": None, "ports": ports}


SR = cablage.switch_rates
PORTS = [pt(2, 8, 4, role="routeur", macs=[m(4)], label="Routeur"), pt(8, 0.8, 0.7, speed=100, macs=[m(1), m(2)]),
         pt(4, None, None, speed=None, up=False, role=None, label="Éteint")]
r = SR(st(PORTS), 1000.0)
check("switch_rates : 8 Mb/s → 1 000 000 o/s, 4 Mb/s → 500 000 o/s (vus du switch)", r[2]["rx"] == 1_000_000 and r[2]["tx"] == 500_000)
check("switch_rates : 0,8 Mb/s → 100 000 o/s, entiers", r[8]["rx"] == 100_000 and r[8]["tx"] == 87_500
      and all(isinstance(r[n][k], int) for n in r for k in ("rx", "tx", "cap")))
check("switch_rates : seulement les ports allumés", sorted(r) == [2, 8])
check("switch_rates : rôle et MAC repris", r[2]["role"] == "routeur" and r[2]["macs"] == [m(4)] and r[8]["macs"] == [m(1), m(2)])
check("switch_rates : 1 000 Mb/s → 125 000 000 o/s, 100 Mb/s → 12 500 000 o/s", r[2]["cap"] == 125_000_000 and r[8]["cap"] == 12_500_000)
check("switch_rates : vitesse 0 ou None → 1 000 Mb/s",
      SR(st([pt(1, 1, 1, speed=0)]), 1000.0)[1]["cap"] == 125_000_000 and SR(st([pt(1, 1, 1, speed=None)]), 1000.0)[1]["cap"] == 125_000_000)
check("switch_rates : relevé de 45 s, débits gardés", SR(st(PORTS, t=955.0), 1000.0)[2]["rx"] == 1_000_000)
r46 = SR(st(PORTS, t=954.0), 1000.0)
check("switch_rates : relevé de 46 s, débits inconnus (None), ports, rôles et capacités gardés",
      r46[2]["rx"] is None and r46[2]["tx"] is None and r46[8]["rx"] is None and r46[2]["role"] == "routeur" and r46[2]["cap"] == 125_000_000
      and r46[8]["macs"] == [m(1), m(2)])
check("switch_rates : relevé daté 3 s après l'heure courante (léger décalage d'horloge), frais",
      SR(st(PORTS, t=1003.0), 1000.0)[2]["rx"] == 1_000_000 and SR(st(PORTS, t=1005.0), 1000.0)[2]["tx"] == 500_000
      and cablage.switch_block(st(PORTS, t=1003.0), 1000.0)["state"] == "ok")
check("switch_rates : relevé daté 60 s après l'heure courante (horloge fausse), pas frais : débits inconnus, bloc « stale »",
      SR(st(PORTS, t=1060.0), 1000.0)[2]["rx"] is None and SR(st(PORTS, t=1006.0), 1000.0)[2]["tx"] is None
      and cablage.switch_block(st(PORTS, t=1060.0), 1000.0)["state"] == "stale")
check("switch_rates : statut « error », débits inconnus", SR(st(PORTS, status="error"), 1000.0)[2]["rx"] is None
      and SR(st(PORTS, status="error"), 1000.0)[2]["tx"] is None)
check("switch_rates : heure du relevé ou heure courante inconnue, débits inconnus",
      SR(st(PORTS, t=None), 1000.0)[2]["rx"] is None and SR(st(PORTS), None)[2]["rx"] is None and SR(st(PORTS, t="x"), 1000.0)[2]["tx"] is None)
check("switch_rates : débit d'un seul sens inconnu", SR(st([pt(1, None, 2)]), 1000.0)[1] == {"rx": None, "tx": 250_000, "cap": 125_000_000,
                                                                                        "role": "appareils", "macs": []})
try:
    rb = SR({"status": "ok", "t": 1000.0, "ports": [None, 3, {"n": "2", "up": True}, {"n": True, "up": True},
                                                     {"n": 5, "up": True, "speed_mbps": "1000", "rx_mbps": "x", "tx_mbps": -3,
                                                      "macs": "zz", "role": 5},
                                                     {"n": 6, "up": True, "speed_mbps": 10 ** 400, "rx_mbps": 1e308, "tx_mbps": float("nan"),
                                                      "macs": [m(6), None, 7]},
                                                     {"n": 7, "up": 1, "rx_mbps": 1, "tx_mbps": 1}]}, 1000.0)
    ok = rb == {5: {"rx": None, "tx": None, "cap": 125_000_000, "role": None, "macs": []},
                6: {"rx": None, "tx": None, "cap": 125_000_000, "role": None, "macs": [m(6)]}}
except Exception:   # noqa: BLE001 — le contrôle porte justement sur l'absence d'exception
    ok = False
check("switch_rates : entrée hostile (n non entier, vitesse en texte, débits absurdes, MAC abîmées, up non booléen) : sans exception", ok)
check("switch_rates : état absent ou abîmé", SR(None, 1000.0) == {} and SR({"ports": "x"}, 1000.0) == {} and SR([], 1000.0) == {})

O = cablage.orient
check("orient : bout b = switch (box-switch) → (reçu, émis) du switch", O("box", "switch", {"rx": 1, "tx": 2}) == (1, 2))
check("orient : bout a = switch (switch-homelab) → (émis, reçu) du switch", O("switch", "homelab", {"rx": 1, "tx": 2}) == (2, 1))
check("orient : ni l'un ni l'autre, débits inconnus ou abîmés", O("box", "nas", {"rx": 1, "tx": 2}) == (None, None)
      and O("switch", "lan1", {"rx": None, "tx": 2}) == (2, None) and O("box", "switch", None) == (None, None)
      and O("box", "switch", {"rx": "x", "tx": -1}) == (None, None))

B = cablage.switch_block
b = B(st(PORTS), 1000.0)
check("switch_block : état ok, ports triés, débits en octets/s vus du switch, vitesse en Mb/s",
      b == {"state": "ok", "ports": [
          {"n": 2, "up": True, "label": "Routeur", "role": "routeur", "speed": 1000, "rx": 1_000_000, "tx": 500_000},
          {"n": 4, "up": False, "label": "Éteint", "role": None, "speed": None, "rx": None, "tx": None},
          {"n": 8, "up": True, "label": "Port", "role": "appareils", "speed": 100, "rx": 100_000, "tx": 87_500}]})
check("switch_block : aucune MAC dans sa sortie", not re.search(r"([0-9a-fA-F]{2}[:-]){5}", json.dumps(b))
      and all("macs" not in p for p in b["ports"]))
bs = B(st(PORTS, t=900.0), 1000.0)
check("switch_block : relevé périmé → « stale », ports gardés, débits inconnus",
      bs["state"] == "stale" and [p["n"] for p in bs["ports"]] == [2, 4, 8] and all(p["rx"] is None and p["tx"] is None for p in bs["ports"])
      and bs["ports"][0]["label"] == "Routeur")
check("switch_block : statut « error » → « stale »", B(st(PORTS, status="error"), 1000.0)["state"] == "stale")
check("switch_block : sans ports → « off »", B(None, 1000.0) == {"state": "off", "ports": []} and B(st([]), 1000.0) == {"state": "off", "ports": []}
      and B({"t": None, "status": "off", "ports": []}, 1000.0) == {"state": "off", "ports": []} and B({"ports": [None, {"n": "x"}]}, 1000.0)["state"] == "off")
check("switch_block : libellé et rôle abîmés, doublon de numéro (le premier gagne)",
      B(st([pt(3, 1, 1, role=["x"], label=None), pt(3, 2, 2, label="b")]), 1000.0)["ports"]
      == [{"n": 3, "up": True, "label": "", "role": None, "speed": 1000, "rx": 125_000, "tx": 125_000}])

NA = cablage.na_strand
ME = {"src": "switch", "ab": 1000, "ba": 500, "cap": 125_000_000, "est": False}
check("na_strand : mesure moins attribué, par sens", NA(ME, 300, 100, False) == {"proto": "na", "ab": 700, "ba": 400, "est": False})
check("na_strand : jamais négatif", NA(ME, 3000, 100, False) == {"proto": "na", "ab": 0, "ba": 400, "est": False})
check("na_strand : est repris", NA(ME, 0, 0, True) == {"proto": "na", "ab": 1000, "ba": 500, "est": True})
check("na_strand : None si la mesure manque", NA(dict(ME, ab=None), 0, 0, False) is None and NA(dict(ME, ba=None), 0, 0, False) is None
      and NA(None, 0, 0, False) is None and NA({"ab": "x", "ba": 1}, 0, 0, False) is None)
check("na_strand : None si les deux sens valent 0", NA(ME, 1000, 500, False) is None and NA(ME, 5000, 900, True) is None)
check("na_strand : attribué abîmé compté 0", NA(ME, "x", None, False) == {"proto": "na", "ab": 1000, "ba": 500, "est": False})

# pureté du module
src = open(os.path.join(ROOT, "infradash", "cablage.py"), encoding="utf-8").read()
check("source : pur (ni état, ni horloge, ni réseau, ni processus)",
      not any(s in src for s in ("STATE", "time.", "import socket", "subprocess")))

print(f"{NB[0]} tests passés.")
