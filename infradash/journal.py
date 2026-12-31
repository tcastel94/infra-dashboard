"""Résumé du journal : les centaines d'événements d'une journée repliés en quelques lignes lisibles.

* Fenêtre : 24 h glissantes, sur les événements gardés en mémoire (state.py en conserve 3 000).
* Bruit replié en une ligne de compteurs : scans du réseau, connexions / déconnexions Tailscale, ouvertures et
  résolutions d'alertes (la file « À faire » les porte déjà).
* Rafales de conteneurs (« X a redémarré », « X : running → exited », « Nouveau conteneur : X ») : les événements
  d'un même type espacés de moins de 15 min forment une seule ligne « N conteneurs relancés entre 04:00 et 04:08 ».
* Répétitions (même machine, même titre aux chiffres près) : « titre ×N », première et dernière occurrence.
* Le reste est gardé tel quel ; les lignes sont triées de la plus récente à la plus ancienne, 12 au plus.
"""
import re
import time
import unicodedata

from .state import STATE
from .util import TZ

WINDOW_S = 24 * 3600
BURST_GAP_S = 15 * 60
MAX_LINES = 12
LEVEL_RANK = {"info": 0, "ok": 0, "warn": 1, "crit": 2}
NOISE = [(re.compile(r"^Scan du réseau"), "scans du réseau"),
         (re.compile(r"(connecté|déconnecté)$"), "connexions Tailscale"),
         (re.compile(r"^(Nouvelle alerte|Alerte résolue|Alerte aggravée) :"), "alertes ouvertes ou résolues")]
BURSTS = [(re.compile(r"^(.+) a redémarré$"), "conteneurs relancés"), (re.compile(r"^Conteneur recréé : (.+)$"), "conteneurs recréés"), (re.compile(r"^(.+) : running → exited$"), "conteneurs arrêtés"),
          (re.compile(r"^(.+) : exited → running$"), "conteneurs revenus en ligne"), (re.compile(r"^(.+) : \S+ → \S+$"), "conteneurs qui ont changé d'état"),
          (re.compile(r"^Nouveau conteneur : (.+)$"), "conteneurs vus comme nouveaux"), (re.compile(r"^Conteneur (?:disparu|supprimé) : (.+)$"), "conteneurs supprimés"),
          (re.compile(r"^(.+ \(\d+\)) ne répond plus$"), "services qui ne répondent plus"), (re.compile(r"^(.+ \(\d+\)) répond$"), "services qui répondent de nouveau"),
          (re.compile(r"^([a-z0-9.-]+\.[a-z]{2,}) en erreur \("), "domaines publics en erreur"), (re.compile(r"^([a-z0-9.-]+\.[a-z]{2,}) de nouveau (?:joignable|en ligne)"), "domaines publics revenus")]
SEV = {"crit": 3, "warn": 2}


def _weight(line):
    """Ce qui mérite une ligne : la gravité d'abord, puis l'ampleur (rafale, répétitions), puis la fraîcheur."""
    return (SEV.get(line["level"], 1) * 100 + min(line["n"], 60), line["t"])


def _norm(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"\d+", "#", s)).strip()[:90]


def _hm(t):
    return time.strftime("%H:%M", time.localtime(t))


