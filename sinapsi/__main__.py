"""Riga di comando di Sinapsi. Senza argomenti apre la dashboard."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import threading
import webbrowser
from pathlib import Path

from . import __version__

RADICE = Path(__file__).resolve().parent.parent


def percorso_vault() -> Path:
    return Path(os.environ.get("SINAPSI_VAULT") or RADICE / "vault")


def config_claude_desktop() -> Path:
    """Dove l'app desktop di Claude tiene la configurazione dei server MCP locali."""
    if os.environ.get("SINAPSI_CLAUDE_CONFIG"):
        return Path(os.environ["SINAPSI_CLAUDE_CONFIG"])
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    if os.name == "nt":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "Claude" / "claude_desktop_config.json"
    return Path.home() / ".config" / "Claude" / "claude_desktop_config.json"


def collega_claude_desktop(blocco: dict, percorso: Path = None) -> str:
    """Aggiunge Sinapsi alla configurazione dell'app senza toccare gli altri server."""
    percorso = percorso or config_claude_desktop()
    attuale = {}
    if percorso.exists():
        testo = percorso.read_text(encoding="utf-8").strip()
        if testo:
            try:
                attuale = json.loads(testo)
            except ValueError:
                raise ValueError("Il file %s non è JSON valido: non lo tocco. Correggilo o "
                                 "incolla il blocco a mano." % percorso)
            if not isinstance(attuale, dict) or not isinstance(attuale.get("mcpServers", {}), dict):
                raise ValueError("Il file %s ha una struttura inattesa: non lo tocco." % percorso)
            shutil.copy2(percorso, percorso.with_name(percorso.name + ".bak"))
    elif not percorso.parent.exists():
        raise ValueError("Non trovo la cartella dell'app (%s). Installa e apri l'app desktop "
                         "almeno una volta, poi riprova." % percorso.parent)
    attuale.setdefault("mcpServers", {}).update(blocco["mcpServers"])
    percorso.write_text(json.dumps(attuale, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return str(percorso)


def _utf8():
    for flusso in (sys.stdout, sys.stderr):
        if hasattr(flusso, "reconfigure"):
            flusso.reconfigure(encoding="utf-8", errors="replace")


def main(argv=None):
    p = argparse.ArgumentParser(prog="sinapsi", description="Second brain per lo studio.")
    p.add_argument("--version", action="version", version="Sinapsi " + __version__)
    sub = p.add_subparsers(dest="comando")
    a = sub.add_parser("avvia", help="Apre la dashboard nel browser (predefinito)")
    a.add_argument("--porta", type=int, default=8765)
    a.add_argument("--no-browser", action="store_true")
    a.add_argument("--demo", action="store_true", help="Apre subito i dati di esempio")
    m = sub.add_parser("mcp", help="Avvia il server MCP (lo lancia l'assistente AI, non tu)")
    m.add_argument("--spazio", default=None)
    k = sub.add_parser("collega", help="Collega Sinapsi al tuo assistente AI")
    k.add_argument("--spazio", default=None)
    k.add_argument("--claude-desktop", action="store_true",
                   help="Scrive la configurazione nell'app desktop di Claude (con copia di sicurezza)")
    c = sub.add_parser("contesto", help="Stampa un riassunto da incollare in qualsiasi chat AI")
    c.add_argument("argomento", nargs="*")
    c.add_argument("--spazio", default=None)
    n = sub.add_parser("cattura", help="Butta un pensiero nella inbox")
    n.add_argument("testo", nargs="+")
    n.add_argument("--spazio", default=None)
    e = sub.add_parser("esporta", help="Salva la dashboard in un unico file HTML")
    e.add_argument("file", nargs="?", default="la-mia-mappa.html")
    e.add_argument("--demo", action="store_true")
    e.add_argument("--spazio", default=None, help="Esporta solo questo spazio (anche se privato)")
    sp = sub.add_parser("spazi", help="Elenca gli spazi, o ne crea uno con --crea")
    sp.add_argument("--crea", default=None)
    sp.add_argument("--aperto", action="store_true", help="Lo spazio nuovo è leggibile dalle altre sessioni")
    s = sub.add_parser("stato", help="Riepilogo veloce nel terminale")
    s.add_argument("--spazio", default=None)
    args = p.parse_args(argv)
    comando = args.comando or "avvia"

    if comando == "mcp":
        from .mcp_server import avvia
        return avvia(percorso_vault(), args.spazio)

    _utf8()
    from . import web
    from .spazi import Casa
    casa = Casa(percorso_vault())
    try:
        if comando == "collega":
            blocco = web.configurazione_mcp(casa.chiave(args.spazio))
            if args.claude_desktop:
                print("Fatto. Ho aggiornato:", collega_claude_desktop(blocco))
                print("Chiudi del tutto l'app di Claude e riaprila.")
            else:
                print(json.dumps(blocco, indent=2, ensure_ascii=False))
        elif comando == "contesto":
            print(casa.cervello(args.spazio).contesto(" ".join(args.argomento)))
        elif comando == "cattura":
            r = casa.cervello(args.spazio).cattura(" ".join(args.testo))
            print("Catturato. Nella inbox ci sono %d elementi da smistare." % r["da_smistare"])
        elif comando == "esporta":
            sorgente = web.casa_demo() if args.demo else casa
            print("Salvato:", web.esporta(sorgente, args.file, demo=args.demo, solo=args.spazio).resolve())
        elif comando == "spazi":
            if args.crea:
                casa.crea(args.crea, privato=not args.aperto)
            for x in casa.elenco():
                print("  %-16s %-22s %s%s" % (x["id"], x["nome"], "privato" if x["privato"] else "aperto",
                                              " (predefinito)" if x["predefinito"] else ""))
        elif comando == "stato":
            s = casa.cervello(args.spazio).panoramica()
            print("Note: %d · da ripassare oggi: %d · lacune: %d · da smistare: %d · giorni di fila: %d" % (
                s["concetti"], s["da_ripassare_oggi"], s["lacune"], s["da_smistare"], s["giorni_di_fila"]))
            for mm in s["materie"]:
                media = "n.d." if mm["padronanza_media"] is None else "%.1f/5" % mm["padronanza_media"]
                print("  %-28s %3d note · padronanza %s" % (mm["nome"], mm["concetti"], media))
        else:
            server = web.crea_server(casa, getattr(args, "porta", 8765))
            threading.Thread(target=web.scalda, args=(casa,), daemon=True).start()
            indirizzo = "http://127.0.0.1:%d/" % server.server_address[1]
            if getattr(args, "demo", False):
                indirizzo += "?demo=1"
            print("Sinapsi è aperto su", indirizzo)
            print("I tuoi dati sono in:", percorso_vault())
            print("Lascia aperta questa finestra mentre usi la dashboard. Per chiudere: Ctrl+C.")
            if not getattr(args, "no_browser", False):
                webbrowser.open(indirizzo)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                print("\nChiuso. A presto.")
            finally:
                server.server_close()
    except ValueError as errore:
        sys.exit("Errore: %s" % errore)


if __name__ == "__main__":
    main()
