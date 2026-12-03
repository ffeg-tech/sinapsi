"""Dashboard locale: un piccolo server HTTP che risponde solo a questo computer."""
from __future__ import annotations

import json
import os
import re
import socket
import sys
import tempfile
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .spazi import Casa

QUI = Path(__file__).resolve().parent
RADICE_PROGETTO = QUI.parent
SEGNAPOSTO = "window.__DATI__ = null;"
_demo = {}


def configurazione_mcp(spazio: str) -> dict:
    """Blocco da incollare nella configurazione MCP di un assistente (percorsi di QUESTO pc)."""
    return {"mcpServers": {"sinapsi-" + spazio: {
        "command": sys.executable,
        "args": [str(RADICE_PROGETTO / "sinapsi.py"), "mcp", "--spazio", spazio]}}}


def casa_demo() -> Casa:
    if "c" not in _demo:
        from .demo import crea_demo
        _demo["dir"] = tempfile.TemporaryDirectory(prefix="sinapsi-demo-")
        _demo["c"] = crea_demo(_demo["dir"].name)
    return _demo["c"]


def dati_spazio(casa: Casa, spazio=None, demo=False, statico=False) -> dict:
    chiave = casa.chiave(spazio)
    dati = casa.cervello(chiave).dati_dashboard()
    dati.update(demo=demo, statico=statico, spazio=chiave, spazi=casa.elenco(),
                collega=None if statico else {"config": configurazione_mcp(chiave),
                                              "cartella": str(casa.radice / chiave)})
    return dati


_pronti = {}


def _impronta(casa: Casa, chiave: str) -> tuple:
    """Cambia appena cambia un file dello spazio (o il giorno): finché è uguale i dati sono validi."""
    voci, da_vedere = [], [casa.radice / chiave / n for n in ("materie", "esami", "inbox", "bozze")]
    while da_vedere:
        try:
            with os.scandir(da_vedere.pop()) as cartella:
                for f in cartella:
                    if f.is_dir():
                        da_vedere.append(f.path)
                    else:
                        s = f.stat()
                        voci.append((f.path, s.st_mtime_ns, s.st_size))
        except OSError:
            continue
    for f in (casa.file, casa.radice / chiave / "diario.jsonl", casa.radice / chiave / "profilo.md",
              casa.radice / chiave / "storia-simulata.jsonl"):
        try:
            s = f.stat()
            voci.append((str(f), s.st_mtime_ns, s.st_size))
        except OSError:
            pass
    return date.today().isoformat(), tuple(sorted(voci))


def dati_pronti(casa: Casa, spazio=None) -> bytes:
    """Come dati_spazio, ma ricalcola solo se qualcosa è cambiato."""
    chiave = casa.chiave(spazio)
    posto, impronta = (str(casa.radice), chiave), _impronta(casa, chiave)
    vecchio = _pronti.get(posto)
    if vecchio and vecchio[0] == impronta:
        return vecchio[1]
    corpo = json.dumps(dati_spazio(casa, chiave), ensure_ascii=False).encode("utf-8")
    _pronti[posto] = (impronta, corpo)
    return corpo


def scalda(casa: Casa):
    for s in casa.elenco():
        try:
            dati_pronti(casa, s["id"])
        except Exception:
            pass


def pagina(dati=None) -> str:
    html = (QUI / "dashboard.html").read_text(encoding="utf-8")
    if dati is not None:
        incorporati = json.dumps(dati, ensure_ascii=False).replace("</", "<\\/")
        html = html.replace(SEGNAPOSTO, "window.__DATI__ = " + incorporati + ";", 1)
    return html


def _solo_mappa(dati: dict):
    """Toglie ciò che non va condiviso: inbox, bozze, profilo, diario, errori, ripartenze."""
    dati.update(inbox=[], bozze=[], riprendi=[], profilo="", manutenzione={"proposte": [], "totale": 0})
    dati["panoramica"]["da_smistare"] = 0
    dati["storia"]["diario"] = []
    for c in dati["concetti"]:
        c["errori"] = []
        # il nome del file di una cattura contiene l'inizio del suo testo
        if re.search(r"(^|[\s/\\])(fonti|inbox)[/\\]|\d{8}T\d{6}-", c["fonte"]):
            c["fonte"] = "appunto personale"
    for v in dati["lacune"]["lacune"]:
        v["errori_tipici"] = []


def esporta(casa: Casa, destinazione, demo=False, solo=None) -> Path:
    """Salva la mappa come unico file HTML. Gli spazi privati entrano solo se li chiedi."""
    solo = casa.chiave(solo) if solo else None
    spazi = [s["id"] for s in casa.elenco() if (s["id"] == solo if solo else demo or not s["privato"])]
    if not spazi:
        raise ValueError("Nessuno spazio da esportare.")
    tutti = {k: dati_spazio(casa, k, demo=demo, statico=True) for k in spazi}
    for d in tutti.values():
        if not demo:
            _solo_mappa(d)
        d["spazi"] = [s for s in d["spazi"] if s["id"] in tutti]
    destinazione = Path(destinazione)
    primo = casa.chiave() if casa.chiave() in tutti else spazi[0]
    destinazione.write_text(pagina({"tutti": tutti, "predefinito": primo}), encoding="utf-8")
    return destinazione


