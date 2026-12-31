#!/usr/bin/env python3
"""Tri des CVE OpenSSH selon la distribution : exemples écrits à la main, aucune machine ni API contactée."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from infradash import distro  # noqa: E402

UB, DEB = "Ubuntu:26.04:LTS", "Debian:13"
n = 0


def ok(cond, label):
    global n
    if not cond:
        sys.exit(f"ÉCHEC : {label}")
    n += 1


def rec(eco, fixed=None, name="openssh"):
    ev = [{"introduced": "0"}] + ([{"fixed": fixed}] if fixed else [])
    return {"affected": [{"package": {"ecosystem": eco, "name": name}, "ranges": [{"type": "ECOSYSTEM", "events": ev}]}]}


B_UB, B_DEB = "SSH-2.0-OpenSSH_10.2p1 Ubuntu-2ubuntu3.8", "SSH-2.0-OpenSSH_10.0p2 Debian-7+deb13u4"
ok(distro.parse_banner(B_UB) == (UB, "1:10.2p1-2ubuntu3.8", "Ubuntu"), "bannière Ubuntu")
ok(distro.parse_banner(B_DEB) == (DEB, "1:10.0p1-7+deb13u4", "Debian"), "bannière Debian (10.0p2 annoncé, paquet 10.0p1)")
for b in (None, "", "SSH-2.0-OpenSSH_10.2", "SSH-2.0-dropbear_2024.86", "SSH-2.0-OpenSSH_9.9p1 Ubuntu-3ubuntu3", "SSH-2.0-OpenSSH_10.0p2 Debian-7"):
    ok(distro.parse_banner(b) is None, f"bannière non exploitable : {b}")

base = {(UB, "CVE-1"): rec(UB, "1:10.2p1-2ubuntu3.4"), (UB, "CVE-2"): rec(UB, "1:10.2p1-2ubuntu3.9"), (UB, "CVE-3"): rec(UB),
        (UB, "CVE-4"): rec(UB, name="openssh-ssh1"), (UB, "CVE-5"): {},
        (DEB, "CVE-1"): rec(DEB, "1:10.0p1-7+deb13u3"), (DEB, "CVE-2"): rec(DEB, "1:10.0p1-7+deb13u5")}
get = lambda eco, c: base.get((eco, c))  # noqa: E731
t = distro.triage(B_UB, ["CVE-1", "CVE-2", "CVE-3", "CVE-4", "CVE-5", "CVE-6", "CVE-2023-51767"], get)
ok(t["fixed"] == ["CVE-1"], "corrigée")
ok(t["open"] == ["CVE-2", "CVE-3"], "correctif plus récent que l'installé, ou aucun correctif")
ok(t["unknown"] == ["CVE-4", "CVE-5", "CVE-6"], "silence de la distribution = à confirmer, jamais écartée")
ok(t["contested"] == ["CVE-2023-51767"], "contestée")
t = distro.triage(B_DEB, ["CVE-1", "CVE-2"], get)
ok(t["fixed"] == ["CVE-1"] and t["open"] == ["CVE-2"], "Debian : révision comparée malgré le « p2 » de la bannière")

g = {"product": "openssh", "ip": "192.0.2.1", "cves": ["CVE-1", "CVE-3"], "scores": {"CVE-1": 7.7, "CVE-3": 4.2}, "n": 2, "max_cvss": 7.7}
rest, out = distro.split_group(g, lambda ip: B_UB, get)
ok(rest["cves"] == ["CVE-3"] and rest["n"] == 1 and rest["max_cvss"] == 4.2, "reste recalculé (nombre et CVSS max)")
ok(len(out) == 1 and out[0]["cves"] == ["CVE-1"] and "2ubuntu3.8" in out[0]["why"], "écartée avec la raison")
rest, out = distro.split_group(dict(g, cves=["CVE-1"]), lambda ip: B_UB, get)
ok(rest is None and len(out) == 1, "tout corrigé : plus d'alerte")
ok(distro.split_group(g, lambda ip: None, get) == (g, []), "bannière muette : alerte inchangée")
ok(distro.split_group(dict(g, product="nginx"), lambda ip: B_UB, get)[1] == [], "autre produit : inchangé")
print(f"{n} contrôles passés.")
