from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from flask import render_template, redirect, url_for, flash, abort, request, jsonify, make_response, session
from flask_login import login_user, logout_user, current_user, login_required
from j4v2 import app, db, bcrypt
from j4v2.models import *
from j4v2.forms import LoginForm, RegistrationForm, RequestForm, UserManagementForm, GaraReviewForm, CsrfForm, TeamLoginForm
from j4v2.utils import *
from j4v2.classifica_builder import *
from sqlalchemy import or_
from sqlalchemy.exc import SQLAlchemyError

import random
import string
import json
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle


def get_gara_approvata_or_404(gara_id):
    gara = Gara.query.get(gara_id)
    if not gara or gara.stato == 0:
        abort(404)
    return gara


def get_team_auth():
    return session.get("team_auth")


def gara_team_in_corso(gara, now_unix):
    if gara.unix_start is None or gara.stato not in (1, 2):
        return False
    return gara.unix_start <= now_unix <= gara.unix_start + gara.durata * 60 + 3


@app.before_request
def aggiorna_database_preprocessor():
    now_unix = int(datetime.now(timezone.utc).timestamp())

    gare_da_attualizzare = Gara.query.filter(Gara.unix_start != None, Gara.unix_start <= now_unix, Gara.stato == 1).all()
    if gare_da_attualizzare:
        for gara in gare_da_attualizzare:
            gara.stato = 2

    gare_da_archiviare = Gara.query.filter(Gara.unix_start != None, Gara.unix_start + Gara.durata * 60 + 86400 <= now_unix, Gara.stato == 2).all()
    if gare_da_archiviare:
        for gara in gare_da_archiviare:
            gara.stato = 3
    
    db.session.commit()

@app.before_request
def enforce_ban():
    if current_user.is_authenticated and current_user.ruolo == -1: # questo non dovrebbe mai accadere in teoria
        logout_user()
        flash("Accesso all'accout negato: la richiesta di creazione del tuo account deve prima essere approvata da un admin", "danger")
        return redirect(url_for("index"))

    if current_user.is_authenticated and current_user.ruolo == -2:
        logout_user()
        flash("Accesso all'account negato: sei stato bannato da Jeiquarta. Se pensi che sia un errore, contatta un admin", "danger")
        return redirect(url_for("index"))

@app.context_processor
def inject_variables():
    return {
        "active_theme": app.config["ACTIVE_THEME"],
        "asset_version": app.config["ASSET_VERSION"],
        "team_auth": get_team_auth()
    }


@app.after_request
def prevent_html_cache(response):
    if response.content_type and response.content_type.startswith("text/html"):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


@app.route("/asset-version")
def asset_version():
    response = jsonify(version=app.config["ASSET_VERSION"])
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response


@app.errorhandler(400)
def bad_request(e):
    return render_template("error.html", title = "Richiesta non valida", error = 400, descrizione = "La richiesta inviata al server non è valida.", meme_filename = get_meme_filename()), 400
@app.errorhandler(401)
def unauthorized(e):
    return render_template("error.html", title = "Non autorizzato", error = 401, descrizione = "Devi effettuare il login per accedere a questa pagina.", meme_filename = get_meme_filename()), 401
@app.errorhandler(403)
def forbidden(e):
    return render_template("error.html", title = "Accesso negato", error = 403, descrizione = "Non hai i permessi necessari per accedere a questa pagina.", meme_filename = get_meme_filename()), 403
@app.errorhandler(404)
def page_not_found(e):
    return render_template("error.html", title = "Pagina non trovata", error = 404, descrizione = "La pagina che stai cercando non esiste.", meme_filename = get_meme_filename()), 404


@app.route("/")
def index():
    return redirect(url_for("calendario"))

@app.route("/about")
def about():
    return render_template("about.html", title = "About")