class Gestore(BaseHTTPRequestHandler):
    casa: Casa = None
    server_version = "Sinapsi"

    def log_message(self, *a):   # niente rumore nel terminale dello studente
        pass

    def _locale(self) -> bool:
        """Accetta solo richieste fatte a localhost (protegge dal DNS rebinding)."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
        return host in ("127.0.0.1", "localhost", "::1")

    def _invia(self, codice, corpo, tipo="application/json; charset=utf-8"):
        if not isinstance(corpo, (bytes, str)):
            corpo = json.dumps(corpo, ensure_ascii=False)
        if isinstance(corpo, str):
            corpo = corpo.encode("utf-8")
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        if not self._locale():
            return self._invia(403, {"errore": "Solo da questo computer."})
        url = urlparse(self.path)
        q = parse_qs(url.query)
        demo = q.get("demo", [""])[0] == "1"
        spazio = q.get("spazio", [""])[0] or None
        try:
            if url.path in ("/", "/index.html"):
                return self._invia(200, pagina(), "text/html; charset=utf-8")
            casa = casa_demo() if demo else self.casa
            try:
                casa.chiave(spazio)
            except ValueError:
                spazio = None          # spazio ricordato dal browser ma non più esistente
            if url.path == "/api/dati":
                return self._invia(200, dati_spazio(casa, spazio, demo=True) if demo
                                   else dati_pronti(casa, spazio))
            if url.path == "/api/contesto":
                return self._invia(200, {"testo": casa.cervello(spazio).contesto(
                    q.get("argomento", [""])[0][:300])})
            return self._invia(404, {"errore": "Non trovato."})
        except Exception as e:
            return self._invia(500, {"errore": str(e)})

    def do_POST(self):
        # L'intestazione personalizzata impedisce a un altro sito di scrivere nel vault
        if not self._locale() or self.headers.get("X-Sinapsi") != "1":
            try:      # legge (e butta) il corpo: su Windows altrimenti la connessione può cadere
                self.rfile.read(max(0, min(int(self.headers.get("Content-Length") or 0), 200_000)))
            except ValueError:
                pass
            return self._invia(403, {"errore": "Richiesta rifiutata."})
        url = urlparse(self.path)
        try:
            lunghezza = int(self.headers.get("Content-Length") or 0)
            if lunghezza > 200_000:
                return self._invia(413, {"errore": "Troppo grande."})
            d = json.loads(self.rfile.read(lunghezza).decode("utf-8") or "{}")
            if not isinstance(d, dict):
                raise ValueError("Richiesta non valida.")
            if url.path == "/api/spazio":
                return self._invia(200, self.casa.crea(d.get("nome", ""), d.get("privato", True)))
            cervello = self.casa.cervello(d.get("spazio"))
            if url.path == "/api/risposta":
                return self._invia(200, cervello.registra_risposta(d.get("id"), d.get("voto"),
                                                                   "Ripasso dalla dashboard"))
            if url.path == "/api/cattura":
                return self._invia(200, cervello.cattura(d.get("testo", "")))
            if url.path == "/api/archivia":
                return self._invia(200, cervello.archivia_cattura(d.get("file", "")))
            if url.path == "/api/bozze":
                ids = d.get("ids")
                if not isinstance(ids, list):
                    raise ValueError("Indica quali bozze.")
                return self._invia(200, cervello.scarta_bozze(ids) if d.get("scarta")
                                   else cervello.conferma_bozze(ids))
            if url.path == "/api/nota":      # trasforma una cattura in nota, senza passare dall'AI
                r = cervello.aggiungi_concetto(d.get("titolo", ""), d.get("materia", ""),
                                               d.get("contenuto", ""), tipo=d.get("tipo") or "nota",
                                               fonte=d.get("fonte", ""))
                if d.get("file"):
                    spostato = cervello.archivia_cattura(d["file"])["spostato_in"]
                    cervello.aggiungi_concetto(d["titolo"], d["materia"], fonte=spostato)
                return self._invia(200, r)
            return self._invia(404, {"errore": "Non trovato."})
        except ValueError as e:
            return self._invia(400, {"errore": str(e)})
        except Exception as e:
            return self._invia(500, {"errore": str(e)})


def crea_server(casa: Casa, porta=8765) -> ThreadingHTTPServer:
    gestore = type("GestoreSinapsi", (Gestore,), {"casa": casa})
    ultimo = None
    for p in range(porta, porta + 20):   # se la porta è occupata prova le successive
        try:
            server = ThreadingHTTPServer(("127.0.0.1", p), gestore)
            return server
        except OSError as e:
            ultimo = e
    raise ultimo


def porta_libera() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
