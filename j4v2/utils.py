from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import os
import random
import string
import json

int_to_day = {
    0: "Lunedì",
    1: "Martedì",
    2: "Mercoledì",
    3: "Giovedì",
    4: "Venerdì",
    5: "Sabato",
    6: "Domenica"
}

int_to_month = {
    1: "Gennaio",
    2: "Febbraio",
    3: "Marzo",
    4: "Aprile",
    5: "Maggio",
    6: "Giugno",
    7: "Luglio",
    8: "Agosto",
    9: "Settembre",
    10: "Ottobre",
    11: "Novembre",
    12: "Dicembre"
}

ruoli_text_dict = {
    0: "Ruolo: User",
    1: "Ruolo: Admin",
    2: "Ruolo: Developer"
}


def _clean_string(value):
    if value is None:
        return ""
    return str(value).strip()


def _parse_csv_ints(value, field_name, allow_empty = True, min_value = 0, require_descending = False):
    if value is None:
        if allow_empty:
            return []
        raise ValueError(f"'{field_name}' non può essere vuoto.")

    if isinstance(value, (list, tuple)):
        items = value
    else:
        items = str(value).split(",")

    parsed = []
    for item in items:
        cleaned = _clean_string(item)
        if cleaned == "":
            if allow_empty:
                continue
            raise ValueError(f"'{field_name}' contiene un valore vuoto.")

        try:
            number = int(cleaned)
        except (TypeError, ValueError):
            raise ValueError(f"'{field_name}' deve contenere solo numeri interi separati da virgola.")

        if number < min_value:
            raise ValueError(f"'{field_name}' non può contenere valori minori di {min_value}.")

        parsed.append(number)

    if require_descending and len(parsed) > 1:
        for previous, current in zip(parsed, parsed[1:]):
            if current >= previous:
                raise ValueError(f"'{field_name}' deve essere ordinato in modo decrescente, ad esempio '15,10,5'.")

    return parsed


def italian_to_unix(italian_time: datetime) -> int:
    if italian_time is None:
        return None
    
    dt = italian_time.replace(tzinfo = ZoneInfo("Europe/Rome")) # il datetime è SEMPRE considerato italiano

    utc_time = dt.astimezone(ZoneInfo("UTC"))
    unix_time = int(utc_time.timestamp())
    return unix_time


def unix_to_italian(unix_time) -> datetime:
    if unix_time is None:
        return None
    output_utc = datetime.fromtimestamp(unix_time, tz = timezone.utc)
    output_ita = output_utc.astimezone(ZoneInfo("Europe/Rome"))
    return output_ita

from j4v2.models import User # qui per evitare circular import