@app.route("/calendario")
def calendario():
    now_unix = int(datetime.now(timezone.utc).timestamp())

    gare_in_corso = Gara.query.filter(
        Gara.stato == 2,
        Gara.unix_start != None, # teoricamente ridondante
        or_(
            Gara.is_pubblica == True,
            current_user.is_authenticated and current_user.ruolo >= 1,
            current_user.is_authenticated and current_user == Gara.richiedente, # teoricamente ridondante
            current_user.is_authenticated and Gara.user_spettatori.any(User.id == current_user.id)
        )
    ).all()
    gare_in_corso.sort(key = lambda g: g.unix_start)

    gare_prossime = Gara.query.filter(
        Gara.stato == 1,
        Gara.unix_start != None,
        Gara.unix_start - now_unix <= 86400,
        or_(
            Gara.is_pubblica == True,
            current_user.is_authenticated and current_user.ruolo >= 1,
            current_user.is_authenticated and current_user == Gara.richiedente, # teoricamente ridondante
            current_user.is_authenticated and Gara.user_spettatori.any(User.id == current_user.id)
        )
    ).all()
    gare_prossime.sort(key = lambda g: g.unix_start)
    
    gare_da_startare = Gara.query.filter(
        Gara.stato == 1,
        Gara.unix_start == None,
        Gara.start_manuale == True,
        or_(
            Gara.is_pubblica == True,
            current_user.is_authenticated and current_user.ruolo >= 1,
            current_user.is_authenticated and current_user == Gara.richiedente, # teoricamente ridondante
            current_user.is_authenticated and Gara.user_spettatori.any(User.id == current_user.id)
        )
    ).all()
    
    gare_lontane = Gara.query.filter(
        Gara.stato == 1,
        Gara.unix_start != None,
        Gara.unix_start - now_unix > 86400,
        or_(
            Gara.is_pubblica == True,
            current_user.is_authenticated and current_user.ruolo >= 1,
            current_user.is_authenticated and current_user == Gara.richiedente, # teoricamente ridondante
            current_user.is_authenticated and Gara.user_spettatori.any(User.id == current_user.id)
        )
    ).all()
    gare_lontane.sort(key = lambda g: g.unix_start)

    calendario_vuoto = not (gare_in_corso or gare_prossime or gare_lontane or gare_da_startare)

    return render_template("calendario.html",
        title = "Calendario",
        gare_in_corso = gare_in_corso,
        gare_prossime = gare_prossime,
        gare_future = gare_lontane + gare_da_startare,
        calendario_vuoto = calendario_vuoto,
        server_time = now_unix
    )

@app.route("/archivio_gare")
def archivio_gare():
    gare_terminate = Gara.query.filter(
        Gara.stato == 3,
        or_(
            Gara.is_pubblica == True,
            current_user.is_authenticated and current_user.ruolo >= 1,
            current_user.is_authenticated and current_user == Gara.richiedente, # teoricamente ridondante
            current_user.is_authenticated and Gara.user_spettatori.any(User.id == current_user.id)
        )
    ).all()
    gare_terminate.sort(key = lambda g: g.unix_start, reverse = True)
    return render_template("archivio_gare.html", title = "Archivio gare", gare_terminate = gare_terminate)



@app.route("/gare/<id>/preview")
def visualizza_gara(id):
    gara = get_gara_approvata_or_404(id)
    if not gara.is_pubblica:
        if not current_user.is_authenticated:
            abort(401)
        if current_user.ruolo < 1 and current_user not in gara.user_spettatori and current_user != gara.richiedente:
            abort(403)
    
    return render_template("visualizza_gara.html", title = f"Preview: {gara.titolo}", gara = gara)


@app.route("/gare/<id>/classifica")
def classifica(id):
    gara = get_gara_approvata_or_404(id)
    if not gara.is_pubblica:
        if not current_user.is_authenticated:
            abort(401)
        if current_user.ruolo < 1 and current_user not in gara.user_spettatori and current_user != gara.richiedente:
            abort(403)

    return render_template("classifica.html", title = gara.titolo, gara = gara.basic_dict())

@app.route("/gare/<id>/get_classifica_table")
def get_classifica_table(id):
    gara = get_gara_approvata_or_404(id)
    if not gara.is_pubblica:
        if not current_user.is_authenticated:
            abort(401)
        if current_user.ruolo < 1 and current_user not in gara.user_spettatori and current_user != gara.richiedente:
            abort(403)

    if gara.unix_start:
        update_from_submissions(gara)

    secondi_passati = 0

    tempo_label = "Non è stato ancora fissato l'inizio di questa gara"
    if (gara.unix_start):
        secondi_passati = int(datetime.now(timezone.utc).timestamp()) - gara.unix_start
        if secondi_passati < 0:
            tempo_label = f"La gara inizierà alle {gara.datetime_formattato['orario']}"
            if secondi_passati < - 3600*24:
                tempo_label += f" del {gara.datetime_formattato['data_contratta']}"
        elif secondi_passati > gara.durata * 60:
            tempo_label = "Gara terminata"
        else:
            total = (gara.durata * 60) - secondi_passati
            hours, remainder = divmod(total, 3600)
            minutes, seconds = divmod(remainder, 60)
            tempo_label = (f"{hours} h " if hours else "") + (f"{minutes:02} min " if minutes or hours else "") + f"{seconds:02} sec"

    oscuramento = ( (gara.durata * 60 - secondi_passati) <= gara.minuti_oscuri * 60 ) and not secondi_passati > gara.durata * 60

    valori_aggiornati = get_valori_aggiornati(gara) if not oscuramento else None
    righe_aggiornate = get_righe_aggiornate(gara) if not oscuramento else None

    return jsonify({
        "valori": valori_aggiornati,
        "righe": righe_aggiornate,
        "tempo": tempo_label,
        "oscuramento": 1 if oscuramento else 0,
        "classifica_archiviata": secondi_passati > gara.durata * 60 + 86400,
        "squadre_nascoste": min(gara.top_n_squadre_nascoste, gara.numero_squadre - gara.numero_ospiti),
        "numero_squadre_non_ospiti": gara.numero_squadre - gara.numero_ospiti
    })


