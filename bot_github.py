"""Bot de alerte 999.md pentru GitHub Actions: o verificare la fiecare rulare.

Tokenul și chat ID-ul se pun în Settings > Secrets, NU în acest fișier.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

# ---------------- SETĂRI ----------------
TOKEN = os.environ.get("TOKEN", "")

# Deschide 999.md, intră la categoria dorită, sortează după cele mai noi
# și copiază aici adresa din browser.
CAUTARI = [
    "https://999.md/ro/list/computers-and-office-equipment/video",
    "https://999.md/ro/list/computers-and-office-equipment/processors",
]

NEGOCIERE = 1.25        # până la +25% peste prețul tău = "de negociat"
CURS = {"lei": 1, "eur": 19.5, "usd": 17.0}   # actualizează cursul

# (nume, expresie căutată în titlu, preț bun în lei)
MODELE = [
    ("RX 6600",         r"rx\s*6600", 3000),
    ("RX 6700 XT",      r"6700\s*xt", 5500),
    ("RX 6800",         r"rx\s*6800(?!\s*xt)", 7000),
    ("RTX 2060",        r"2060", 2500),
    ("RTX 3060 Ti",     r"3060\s*ti", 5000),
    ("RTX 2080",        r"rtx\s*2080(?!\s*ti)", 5000),
    ("RTX 3060 12GB",   r"3060(?!\s*ti).*12\s*g", 4500),
    ("GTX 1080 Ti",     r"1080\s*ti", 3200),
    ("RTX 5060",        r"5060(?!\s*ti)", 7500),
    ("RTX 5060 Ti 16GB", r"5060\s*ti.*16\s*g", 11900),
    ("RX 9060 XT 16GB", r"9060\s*xt.*16\s*g", 11000),
    ("Ryzen 5 5600",    r"(ryzen|r5).*\b5600x?\b", 1600),
]

EXCLUDE = r"defect|stricat|piese|cump[aă]r|нерабоч|не раб|запчаст|куплю|ноутбук|laptop|calculator|компьютер|\bpc\b"
# ----------------------------------------

VAZUTE = Path("vazute.json")
web = requests.Session()
web.headers["User-Agent"] = "Mozilla/5.0 (alerte personale)"


def pagina(url):
    r = web.get(url, timeout=20)
    r.raise_for_status()
    time.sleep(2)   # nu solicităm site-ul
    return BeautifulSoup(r.text, "html.parser")


def linkuri(soup):
    gasite = {}
    for a in soup.find_all("a", href=True):
        m = re.match(r"^(?:https://999\.md)?/(?:ro|ru)/(\d{6,})(?:\?.*)?$", a["href"])
        if m:
            gasite[m.group(1)] = f"https://999.md/ro/{m.group(1)}"
    return gasite


def in_lei(valoare, moneda):
    m = moneda.lower()
    cheie = "eur" if m in ("eur", "€") else "usd" if m in ("usd", "$") else "lei"
    return int(float(valoare) * CURS[cheie])


def citeste_anunt(soup):
    og = soup.find("meta", property="og:title")
    h1 = soup.find("h1")
    titlu = h1.get_text(" ", strip=True) if h1 else (og or {}).get("content", "")

    # 1) date structurate
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            oferta = json.loads(s.string).get("offers") or {}
            if oferta.get("price"):
                return titlu, in_lei(oferta["price"], oferta.get("priceCurrency", "MDL"))
        except (ValueError, TypeError, AttributeError):
            pass

    # 2) marcaj de preț din pagină
    p = soup.find(attrs={"itemprop": "price"})
    if p and p.get("content"):
        c = soup.find(attrs={"itemprop": "priceCurrency"})
        try:
            return titlu, in_lei(p["content"], c.get("content", "MDL") if c else "MDL")
        except ValueError:
            pass
    return titlu, None


def evalueaza(titlu, pret):
    t = titlu.lower()
    if pret is None or pret < 300 or re.search(EXCLUDE, t):
        return None
    for nume, expresie, bun in MODELE:
        if re.search(expresie, t):
            if pret <= bun:
                return f"🔥 PREȚ BUN: {nume} (ținta ta {bun} lei)"
            if pret <= bun * NEGOCIERE:
                return f"🤝 DE NEGOCIAT: {nume}, oferă ~{bun} lei"
    return None


def api(metoda, **date):
    r = requests.post(f"https://api.telegram.org/bot{TOKEN}/{metoda}", json=date, timeout=20)
    r.raise_for_status()
    return r.json()["result"]


def verifica(vazute, trimite):
    for cautare in CAUTARI:
        anunturi = linkuri(pagina(cautare))
        if not anunturi:
            print("ATENȚIE: niciun anunț găsit (adresă greșită sau site schimbat):", cautare)
        noi = [(i, u) for i, u in anunturi.items() if i not in vazute][:30]
        print(f"{len(anunturi)} anunțuri, {len(noi)} noi de verificat")
        for ident, url in noi:
            try:
                titlu, pret = citeste_anunt(pagina(url))
                verdict = evalueaza(titlu, pret)
                if verdict:
                    trimite(f"{verdict}\n{titlu}\n{pret} lei\n{url}")
                vazute.add(ident)
            except requests.RequestException as e:
                print("Eroare, reîncerc mai târziu:", type(e).__name__)


def main():
    chat = os.environ.get("CHAT_ID", "")
    if not TOKEN or not chat:
        sys.exit("Lipsesc secretele TOKEN și CHAT_ID.")
    vazute = set(json.loads(VAZUTE.read_text())) if VAZUTE.exists() else set()
    try:
        verifica(vazute, lambda text: api("sendMessage", chat_id=chat, text=text))
    except requests.RequestException as e:
        # fără URL în mesaj: conține tokenul
        sys.exit(f"Eroare de rețea sau blocare: {type(e).__name__}")
    finally:
        VAZUTE.write_text(json.dumps(sorted(vazute)))


if __name__ == "__main__":
    main()
