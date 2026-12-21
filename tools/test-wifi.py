#!/usr/bin/env python3
"""Tests du lecteur de la liste des clients AiMesh (infradash/wifi.py : parse), sur des exemples écrits à la main.
Aucune machine contactée, adresses MAC fictives (02:00:00:00:00:NN), adresses IP de documentation (192.0.2.x).

@author : Jeff Pomponne

Lancer :  python3 -I tools/test-wifi.py
Sortie :  une ligne par test, code retour 1 au premier échec (utilisable comme test de non-régression).
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from infradash import wifi  # noqa: E402

NB = [0]   # nombre de contrôles passés


def check(name, cond):
    NB[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + name)
    if not cond:
        sys.exit(1)


BOX, REP = "02:00:00:00:00:01", "02:00:00:00:00:02"
REP2 = "02:00:00:00:00:03"
J = lambda d: json.dumps(d)  # noqa: E731
txt = lambda d, mac=BOX: J(d) + "\n@@mac\n" + mac + "\n"  # noqa: E731
VIDE = {"ok": False, "nodes": [], "clients": {}}

check("constantes : hôte de la box", wifi.HOST == "192.168.2.1")
check("constantes : commande imposée", wifi.CMD == "cat /tmp/clientlist.json; echo; echo @@mac; nvram get lan_hwaddr")
check("constantes : séparateur et plafond", wifi.SEP == "@@mac" and wifi.MAX_CLIENTS == 500)

nominal = {BOX: {"2G": {"02:00:00:00:00:10": {"ip": "192.0.2.10", "rssi": "-48"}},
                 "5G": {"02:00:00:00:00:11": {"ip": "192.0.2.11", "rssi": "-60"}},
                 "wired_mac": {"02:00:00:00:00:12": {"ip": "192.0.2.12"}}},
           REP: {"5G": {"02:00:00:00:00:20": {"ip": "192.0.2.20", "rssi": "-71"}}}}
r = wifi.parse(txt(nominal))
check("nominal : lu", r["ok"] is True)
check("nominal : box et répéteur", [(n["mac"], n["label"]) for n in r["nodes"]] == [(BOX, "Box"), (REP, "Répéteur")])
check("nominal : comptes par nœud", [(n["wifi"], n["wired"]) for n in r["nodes"]] == [(2, 1), (1, 0)])
check("nominal : client 2,4 GHz", r["clients"]["02:00:00:00:00:10"] == {"node": "Box", "band": "2,4 GHz", "rssi": -48, "wired": False})
check("nominal : client du répéteur", r["clients"]["02:00:00:00:00:20"] == {"node": "Répéteur", "band": "5 GHz", "rssi": -71, "wired": False})
check("nominal : filaire", r["clients"]["02:00:00:00:00:12"] == {"node": "Box", "band": None, "rssi": None, "wired": True})

# bandes
b = wifi.parse(txt({BOX: {"5G1": {"02:00:00:00:00:30": {"rssi": "-50"}}, "5G2": {"02:00:00:00:00:31": {"rssi": "-51"}},
                          "6G": {"02:00:00:00:00:32": {"rssi": "-52"}}, "60G": {"02:00:00:00:00:33": {"rssi": "-53"}}}}))["clients"]
check("bande 5G1 → 5 GHz", b["02:00:00:00:00:30"]["band"] == "5 GHz")
check("bande 5G2 → 5 GHz", b["02:00:00:00:00:31"]["band"] == "5 GHz")
check("bande 6G → 6 GHz", b["02:00:00:00:00:32"]["band"] == "6 GHz")
check("bande inconnue : client gardé, bande None", b["02:00:00:00:00:33"] == {"node": "Box", "band": None, "rssi": -53, "wired": False})
# Clés relevées sur la box de l'utilisateur (2026-12-12) : la bande, suivie de « _N »
b = wifi.parse(txt({BOX: {"2G_1": {"02:00:00:00:00:34": {"rssi": "-54"}}, "5G_1": {"02:00:00:00:00:35": {"rssi": "-55"}},
                          "5G1_1": {"02:00:00:00:00:36": {"rssi": "-56"}}, "6G_2": {"02:00:00:00:00:37": {"rssi": "-57"}},
                          "2G_": {"02:00:00:00:00:38": {"rssi": "-58"}}, "2G_x": {"02:00:00:00:00:39": {"rssi": "-59"}},
                          "2G1": {"02:00:00:00:00:3a": {"rssi": "-60"}}}}))["clients"]
check("bande 2G_1 → 2,4 GHz", b["02:00:00:00:00:34"]["band"] == "2,4 GHz")
check("bande 5G_1 → 5 GHz", b["02:00:00:00:00:35"]["band"] == "5 GHz")
check("bande 5G1_1 → 5 GHz", b["02:00:00:00:00:36"]["band"] == "5 GHz")
check("bande 6G_2 → 6 GHz", b["02:00:00:00:00:37"]["band"] == "6 GHz")
check("bande « 2G_ » sans numéro : inconnue", b["02:00:00:00:00:38"]["band"] is None)
check("bande « 2G_x » : inconnue", b["02:00:00:00:00:39"]["band"] is None)
check("bande « 2G1 » : inconnue (règle inchangée)", b["02:00:00:00:00:3a"]["band"] is None)

# casse des adresses MAC
maj = {BOX.upper(): {"5G": {"02:00:00:00:00:AA": {"rssi": "-40"}}}}
c = wifi.parse(txt(maj, BOX.upper()))
check("casse : clé de client en minuscules", list(c["clients"]) == ["02:00:00:00:00:aa"])
check("casse : nœud en minuscules, Box trouvée", [(n["mac"], n["label"]) for n in c["nodes"]] == [(BOX, "Box")])
check("casse : client rattaché à la Box", c["clients"]["02:00:00:00:00:aa"]["node"] == "Box")

# itinérance
cl = "02:00:00:00:00:40"
roam = wifi.parse(txt({BOX: {"5G": {cl: {"rssi": "-60"}}}, REP: {"2G": {cl: {"rssi": "-70"}}}}))
check("itinérance : une seule entrée", list(roam["clients"]) == [cl])
check("itinérance : nœud de plus petite MAC", roam["clients"][cl] == {"node": "Box", "band": "5 GHz", "rssi": -60, "wired": False})
roam2 = wifi.parse(txt({REP: {"5G": {cl: {"rssi": "-60"}}}, BOX: {"2G": {cl: {"rssi": "-70"}}}}))
check("itinérance : indépendante de l'ordre du JSON", roam2["clients"][cl]["node"] == "Box")
dbl = wifi.parse(txt({BOX: {"wired_mac": {cl: {}}, "5G": {cl: {"rssi": "-61"}}}}))
check("Wi-Fi et filaire du même nœud : l'entrée Wi-Fi", dbl["clients"][cl] == {"node": "Box", "band": "5 GHz", "rssi": -61, "wired": False})
check("Wi-Fi et filaire : comptes sans doublon", [(n["wifi"], n["wired"]) for n in dbl["nodes"]] == [(1, 0)])

# filaire sur un nœud, Wi-Fi sur un autre : le Wi-Fi l'emporte, quel que soit l'ordre des MAC
cw = "02:00:00:00:00:41"
for nom, filaire, wifi_n in (("box filaire, répéteur Wi-Fi", BOX, REP), ("répéteur filaire, box Wi-Fi", REP, BOX)):
    mix = wifi.parse(txt({filaire: {"wired_mac": {cw: {}}}, wifi_n: {"5G": {cw: {"rssi": "-66"}}}}))
    lib = {BOX: "Box", REP: "Répéteur"}
    check(f"filaire d'un nœud, Wi-Fi d'un autre ({nom}) : Wi-Fi",
          mix["clients"][cw] == {"node": lib[wifi_n], "band": "5 GHz", "rssi": -66, "wired": False})
    check(f"filaire d'un nœud, Wi-Fi d'un autre ({nom}) : comptes",
          sorted((n["label"], n["wifi"], n["wired"]) for n in mix["nodes"]) == sorted([(lib[wifi_n], 1, 0), (lib[filaire], 0, 0)]))
fil2 = wifi.parse(txt({BOX: {"wired_mac": {cw: {}}}, REP: {"wired_mac": {cw: {}}}}))
check("filaire sur deux nœuds : une entrée, plus petite MAC", fil2["clients"][cw]["node"] == "Box" and fil2["clients"][cw]["wired"] is True)
plaf = {BOX: {"wired_mac": {"02:00:00:%02x:%02x:01" % (i // 256, i % 256): {} for i in range(wifi.MAX_CLIENTS)}},
        REP: {"5G": {"02:00:00:%02x:%02x:02" % (i // 256, i % 256): {"rssi": "-50"} for i in range(30)}}}
pl = wifi.parse(txt(plaf))
check("plafond avec deux passes : MAX_CLIENTS, Wi-Fi d'abord",
      len(pl["clients"]) == wifi.MAX_CLIENTS and sum(1 for v in pl["clients"].values() if not v["wired"]) == 30)
check("plafond avec deux passes : comptes cohérents", sum(n["wifi"] + n["wired"] for n in pl["nodes"]) == wifi.MAX_CLIENTS)

# étiquettes des nœuds
deux = wifi.parse(txt({REP2: {}, REP: {}, BOX: {}}))
check("deux répéteurs numérotés dans l'ordre des MAC",
      [(n["mac"], n["label"]) for n in deux["nodes"]] == [(BOX, "Box"), (REP, "Répéteur 1"), (REP2, "Répéteur 2")])
for nom, suffixe in (("sans ligne @@mac", ""), ("MAC du routeur vide", "\n@@mac\n\n"),
                     ("MAC du routeur inconnu", "\n@@mac\n02:00:00:00:00:99\n")):
    p = wifi.parse(J({REP: {}, BOX: {}}) + suffixe)
    check("routeur non identifié (" + nom + ") : points d'accès numérotés",
          [(n["mac"], n["label"]) for n in p["nodes"]] == [(BOX, "Point d'accès 1"), (REP, "Point d'accès 2")])
seul = wifi.parse(txt({BOX: {"5G": {"02:00:00:00:00:50": {"rssi": "-45"}}}}))
check("un seul nœud, la box", [n["label"] for n in seul["nodes"]] == ["Box"])
vide = wifi.parse(txt({BOX: {}}))
check("nœud sans client : listé, comptes (0, 0)", vide["ok"] and [(n["label"], n["wifi"], n["wired"]) for n in vide["nodes"]] == [("Box", 0, 0)])

# signal
def rssi_de(v):
    cli = {} if v is None else {"rssi": v}
    return wifi.parse(txt({BOX: {"5G": {"02:00:00:00:00:60": cli}}}))["clients"]["02:00:00:00:00:60"]["rssi"]


check("rssi « -36 » → -36", rssi_de("-36") == -36)
check("rssi entier JSON -36 → -36", rssi_de(-36) == -36)
check("rssi « -100 » → -100", rssi_de("-100") == -100)
check("rssi « -1 » → -1", rssi_de("-1") == -1)
for v in ("0", "5", "-101", "abc", ""):
    check(f"rssi « {v} » → None", rssi_de(v) is None)
check("rssi absent → None", rssi_de(None) is None)
check("rssi booléen → None", rssi_de(True) is None)

# adresses invalides et valeurs étranges
inv = wifi.parse(txt({"pas-une-mac": {"5G": {"02:00:00:00:00:70": {}}}, BOX: {"5G": {"zz:00:00:00:00:71": {}, "02:00:00:00:00:72": "texte"}}}))
check("MAC de nœud invalide ignorée", [n["mac"] for n in inv["nodes"]] == [BOX])
check("MAC de client invalide ignorée", list(inv["clients"]) == ["02:00:00:00:00:72"])
check("valeur de client non dictionnaire : gardé, rssi None", inv["clients"]["02:00:00:00:00:72"]["rssi"] is None)

# entrées inexploitables
check("texte vide", wifi.parse("") == VIDE)
check("None", wifi.parse(None) == VIDE)
check("JSON abîmé", wifi.parse('{"02:00:00:00:00:01": {') == VIDE)
check("JSON qui est une liste", wifi.parse("[1, 2]\n@@mac\n" + BOX) == VIDE)

# plafond
gros = {BOX: {"5G": {"02:00:00:%02x:%02x:00" % (i // 256, i % 256): {"rssi": "-50"} for i in range(wifi.MAX_CLIENTS + 40)}}}
g = wifi.parse(txt(gros))
check("plafond : exactement MAX_CLIENTS gardés", len(g["clients"]) == wifi.MAX_CLIENTS)
check("plafond : comptes cohérents", g["nodes"][0]["wifi"] == wifi.MAX_CLIENTS)

# --- collecte : réglage, SSH factice, état publié (aucune machine contactée, STATE en mémoire) ---
import tempfile  # noqa: E402
from infradash.state import STATE  # noqa: E402

TMP = tempfile.mkdtemp()
wifi.CFG_FILE = os.path.join(TMP, "router.json")
wifi.RO_KEY = os.path.join(TMP, "infradash_router")
CREES, REPONSE = [], {"texte": None, "err": ""}


class FauxSSH:
    def __init__(self, user, host, port=22, key=None):
        self.user, self.host, self.port, self.key = user, host, port, key
        self.last_error = ""
        self.commandes = []
        CREES.append(self)

    def run(self, command, timeout=15):
        self.commandes.append(command)
        self.last_error = REPONSE["err"]
        return REPONSE["texte"]


wifi.SSH = FauxSSH


def ecrire(contenu):
    with open(wifi.CFG_FILE, "w") as f:
        f.write(contenu if isinstance(contenu, str) else J(contenu))


def cle(presente=True):
    if presente:
        open(wifi.RO_KEY, "w").close()
    elif os.path.exists(wifi.RO_KEY):
        os.remove(wifi.RO_KEY)


def reinit():
    wifi._S["ssh"].clear()
    wifi._S["t"], wifi._S["clients"], wifi._S["configured"] = None, {}, False
    del CREES[:]
    REPONSE.update(texte=None, err="")


def etat():
    return STATE.get("slow", "wifi", None)


reinit()
check("réglage absent : (None, None)", wifi.load_cfg() == (None, None))
wifi.run()
check("réglage absent : statut off", etat()["status"] == "off" and etat()["nodes"] == [] and etat()["t"] is None)
check("réglage absent : aucun SSH, non configuré", CREES == [] and wifi.snapshot()["configured"] is False)

ecrire({"user": "admin"})
check("réglage : compte seul, port par défaut", wifi.load_cfg() == ({"user": "admin", "port": 2211}, None))
ecrire({"user": "admin", "port": 22})
check("réglage : port 22", wifi.load_cfg() == ({"user": "admin", "port": 22}, None))

cle(True)
mauvais = [{"user": "-oProxyCommand=x"}, {"user": "admin\n"}, {"user": "\nadmin"}, {"user": "ad min"}, {"user": "a@b"}, {"user": ""}, {"user": "a" * 33}, {"user": 123}, {},
           {"user": "admin", "port": "22"}, {"user": "admin", "port": True}, {"user": "admin", "port": 0},
           {"user": "admin", "port": 70000}, "{abîmé", "[1, 2]"]
for m in mauvais:
    reinit()
    ecrire(m)
    cfg, err = wifi.load_cfg()
    wifi.run()
    check(f"réglage refusé {str(m)[:40]!r}", cfg is None and isinstance(err, str) and err and CREES == []
          and etat()["status"] == "error" and wifi.snapshot()["configured"] is False)
check("réglage refusé : 32 caractères acceptés", (ecrire({"user": "a" * 32}), wifi.load_cfg())[1][1] is None)

# clé absente
reinit()
ecrire({"user": "admin"})
cle(False)
wifi.run()
check("clé absente : erreur nommant la clé", etat()["status"] == "error" and "infradash_router" in etat()["error"])
check("clé absente : aucun SSH, configuré", CREES == [] and wifi.snapshot()["configured"] is True)

# relevé nominal
cle(True)
REPONSE["texte"] = txt(nominal)
t0 = time.time()
wifi.run()
t1 = time.time()
e = etat()
check("nominal : statut ok", e["status"] == "ok" and e["error"] == "" and t0 <= e["t"] <= t1)
check("nominal : nœuds sans MAC", e["nodes"] == [{"label": "Box", "wifi": 2, "wired": 1}, {"label": "Répéteur", "wifi": 1, "wired": 0}])
check("nominal : aucune MAC publiée", "02:00:00:00" not in J(e))
check("nominal : SSH sur l'hôte fixe avec la commande fixe",
      len(CREES) == 1 and CREES[0].host == "192.168.2.1" and CREES[0].commandes == [wifi.CMD]
      and CREES[0].user == "admin" and CREES[0].port == 2211 and CREES[0].key == wifi.RO_KEY)
t = e["t"]
s = wifi.snapshot(now=t + 179)
check("fraîcheur : 179 s", s["fresh"] is True and s["configured"] is True and s["t"] == t)
check("fraîcheur : 181 s", wifi.snapshot(now=t + 181)["fresh"] is False)
avant = wifi.snapshot()["clients"]
check("snapshot : clients du relevé", avant["02:00:00:00:00:20"]["node"] == "Répéteur" and len(avant) == 4)

# routeur injoignable
REPONSE.update(texte=None, err="timeout")
wifi.run()
e = etat()
check("injoignable : erreur avec cause", e["status"] == "error" and e["error"] == "routeur injoignable : timeout")
check("injoignable : t du dernier bon relevé, clients gardés", e["t"] == t and wifi.snapshot()["clients"] == avant)
REPONSE["err"] = "x" * 500
wifi.run()
check("injoignable : cause tronquée à 200", etat()["error"] == "routeur injoignable : " + "x" * 200)
REPONSE["err"] = ""
wifi.run()
check("injoignable : sans cause", etat()["error"] == "routeur injoignable")

# texte illisible, et liste vide ({} : AiMesh désactivé)
for texte, nom in (("", "vide"), ("{}\n@@mac\n" + BOX + "\n", "objet vide")):
    REPONSE["texte"] = texte
    wifi.run()
    e = etat()
    check(f"illisible ({nom}) : message", e["status"] == "error" and e["error"] == "liste des clients illisible (AiMesh désactivé ?)")
    check(f"illisible ({nom}) : relevé précédent gardé", e["t"] == t and wifi.snapshot()["clients"] == avant)

# un seul SSH par réglage, un nouveau si le port change
REPONSE["texte"] = txt(nominal)
wifi.run()
wifi.run()
check("cache : un seul SSH pour le même réglage", len(CREES) == 1 and etat()["status"] == "ok")
check("node_macs : MAC de nœud → libellé", wifi.node_macs() == {BOX: "Box", REP: "Répéteur"})
_copie = wifi.node_macs()
_copie["x"] = "y"
check("node_macs : copie", wifi.node_macs() == {BOX: "Box", REP: "Répéteur"})
ecrire({"user": "admin", "port": 22})
wifi.run()
check("cache : port changé, nouveau SSH", len(CREES) == 2 and CREES[1].port == 22)

# retour arrière : le fichier disparaît, plus rien de périmé
os.remove(wifi.CFG_FILE)
wifi.run()
check("node_macs : gardées sans router.json", wifi.node_macs() == {BOX: "Box", REP: "Répéteur"})
check("retour arrière : statut off, t et clients effacés",
      etat()["status"] == "off" and etat()["t"] is None and wifi.snapshot()["clients"] == {}
      and wifi.snapshot()["configured"] is False and wifi.snapshot()["t"] is None)

# --------------------------------------------------------------------------- rattachement aux appareils (lan : fonctions pures seulement)
from infradash import lan  # noqa: E402

REP = {"node": "Répéteur", "band": "5 GHz", "rssi": -62, "wired": False}
FIL = {"node": "Box", "band": None, "rssi": None, "wired": True}
D10 = {"mac": "02:00:00:00:00:10"}
lk = lan.classify_link(D10, None, None, ap=REP)
check("liaison : client Wi-Fi du répéteur, source routeur, forte",
      lk["type"] == "wifi" and lk["source"] == "routeur" and lk["confidence"] == "forte"
      and lk["evidence"] == ["routeur : client Wi-Fi de Répéteur (5 GHz)"])
lk = lan.classify_link(D10, None, None, ap=dict(REP, band=None))
check("liaison : sans bande, pas de parenthèses", lk["evidence"] == ["routeur : client Wi-Fi de Répéteur"])
lk = lan.classify_link(D10, None, None, ap=FIL)
check("liaison : fiche filaire", lk["type"] == "wired" and lk["evidence"] == ["routeur : branché par câble sur Box"])
lk = lan.classify_link(D10, None, "wired", ap=REP)
check("liaison : le réglage manuel gagne", lk["type"] == "wired" and lk["source"] == "manuel")
lk = lan.classify_link(D10, None, None, {"type": "wired", "speed_mbps": 2500, "iface": "eth0"}, ap=FIL)
check("liaison : le routeur passe avant l'interface locale, vitesse reprise",
      lk["source"] == "routeur" and lk["speed_mbps"] == 2500)
lk = lan.classify_link({"mac": "02:00:00:00:00:11"}, None, None, ap=None)
check("liaison : sans fiche, comportement inchangé", lk["source"] == "indices")

SNAP_OK = {"configured": True, "fresh": True, "t": 1765540000.0, "clients": {}}
check("ap : fiche Wi-Fi publiée",
      lan._ap_field("wifi", REP, SNAP_OK, True) == {"node": "Répéteur", "band": "5 GHz", "rssi": -62, "t": 1765540000.0})
check("ap : appareil filaire, aucun", lan._ap_field("wired", REP, SNAP_OK, True) is None)
check("ap : Wi-Fi sans fiche, routeur configuré : à confirmer", lan._ap_field("wifi", None, SNAP_OK, True) == {"node": None})
check("ap : Wi-Fi sans fiche, routeur non configuré : aucun", lan._ap_field("wifi", None, {"configured": False}, True) is None)
check("ap : fiche filaire pour un appareil classé Wi-Fi : à confirmer", lan._ap_field("wifi", FIL, SNAP_OK, True) == {"node": None})
check("ap : relevé sans clés, pas d'exception", lan._ap_field("wifi", REP, {}, True)["t"] is None and lan._ap_field("wifi", None, {}, True) is None)

check("ap : appareil hors ligne avec fiche : aucune mention", lan._ap_field("wifi", REP, SNAP_OK, False) is None)
check("ap : appareil hors ligne sans fiche, routeur configuré : aucune mention", lan._ap_field("wifi", None, SNAP_OK, False) is None)
check("ap : appareil en ligne sans fiche : à confirmer", lan._ap_field("wifi", None, SNAP_OK, True) == {"node": None})

print(f"{NB[0]} tests passés.")