@app.route("/gare/<id>/esporta")
def esporta(id):
    gara = get_gara_approvata_or_404(id)
    if not gara.is_pubblica:
        if not current_user.is_authenticated:
            abort(401)
        if current_user.ruolo < 1 and current_user not in gara.user_spettatori and current_user != gara.richiedente:
            abort(403)

    dati = gara_to_dict(gara)

    response = make_response(json.dumps(dati, ensure_ascii = False, indent = 4))
    response.headers["Content-Type"] = "application/json"
    response.headers["Content-Disposition"] = (f'attachment; filename="gara_{id}.json"')

    return response

@app.route("/importa_json_gara", methods = ["POST"])
def importa_json_gara():
    if not current_user.is_authenticated:
        abort(401)
    if current_user.ruolo < 1:
        abort(403)

    form = CsrfForm()
    if not form.validate_on_submit():
        abort(400)

    file = request.files.get("file")

    if file is None or not file.filename:
        flash("Seleziona un file JSON da caricare.", "warning")
        return redirect(url_for("area_riservata"))

    try:
        dati = json.load(file)
        nuova_gara = costruisci_gara(dati)
        nuova_gara.richiedente_id = current_user.id
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        flash(f"Impossibile importare il file JSON: {exc}", "danger")
    except SQLAlchemyError:
        db.session.rollback()
        app.logger.exception("Errore durante l'importazione della gara da JSON")
        flash("Errore durante il salvataggio della gara importata.", "danger")
    else:
        flash(f"Gara \"{nuova_gara.titolo}\" importata correttamente.", "success")

    return redirect(url_for("area_riservata"))


@app.route("/gare/<id>/gestisci")
def gestisci_gara(id):
    gara = get_gara_approvata_or_404(id)
    if not current_user.is_authenticated:
        abort(401)
    if current_user.ruolo < 1 and current_user not in gara.user_controllanti and current_user != gara.richiedente:
        abort(403)

    return render_template(
        "gestisci_gara.html",
        title = "Gestisci_gara",
        gara = gara,
        squadre = gara.squadre,
        problemi = gara.problemi,
        start_form = CsrfForm(),
        submission_form = CsrfForm()
    )


@app.route("/gare/<int:id>/gestisci/codici-squadre.pdf")
def scarica_codici_squadre_pdf(id):
    gara = get_gara_approvata_or_404(id)
    if not current_user.is_authenticated:
        abort(401)
    if current_user.ruolo < 1 and current_user not in gara.user_controllanti and current_user != gara.richiedente:
        abort(403)

    pdf_buffer = BytesIO()
    document = SimpleDocTemplate(
        pdf_buffer,
        pagesize = A4,
        leftMargin = 18 * mm,
        rightMargin = 18 * mm,
        topMargin = 18 * mm,
        bottomMargin = 18 * mm,
        title = "Codici di accesso squadre",
        author = "Jeiquarta"
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TeamCodesTitle",
        parent = styles["Title"],
        alignment = TA_CENTER,
        fontName = "Helvetica-Bold",
        fontSize = 20,
        leading = 24,
        spaceAfter = 8
    )
    gara_style = ParagraphStyle(
        "TeamCodesGara",
        parent = styles["Heading2"],
        alignment = TA_CENTER,
        fontName = "Helvetica",
        fontSize = 13,
        leading = 16,
        spaceAfter = 14
    )
    table_style = ParagraphStyle(
        "TeamCodesTable",
        parent = styles["BodyText"],
        fontName = "Helvetica",
        fontSize = 10,
        leading = 12
    )

    elements = [
        Paragraph("Codici di accesso squadre", title_style),
        Paragraph(gara.titolo, gara_style)
    ]

    table_data = [[
        Paragraph("Squadra", table_style),
        Paragraph("Identificativo", table_style),
        Paragraph("Codice", table_style)
    ]]
    for squadra in gara.squadre:
        table_data.append([
            Paragraph(squadra.nome or "", table_style),
            Paragraph(squadra.identificativo_squadra or "", table_style),
            Paragraph(squadra.codice_accesso_squadra or "", table_style)
        ])

    table = Table(
        table_data,
        colWidths = [95 * mm, 42 * mm, 37 * mm],
        repeatRows = 1,
        hAlign = "CENTER"
    )
    table_style_commands = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#808080")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("ALIGN", (1, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#666666")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]
    for row_index in range(1, len(table_data)):
        background = colors.white if row_index % 2 == 1 else colors.HexColor("#e8e8e8")
        table_style_commands.append(("BACKGROUND", (0, row_index), (-1, row_index), background))

    table.setStyle(TableStyle(table_style_commands))
    elements.append(table)
    document.build(elements)

    pdf_buffer.seek(0)
    safe_title = "".join(
        character if character.isalnum() or character in ("-", "_") else "_"
        for character in gara.titolo
    ).strip("_") or "gara"
    response = make_response(pdf_buffer.read())
    response.headers["Content-Type"] = "application/pdf"
    response.headers["Content-Disposition"] = f'attachment; filename="codici_squadre_{safe_title}.pdf"'
    return response


