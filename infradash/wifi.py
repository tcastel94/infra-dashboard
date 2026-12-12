"""Wi-Fi : point d'accès de chaque appareil (box ou répéteur AiMesh) — lecture seule.

Rôle : savoir, pour chaque appareil en Wi-Fi, à quel nœud du réseau AiMesh (routeur ASUS ou répéteur) il est accroché,
sur quelle bande et avec quel signal. Une fois par minute, le collecteur lit sur le routeur la liste des clients AiMesh
(/tmp/clientlist.json) et l'adresse MAC du routeur ; `parse` (pur : ni réseau, ni fichier, ni horloge) en tire
« client → nœud, bande, signal ». Rien n'est écrit dans VictoriaMetrics.

Lecture seule : une seule commande, la chaîne fixe `CMD`, sur l'hôte fixe `HOST` (l'adresse de la box dans KNOWN_IPS),
jamais un paramètre. Côté routeur, la clé n'ouvre que cette commande (« command="…" » imposée dans authorized_keys) :
aucune clé d'administration sans commande imposée.

Réglage (hors dépôt, mode 600 conseillé) :
  ~/.config/infradash/router.json   {"user": "…"}   compte SSH du routeur
  ~/.ssh/infradash_router           clé privée dédiée à cet usage
Sans fichier de réglage, le collecteur est « off » : aucun appareil n'a de point d'accès connu.

Intégration : loop("wifi", 60, wifi.run) ; état publié dans STATE slow.wifi. Un relevé plus vieux que FRESH_S secondes
n'est jamais présenté comme actuel : le point d'accès devient « à confirmer ».
"""
import json
import re

from .config import KNOWN_IPS

HOST = next(ip for ip, v in KNOWN_IPS.items() if v[0] == "box")
CMD = "cat /tmp/clientlist.json; echo; echo @@mac; nvram get lan_hwaddr"
SEP = "@@mac"                # sépare le JSON de la ligne donnant l'adresse MAC du routeur
MAX_CLIENTS = 500            # plafond de clients gardés par relevé

# Clés de bande du routeur → libellé affiché (table fixe : aucun texte du routeur n'est repris tel quel)
BANDS = ((re.compile(r"^2G$", re.I), "2,4 GHz"),
         (re.compile(r"^5G\d*$", re.I), "5 GHz"),
         (re.compile(r"^6G\d*$", re.I), "6 GHz"))
WIRED = "wired_mac"
_MAC = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")
_RSSI = re.compile(r"^-?\d{1,4}$")
_ECHEC = {"ok": False, "nodes": [], "clients": {}}


def _mac(v):
    """Adresse MAC en minuscules, ou None si elle n'a pas la forme attendue."""
    if not isinstance(v, str):
        return None
    v = v.strip().lower()
    return v if _MAC.match(v) else None


def _rssi(v):
    """Signal entier de -100 à -1, sinon None (le routeur écrit 0 quand le signal est inconnu)."""
    if isinstance(v, bool):
        return None
    if isinstance(v, str) and _RSSI.match(v.strip()):
        v = int(v.strip())
    if isinstance(v, int) and -100 <= v <= -1:
        return v
    return None


def _band(key):
    for rx, label in BANDS:
        if rx.match(key):
            return label
    return None


def _labels(macs, router):
    """Étiquettes des nœuds (macs triées) : « Box » si le routeur est identifié, sinon « Point d'accès N »."""
    if router not in macs:
        return {m: f"Point d'accès {i}" for i, m in enumerate(macs, 1)}
    others = [m for m in macs if m != router]
    out = {router: "Box"}
    for i, m in enumerate(others, 1):
        out[m] = "Répéteur" if len(others) == 1 else f"Répéteur {i}"
    return out


def parse(text):
    """Texte rendu par CMD → {"ok", "nodes": [{mac, label, wifi, wired}], "clients": {mac: {node, band, rssi, wired}}}.

    Ne lève jamais d'exception ; texte inexploitable → {"ok": False, "nodes": [], "clients": {}}.
    Un client vu par plusieurs nœuds ou à la fois en Wi-Fi et en filaire n'a qu'une entrée : la première rencontrée,
    nœuds par ordre de MAC, bandes dans l'ordre des clés puis « wired_mac » en dernier.
    """
    try:
        if not isinstance(text, str) or not text.strip():
            return dict(_ECHEC, nodes=[], clients={})
        lines = text.splitlines()
        cut = next((i for i, ln in enumerate(lines) if ln.strip() == SEP), None)
        body = lines if cut is None else lines[:cut]
        router = None
        if cut is not None:
            router = _mac(next((ln for ln in lines[cut + 1:] if ln.strip()), ""))
        data = json.loads("\n".join(body))
        if not isinstance(data, dict):
            return dict(_ECHEC, nodes=[], clients={})
        found = {}
        for raw, node in data.items():
            m = _mac(raw)
            if m and isinstance(node, dict):
                found.setdefault(m, node)
        macs = sorted(found)
        labels = _labels(macs, router)
        nodes = {m: {"mac": m, "label": labels[m], "wifi": 0, "wired": 0} for m in macs}
        clients = {}
        for m in macs:
            node = found[m]
            keys = [k for k in node if k != WIRED] + ([WIRED] if WIRED in node else [])
            for k in keys:
                group = node[k]
                if not isinstance(group, dict):
                    continue
                wired = k == WIRED
                band = None if wired else _band(str(k))
                for craw, info in group.items():
                    c = _mac(craw)
                    if not c or c in clients:
                        continue
                    if len(clients) >= MAX_CLIENTS:
                        break
                    rssi = None if wired or not isinstance(info, dict) else _rssi(info.get("rssi"))
                    clients[c] = {"node": labels[m], "band": band, "rssi": rssi, "wired": wired}
                    nodes[m]["wired" if wired else "wifi"] += 1
        return {"ok": True, "nodes": [nodes[m] for m in macs], "clients": clients}
    except Exception:  # noqa: BLE001 — le lecteur ne doit jamais faire tomber le collecteur
        return dict(_ECHEC, nodes=[], clients={})
