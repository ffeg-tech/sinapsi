"""Vault: note markdown (una per concetto) + diario degli eventi.

Tutto è testo leggibile: le note si aprono con qualsiasi editor (anche Obsidian),
il diario è un file JSON-lines. Nessun database, nessuna dipendenza esterna.
"""
from __future__ import annotations

import json
import os
import re
import time
import unicodedata
import uuid
from datetime import datetime
from pathlib import Path

TIPI_COLLEGAMENTO = ("stessa-matematica", "analogia", "applicazione", "correlato")
# Solo i 'concetto' entrano in ripassi e lacune; gli altri tipi sono memoria libera
TIPI_NOTA = ("concetto", "nota", "persona", "decisione", "diario", "misconcezione")
# Da qui in giù la nota contiene i [[link]] generati per Obsidian: Sinapsi li riscrive da solo
SEGNO_LINK = "<!-- sinapsi:collegamenti (generato, non modificare sotto questa riga) -->"
ESTENSIONI_TESTO = (".md", ".txt", ".csv", ".tex")
_CAMPI_LISTA = ("tag", "prerequisiti", "collegamenti")


def slug(testo: str) -> str:
    """'Legge di Faraday' -> 'legge-di-faraday' (senza accenti, solo a-z 0-9 -)."""
    t = unicodedata.normalize("NFKD", str(testo))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t[:80] or "senza-nome"


def adesso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def _pulisci(valore: str) -> str:
    """Un valore di frontmatter sta su una riga sola."""
    return re.sub(r"\s+", " ", str(valore)).strip()


def _lista(valore: str) -> list:
    v = valore.strip()
    if v.startswith("[") and v.endswith("]"):
        v = v[1:-1]
    return [x.strip() for x in v.split(",") if x.strip()]


def leggi_nota(testo: str) -> dict:
    """Separa frontmatter (--- chiave: valore ---) e corpo della nota."""
    meta, corpo = {}, testo
    righe = testo.splitlines()
    if righe and righe[0].strip() == "---":
        for i in range(1, len(righe)):
            if righe[i].strip() == "---":
                for r in righe[1:i]:
                    if ":" in r:
                        k, v = r.split(":", 1)
                        meta[k.strip().lower()] = v.strip()
                corpo = "\n".join(righe[i + 1:])
                break
    corpo = corpo.split(SEGNO_LINK)[0]
    for campo in _CAMPI_LISTA:
        meta[campo] = _lista(meta.get(campo, ""))
    collegamenti = []
    for voce in meta["collegamenti"]:
        tipo, _, a = voce.partition(":")
        if not a:
            tipo, a = "correlato", tipo
        tipo = tipo.strip() if tipo.strip() in TIPI_COLLEGAMENTO else "correlato"
        collegamenti.append({"tipo": tipo, "a": slug(a)})
    meta["collegamenti"] = collegamenti
    meta["prerequisiti"] = [slug(p) for p in meta["prerequisiti"]]
    meta["testo"] = corpo.strip()
    if "tipo" in meta and meta["tipo"] not in TIPI_NOTA:
        meta["tipo"] = "nota"
    return meta


def scrivi_nota(c: dict) -> str:
    righe = [
        "---",
        "id: " + c["id"],
        "titolo: " + _pulisci(c["titolo"]),
        "materia: " + _pulisci(c["materia"]),
        "tipo: " + (c.get("tipo") if c.get("tipo") in TIPI_NOTA else "concetto"),
        "fonte: " + _pulisci(c.get("fonte", "")),
        "tag: [" + ", ".join(_pulisci(t).replace(",", " ") for t in c.get("tag", [])) + "]",
        "prerequisiti: [" + ", ".join(c.get("prerequisiti", [])) + "]",
        "collegamenti: [" + ", ".join(
            "%s:%s" % (l["tipo"], l["a"]) for l in c.get("collegamenti", [])) + "]",
        "creato: " + c.get("creato", adesso()),
        "---",
        "",
        c.get("testo", "").strip(),
        "",
    ]
    legami = ["- prerequisito: [[%s]]" % p for p in c.get("prerequisiti", [])]
    legami += ["- %s: [[%s]]" % (l["tipo"], l["a"]) for l in c.get("collegamenti", [])]
    if legami:
        righe += [SEGNO_LINK, "## Collegamenti", ""] + legami + [""]
    return "\n".join(righe)