@app.route("/gare/<id>/gestisci/submissions")
def gestisci_submissions(id):
    gara = get_gara_approvata_or_404(id)
    if not current_user.is_authenticated:
        abort(401)
    if current_user.ruolo < 1 and current_user not in gara.user_controllanti and current_user != gara.richiedente:
        abort(403)

    indice_squadre = { squadra.id: indice for indice, squadra in enumerate(gara.squadre, start = 1) }
    indice_problemi = { problema.id: indice for indice, problema in enumerate(gara.problemi, start = 1) }

    submissions = [
        {
            "submission": submission,
            "indice": indice,
            "timestamp": datetime.fromtimestamp(
                submission.unix_time,
                tz = timezone.utc
            ).astimezone(ZoneInfo("Europe/Rome")).strftime("%d/%m/%Y - %H:%M:%S"),
            "codice_squadra": indice_squadre[submission.squadra_id],
            "numero_problema": indice_problemi[submission.problema_id],
        }
        for indice, submission in enumerate(gara.submissions, start = 1)
    ]

    return render_template(
        "gestisci_submissions.html",
        title = "Gestisci submissions",
        gara = gara,
        submissions = submissions
    )


@app.route("/gare/<int:id>/start", methods = ["POST"])
def start_gara_manuale(id):
    gara = get_gara_approvata_or_404(id)
    if not current_user.is_authenticated:
        abort(401)
    if current_user.ruolo < 1 and current_user not in gara.user_controllanti and current_user != gara.richiedente:
        abort(403)
    form = CsrfForm()
    if not form.validate_on_submit():
        abort(400)
    if gara.unix_start is not None or not gara.start_manuale or gara.stato != 1:
        abort(400)

    gara.unix_start = int(datetime.now(timezone.utc).timestamp())
    gara.stato = 2
    db.session.commit()
    flash("La gara è iniziata.", "success")
    return redirect(url_for("gestisci_gara", id = id))


@app.route("/inserimento/submission_admin", methods = ["POST"])
def inserimento_submission_admin():
    id_gara = request.form.get("gara_id")
    id_squadra = request.form.get("squadra_id")
    numero_problema = request.form.get("problema_numero")
    is_jolly = request.form.get("is_jolly") == "on"

    try:
        id_gara = int(id_gara)
        id_squadra = int(id_squadra)
        numero_problema = int(numero_problema)
    except (TypeError, ValueError):
        abort(400)

    gara = Gara.query.get(id_gara)
    if gara and gara.stato == 0:
        abort(404)
    squadra = Squadra.query.get(id_squadra)
    if not gara or not squadra or squadra.gara_id != id_gara:
        abort(400)
    if not current_user.is_authenticated:
        abort(401)
    if current_user.ruolo < 1 and current_user not in gara.user_controllanti and current_user != gara.richiedente:
        abort(403)
    form = CsrfForm()
    if not form.validate_on_submit():
        abort(400)
    if numero_problema < 1 or numero_problema > gara.numero_problemi:
        abort(400)

    problema = gara.problemi[numero_problema - 1]
    risultato = request.form.get("risultato")
    if is_jolly:
        risultato = 0
    else:
        try:
            risultato = int(risultato)
        except (TypeError, ValueError):
            abort(400)
        if risultato < 0 or risultato > 9999:
            abort(400)

    submissions_precedenti_giuste = Submission.query.filter_by(
        is_enabled = True,
        gara_id = id_gara,
        squadra_id = id_squadra,
        problema_id = problema.id,
        is_corretta = True
    ).all()
    stato_jolly = 0
    if is_jolly:
        if squadra.jolly_id is not None:
            flash("Errore: la squadra ha già piazzato un jolly in precedenza", "danger")
            return redirect(url_for("gestisci_gara", id = id_gara))
        squadra.jolly_id = problema.id
        if submissions_precedenti_giuste:
            stato_jolly = -1 # il jolly è piazzato dopo una submission corretta
        else:
            stato_jolly = 1

    stato_jolly_allenamento = 1
    id_squadre_affette = [id_squadra]
    if is_jolly and gara.is_allenamento:
        if id_squadra != gara.squadre[0].id:
            flash("Errore: solo il capitano può impostare il jolly", "danger")
            return redirect(url_for("gestisci_gara", id = id_gara))
        
        id_squadre_affette = [s.id for s in gara.squadre]
        submissions_precedenti_giuste_team = Submission.query.filter_by(
            is_enabled = True,
            gara_id = id_gara,
            problema_id = problema.id,
            is_corretta = True
        ).all()
        if submissions_precedenti_giuste_team:
            stato_jolly_allenamento = -1
        squadra.jolly_id = problema.id

    for idd in id_squadre_affette:
        new_submission = Submission(
            gara_id = id_gara,
            squadra_id = idd,
            problema_id = problema.id,
            unix_time = int(datetime.now(timezone.utc).timestamp()),
            risultato = risultato,
            is_corretta = (risultato == problema.risultato),
            stato_jolly = stato_jolly if not gara.is_allenamento else stato_jolly_allenamento,
            is_scelta_jolly = is_jolly,
            is_enabled = True,
        )
        db.session.add(new_submission)
    
    db.session.commit()

    return redirect(url_for("gestisci_gara", id = id_gara))