def gara_to_dict(gara):
    squadre_ordinate = sorted(gara.squadre, key = lambda squadra: squadra.ordine)
    problema_riferimenti = {
        id(problema): f"P{indice}"
        for indice, problema in enumerate(gara.problemi, start = 1)
    }
    problema_riferimenti_per_id = {
        problema.id: problema_riferimenti[id(problema)]
        for problema in gara.problemi
    }
    squadra_riferimenti = {
        id(squadra): f"S{indice}"
        for indice, squadra in enumerate(squadre_ordinate, start = 1)
    }

    return {
        "titolo": gara.titolo,
        "unix_start": gara.unix_start,
        "start_manuale": gara.start_manuale,

        "stato": gara.stato,
        "is_allenamento": gara.is_allenamento,
        "is_pubblica": gara.is_pubblica,

        "durata": gara.durata,
        "n": gara.n,
        "fine_incremento": gara.fine_incremento,
        "tempo_jolly": gara.tempo_jolly,
        "bonus_risposte_json": gara.bonus_risposte_json,
        "bonus_fullato_json": gara.bonus_fullato_json,
        "minuti_oscuri": gara.minuti_oscuri,
        "top_n_squadre_nascoste": gara.top_n_squadre_nascoste,

        "problemi": [
            {
                "riferimento": problema_riferimenti[id(problema)],
                "titolo": problema.titolo,
                "risultato": problema.risultato,
                "valore": problema.VALORE
            }
            for problema in gara.problemi
        ],

        "squadre": [
            {
                "riferimento": squadra_riferimenti[id(squadra)],
                "nome": squadra.nome,
                "is_ospite": squadra.is_ospite,
                # non metto email, identificativo e codice squadra
                "bonus_punti": squadra.bonus_punti,
                "ha_fullato": squadra.ha_fullato,
                "unix_time_full": squadra.unix_time_full,
                "jolly": (
                    problema_riferimenti_per_id[squadra.jolly_id]
                    if squadra.jolly_id is not None
                    else None
                )
            }
            for squadra in squadre_ordinate
        ],

        "submissions": [
            {
                "squadra": squadra_riferimenti[id(submission.squadra)],
                "problema": problema_riferimenti[id(submission.problema)],
                "unix_time": submission.unix_time,
                "risultato": submission.risultato,
                "is_corretta": submission.is_corretta,
                "stato_jolly": submission.stato_jolly,
                "is_scelta_jolly": submission.is_scelta_jolly,
                "is_enabled": submission.is_enabled
            }
            for submission in gara.submissions
        ]
    }