def build(now=None, events=None, window_s=WINDOW_S, max_lines=MAX_LINES):
    """Sans argument : résumé des 24 dernières heures. `events`, `window_s` et `max_lines` permettent à l'opérateur de nuit
    (night.py) de replier de la même façon une fenêtre quelconque du journal, [now - window_s, now]."""
    now = now or time.time()
    evs = [e for e in (STATE.recent_events(3000) if events is None else events)
           if isinstance(e, dict) and now - window_s < (e.get("t") or 0) <= now]
    evs.sort(key=lambda e: e.get("t") or 0)
    noise, bursts, groups = {}, {}, {}
    for e in evs:
        title = e.get("title") or ""
        lab = next((lab for rx, lab in NOISE if rx.search(title)), None)
        if lab and (lab != "connexions Tailscale" or e.get("host") == "tailscale"):
            noise[lab] = noise.get(lab, 0) + 1
            continue
        hit = next(((rx.match(title), verb) for rx, verb in BURSTS if rx.match(title)), None)
        if hit and hit[0]:
            name, verb = hit[0].group(1), hit[1]
            chain = bursts.setdefault(verb, [])
            if chain and e["t"] - chain[-1]["t_end"] <= BURST_GAP_S:
                b = chain[-1]
                b["t_end"], b["n"] = e["t"], b["n"] + 1
                b["names"].append(name)
                b["level"] = max(b["level"], e.get("level") or "info", key=lambda l: LEVEL_RANK.get(l, 0))
            else:
                chain.append({"t0": e["t"], "t_end": e["t"], "n": 1, "names": [name], "level": e.get("level") or "info", "host": e.get("host") or "",
                              "verb": verb, "title": title, "detail": e.get("detail") or ""})
            continue
        k = (e.get("host") or "", _norm(title))
        g = groups.get(k)
        if g:
            g["t_end"], g["n"] = e["t"], g["n"] + 1
            g["detail"] = e.get("detail") or g["detail"]
            g["level"] = max(g["level"], e.get("level") or "info", key=lambda l: LEVEL_RANK.get(l, 0))
            g["title"] = title
        else:
            groups[k] = {"t0": e["t"], "t_end": e["t"], "n": 1, "level": e.get("level") or "info", "host": e.get("host") or "", "title": title,
                         "detail": e.get("detail") or ""}

    lines = []
    for chain in bursts.values():
        for b in chain:
            if b["n"] >= 3:
                names = sorted(set(b["names"]))
                lines.append({"t": b["t_end"], "t0": b["t0"], "n": b["n"], "level": b["level"], "host": b["host"], "kind": "burst", "verb": b["verb"], "names": names,
                              "title": f"{b['n']} {b['verb']} entre {_hm(b['t0'])} et {_hm(b['t_end'])}",
                              "detail": ", ".join(names[:8]) + (f" et {len(names) - 8} autres" if len(names) > 8 else "")})
            else:
                lines.append({"t": b["t_end"], "t0": b["t0"], "n": b["n"], "level": b["level"], "host": b["host"], "kind": "event", "verb": b["verb"],
                              "names": sorted(set(b["names"])), "title": b["title"] if b["n"] == 1 else f"{b['n']} {b['verb']}", "detail": b["detail"] if b["n"] == 1 else ", ".join(b["names"])})
    for g in groups.values():
        if g["n"] >= 2:
            lines.append({"t": g["t_end"], "t0": g["t0"], "n": g["n"], "level": g["level"], "host": g["host"], "kind": "repeat",
                          "title": f"{g['title']} ×{g['n']}", "detail": f"première {_hm(g['t0'])}, dernière {_hm(g['t_end'])}" + (f" · {g['detail']}" if g["detail"] else "")})
        else:
            lines.append({"t": g["t_end"], "t0": g["t0"], "n": 1, "level": g["level"], "host": g["host"], "kind": "event", "title": g["title"], "detail": g["detail"]})
    kept = sorted(lines, key=_weight, reverse=True)[:max_lines]   # les plus graves et les plus amples d'abord…
    kept.sort(key=lambda l: -l["t"])                                # … affichées de la plus récente à la plus ancienne
    for l in kept:
        l["detail"] = str(l["detail"] or "")[:300]
    return {"t": now, "window_h": window_s // 3600, "n_events": len(evs), "n_lines": len(lines), "lines": kept,
            "noise": [{"label": k, "n": v} for k, v in sorted(noise.items(), key=lambda kv: -kv[1])],
            "n_noise": sum(noise.values()), "tz": datetime_tz()}


def datetime_tz():
    try:
        return str(TZ)
    except Exception:  # noqa
        return ""


def run():
    STATE.set("derived", "digest", build())