@app.route("/richiedi_gara", methods = ["GET", "POST"])
@login_required
def richiedi_gara():
    if current_user.ruolo < 0:
        abort(403)

    form = RequestForm()

    if form.validate_on_submit():
        mistake = request_find_mistake(form)
        if mistake is not None:
            title = "Richiedi un allenamento" if form.is_allenamento.data and current_user.ruolo == 0 else "Fissa un allenamento" if form.is_allenamento.data else "Richiedi una gara" if current_user.ruolo == 0 else "Fissa una gara"
            return render_template("richiedi_gara.html", title = title, form = form, error_message = mistake)
        try:
            new_gara = Gara(
                titolo = form.titolo.data,
                unix_start = italian_to_unix(form.datetime_start.data) if form.start_manuale.data is False else None,
                start_manuale = form.start_manuale.data,
                stato = 0 if current_user.ruolo <= 0 else 1,
                richiedente_id = current_user.id,
                is_allenamento = form.is_allenamento.data,
                is_pubblica = not form.is_privata.data,
                is_modificabile_da_richiedente = True,
                durata = form.durata.data,
                n = form.n.data,
                fine_incremento = form.fine_incremento.data,
                tempo_jolly = form.tempo_jolly.data,
                bonus_risposte_json = f"[{form.bonus_risposte_string.data.replace(' ', '')}]",
                bonus_fullato_json = f"[{form.bonus_fullato_string.data.replace(' ', '')}]",
                minuti_oscuri = form.minuti_oscuri.data,
                top_n_squadre_nascoste = form.top_n_squadre_nascoste.data
            )

            for problema in form.problemi.data:
                new_problema = Problema(
                    titolo = problema["titolo"],
                    risultato = problema["risultato"],
                    gara = new_gara
                )
                db.session.add(new_problema)

            for ordine, squadra in enumerate(form.squadre.data):
                new_squadra = Squadra(
                    nome = squadra["nome"],
                    gara = new_gara,
                    ordine = ordine,
                    is_ospite = squadra["is_ospite"],
                    identificativo_squadra = ''.join(random.choices(string.ascii_uppercase, k = 6)),
                    codice_accesso_squadra = ''.join(random.choices(string.digits, k = 6)),
                    bonus_punti = 0,
                    ha_fullato = False
                )
                db.session.add(new_squadra)

            usernames_controllanti = [username.strip() for username in str(form.user_controllanti_string.data or "").split(",") if username.strip() != ""]
            if usernames_controllanti:
                for username in usernames_controllanti:
                    user = User.query.filter(User.username == username).first()
                    new_gara.user_controllanti.append(user)
                    new_gara.user_spettatori.append(user)
            if current_user.username not in usernames_controllanti:
                new_gara.user_controllanti.append(current_user)
                new_gara.user_spettatori.append(current_user)

            if form.is_privata.data:
                usernames_spettatori = [username.strip() for username in str(form.user_spettatori_string.data or "").split(",") if username.strip() != ""]
                if usernames_spettatori:
                    for username in usernames_spettatori:
                        if username in usernames_controllanti or username == current_user.username: # già gestito
                            continue
                        user = User.query.filter(User.username == username).first()
                        new_gara.user_spettatori.append(user)


            db.session.add(new_gara)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            title = "Richiedi un allenamento" if form.is_allenamento.data and current_user.ruolo == 0 else "Fissa un allenamento" if form.is_allenamento.data else "Richiedi una gara" if current_user.ruolo == 0 else "Fissa una gara"
            return render_template("richiedi_gara.html", title = title, form = form, error_message = str(e))

        return redirect(url_for("richiesta_effettuata", tipo = "allenamento" if form.is_allenamento.data else "gara"))

    title = "Richiedi un allenamento" if form.is_allenamento.data and current_user.ruolo == 0 else "Fissa un allenamento" if form.is_allenamento.data else "Richiedi una gara" if current_user.ruolo == 0 else "Fissa una gara"
    return render_template("richiedi_gara.html", title = title, form = form)