def costruisci_gara(dati):
    from j4v2 import db
    from j4v2.models import Gara, Problema, Squadra, Submission

    if not isinstance(dati, dict):
        raise ValueError("Il contenuto del file deve essere un oggetto JSON.")

    def field(record, name):
        if not isinstance(record, dict) or name not in record:
            raise ValueError(f"Campo mancante o non valido: '{name}'.")
        return record[name]

    def text(value, name, max_length, allow_empty = False):
        if (
            not isinstance(value, str)
            or len(value) > max_length
            or (not value and not allow_empty)
            or (value and not value.strip())
        ):
            descrizione = "testo" if allow_empty else "testo non vuoto"
            raise ValueError(f"'{name}' deve essere un {descrizione} di massimo {max_length} caratteri.")
        return value

    def boolean(value, name):
        if not isinstance(value, bool):
            raise ValueError(f"'{name}' deve essere true oppure false.")
        return value

    def integer(value, name, minimum = None, maximum = None, nullable = False):
        if nullable and value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"'{name}' deve essere un numero intero.")
        if minimum is not None and value < minimum:
            raise ValueError(f"'{name}' non può essere minore di {minimum}.")
        if maximum is not None and value > maximum:
            raise ValueError(f"'{name}' non può essere maggiore di {maximum}.")
        return value

    def array(value, name, allow_empty):
        if not isinstance(value, list) or (not allow_empty and not value):
            suffisso = "una lista" if allow_empty else "una lista non vuota"
            raise ValueError(f"'{name}' deve essere {suffisso}.")
        return value

    def bonus_json(value, name):
        if not isinstance(value, str):
            raise ValueError(f"'{name}' deve contenere una lista JSON.")
        try:
            valori = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError(f"'{name}' non contiene una lista JSON valida.") from exc
        if not isinstance(valori, list) or any(type(valore) is not int for valore in valori):
            raise ValueError(f"'{name}' deve contenere solo numeri interi.")
        valori = _parse_csv_ints(valori, name, allow_empty = True, min_value = 0, require_descending = True)
        risultato = json.dumps(valori, separators = (",", ":"))
        if len(risultato) > 16:
            raise ValueError(f"'{name}' supera la lunghezza massima consentita.")
        return risultato

    titolo = text(field(dati, "titolo"), "titolo", 64)
    unix_start = integer(field(dati, "unix_start"), "unix_start", nullable = True)
    start_manuale = boolean(field(dati, "start_manuale"), "start_manuale")
    if unix_start is None and not start_manuale:
        raise ValueError("'unix_start' è obbligatorio se l'avvio non è manuale.")

    stato = integer(field(dati, "stato"), "stato", minimum = 1, maximum = 3)
    is_allenamento = boolean(field(dati, "is_allenamento"), "is_allenamento")
    is_pubblica = boolean(field(dati, "is_pubblica"), "is_pubblica")
    durata = integer(field(dati, "durata"), "durata", minimum = 1)
    n = integer(field(dati, "n"), "n", minimum = 0 if is_allenamento else 1)
    fine_incremento = integer(field(dati, "fine_incremento"), "fine_incremento", minimum = 0)
    tempo_jolly = integer(field(dati, "tempo_jolly"), "tempo_jolly", minimum = 1)
    bonus_risposte_json = bonus_json(field(dati, "bonus_risposte_json"), "bonus_risposte_json")
    bonus_fullato_json = bonus_json(field(dati, "bonus_fullato_json"), "bonus_fullato_json")
    minuti_oscuri = integer(field(dati, "minuti_oscuri"), "minuti_oscuri", minimum = 0)
    top_n_squadre_nascoste = integer(
        field(dati, "top_n_squadre_nascoste"),
        "top_n_squadre_nascoste",
        minimum = 0
    )
    if top_n_squadre_nascoste == 1:
        raise ValueError("'top_n_squadre_nascoste' deve essere 0 oppure almeno 2.")

    problemi = array(field(dati, "problemi"), "problemi", allow_empty = False)
    problemi_per_riferimento = {}
    for indice, dati_problema in enumerate(problemi, start = 1):
        riferimento = text(field(dati_problema, "riferimento"), f"riferimento del problema {indice}", 64)
        if riferimento in problemi_per_riferimento:
            raise ValueError(f"Riferimento problema duplicato: '{riferimento}'.")
        problemi_per_riferimento[riferimento] = Problema(
            titolo = text(field(dati_problema, "titolo"), f"titolo del problema {indice}", 64, allow_empty = True),
            risultato = integer(field(dati_problema, "risultato"), f"risultato del problema {indice}", minimum = 0, maximum = 9999),
            VALORE = integer(field(dati_problema, "valore"), f"valore del problema {indice}", nullable = True),
        )

    squadre = array(field(dati, "squadre"), "squadre", allow_empty = False)
    squadre_per_riferimento = {}
    riferimenti_jolly = []
    for indice, dati_squadra in enumerate(squadre, start = 1):
        riferimento = text(field(dati_squadra, "riferimento"), f"riferimento della squadra {indice}", 64)
        if riferimento in squadre_per_riferimento:
            raise ValueError(f"Riferimento squadra duplicato: '{riferimento}'.")
        jolly = field(dati_squadra, "jolly")
        if jolly is not None:
            jolly = text(jolly, f"jolly della squadra {indice}", 64)
            if jolly not in problemi_per_riferimento:
                raise ValueError(f"Il jolly della squadra {indice} fa riferimento a un problema inesistente.")

        squadra = Squadra(
            nome = text(field(dati_squadra, "nome"), f"nome della squadra {indice}", 64),
            ordine = indice - 1,
            is_ospite = boolean(field(dati_squadra, "is_ospite"), f"is_ospite della squadra {indice}"),
            identificativo_squadra = "".join(random.choices(string.ascii_uppercase, k = 6)),
            codice_accesso_squadra = "".join(random.choices(string.digits, k = 6)),
            bonus_punti = integer(field(dati_squadra, "bonus_punti"), f"bonus_punti della squadra {indice}"),
            ha_fullato = boolean(field(dati_squadra, "ha_fullato"), f"ha_fullato della squadra {indice}"),
            unix_time_full = integer(field(dati_squadra, "unix_time_full"), f"unix_time_full della squadra {indice}", nullable = True),
        )
        squadre_per_riferimento[riferimento] = squadra
        riferimenti_jolly.append((squadra, jolly))

    nuova_gara = Gara(
        titolo = titolo,
        unix_start = unix_start,
        start_manuale = start_manuale,
        stato = stato,
        is_allenamento = is_allenamento,
        is_pubblica = is_pubblica,
        durata = durata,
        n = n,
        fine_incremento = fine_incremento,
        tempo_jolly = tempo_jolly,
        bonus_risposte_json = bonus_risposte_json,
        bonus_fullato_json = bonus_fullato_json,
        minuti_oscuri = minuti_oscuri,
        top_n_squadre_nascoste = top_n_squadre_nascoste,
    )

    for problema in problemi_per_riferimento.values():
        problema.gara = nuova_gara
    for squadra in squadre_per_riferimento.values():
        squadra.gara = nuova_gara

    submissions = array(field(dati, "submissions"), "submissions", allow_empty = True)
    for indice, dati_submission in enumerate(submissions, start = 1):
        riferimento_squadra = text(field(dati_submission, "squadra"), f"squadra della submission {indice}", 64)
        riferimento_problema = text(field(dati_submission, "problema"), f"problema della submission {indice}", 64)
        if riferimento_squadra not in squadre_per_riferimento:
            raise ValueError(f"La submission {indice} fa riferimento a una squadra inesistente.")
        if riferimento_problema not in problemi_per_riferimento:
            raise ValueError(f"La submission {indice} fa riferimento a un problema inesistente.")

        is_scelta_jolly = boolean(field(dati_submission, "is_scelta_jolly"), f"is_scelta_jolly della submission {indice}")
        stato_jolly = integer(field(dati_submission, "stato_jolly"), f"stato_jolly della submission {indice}", minimum = -1, maximum = 1)
        if is_scelta_jolly != (stato_jolly != 0):
            raise ValueError(f"La submission {indice} ha uno stato jolly incoerente.")

        Submission(
            gara = nuova_gara,
            squadra = squadre_per_riferimento[riferimento_squadra],
            problema = problemi_per_riferimento[riferimento_problema],
            unix_time = integer(field(dati_submission, "unix_time"), f"unix_time della submission {indice}"),
            risultato = integer(field(dati_submission, "risultato"), f"risultato della submission {indice}", minimum = 0, maximum = 9999),
            is_corretta = boolean(field(dati_submission, "is_corretta"), f"is_corretta della submission {indice}"),
            stato_jolly = stato_jolly,
            is_scelta_jolly = is_scelta_jolly,
            is_enabled = boolean(field(dati_submission, "is_enabled"), f"is_enabled della submission {indice}"),
        )

    db.session.add(nuova_gara)
    db.session.flush()
    for squadra, riferimento_jolly in riferimenti_jolly:
        if riferimento_jolly is not None:
            squadra.jolly_id = problemi_per_riferimento[riferimento_jolly].id
    db.session.flush()

    return nuova_gara


