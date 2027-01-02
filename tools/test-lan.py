#!/usr/bin/env python3
"""Contrôles du réseau local : icône et famille d'un appareil, liaison déduite du switch. Noms inventés, aucune machine contactée.
Lancer : python3 -I tools/test-lan.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from infradash import genre, lan, netscan  # noqa: E402

n = 0


def check(nom, ok):
    global n
    n += 1
    if not ok:
        print("ÉCHEC", nom)
        sys.exit(1)
    print("ok   ", nom)


def g(name="", typ="", vendor=""):
    return genre.deviner(name, typ, vendor)


# --------------------------------------------------------------------------- icône et famille : une seule table, donc jamais en désaccord
# (nom, type NetScan, fabricant) -> (icône, famille). Chaque ligne est une erreur vue en vrai ou un cas voisin.
CAS = [
    (("Home Assistant", "tv", "Raspberry Pi Trading"), ("home", "Ordinateurs & serveurs")),
    (("Google Home exemple", "tv", "Google, Inc."), ("speaker", "Multimédia")),
    (("Google Home mini exemple", "router", "Google, Inc."), ("speaker", "Multimédia")),
    (("Google Nest exemple", "iot", ""), ("speaker", "Multimédia")),
    (("Ampli exemple", "router", "D-Link"), ("tv", "Multimédia")),
    (("EufyBox exemple", "router", ""), ("camera", "Maison connectée")),
    (("Télécommande IR", "router", ""), ("home", "Maison connectée")),
    (("Harmony Hub", "", ""), ("home", "Maison connectée")),
    (("PC exemple", "router", "TP-Link"), ("pc", "Ordinateurs & serveurs")),
    (("PCFIXE-EXEMPLE", "router", ""), ("pc", "Ordinateurs & serveurs")),
    (("WIN-ABC123", "", ""), ("pc", "Ordinateurs & serveurs")),
    (("Portable exemple", "", "Intel"), ("laptop", "Ordinateurs & serveurs")),
    (("Téléphone portable", "", ""), ("phone", "Mobiles")),
    (("Alexa exemple", "phone", "Amazon Technologies"), ("speaker", "Multimédia")),
    (("Freebox Player", "phone", "Freebox SAS"), ("tv", "Multimédia")),
    (("Freebox Server", "", "Freebox SAS"), ("router", "Réseau")),
    (("android-1234", "phone", "NVIDIA"), ("tv", "Multimédia")),
    (("android-5678", "phone", ""), ("phone", "Mobiles")),
    (("Nintendo Switch", "", ""), ("gamepad", "Multimédia")),
    (("nom-interne-de-puce", "unknown", "Sony Interactive Entertainment"), ("gamepad", "Multimédia")),
    (("Télé exemple", "", "Sony Corporation"), ("tv", "Multimédia")),
    (("Switch exemple", "", "D-Link"), ("router", "Réseau")),
    (("Machine à laver", "", "Tuya"), ("plug", "Maison connectée")),
    (("MacBook exemple", "", "Apple"), ("laptop", "Ordinateurs & serveurs")),
    (("iMac exemple", "", "Apple"), ("pc", "Ordinateurs & serveurs")),
    (("iPad exemple", "", "Apple"), ("tablet", "Mobiles")),
    (("Montre exemple", "phone", "Samsung"), ("watch", "Mobiles")),
    (("Caméra exemple", "", ""), ("camera", "Maison connectée")),
    (("BRW1234567", "", "Brother"), ("printer", "Maison connectée")),
    (("LG webOS TV", "", ""), ("tv", "Multimédia")),
    (("SmartTV-exemple", "", ""), ("tv", "Multimédia")),
    (("Ampoule exemple", "", ""), ("bulb", "Maison connectée")),
    (("", "", "Philips Lighting"), ("bulb", "Maison connectée")),
    (("", "", "Espressif Inc."), ("plug", "Maison connectée")),
    (("Appareil inconnu", "router", "TP-Link"), ("router", "Réseau")),
    (("Appareil inconnu", "", ""), ("unknown", "Autres")),
    (("Dupont", "", ""), ("unknown", "Autres")),
]
for entree, attendu in CAS:
    check(f"genre : {' / '.join(x for x in entree if x) or 'rien'} → {attendu[0]}, {attendu[1]}", g(*entree) == attendu)
check("genre : entrées abîmées sans erreur", genre.deviner(None, 12, ["x"]) == ("unknown", "Autres"))
check("genre : chaque icône et chaque famille existent dans l'interface", all(i in lan.ICONS and f in lan.CATS for _, i, f in genre.TABLE))
check("famille NetScan : même table", netscan._cat("PC exemple", "router", "TP-Link") == "Ordinateurs & serveurs" and netscan._cat("Harmony Hub") == "Maison connectée")
check("icône de l'inventaire : même table", lan._guess_icon({"name": "Google Home exemple", "ns_type": "tv", "vendor": ""}, None) == "speaker")
check("icône d'une machine suivie : son rôle, quel que soit son nom", [lan._guess_icon({"infra": i, "name": "x"}, None) for i in ("nas", "homelab", "clawhost", "ha", "box", "switch", "pc")]
      == ["nas", "server", "claw", "home", "router", "router", "pc"])

# --------------------------------------------------------------------------- liaison : ce que voit le switch compte
MAC = "00:11:22:33:44:55"


def lien(sw, ap=None, ov=None, **d):
    return lan.classify_link(dict({"mac": MAC, "name": "x"}, **d), None, ov, None, ap=ap, sw=sw)


check("liaison : vu seul sur un port du switch → câble, sûr", (lambda r: (r["type"], r["source"], r["confidence"]))(lien({"port": 8, "role": "direct", "others": 0})) == ("wired", "switch", "forte"))
check("liaison : vu avec d'autres sur un port → câble, moins sûr (un point d'accès peut être au bout)",
      (lambda r: (r["type"], r["confidence"]))(lien({"port": 8, "role": "partagé", "others": 2})) == ("wired", "moyenne"))
check("liaison : derrière le routeur ou le répéteur, le switch ne sait pas", all(lien({"port": 2, "role": r, "others": 9})["source"] == "indices" for r in ("routeur", "répéteur")))
check("liaison : adresse privée aléatoire sur un port partagé → le switch ne suffit pas", lan.classify_link({"mac": "02:11:22:33:44:55", "name": "x"}, None, None, None, sw={"port": 8, "role": "partagé", "others": 2})["source"] == "indices")
check("liaison : réglage manuel puis routeur passent avant le switch", lien({"port": 8, "role": "direct", "others": 0}, ov="wifi")["source"] == "manuel"
      and lien({"port": 8, "role": "direct", "others": 0}, ap={"node": "Répéteur", "wired": False})["source"] == "routeur")
check("liaison : sans relevé du switch, comme avant", lien(None)["source"] == "indices")

print(f"{n} tests passés.")