@app.route("/richiesta_effettuata")
def richiesta_effettuata():
    tipo = request.args.get("tipo")
    h1_testo = ""
    h2_testo = "Aspetta che un admin convalidi la tua richiesta" if current_user.ruolo == 0 else ""
    if tipo == "gara":
        h1_testo = "Gara richiesta" if current_user.ruolo == 0 else "Gara fissata"
    elif tipo == "allenamento":
        h1_testo = "Allenamento richiesto" if current_user.ruolo == 0 else "Allenamento fissato"
    else:
        return redirect(url_for("index"))

    return render_template("richiesta_effettuata.html", title = "Richiesta effettuata", h1_testo = h1_testo, h2_testo = h2_testo)



@app.route("/register", methods = ["GET", "POST"])
def register():
    form = RegistrationForm()
    if form.validate_on_submit():
        if User.query.filter_by(username = form.username.data).first():
            flash(f"Username {form.username.data} già in uso. Scegline un altro.", "danger")
            return redirect(url_for("register"))
        if User.query.filter_by(email = form.email.data).first():
            flash(f"Email {form.email.data} già in uso. Scegline un'altra.", "danger")
            return redirect(url_for("register"))

        hashed_password = bcrypt.generate_password_hash(form.password.data).decode("utf-8")
        new_user = User(nome = form.nome.data, cognome = form.cognome.data, email = form.email.data, username = form.username.data, hashed_password = hashed_password, ruolo = -1)
        db.session.add(new_user)
        db.session.commit()

        flash(f"Richiesta la creazione dell'account {form.username.data} inviata. Un admin la approverà quanto prima.", "success")
        return redirect(url_for("index"))
    return render_template("register.html", title = "Richiedi un account", form = form)

@app.route("/login", methods = ["GET", "POST"])
def login():
    if current_user.is_authenticated:
        flash(f"Effettuato l'accesso come {current_user.username}", "success")
        return redirect(url_for("area_riservata"))

    form = LoginForm()

    if form.validate_on_submit():
        user = User.query.filter_by(username = form.username.data).first()

        if not(user and bcrypt.check_password_hash(user.hashed_password, form.password.data)):
            flash(f"Username e/o password non validi", "danger")
            return render_template("login.html", title = "Login", form = form)

        if user.ruolo == -2:
            flash(f"Accesso negato: sei stato bannato da Jeiquarta. Se pensi che sia un errore, contatta un admin", "danger")
            return render_template("login.html", title = "Login", form = form)

        if user.ruolo == -1:
            flash(f"Accesso negato: la richiesta di creazione del tuo account deve prima essere approvata da un admin", "danger")
            return render_template("login.html", title = "Login", form = form)
        
        login_user(user, remember = form.remember.data)
        flash(f"Login effettuato come {form.username.data}", "success")
        return redirect(url_for("area_riservata"))

    return render_template("login.html", title = "Login", form = form)

@app.route("/logout")
def logout():
    logout_user()
    flash("Disconnessione dall'account effettuata con successo", "success")
    return redirect(url_for("index"))


@app.route("/squadra/login", methods = ["GET", "POST"])
def team_login():
    team_auth = get_team_auth()
    if team_auth:
        return redirect(url_for("inserimento_squadra"))

    form = TeamLoginForm()
    if form.validate_on_submit():
        identificativo = form.identificativo.data.strip().upper()
        codice = form.codice.data.strip()
        squadra = Squadra.query.filter_by(
            identificativo_squadra = identificativo,
            codice_accesso_squadra = codice
        ).first()

        if not squadra:
            flash("Credenziali squadra non valide", "danger")
            return render_template("team_login.html", title = "Login squadra", form = form)

        session.permanent = True
        session["team_auth"] = {
            "squadra_id": squadra.id,
            "gara_id": squadra.gara_id,
            "squadra_nome": squadra.nome
        }
        flash(f"Accesso effettuato come {squadra.nome}", "success")
        return redirect(url_for("inserimento_squadra"))

    return render_template("team_login.html", title = "Login squadra", form = form)


@app.route("/squadra/logout")
def team_logout():
    team_auth = get_team_auth()
    if team_auth:
        session.pop("team_auth", None)
        flash("Disconnessione della squadra effettuata con successo", "success")
    return redirect(url_for("index"))


@app.route("/squadra/inserimento")
def inserimento_squadra():
    team_auth = get_team_auth()
    if not team_auth:
        flash("Per inserire i risultati devi accedere come squadra", "info")
        return redirect(url_for("team_login"))

    gara_id = team_auth["gara_id"]
    gara = get_gara_approvata_or_404(gara_id)
    squadra = Squadra.query.get(team_auth["squadra_id"])
    if not squadra or squadra.gara_id != gara_id:
        session.pop("team_auth", None)
        abort(403)

    now_unix = int(datetime.now(timezone.utc).timestamp())
    gara_in_corso = gara_team_in_corso(gara, now_unix)
    jolly_disponibile = (
        gara_in_corso
        and squadra.jolly_id is None
        and now_unix - gara.unix_start < gara.tempo_jolly * 60
        and (not gara.is_allenamento or squadra.id == gara.squadre[0].id)
    )

    return render_template(
        "inserimento.html",
        title = "Inserimento squadra",
        gara = gara,
        squadra = squadra,
        gara_in_corso = gara_in_corso,
        jolly_disponibile = jolly_disponibile,
        submission_form = CsrfForm()
    )


