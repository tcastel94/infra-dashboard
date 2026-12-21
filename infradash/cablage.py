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

Mesures des câbles (spec § 6) : le switch publie des Mb/s vus de lui-même (`rx_mbps` = reçu par le switch sur ce port) ;
`switch_rates` les convertit en octets/s (× `MBPS`) et juge seule leur fraîcheur à partir de l'heure courante qu'on lui
passe : relevé de plus de `STALE_S` secondes, daté de plus de `AHEAD_S` secondes après l'heure courante, ou statut autre
que « ok » → débits `None` (« à confirmer », jamais 0).
`orient` ramène un port au sens d'une piste (`ab` = du bout `a` vers le bout `b`), `switch_block` donne l'état publié des
ports (sans aucune MAC), `na_strand` le brin gris « non attribué » d'un câble mesuré.
"""
import math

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


# --------------------------------------------------------------------------- mesures des câbles (spec § 6)
MBPS = 125_000              # 1 Mb/s en octets par seconde
STALE_S = 45                # égal à switch.STALE_S : relevé plus vieux → débits inconnus
AHEAD_S = 5                 # relevé daté d'au plus 5 s après l'heure courante : frais (léger décalage d'horloge)
DEFAULT_SPEED_MBPS = 1000   # vitesse d'un port inconnue (ou 0) : 1 Gb/s


def _amount(x):
    """Nombre fini et positif, arrondi à l'entier, ou None (booléen, texte, négatif, infini, NaN, trop grand)."""
    try:
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x < 0:
            return None
        return round(x)
    except (OverflowError, ValueError):
        return None


def _bytes(mbps):
    """Mb/s → octets/s (entier), ou None."""
    try:
        if isinstance(mbps, bool) or not isinstance(mbps, (int, float)) or not math.isfinite(mbps) or mbps < 0:
            return None
        return _amount(mbps * MBPS)
    except (OverflowError, ValueError):
        return None


def _speed(x):
    """Vitesse d'un port en Mb/s (nombre fini strictement positif), ou None si elle est inconnue."""
    v = _amount(x)
    return v if v else None


def _fresh(state, now):
    """Vrai si l'état du switch a le statut « ok » et date d'au plus STALE_S secondes avant `now`. Un relevé daté d'au plus
    AHEAD_S secondes après `now` (publié entre la lecture de l'horloge et celle de l'état, léger décalage) est frais ; plus
    loin dans le futur, l'heure n'est pas digne de confiance : pas frais."""
    t = state.get("t")
    if state.get("status") != "ok" or isinstance(t, bool) or isinstance(now, bool):
        return False
    try:
        return isinstance(t, (int, float)) and isinstance(now, (int, float)) and math.isfinite(t) and math.isfinite(now) \
            and -AHEAD_S <= now - t <= STALE_S
    except OverflowError:
        return False


def _ports(state):
    """Ports lisibles de l'état du switch, triés par numéro (entier) ; un numéro en double : le premier gagne."""
    out = {}
    raw = state.get("ports")
    for p in raw if isinstance(raw, list) else []:
        if not isinstance(p, dict):
            continue
        n = p.get("n")
        if isinstance(n, int) and not isinstance(n, bool) and n not in out:
            out[n] = p
    return [out[n] for n in sorted(out)]


def switch_rates(state, now):
    """Débits des ports allumés, en octets/s vus du switch : `{n: {"rx", "tx", "cap", "role", "macs"}}`.

    `rx` = reçu par le switch sur ce port ; `rx`/`tx` valent None si le relevé a plus de STALE_S secondes (ou est daté de
    plus de AHEAD_S secondes après `now`), si son statut n'est pas « ok » ou si le switch ne les a pas calculés. `cap` :
    vitesse du port (inconnue ou 0 → DEFAULT_SPEED_MBPS).
    Les ports, rôles et MAC d'un relevé périmé restent (les câbles déjà connus gardent leur numéro de port)."""
    state = _dict(state)
    fresh = _fresh(state, now)
    out = {}
    for p in _ports(state):
        if p.get("up") is not True:
            continue
        macs = p.get("macs")
        role = p.get("role")
        out[p["n"]] = {"rx": _bytes(p.get("rx_mbps")) if fresh else None, "tx": _bytes(p.get("tx_mbps")) if fresh else None,
                       "cap": (_speed(p.get("speed_mbps")) or DEFAULT_SPEED_MBPS) * MBPS,
                       "role": role if isinstance(role, str) else None,
                       "macs": [m for m in macs if isinstance(m, str)] if isinstance(macs, list) else []}
    return out


def switch_block(state, now):
    """État publié du switch dans la carte : `{"state": "ok" | "stale" | "off", "ports": [{"n", "up", "label", "role",
    "speed", "rx", "tx"}]}`, ports triés par numéro, aucune MAC. `speed` en Mb/s (None si inconnue), `rx`/`tx` en octets/s
    vus du switch (None sur un port éteint ou un relevé qui n'est pas frais). « off » : aucun port connu (switch non
    configuré ou jamais relevé) ; « stale » : relevé périmé ou en erreur."""
    state = _dict(state)
    ports = _ports(state)
    if not ports:
        return {"state": "off", "ports": []}
    fresh = _fresh(state, now)
    out = []
    for p in ports:
        up = p.get("up") is True
        label, role = p.get("label"), p.get("role")
        out.append({"n": p["n"], "up": up, "label": label if isinstance(label, str) else "", "role": role if isinstance(role, str) else None,
                    "speed": _speed(p.get("speed_mbps")), "rx": _bytes(p.get("rx_mbps")) if fresh and up else None,
                    "tx": _bytes(p.get("tx_mbps")) if fresh and up else None})
    return {"state": "ok" if fresh else "stale", "ports": out}


def orient(a, b, rate):
    """(ab, ba) d'un port du switch dans le sens de la piste `a-b` : bout `a` = switch → (émis, reçu) du switch ; bout `b` =
    switch → (reçu, émis). Un débit inconnu ou abîmé vaut None ; une piste sans bout switch donne (None, None)."""
    rate = _dict(rate)
    rx, tx = _amount(rate.get("rx")), _amount(rate.get("tx"))
    if b == "switch":
        return rx, tx
    if a == "switch":
        return tx, rx
    return None, None


def na_strand(meas, att_ab, att_ba, est):
    """Brin gris « non attribué » d'un câble mesuré : `{"proto": "na", "ab", "ba", "est"}`, chaque sens = mesure − attribué,
    jamais négatif ; None si la mesure manque (un sens inconnu suffit) ou si les deux sens valent 0. Un attribué abîmé
    compte pour 0 ; `est` est repris tel quel."""
    meas = _dict(meas)
    m_ab, m_ba = _amount(meas.get("ab")), _amount(meas.get("ba"))
    if m_ab is None or m_ba is None:
        return None
    ab = max(0, m_ab - (_amount(att_ab) or 0))
    ba = max(0, m_ba - (_amount(att_ba) or 0))
    if ab == 0 and ba == 0:
        return None
    return {"proto": "na", "ab": ab, "ba": ba, "est": bool(est)}
