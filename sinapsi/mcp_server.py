"""Server MCP locale (stdio), scritto con la sola libreria standard.

Parla JSON-RPC 2.0, un messaggio per riga, come previsto dal trasporto stdio di MCP.
Su stdout escono SOLO messaggi del protocollo: i log vanno su stderr.
"""
from __future__ import annotations

import json
import sys

from . import __version__
from .motore import Cervello
from .regole import ISTRUZIONI_MCP, PROMPT

VERSIONI = ("2025-06-18", "2025-03-26", "2024-11-05")


def _s(descrizione, **extra):
    d = {"type": "string", "description": descrizione}
    d.update(extra)
    return d


def _schema(obbligatori=(), **proprieta):
    return {"type": "object", "properties": proprieta, "required": list(obbligatori)}


_LISTA = {"type": "array", "items": {"type": "string"}}

STRUMENTI = [
    ("oggi", "Il punto della situazione: da dove riprendere, cosa ripassare oggi, lacune da cui "
     "partire, esami, inbox da smistare, cosa il cervello sa dello studente. Chiamalo all'inizio "
     "di ogni conversazione.", _schema()),
    ("trova_collegati", "Trova le note già presenti collegate a un argomento, con priorità alle "
     "ALTRE materie. Chiamalo quando lo studente inizia un argomento, per fare rimandi del tipo "
     "'ti ricordi…?'. Include anche gli spazi aperti.",
     _schema(["argomento"], argomento=_s("Titolo/id di una nota, oppure testo libero"),
             materia=_s("Materia che lo studente sta studiando ora"),
             massimo={"type": "integer", "description": "Numero massimo di suggerimenti (default 5)"})),
    ("cerca", "Cerca nelle note dello spazio corrente.",
     _schema(["domanda"], domanda=_s("Cosa cercare"), materia=_s("Limita a una materia o area"))),
    ("leggi_nota", "Legge una nota completa: testo, fonte, collegamenti, padronanza ed errori tipici.",
     _schema(["nota"], nota=_s("Titolo o id"))),
    ("aggiungi_nota", "Salva come bozza una nota nuova o aggiornata. Una nota = un'idea, breve. Restituisce anche "
     "i collegamenti suggeriti.",
     _schema(["titolo", "materia"], titolo=_s("Nome della nota"),
             materia=_s("Materia, corso o area (es. 'Fisica 2', 'Obiettivi', 'Tirocinio')"),
             tipo=_s("'concetto' = si ripassa e si verifica (default). Gli altri sono memoria libera.",
                     enum=["concetto", "nota", "persona", "decisione", "diario", "misconcezione"]),
             contenuto=_s("La nota in markdown"),
             fonte=_s("Da dove viene: lezione, slide, pagina, oppure fonti/<file> di una cattura"),
             prerequisiti=dict(_LISTA, description="Concetti che servono per capirlo (titoli o id)"),
             collegamenti=dict(_LISTA, description="Formato 'tipo:nota'. Tipi: stessa-matematica, "
                               "analogia, applicazione, correlato"),
             tag=dict(_LISTA, description="Parole chiave"))),
    ("collega", "Conferma un collegamento tra due note. Usalo solo dopo che lo studente ha "
     "confermato. Con tipo 'prerequisito', 'da' è il prerequisito di 'a'.",
     _schema(["da", "a"], da=_s("Titolo o id"), a=_s("Titolo o id"),
             tipo=_s("Tipo di collegamento", enum=["prerequisito", "stessa-matematica", "analogia",
                                                  "applicazione", "correlato"]))),
    ("registra_risposta", "Registra l'esito di una domanda fatta allo studente. Aggiorna "
     "padronanza e prossimo ripasso.",
     _schema(["concetto", "voto"], concetto=_s("Titolo o id"),
             voto={"type": "integer", "minimum": 0, "maximum": 5,
                   "description": "0 buio totale · 3 giusto con fatica · 5 perfetto"},
             domanda=_s("La domanda posta"), errore=_s("L'errore commesso, se c'è, in poche parole "
                                                       "e sempre uguali per lo stesso errore"))),
    ("cattura", "Mette nella inbox un pensiero, un appunto grezzo o qualcosa da ricordare, senza "
     "decidere ora dove va.",
     _schema(["testo"], testo=_s("Il contenuto, così com'è"), titolo=_s("Titolo breve"))),
    ("inbox", "Elenca ciò che aspetta di essere smistato (catture e file messi nella cartella inbox).",
     _schema()),
    ("archivia_cattura", "Dopo aver ricavato le note da un elemento della inbox, lo sposta in "
     "fonti/ (non viene cancellato).", _schema(["file"], file=_s("Nome del file nella inbox"))),
    ("ricorda", "Salva qualcosa su chi studia che vale anche in futuro: come impara, difficoltà, "
     "obiettivi, preferenze.",
     _schema(["testo"], testo=_s("Una frase"),
             origine=_s("'detto da te' se l'ha detto lo studente; altrimenti da dove lo deduci"))),
    ("bozze", "Elenca le bozze in attesa: salvate dall'AI ma non ancora confermate.", _schema()),
    ("conferma_bozze", "Conferma le bozze. Usalo SOLO dopo un sì esplicito dello studente.",
     _schema(ids=dict(_LISTA, description="Id delle bozze; se manca, tutte"))),
    ("scarta_bozze", "Scarta bozze che lo studente non vuole (restano in bozze/scartate).",
     _schema(["ids"], ids=dict(_LISTA, description="Id delle bozze"))),
    ("chiudi", "Chiude la sessione e CONFERMA TUTTE le bozze. Usalo SOLO quando lo studente dice "
     "'per oggi basta' o simile. Poi mostragli il riepilogo di ciò che è stato confermato.",
     _schema(["materia"], materia=_s("Materia o area"), fatto=_s("Cosa si è fatto"),
             prossimo_passo=_s("Da dove ripartire la prossima volta"),
             minuti={"type": "integer", "description": "Durata approssimativa"},
             note=_s("Cosa è andato bene o male"),
             lascia_in_bozza=dict(_LISTA, description="Id delle bozze da NON confermare"))),
    ("lacune", "Mappa delle lacune: concetti deboli, con la causa probabile nei prerequisiti e "
     "cosa bloccano.", _schema(materia=_s("Limita a una materia"))),
    ("manutenzione", "Proposte per riordinare il cervello: doppioni, note isolate, riferimenti "
     "rotti, errori ricorrenti, inbox ferma. Non modifica nulla.", _schema()),
    ("imposta_esame", "Fissa la data di un esame.",
     _schema(["materia", "data"], materia=_s("Materia"), data=_s("Data AAAA-MM-GG"))),
    ("aggiungi_materiale_esame", "Salva un tema d'esame passato o le indicazioni del docente, "
     "per simulazioni nello stile giusto.",
     _schema(["materia", "titolo", "contenuto"], materia=_s("Materia"),
             titolo=_s("Es. 'Appello gennaio 2026'"), contenuto=_s("Testo delle domande"))),
    ("prepara_esame", "Tutto ciò che serve per preparare un esame: giorni mancanti, concetti dal "
     "più debole, lacune, temi d'esame salvati.", _schema(["materia"], materia=_s("Materia"))),
]


