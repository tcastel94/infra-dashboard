"""Pilote : enquête automatique en lecture seule sur un conteneur (relevé, logs d'erreur Loki, contexte de la décision).

@author : Jeff Pomponne

L'enquête ne lance aucune commande sur aucune machine : elle lit le relevé déjà en mémoire (`containers`), le contexte déjà construit
par la boucle du pilote (`ctx`) et, au plus, une requête Loki fixe du catalogue de `logs_ai` (la même que `night.log_extracts`).
Les lignes de log sont du contenu non fiable : elles restent des données (liste de chaînes, 300 caractères au plus, secrets masqués),
jamais interprétées. Le résultat va dans le journal des décisions et dans l'état du pilote, jamais dans un message Telegram.
"""
import math

from .util import redact

ENQUETE_LINES = 8     # lignes de journal gardées
LINE_MAX = 300        # longueur maximale d'une ligne gardée
_NOMBRE = (int, float)


def fetch_loki(name):
    """Lignes d'erreur des 24 dernières heures du conteneur : requête fixe `erreurs` du catalogue de logs_ai (délai HTTP de 45 s,
    `logs_ai.HTTP_TIMEOUT`). Lève en cas d'échec ; l'appelant le traite."""
    from . import logs_ai
    res = logs_ai.run_query("erreurs", name, "tous", "24h")
    return list(res.get("lines") or [])


def _texte(v, n):
    return v[:n] if isinstance(v, str) else None


def _scalaire(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, _NOMBRE):
        return v if math.isfinite(v) else None
    return _texte(v, 60)


def _contexte(ctx, host):
    """Phrases tirées du contexte de décision : tâche planifiée, parité, épisode collectif. Une clé absente ne dit rien."""
    ctx = ctx if isinstance(ctx, dict) else {}
    out = []
    if ctx.get("job_now"):
        out.append(f"Tâche planifiée en cours sur la machine : {str(ctx['job_now'])[:120]}")
    parity = ctx.get("parity")
    if host == "nas" and isinstance(parity, str) and parity not in ("aucun", "inconnu"):
        out.append(f"Contrôle de parité : {parity[:60]}")
    if ctx.get("mass") is True:
        out.append("Épisode collectif en cours : plusieurs conteneurs de la machine ont changé d'état en quelques minutes")
    return out


def enquete(host, name, now, containers, ctx, fetch_logs=None):
    """Relevé du conteneur + lignes d'erreur expurgées + contexte. Ne lève jamais. `fetch_logs(name) -> list[str]` est injecté par les
    tests ; par défaut, Loki. Conteneur absent du relevé : état « inconnu »."""
    c = next((x for x in containers if isinstance(x, dict) and x.get("name") == name), None) if isinstance(containers, list) else None
    c = c or {}
    contexte = _contexte(ctx, host)
    logs = []
    try:
        brut = (fetch_logs or fetch_loki)(name)
        if not isinstance(brut, (list, tuple)):
            raise TypeError("logs de forme inattendue")
        logs = [redact(x if isinstance(x, str) else str(x))[:LINE_MAX] for x in brut[:ENQUETE_LINES]]   # masquer avant de couper
        if not logs:
            contexte.append("Aucune ligne d'erreur dans les logs des dernières 24 h")
    except Exception:  # noqa — Loki arrêté ou muet, conteneur sans logs : jamais bloquant
        logs = []
        contexte.append("Logs indisponibles")
    since = c.get("started") if c.get("started") is not None else c.get("created")
    return {"t": now, "host": host, "name": name, "state": _texte(c.get("state"), 40) or "inconnu", "health": _texte(c.get("health"), 40) or None,
            "restarts": c.get("restarts") if isinstance(c.get("restarts"), _NOMBRE) and not isinstance(c.get("restarts"), bool) else None,
            "image": _texte(c.get("image"), 200), "since": _scalaire(since), "logs": logs, "contexte": contexte}