class Vault:
    _ultima = 0

    def __init__(self, radice):
        self.radice = Path(radice)
        self.dir_materie = self.radice / "materie"
        self.dir_esami = self.radice / "esami"
        self.file_diario = self.radice / "diario.jsonl"
        self.dir_inbox = self.radice / "inbox"
        self.dir_fonti = self.radice / "fonti"
        self.file_profilo = self.radice / "profilo.md"
        self.file_simulata = self.radice / "storia-simulata.jsonl"   # solo per la pagina La mia storia
        self.dir_bozze = self.radice / "bozze"

    def prepara(self):
        for cartella in (self.dir_materie, self.dir_esami, self.dir_inbox, self.dir_fonti):
            cartella.mkdir(parents=True, exist_ok=True)
        if not self.file_diario.exists():
            self.file_diario.write_text("", encoding="utf-8")

    # ---- concetti -------------------------------------------------------
    def concetti(self) -> dict:
        """Tutti i concetti, indicizzati per id."""
        risultato = {}
        if not self.dir_materie.exists():
            return risultato
        for percorso in sorted(self.dir_materie.glob("*/*.md")):
            try:
                c = leggi_nota(percorso.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError):
                continue
            c["id"] = slug(c.get("id") or percorso.stem)
            c.setdefault("titolo", percorso.stem.replace("-", " ").capitalize())
            # una nota scritta a mano può non avere 'materia': usa la cartella
            c.setdefault("materia", percorso.parent.name.replace("-", " ").capitalize())
            c.setdefault("fonte", "")
            c.setdefault("creato", "")
            c.setdefault("tipo", "concetto")
            c["file"] = str(percorso.relative_to(self.radice)).replace(os.sep, "/")
            risultato[c["id"]] = c
        return risultato

    def salva_concetto(self, c: dict) -> Path:
        self.prepara()
        cartella = self.dir_materie / slug(c["materia"])
        cartella.mkdir(parents=True, exist_ok=True)
        percorso = cartella / (c["id"] + ".md")
        # se la materia è cambiata, togli la vecchia copia
        for vecchio in self.dir_materie.glob("*/" + c["id"] + ".md"):
            if vecchio != percorso:
                vecchio.unlink()
        _scrivi_atomico(percorso, scrivi_nota(c))
        return percorso

    # ---- materiale d'esame ---------------------------------------------
    def salva_esame(self, materia: str, titolo: str, contenuto: str) -> Path:
        self.prepara()
        cartella = self.dir_esami / slug(materia)
        cartella.mkdir(parents=True, exist_ok=True)
        percorso = cartella / (slug(titolo) + ".md")
        _scrivi_atomico(percorso, "# %s\n\n%s\n" % (_pulisci(titolo), contenuto.strip()))
        return percorso

    def materiale_esame(self, materia: str) -> list:
        cartella = self.dir_esami / slug(materia)
        if not cartella.exists():
            return []
        return [{"titolo": p.stem.replace("-", " "), "testo": p.read_text(encoding="utf-8")}
                for p in sorted(cartella.glob("*.md"))]

    # ---- inbox: cattura veloce, da smistare dopo --------------------------
    def cattura(self, testo: str, titolo: str = "", quando: str = None) -> str:
        self.prepara()
        testo = str(testo).strip()
        if not testo:
            raise ValueError("Niente da catturare: il testo è vuoto.")
        quando = quando or adesso()
        base = quando.replace(":", "").replace("-", "")[:15] + "-" + slug(titolo or testo[:40])[:40]
        percorso, n = self.dir_inbox / (base + ".md"), 1
        while percorso.exists():
            n += 1
            percorso = self.dir_inbox / ("%s-%d.md" % (base, n))
        _scrivi_atomico(percorso, testo + "\n")
        return percorso.name

    def inbox(self) -> list:
        """Tutto ciò che aspetta di essere smistato: catture e file trascinati nella cartella."""
        if not self.dir_inbox.exists():
            return []
        voci = []
        for p in sorted(self.dir_inbox.iterdir()):
            if not p.is_file() or p.name.startswith(".") or p.suffix == ".tmp":
                continue
            voce = {"file": p.name,
                    "quando": datetime.fromtimestamp(p.stat().st_mtime).replace(microsecond=0).isoformat(),
                    "testo": None}
            m = re.match(r"(\d{8})T(\d{6})-", p.name)
            if m:   # le catture portano la data nel nome: più affidabile della data del file
                d, o = m.groups()
                voce["quando"] = "%s-%s-%sT%s:%s:%s" % (d[:4], d[4:6], d[6:], o[:2], o[2:4], o[4:])
            if p.suffix.lower() in ESTENSIONI_TESTO:
                try:
                    voce["testo"] = p.read_text(encoding="utf-8")[:6000]
                except (OSError, UnicodeDecodeError):
                    pass
            if voce["testo"] is None:      # il percorso serve solo per aprire foto e PDF
                voce["percorso"] = str(p)
            voci.append(voce)
        return voci

    def archivia(self, nome_file: str) -> str:
        """Sposta un elemento dalla inbox a fonti/. L'originale non viene mai cancellato."""
        nome = Path(str(nome_file)).name          # solo il nome: niente percorsi fuori dalla inbox
        sorgente = self.dir_inbox / nome
        if not nome or not sorgente.is_file():
            raise ValueError("Elemento non trovato nella inbox: %s" % nome_file)
        self.dir_fonti.mkdir(parents=True, exist_ok=True)
        destinazione, n = self.dir_fonti / nome, 1
        while destinazione.exists():
            n += 1
            destinazione = self.dir_fonti / ("%s-%d%s" % (sorgente.stem, n, sorgente.suffix))
        os.replace(sorgente, destinazione)
        return "fonti/" + destinazione.name

    # ---- profilo: cosa il cervello sa di te -------------------------------
    def profilo(self) -> str:
        try:
            return self.file_profilo.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return ""

    def aggiungi_profilo(self, testo: str, origine: str = "detto da te", quando: str = None) -> str:
        self.prepara()
        testo = _pulisci(testo)
        if not testo:
            raise ValueError("Niente da ricordare: il testo è vuoto.")
        riga = "- %s _(%s, %s)_" % (testo, _pulisci(origine) or "detto da te", (quando or adesso())[:10])
        attuale = self.profilo() or "# Cosa so di te\n\nPuoi modificare o cancellare qualsiasi riga.\n\n"
        _scrivi_atomico(self.file_profilo, attuale.rstrip("\n") + "\n" + riga + "\n")
        return riga

    # ---- bozze: ciò che l'AI propone, finché chi studia non dice sì --------
    def salva_bozza(self, azione: str, dati: dict, quando: str = None) -> dict:
        self.dir_bozze.mkdir(parents=True, exist_ok=True)
        Vault._ultima = max(time.time_ns(), Vault._ultima + 1)   # su Windows l'orologio si ripete
        b = {"id": "%020d-%s" % (Vault._ultima, uuid.uuid4().hex[:6]), "t": quando or adesso(),
             "azione": azione, "dati": dati}
        _scrivi_atomico(self.dir_bozze / (b["id"] + ".json"), json.dumps(b, ensure_ascii=False, indent=1))
        return b

    def bozze(self) -> list:
        voci = []
        for p in sorted(self.dir_bozze.glob("*.json")) if self.dir_bozze.exists() else []:
            try:
                b = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(b, dict) and isinstance(b.get("dati"), dict) and b.get("azione"):
                b["id"] = p.stem
                voci.append(b)
        return voci

    def prendi_bozza(self, bid: str):
        """La mette da parte: due programmi aperti insieme non la applicano due volte."""
        p = self.dir_bozze / (bid + ".json")
        presa = p.with_suffix(".inuso")
        try:
            os.replace(p, presa)
        except OSError:
            return None
        return presa

    # ---- diario ---------------------------------------------------------
    def eventi_simulati(self) -> list:
        """Eventi di esempio: li mostra solo la pagina della storia, il tutor non li vede."""
        return [dict(e, simulato=True) for e in self.eventi(self.file_simulata)]

    def eventi(self, file=None) -> list:
        file = file or self.file_diario
        if not file.exists():
            return []
        eventi = []
        with open(file, encoding="utf-8") as f:
            for riga in f:
                riga = riga.strip()
                if not riga:
                    continue
                try:
                    e = json.loads(riga)
                except ValueError:
                    continue  # una riga rovinata non deve bloccare tutto
                if isinstance(e, dict) and "t" in e and "tipo" in e:
                    eventi.append(e)
        eventi.sort(key=lambda e: e["t"])
        return eventi

    def registra(self, tipo: str, quando: str = None, **dati) -> dict:
        self.prepara()
        evento = {"t": quando or adesso(), "tipo": tipo}
        evento.update(dati)
        with open(self.file_diario, "a", encoding="utf-8") as f:
            f.write(json.dumps(evento, ensure_ascii=False) + "\n")
        return evento


def _scrivi_atomico(percorso: Path, testo: str):
    temporaneo = percorso.with_suffix(percorso.suffix + ".tmp")
    temporaneo.write_text(testo, encoding="utf-8")
    os.replace(temporaneo, percorso)