def esegui(cervello: Cervello, nome: str, a: dict, sessione: dict = None):
    sessione = sessione or {}
    if nome == "oggi":
        r = cervello.oggi()
        r["spazio"] = sessione.get("spazio")
        r["altri_spazi_leggibili"] = [x["nome"] for x in sessione.get("aperti", [])]
        return r
    if nome == "trova_collegati":
        r = cervello.trova_collegati(a["argomento"], a.get("materia"), a.get("massimo") or 5)
        altri = []
        for spazio, altro in sessione.get("cervelli_aperti", []):   # solo spazi dichiarati aperti
            for x in altro.cerca(str(a["argomento"]), massimo=3):
                if x["punteggio"] >= 0.12:
                    altri.append(dict(x, spazio=spazio, stato="suggerito"))
        if altri:
            r["da_altri_spazi"] = altri
        return r
    if nome == "cerca":
        return cervello.cerca(a["domanda"], a.get("materia"))
    if nome == "leggi_nota":
        return cervello.leggi_concetto(a["nota"])
    if nome in cervello.AZIONI_BOZZA:
        return cervello.in_bozza(nome, a)
    if nome == "bozze":
        return {"bozze": cervello.bozze()}
    if nome == "conferma_bozze":
        return cervello.conferma_bozze(a.get("ids"))
    if nome == "scarta_bozze":
        return cervello.scarta_bozze(a["ids"])
    if nome == "cattura":
        return cervello.cattura(a["testo"], a.get("titolo", ""))
    if nome == "inbox":
        return {"elementi": cervello.vault.inbox(),
                "nota": "I file non testuali (foto, PDF) vanno letti dal loro percorso, se puoi."}
    if nome == "archivia_cattura":
        return cervello.archivia_cattura(a["file"])
    if nome == "chiudi":
        r = cervello.chiudi(a["materia"], a.get("fatto", ""), a.get("prossimo_passo", ""),
                            a.get("minuti", 0), a.get("note", ""))
        r["bozze"] = cervello.conferma_bozze(tranne=a.get("lascia_in_bozza"))
        return r
    if nome == "lacune":
        return cervello.lacune(a.get("materia"))
    if nome == "manutenzione":
        return cervello.manutenzione()
    if nome == "imposta_esame":
        return cervello.imposta_esame(a["materia"], a["data"])
    if nome == "aggiungi_materiale_esame":
        return cervello.aggiungi_materiale_esame(a["materia"], a["titolo"], a["contenuto"])
    if nome == "prepara_esame":
        return cervello.prepara_esame(a["materia"])
    raise KeyError(nome)


