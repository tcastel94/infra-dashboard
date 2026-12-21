"""Switch D-Link DGS-1100-16 : débits, table MAC et rôle des ports (SNMP v2c) — lecture seule.

Rôle : relever le switch toutes les 15 s, calculer le débit de chaque port, le rôle du port (routeur, répéteur, machine,
appareils, inconnu, silencieux, éteint) et le port de chaque appareil. Cette partie du module est PURE : ni réseau, ni
horloge, ni état global ; le relevé SNMP (`snmp.py`) et la publication viennent ensuite. Rien n'est écrit dans
VictoriaMetrics.

Lecture seule : hôte fixe `HOST` (entrée « switch » de KNOWN_IPS), port UDP 161, jamais un paramètre ; seules les requêtes
GetRequest et GetNextRequest existent dans `snmp.py`.

Réglage (hors dépôt, mode 600 conseillé) :
  ~/.config/infradash/switch.json   {"community": "…"}   communauté SNMP v2c en lecture seule
Sans fichier de réglage, le collecteur est « off ». La communauté n'apparaît que dans les datagrammes envoyés au switch :
ni dans l'état publié, ni dans le journal, ni dans un message d'erreur.

Intégration : loop("switch", 15, switch.run) ; état publié dans STATE slow.switch.
"""
import json
import os
import re

from .config import KNOWN_IPS

HOST = next(ip for ip, v in KNOWN_IPS.items() if v[0] == "switch")
PORT = 161
CFG_FILE = os.environ.get("INFRADASH_SWITCH_FILE", os.path.expanduser("~/.config/infradash/switch.json"))

FAST_S = 15                  # période du relevé rapide (état des ports, compteurs)
SLOW_EVERY = 4               # relevé lent (noms, table MAC) : un passage rapide sur 4
STALE_S = 45                 # relevé plus vieux : débits inconnus (None)
DOWN_S = 180                 # relevé plus vieux : « injoignable »
ERR_WINDOW_S = 3600          # fenêtre de comptage des erreurs de réception
ERR_JOURNAL_MIN = 10         # nouvelles erreurs sur la fenêtre à partir desquelles un évènement est écrit
RATE_CEIL = 1.05             # plafond de débit = vitesse du port × 1,05
WALK_MAX_ROWS = 2048         # plafond de lignes par parcours de table
WALK_MAX_S = 5.0             # plafond de durée par parcours de table
TIMEOUT_S = 2.0              # délai d'une requête, avec 1 nouvelle tentative
RETRIES = 1
LABEL_MAX = 32               # longueur maximale d'un libellé de port
DESCR_MAX = 64               # longueur maximale de sysDescr gardée

_IF = (1, 3, 6, 1, 2, 1, 2, 2, 1)
SYS_DESCR = (1, 3, 6, 1, 2, 1, 1, 1, 0)
SYS_UPTIME = (1, 3, 6, 1, 2, 1, 1, 3, 0)
IF_DESCR = _IF + (2,)
IF_SPEED = _IF + (5,)
IF_OPER = _IF + (8,)
IF_IN = _IF + (10,)
IF_IN_ERR = _IF + (14,)
IF_OUT = _IF + (16,)
BASE_PORT = (1, 3, 6, 1, 2, 1, 17, 1, 4, 1, 2)            # dot1dBasePortIfIndex : port du pont → interface
FDB_PORT = (1, 3, 6, 1, 2, 1, 17, 4, 3, 1, 2)             # dot1dTpFdbPort : MAC → port du pont
QFDB_PORT = (1, 3, 6, 1, 2, 1, 17, 7, 1, 2, 2, 1, 2)      # dot1qTpFdbPort : FDB + MAC → port du pont

ERR_CFG = "communauté illisible dans switch.json"
_COMMUNITY = re.compile(r"[\x21-\x7e]{1,64}")
_PORT_END = re.compile(r"(\d+)\s*$")
_MACHINES = {"nas", "homelab", "clawhost", "ha"}          # valeurs « infra » de l'inventaire qui sont des machines


def load_cfg():
    """(config, erreur) — config = {"community"} ; (None, None) sans fichier ; (None, message) sinon.
    Le message ne contient jamais la valeur lue."""
    try:
        with open(CFG_FILE, encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError):
        return None, ERR_CFG
    c = d.get("community") if isinstance(d, dict) else None
    if not isinstance(c, str) or not _COMMUNITY.fullmatch(c):
        return None, ERR_CFG
    return {"community": c}, None


def clean_descr(v):
    """sysDescr (bytes ou str) → caractères imprimables, espaces réduits, 64 caractères au plus ; autre type → ''."""
    if isinstance(v, (bytes, bytearray)):
        v = bytes(v).decode("utf-8", "replace")
    if not isinstance(v, str):
        return ""
    v = "".join(c if c.isprintable() else (" " if c.isspace() else "") for c in v)
    return " ".join(v.split())[:DESCR_MAX]


def port_number(descr, ifindex):
    """Numéro affiché du port : nombre final de ifDescr (1 à 999), sinon l'ifIndex."""
    m = _PORT_END.search(descr) if isinstance(descr, str) else None
    if m and 1 <= int(m.group(1)) <= 999:
        return int(m.group(1))
    return ifindex


