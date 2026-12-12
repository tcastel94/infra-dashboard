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

print(f"{NB[0]} tests passés.")