def request_find_mistake(form):
    if form is None:
        return "Errore: form non pervenuto."

    if not hasattr(form, "titolo") or _clean_string(form.titolo.data) == "":
        return "Inserire un titolo valido per la gara."

    for field_name, label, minimum in [
        ("durata", "Durata", 1),
        ("n", "n", 1),
        ("fine_incremento", "Minuti di incremento automatico", 0),
        ("tempo_jolly", "Minuti per la scelta del jolly", 0),
        ("minuti_oscuri", "Minuti a classifica oscurata", 0),
        ("top_n_squadre_nascoste", "Squadre nascoste a fine gara", 0),
    ]:
        if getattr(form, "is_allenamento", None) is not None and form.is_allenamento.data and field_name in ["n", "fine_incremento", "top_n_squadre_nascoste"]:
            continue

        if not hasattr(form, field_name):
            return f"Inserire un valore valido per '{label}'."

        value = getattr(form, field_name).data
        if value is None:
            return f"Inserire un valore valido per '{label}'."

        try:
            number = int(value)
        except (TypeError, ValueError):
            return f"Il campo '{label}' deve essere un numero intero."

        if number < minimum:
            return f"Il campo '{label}' deve essere maggiore o uguale a {minimum}."

        if field_name == "top_n_squadre_nascoste" and number == 1:
            return "Il numero di squadre da nascondere deve essere 0 oppure almeno 2."

    if (not hasattr(form, "datetime_start") or form.datetime_start.data is None) and form.start_manuale.data is False:
        return "Inserire una data e ora di inizio valida."

    if form.start_manuale.data is False:
        dt_start = form.datetime_start.data
        if dt_start.tzinfo is None:
            dt_start = dt_start.replace(tzinfo = ZoneInfo("Europe/Rome"))
        else:
            dt_start = dt_start.astimezone(ZoneInfo("Europe/Rome"))
        now_unix = int(datetime.now(timezone.utc).timestamp())
        if italian_to_unix(dt_start) < now_unix:
            return "La data e ora di inizio della gara non può essere nel passato."

    if not hasattr(form, "problemi") or form.problemi is None:
        return "Inserire almeno un problema."

    if len(form.problemi) == 0:
        return "Inserire almeno un problema."

    for index, problema in enumerate(form.problemi, start = 1):
        if problema is None:
            return f"Il problema {index} non è valido."

        if not hasattr(problema, "risultato") or problema.risultato.data is None:
            return f"Inserire un risultato valido per il problema {index}."

        try:
            risultato = int(problema.risultato.data)
        except (TypeError, ValueError):
            return f"Il risultato del problema {index} deve essere un numero intero."

        if risultato < 0 or risultato > 9999:
            return f"Il risultato del problema {index} deve essere compreso tra 0 e 9999."

    if not hasattr(form, "squadre") or form.squadre is None:
        return "Inserire almeno una squadra."

    if len(form.squadre) == 0:
        return "Inserire almeno una squadra."

    for index, squadra in enumerate(form.squadre, start = 1):
        if squadra is None:
            return f"La squadra {index} non è valida."

        nome = getattr(squadra, "nome", None)
        if nome is None or getattr(nome, "data", None) is None or _clean_string(nome.data) == "":
            return f"Inserire un nome valido per la squadra {index}."

    for field_name, label in [("bonus_risposte_string", "Bonus velocità"), ("bonus_fullato_string", "Bonus per chi fulla")]:
        if getattr(form, "is_allenamento", None) is not None and form.is_allenamento.data:
            continue

        if not hasattr(form, field_name):
            continue

        value = getattr(form, field_name).data
        if value is None or _clean_string(value) == "":
            continue

        try:
            parsed = _parse_csv_ints(value, label, allow_empty = False, min_value = 0, require_descending = True)
        except ValueError as exc:
            return str(exc)

    for field_name, label in [("user_controllanti_string", "Utenti controllanti"), ("user_spettatori_string", "Utenti spettatori")]:
        if not hasattr(form, field_name):
            continue

        if field_name == "user_spettatori_string":
            is_private = getattr(form, "is_privata", None) is not None and form.is_privata.data
            if not is_private:
                continue

        value = getattr(form, field_name).data
        if value is None or _clean_string(value) == "":
            continue

        usernames = [username.strip() for username in str(value).split(",") if username.strip() != ""]
        if not usernames:
            continue
        for username in usernames:
            if len(username) < 3 or len(username) > 16:
                return f"'{label}' contiene uno o più username invalidi."
            if not User.query.filter_by(username = username).first():
                return f"'{label}' contiene uno o più username non esistenti."

    return None

def get_meme_filename():
    directory_meme = os.path.join(os.path.dirname(__file__), "static", "images", "meme")
    filenames = [f for f in os.listdir(directory_meme) if os.path.isfile(os.path.join(directory_meme, f))]

    if filenames:
        return random.choice(filenames)

    return None