def gestisci(cervello: Cervello, msg: dict, sessione: dict = None):
    """Restituisce la risposta JSON-RPC, oppure None per le notifiche."""
    metodo, mid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    if mid is None:
        return None   # notifica (es. notifications/initialized): nessuna risposta

    def ok(risultato):
        return {"jsonrpc": "2.0", "id": mid, "result": risultato}

    def errore(codice, testo):
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": codice, "message": testo}}

    if metodo == "initialize":
        chiesta = params.get("protocolVersion")
        return ok({"protocolVersion": chiesta if chiesta in VERSIONI else VERSIONI[0],
                   "capabilities": {"tools": {}, "prompts": {}},
                   "serverInfo": {"name": "sinapsi", "version": __version__},
                   "instructions": ISTRUZIONI_MCP})
    if metodo == "ping":
        return ok({})
    if metodo == "tools/list":
        return ok({"tools": [{"name": n, "description": d, "inputSchema": s} for n, d, s in STRUMENTI]})
    if metodo == "tools/call":
        nome, argomenti = params.get("name"), params.get("arguments") or {}
        if nome not in {n for n, _, _ in STRUMENTI}:
            return errore(-32602, "Strumento sconosciuto: %s" % nome)
        try:
            risultato = esegui(cervello, nome, argomenti, sessione)
            testo = json.dumps(risultato, ensure_ascii=False, indent=1)
            return ok({"content": [{"type": "text", "text": testo}], "isError": False})
        except KeyError as e:
            return ok({"content": [{"type": "text", "text": "Manca il parametro %s." % e}], "isError": True})
        except OSError as e:               # str(e) conterrebbe il percorso del computer
            return ok({"content": [{"type": "text", "text": "Errore: %s" % (e.strerror or "errore di file")}],
                       "isError": True})
        except (ValueError, TypeError) as e:
            return ok({"content": [{"type": "text", "text": "Errore: %s" % e}], "isError": True})
    if metodo == "prompts/list":
        return ok({"prompts": [{"name": n, "description": p["descrizione"], "arguments": p["argomenti"]}
                               for n, p in PROMPT.items()]})
    if metodo == "prompts/get":
        p = PROMPT.get(params.get("name"))
        if not p:
            return errore(-32602, "Prompt sconosciuto: %s" % params.get("name"))
        valori = {x["name"]: "" for x in p["argomenti"]}
        valori.update({k: str(v) for k, v in (params.get("arguments") or {}).items() if k in valori})
        testo = " ".join(p["testo"].format(**valori).split())
        return ok({"description": p["descrizione"],
                   "messages": [{"role": "user", "content": {"type": "text", "text": testo}}]})
    return errore(-32601, "Metodo non supportato: %s" % metodo)


def avvia(radice, spazio=None, ingresso=None, uscita=None):
    ingresso = ingresso or sys.stdin
    uscita = uscita or sys.stdout
    for flusso in (ingresso, uscita):
        if hasattr(flusso, "reconfigure"):
            flusso.reconfigure(encoding="utf-8", newline="\n")   # Windows: niente cp1252, niente \r\n
    from .spazi import Casa
    casa = Casa(radice)
    chiave = casa.chiave(spazio)
    cervello = casa.cervello(chiave)
    aperti = casa.leggibili_da(chiave)
    sessione = {"spazio": chiave, "aperti": aperti,
                "cervelli_aperti": [(x["nome"], casa.cervello(x["id"])) for x in aperti]}
    print("Sinapsi MCP in ascolto (spazio: %s, cartella: %s)" % (chiave, radice), file=sys.stderr)
    for riga in ingresso:
        riga = riga.strip()
        if not riga:
            continue
        try:
            msg = json.loads(riga)
        except ValueError:
            risposta = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "JSON non valido"}}
        else:
            try:
                risposta = gestisci(cervello, msg, sessione) if isinstance(msg, dict) else None
            except Exception as e:   # il server non deve mai morire per una richiesta
                risposta = {"jsonrpc": "2.0", "id": msg.get("id"),
                            "error": {"code": -32603, "message": "Errore interno: %s" % e}}
        if risposta is not None:
            uscita.write(json.dumps(risposta, ensure_ascii=False) + "\n")
            uscita.flush()