@app.route("/inserimento/submission", methods = ["POST"])
def inserimento_submission():
    team_auth = get_team_auth()
    if not team_auth:
        abort(401)

    try:
        numero_problema = int(request.form.get("problema_numero"))
    except (TypeError, ValueError):
        abort(400)

    gara_id = team_auth["gara_id"]
    gara = get_gara_approvata_or_404(gara_id)
    squadra = Squadra.query.get(team_auth["squadra_id"])
    if not squadra or squadra.gara_id != gara_id:
        abort(403)

    form = CsrfForm()
    if not form.validate_on_submit():
        abort(400)

    now_unix = int(datetime.now(timezone.utc).timestamp())
    if not gara_team_in_corso(gara, now_unix):
        flash("La gara non è in corso", "danger")
        return redirect(url_for("inserimento_squadra"))
    if numero_problema < 1 or numero_problema > gara.numero_problemi:
        abort(400)

    problema = gara.problemi[numero_problema - 1]
    is_jolly = request.form.get("is_jolly") == "on"

    if is_jolly:
        if now_unix - gara.unix_start >= gara.tempo_jolly * 60:
            flash("Il tempo disponibile per scegliere il jolly è terminato", "danger")
            return redirect(url_for("inserimento_squadra"))
        if squadra.jolly_id is not None:
            flash("Il jolly è già stato scelto", "danger")
            return redirect(url_for("inserimento_squadra"))

        if gara.is_allenamento:
            if squadra.id != gara.squadre[0].id:
                flash("Solo il capitano (che compare come primo membro della squadra) può scegliere il jolly", "danger")
                return redirect(url_for("inserimento_squadra"))

            submissions_precedenti = Submission.query.filter_by(
                is_enabled = True,
                gara_id = gara_id,
                problema_id = problema.id,
                is_corretta = True
            ).all()
            stato_jolly = -1 if submissions_precedenti else 1

            for membro in gara.squadre:
                membro.jolly_id = problema.id
                db.session.add(Submission(
                    gara_id = gara_id,
                    squadra_id = membro.id,
                    problema_id = problema.id,
                    unix_time = now_unix,
                    risultato = 0,
                    is_corretta = False,
                    stato_jolly = stato_jolly,
                    is_scelta_jolly = True,
                    is_enabled = True
                ))
        else:
            submissions_precedenti = Submission.query.filter_by(
                is_enabled = True,
                gara_id = gara_id,
                squadra_id = squadra.id,
                problema_id = problema.id,
                is_corretta = True
            ).all()
            stato_jolly = -1 if submissions_precedenti else 1
            
            squadra.jolly_id = problema.id
            db.session.add(Submission(
                gara_id = gara_id,
                squadra_id = squadra.id,
                problema_id = problema.id,
                unix_time = now_unix,
                risultato = 0,
                is_corretta = False,
                stato_jolly = stato_jolly,
                is_scelta_jolly = True,
                is_enabled = True
            ))
    else:
        try:
            risultato = int(request.form.get("risultato"))
        except (TypeError, ValueError):
            abort(400)
        if risultato < 0 or risultato > 9999:
            abort(400)

        db.session.add(Submission(
            gara_id = gara_id,
            squadra_id = squadra.id,
            problema_id = problema.id,
            unix_time = now_unix,
            risultato = risultato,
            is_corretta = risultato == problema.risultato,
            stato_jolly = 0,
            is_scelta_jolly = False,
            is_enabled = True
        ))

    db.session.commit()
    flash("Risultato inserito", "success")
    return redirect(url_for("inserimento_squadra"))


