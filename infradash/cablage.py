"""Câblage réel : rattachement des appareils, mémoire, câbles des pièces et chemin d'une conversation — module pur.

@author : Jeff Pomponne

Rôle : dire par où chaque appareil du réseau local est branché (un port du switch, le Wi-Fi de la box, le répéteur), en
déduire les câbles à dessiner vers chaque pièce, et le chemin unique d'une conversation dans l'arbre du réseau. Aucune
lecture de machine, aucun fichier, aucune horloge : les relevés déjà publiés (switch, routeur, inventaire) arrivent en
paramètres, rien ne lève jamais d'exception (entrée abîmée → appareil ignoré).

Rattachement d'un appareil (spec § 5.3), dans l'ordre :
  1. lien du switch de rôle « direct » ou « partagé » → `switch` (avec son numéro de port) ;
  2. lien du switch de rôle « répéteur » → `repeater` ;
  3. client du routeur : Wi-Fi de la box → `box` ; Wi-Fi ou câble d'un autre nœud → `repeater` ; le câble de la box est
     ignoré : la box range parmi ses clients « filaires » tout ce qui est derrière ses ports, switch compris, et s'y fier
     tirerait un appareil du switch depuis la box ;
  4. lien du switch de rôle « routeur » → `box` (derrière le routeur) ;
  5. champ `ap` de l'inventaire, même règle que 3 (« Box » → `box`, « Répéteur… » → `repeater`) ;
  6. sinon inconnu (`None`).

Un relevé du switch n'est utilisable que s'il est configuré, frais et qu'au moins un port a le rôle « routeur » : le premier
relevé après un démarrage précède la première publication de l'inventaire, le routeur n'y est pas encore reconnu et tout ce
qui est derrière lui paraîtrait « partagé » sur son port ; ce relevé est donc ignoré (sources 1, 2 et 4). Un relevé du
routeur non configuré ou non frais est ignoré de la même façon (source 3).

Mémoire : `remember` garde le dernier rattachement connu de chaque appareil, remplacé seulement par un rattachement connu
plus récent, jamais retiré. Les câbles d'une pièce (`room_cables`, spec § 5.4) sont l'ensemble des rattachements de tous ses
appareils, dans l'ordre switch, box, répéteur ; une pièce sans rattachement connu a un seul câble « box » à confirmer.

Chemin (`route`, spec § 5.5) : le squelette (`PARENT`) plus les pièces (parent d'une pièce = son rattachement) forment un
arbre dont la racine est la box ; le chemin entre deux bouts est unique.
"""

VIAS = ("switch", "box", "repeater")
PARENT = {"internet": "box", "nas": "box", "switch": "box", "homelab": "switch", "clawhost": "switch", "ha": "switch",
          "repeater": "switch"}
RACINE = "box"
BOX = "Box"   # libellé du nœud routeur dans wifi.snapshot()


def _dict(x):
    return x if isinstance(x, dict) else {}


def switch_usable(sw):
    """Relevé du switch digne de confiance : configuré, frais, et au moins un port de rôle « routeur »."""
    sw = _dict(sw)
    if not sw.get("configured") or not sw.get("fresh"):
        return False
    return any(_dict(v).get("role") == "routeur" for v in _dict(sw.get("links")).values())


def _wifi_ok(wifi):
    wifi = _dict(wifi)
    return bool(wifi.get("configured") and wifi.get("fresh"))


def _via_node(node, wired):
    """Rattachement d'après un nœud AiMesh : Wi-Fi de la box → box ; autre nœud → répéteur ; câble de la box → inconnu."""
    if not isinstance(node, str) or not node:
        return None
    if node == BOX:
        return None if wired else {"via": "box", "port": None}
    return {"via": "repeater", "port": None}


def attach_one(mac, ap, sw, wifi, wired=False):
    """Rattachement connu d'un appareil, `{"via", "port"}`, ou `None`."""
    if not isinstance(mac, str) or not mac:
        return None
    link = None
    if switch_usable(sw):
        link = _dict(_dict(_dict(sw).get("links")).get(mac)) or None
    role = link.get("role") if link else None
    if role in ("direct", "partagé"):
        port = link.get("port")
        return {"via": "switch", "port": port if isinstance(port, int) and not isinstance(port, bool) else None}
    if role == "répéteur":
        return {"via": "repeater", "port": None}
    if _wifi_ok(wifi):
        c = _dict(_dict(_dict(wifi).get("clients")).get(mac))
        if c:
            r = _via_node(c.get("node"), bool(c.get("wired")))
            if r:
                return r
    if role == "routeur":
        return {"via": "box", "port": None}
    if isinstance(ap, str) and ap not in ("", "?"):
        return _via_node(ap, bool(wired))
    return None


def attach_all(devices, sw, wifi):
    """Rattachements connus de l'inventaire (`lan.roster()`) : `{mac: {"via", "port"}}`."""
    out = {}
    if not isinstance(devices, (list, tuple)):
        return out
    for d in devices:
        if not isinstance(d, dict):
            continue
        mac = d.get("mac")
        r = attach_one(mac, d.get("ap"), sw, wifi, wired=(d.get("conn") == "wired"))
        if r:
            out[mac] = r
    return out


def remember(mem, cur):
    """Met la mémoire à jour en place : un rattachement connu remplace l'ancien, un `None` ne remplace rien."""
    if isinstance(mem, dict) and isinstance(cur, dict):
        for mac, a in cur.items():
            if a:
                mem[mac] = a
    return mem


def room_cables(isl, attach):
    """Câbles de chaque pièce : `{"lan3": {"vias": ["switch", "box"], "ports": [8], "unsure": False}}`."""
    attach = _dict(attach)
    out = {}
    for i in isl if isinstance(isl, (list, tuple)) else []:
        if not isinstance(i, dict) or not isinstance(i.get("id"), str):
            continue
        vias, ports = set(), set()
        devs = i.get("devices")
        for d in devs if isinstance(devs, (list, tuple)) else []:
            did = _dict(d).get("id")
            a = _dict(attach.get(did)) if isinstance(did, str) else {}
            if a.get("via") in VIAS:
                vias.add(a["via"])
                if a["via"] == "switch" and isinstance(a.get("port"), int):
                    ports.add(a["port"])
        if vias:
            out[i["id"]] = {"vias": [v for v in VIAS if v in vias], "ports": sorted(ports), "unsure": False}
        else:
            out[i["id"]] = {"vias": ["box"], "ports": [], "unsure": True}
    return out


def _up(node, via):
    """Nœud et ses ancêtres jusqu'à la racine, ou `[]` si le nœud est inconnu."""
    if not isinstance(node, str):
        return []
    chain = [node]
    if node in PARENT:
        pass
    elif isinstance(node, str) and node.startswith("lan") and via in VIAS:
        chain.append(via)
        node = via
    elif node != RACINE:
        return []
    while node != RACINE:
        node = PARENT.get(node)
        if node is None:
            return []
        chain.append(node)
    return chain


def route(a, b, via=None):
    """Chemin unique entre deux nœuds de l'arbre ; `via` sert quand `b` est une pièce `lanN`. Inconnu → `[]`."""
    via = via if isinstance(via, str) else None
    ca, cb = _up(a, via), _up(b, via)
    if not ca or not cb:
        return []
    common = next((n for n in ca if n in cb), None)
    if common is None:
        return []
    return ca[:ca.index(common) + 1] + list(reversed(cb[:cb.index(common)]))