def rate_mbps(prev, cur, dt, speed_mbps, rebooted):
    """Débit en Mb/s entre deux relevés d'un compteur d'octets 32 bits (tour de compteur géré), arrondi à 3 décimales.
    None si un relevé manque, après un redémarrage, si dt est hors de ]0 ; STALE_S], ou si le résultat dépasse
    1,05 × la vitesse du port (vitesse inconnue ou 0 : pas de plafond)."""
    if rebooted or prev is None or cur is None or not 0 < dt <= STALE_S:
        return None
    mbps = ((cur - prev) % 2 ** 32) * 8 / dt / 1e6
    if speed_mbps and mbps > speed_mbps * RATE_CEIL:
        return None
    return round(mbps, 3)


def fdb_map(rows, root, index_len, base, numbers):
    """Table MAC → {mac: numéro de port affiché}. `rows` = [(oid, port du pont)] sous `root` ; `index_len` = 6 (FDB_PORT)
    ou 7 (QFDB_PORT, dont le premier nombre est le numéro de FDB). `base` : port du pont → ifIndex ; `numbers` :
    ifIndex → numéro affiché. Une entrée abîmée (OID hors racine, index de longueur inattendue, nombre > 255, port du
    pont 0 ou inconnu) est ignorée, le reste est gardé."""
    out = {}
    n = len(root)
    for oid, bport in rows:
        if not isinstance(oid, tuple) or oid[:n] != root or len(oid) - n != index_len:
            continue
        mac = oid[-6:]
        if not all(isinstance(x, int) and 0 <= x <= 255 for x in oid[n:]):
            continue
        if isinstance(bport, bool) or not isinstance(bport, int) or bport == 0 or bport not in base:
            continue
        num = numbers.get(base[bport])
        if num is not None:
            out[":".join("%02x" % x for x in mac)] = num
    return out


def _mac(v):
    return v.strip().lower() if isinstance(v, str) else None


def context(inventory, nodes):
    """Ce que l'on sait des adresses MAC : routeur, répéteurs, machines, appareils connus, noms et pièces.
    `inventory` : liste d'appareils (dicts, éléments invalides tolérés) ou None ; `nodes` : {mac de nœud: libellé Wi-Fi}
    (« Box », « Répéteur », « Répéteur 2 », « Point d'accès N ») ou None."""
    ctx = {"router": set(), "repeaters": set(), "machines": set(), "known": set(), "names": {}}
    for d in inventory if isinstance(inventory, list) else []:
        mac = _mac(d.get("mac")) if isinstance(d, dict) else None
        if not mac:
            continue
        infra = d.get("infra")
        if infra == "box":
            ctx["router"].add(mac)
        if infra in _MACHINES:
            ctx["machines"].add(mac)
        if d.get("known"):
            ctx["known"].add(mac)
        ctx["names"][mac] = {"name": str(d.get("name") or ""), "room": str(d.get("room") or "")}
    for mac, label in (nodes.items() if isinstance(nodes, dict) else []):
        mac, label = _mac(mac), str(label or "")
        if not mac:
            continue
        if label == "Box":
            ctx["router"].add(mac)
        elif label.startswith("Répéteur"):
            ctx["repeaters"].add(mac)
    return ctx


def port_roles(port_macs, up, ctx):
    """{port: rôle} — None (éteint, ou absent de `up`), « routeur », « répéteur », « machine », « appareils », « inconnu »,
    « silencieux ». Priorité dans cet ordre."""
    roles = {}
    for port in set(port_macs) | set(up):
        if not up.get(port):
            roles[port] = None
            continue
        macs = set(port_macs.get(port, ()))
        if macs & ctx["router"]:
            roles[port] = "routeur"
        elif macs & ctx["repeaters"]:
            roles[port] = "répéteur"
        elif macs & ctx["machines"]:
            roles[port] = "machine"
        elif macs & ctx["known"]:
            roles[port] = "appareils"
        elif macs:
            roles[port] = "inconnu"
        else:
            roles[port] = "silencieux"
    return roles


def device_links(port_macs, roles, ctx):
    """{mac: {"port", "role": direct | partagé | routeur | répéteur, "others"}} pour les MAC des ports dont le rôle n'est pas
    None. « direct » : seule adresse du port, ou celle qui donne son rôle au port routeur / répéteur. Sans contexte, un
    port à plusieurs adresses ne donne jamais « direct »."""
    out = {}
    for port, macs in port_macs.items():
        role = roles.get(port)
        if role is None:
            continue
        macs = sorted(set(macs))
        owners = ctx["router"] if role == "routeur" else ctx["repeaters"] if role == "répéteur" else None
        for mac in macs:
            if owners is not None:
                kind = "direct" if mac in owners else role
            else:
                kind = "direct" if len(macs) == 1 else "partagé"
            out[mac] = {"port": port, "role": kind, "others": len(macs) - 1}
    return out


def port_label(role, macs, ctx):
    """Libellé court du port (32 caractères au plus), calculé côté serveur."""
    macs = sorted(set(macs))
    names = ctx["names"]

    def name(m):
        return names.get(m, {}).get("name") or "Inconnu"
    if role is None:
        return "Éteint"
    if role == "routeur":
        return "Routeur"
    if role == "répéteur":
        return "Répéteur"
    if role == "silencieux":
        return "Silencieux"
    if role == "machine":
        first = next((m for m in macs if m in ctx["machines"]), None)
        txt = name(first) if first else "Inconnu"
    elif role == "appareils":
        if len(macs) == 1:
            txt = name(macs[0])
        else:
            rooms = {names.get(m, {}).get("room", "") for m in macs}
            same = len(rooms) == 1 and "" not in rooms
            txt = f"{next(iter(rooms))} · {len(macs)}" if same else f"{len(macs)} appareils"
    else:
        txt = "Inconnu" if len(macs) <= 1 else f"{len(macs)} adresses inconnues"
    return txt[:LABEL_MAX]