@app.route("/area_riservata")
@login_required
def area_riservata():
    richieste_account = []
    richieste_gare = []
    utenti_per_ruolo = {}
    if current_user.ruolo >= 1:
        richieste_account = User.query.filter_by(ruolo = -1).order_by(User.username).all()
        richieste_gare = Gara.query.filter_by(stato = 0).order_by(Gara.id).all()
        utenti_per_ruolo = {
            "Utenti": User.query.filter_by(ruolo = 0).order_by(User.username).all(),
            "Admin": User.query.filter_by(ruolo = 1).order_by(User.username).all(),
            "Developer": User.query.filter_by(ruolo = 2).order_by(User.username).all(),
            "Bannati": User.query.filter_by(ruolo = -2).order_by(User.username).all()
        }

    gare_richieste_da_approvare = Gara.query.filter(
        Gara.richiedente_id == current_user.id,
        Gara.stato == 0
    ).all()

    gare_richieste_da_startare = Gara.query.filter(
        Gara.richiedente_id == current_user.id,
        Gara.stato == 1,
        Gara.start_manuale == True,
        Gara.unix_start == None
    ).order_by(Gara.id).all()

    gare_richieste_non_da_startare = Gara.query.filter(
        Gara.richiedente_id == current_user.id,
        Gara.stato == 1,
        or_(
            Gara.start_manuale == False,
            Gara.unix_start != None
        )
    ).order_by(-Gara.unix_start).all()

    return render_template(
        "area_riservata.html",
        title = "Area riservata",
        ruolo_text = ruoli_text_dict.get(current_user.ruolo, "Ruolo sconosciuto"),
        gare_richieste = gare_richieste_da_approvare + gare_richieste_da_startare + gare_richieste_non_da_startare,
        server_time = int(datetime.now(timezone.utc).timestamp()),
        stati_gara = {
            0: "In attesa di approvazione",
            1: "In programma",
            2: "In corso",
            3: "Terminata"
        },
        richieste_account = richieste_account,
        richieste_gare = richieste_gare,
        utenti_per_ruolo = utenti_per_ruolo,
        gestione_utente_form = UserManagementForm(),
        importa_gara_form = CsrfForm()
    )

@app.route("/utenti/<int:user_id>/<azione>", methods = ["POST"])
@login_required
def gestisci_utente(user_id, azione):
    if current_user.ruolo < 1:
        abort(403)
    form = UserManagementForm()
    if not form.validate_on_submit() or form.azione.data != azione:
        abort(400)

    utente = User.query.get_or_404(user_id)
    if utente.id == current_user.id:
        flash("Non puoi modificare il ruolo o lo stato del tuo stesso account.", "danger")
        return redirect(url_for("area_riservata"))

    if azione in ("approva", "elimina_richiesta"):
        if utente.ruolo != -1:
            flash("Questa richiesta non è più in attesa di approvazione.", "warning")
        elif azione == "approva":
            utente.ruolo = 0
            db.session.commit()
            flash(f"L'account {utente.username} è stato abilitato.", "success")
        else:
            usn = utente.username
            db.session.delete(utente)
            db.session.commit()
            flash(f"La richiesta di creazione dell'account {usn} è stata eliminata.", "success")
        return redirect(url_for("area_riservata"))

    is_developer = current_user.ruolo == 2
    if azione == "promuovi" and utente.ruolo == 0:
        utente.ruolo = 1
        messaggio = f"{utente.username} è stato promosso ad admin."
    elif azione == "declassa" and is_developer and utente.ruolo == 1:
        utente.ruolo = 0
        messaggio = f"{utente.username} è stato declassato a utente."
    elif azione == "banna" and (utente.ruolo == 0 or (is_developer and utente.ruolo == 1)):
        utente.ruolo = -2
        messaggio = f"{utente.username} è stato bannato."
    elif azione == "sbanna" and utente.ruolo == -2:
        utente.ruolo = 0
        messaggio = f"{utente.username} è stato sbannato ed è ora un utente."
    else:
        abort(403)

    db.session.commit()
    flash(messaggio, "success")
    return redirect(url_for("area_riservata"))

@app.route("/gare/<int:gara_id>/revisiona", methods = ["GET", "POST"])
@login_required
def revisiona_gara(gara_id):
    if current_user.ruolo < 1:
        abort(403)

    gara = Gara.query.get_or_404(gara_id)
    if gara.stato != 0:
        flash("Questa richiesta di gara non è più in attesa di approvazione.", "warning")
        return redirect(url_for("area_riservata"))

    form = GaraReviewForm()
    form_valid = form.validate_on_submit()
    if request.method == "POST" and not form_valid:
        abort(400)

    if form_valid:
        if form.azione.data == "approva":
            gara.stato = 1
            db.session.commit()
            flash(f"La richiesta di { 'allenamento' if gara.is_allenamento else 'gara' } «{gara.titolo}» è stata approvata.", "success")
        elif form.azione.data == "elimina":
            titolo = gara.titolo
            is_allenamento = gara.is_allenamento
            for submission in gara.submissions:
                db.session.delete(submission)
            for squadra in gara.squadre:
                db.session.delete(squadra)
            for problema in gara.problemi:
                db.session.delete(problema)
            db.session.delete(gara)
            db.session.commit()
            flash(f"La richiesta di { 'allenamento' if is_allenamento else 'gara' } «{titolo}» è stata eliminata.", "success")
        return redirect(url_for("area_riservata"))

    return render_template("revisiona_gara.html", title = "Revisiona richiesta gara", gara = gara, form = form)

@app.route("/soundboard")
def soundboard():
    directory_sfx = os.path.join(os.path.dirname(__file__), "static", "sfx")
    filenames = [f for f in os.listdir(directory_sfx) if os.path.isfile(os.path.join(directory_sfx, f))]
    filenames.sort()

    return render_template("soundboard.html", title = "Soundboard", filenames = filenames)
