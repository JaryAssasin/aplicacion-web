import os
from datetime import date, timedelta
from io import BytesIO

from flask import Flask, render_template, request, redirect, url_for, flash, send_file, g, abort

from database.models import (db, iniciar_db, mapa_asientos, reservar, listar_boletos, asientos_ocupados,
                             boletos_en_periodo, cancelar_boleto, puede_cancelar,
                             Boleto, ESTADO_VENDIDO, ESTADO_CANCELADO, TOTAL_ASIENTOS)
from database.usuarios import crear_admin_inicial
from rutas import ORIGEN, RUTAS, opciones
from reportes import generar_pdf_corte
from validaciones import validar_nombre, validar_fecha, validar_asiento, parsear_fecha, validar_motivo
import seguridad
from seguridad import admin_requerido
import auth
import admin

app = Flask(__name__)
app.secret_key = seguridad.clave_secreta(app)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),  # la sesion se cierra sola a las 8 horas
)
iniciar_db(app)
with app.app_context():
    if crear_admin_inicial():
        print('>>> Se creó el administrador inicial: usuario "admin" / contraseña "Admin2026!" (te pedirá cambiarla)')

seguridad.configurar(app)
app.register_blueprint(auth.bp)
app.register_blueprint(admin.bp)


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/venta')
def venta():
    """Flujo: 1) rutas  2) bajada + fecha  3) asiento  4) nombre y confirmar."""
    ruta = request.args.get('ruta', '')
    if ruta not in RUTAS:
        ruta = ''

    # fecha (por defecto hoy; sirve tambien para contar asientos libres en las tarjetas)
    fecha = None
    texto_fecha = request.args.get('fecha', '')
    if texto_fecha:
        ok, resultado = validar_fecha(texto_fecha)
        if ok:
            fecha = resultado
        else:
            flash(resultado, 'error')
    fecha_cards = fecha or date.today()

    # asientos libres de cada ruta en esa fecha
    libres = {rid: TOTAL_ASIENTOS - len(asientos_ocupados(fecha_cards, rid)) for rid in RUTAS}

    # paso 2: paradas de la ruta elegida
    paradas = opciones(ruta) if ruta else []
    precios = dict(paradas)
    destino = request.args.get('destino', '')
    if destino not in precios:
        destino = ''
    destino_sel = destino or (paradas[-1][0] if paradas else '')

    # paso 3 y 4: asientos y confirmacion (solo si ya hay ruta + bajada + fecha)
    asientos = []
    seleccionado = None
    if ruta and destino and fecha:
        asientos = mapa_asientos(fecha, ruta)
        if request.args.get('asiento'):
            ok_a, n = validar_asiento(request.args.get('asiento'))
            if ok_a and n not in asientos_ocupados(fecha, ruta):
                seleccionado = n
            else:
                flash('Ese asiento no está disponible', 'error')

    return render_template(
        'venta.html',
        rutas=RUTAS,
        origen=ORIGEN,
        ruta=ruta,
        libres=libres,
        paradas=paradas,
        destino=destino,
        destino_sel=destino_sel,
        precio=precios.get(destino),
        fecha=fecha,
        fecha_valor=fecha_cards.isoformat(),
        asientos=asientos,
        seleccionado=seleccionado,
        hoy=date.today().isoformat(),
    )


@app.route('/reservar', methods=['POST'])
def confirmar_reserva():
    texto_fecha = request.form.get('fecha', '')
    ruta = request.form.get('ruta', '')
    destino = request.form.get('destino', '')
    ok_f, fecha = validar_fecha(texto_fecha)
    ok_a, asiento = validar_asiento(request.form.get('asiento'))
    ok_n, nombre = validar_nombre(request.form.get('pasajero'))

    # el precio se busca en el servidor, nunca se toma del formulario
    precios = dict(opciones(ruta)) if ruta in RUTAS else {}

    if not ok_f or not ok_a or destino not in precios:
        flash('Datos de reserva no válidos', 'error')
        return redirect(url_for('venta'))

    if not ok_n:
        flash(nombre, 'error')  # aqui 'nombre' trae el mensaje de error
        return redirect(url_for('venta', ruta=ruta, destino=destino, fecha=texto_fecha, asiento=asiento) + '#confirmar')

    ok, mensaje = reservar(fecha, ruta, asiento, nombre, destino, precios[destino], g.usuario)
    flash(mensaje, 'ok' if ok else 'error')
    if ok:
        return redirect(url_for('boletos'))
    return redirect(url_for('venta', ruta=ruta, destino=destino, fecha=texto_fecha))


@app.route('/boletos')
def boletos():
    estado = request.args.get('estado', '')
    if estado not in (ESTADO_VENDIDO, ESTADO_CANCELADO):
        estado = ''
    return render_template('boletos.html', boletos=listar_boletos(estado or None), rutas=RUTAS, origen=ORIGEN,
                           estado=estado, hoy=date.today())


@app.route('/boletos/<int:bid>/cancelar', methods=['GET', 'POST'])
def cancelar(bid):
    """Cancelar un boleto: lo pueden hacer usuarios y administradores (el usuario solo viajes de hoy en adelante)."""
    boleto = db.session.get(Boleto, bid)
    if boleto is None:
        abort(404)
    ok, error = puede_cancelar(boleto, g.usuario)
    if not ok:
        flash(error, 'error')
        return redirect(url_for('boletos'))

    if request.method == 'POST':
        ok_m, motivo = validar_motivo(request.form.get('motivo'))
        if not ok_m:
            flash(motivo, 'error')
            return redirect(url_for('cancelar', bid=bid))
        ok, mensaje = cancelar_boleto(boleto, g.usuario, motivo)
        flash(mensaje, 'ok' if ok else 'error')
        return redirect(url_for('boletos'))

    return render_template(
        'confirmar.html', titulo='Cancelar boleto', peligro=True, boton='Sí, cancelar boleto',
        accion=url_for('cancelar', bid=boleto.id), volver=url_for('boletos'),
        mensaje='El asiento quedará libre para volver a venderse. El boleto se queda guardado como cancelado.',
        detalles=[('Boleto', f'#{boleto.id}'), ('Pasajero', boleto.pasajero), ('Asiento', f'#{boleto.asiento}'),
                  ('Viaje', f'{boleto.fecha_viaje.strftime("%d/%m/%Y")} · {RUTAS[boleto.ruta]["nombre"] if boleto.ruta in RUTAS else boleto.ruta} → {boleto.destino}'),
                  ('Precio', f'${boleto.precio}')],
        campo_motivo=True)


# ---------------------------------------------------------------- Corte de caja
def _filtros_corte():
    """Lee modo (dia/periodo) y fechas desde la URL. El corte siempre es por fecha de venta."""
    hoy = date.today()
    modo = request.args.get('modo', 'dia')
    if modo not in ('dia', 'periodo'):
        modo = 'dia'

    error = None
    ok, desde = parsear_fecha(request.args.get('desde') or hoy.isoformat())
    if not ok:
        error, desde = desde, hoy

    if modo == 'dia':
        hasta = desde
    else:
        ok, hasta = parsear_fecha(request.args.get('hasta') or desde.isoformat())
        if not ok:
            error, hasta = hasta, desde
    if hasta < desde:
        error, hasta = 'La fecha final no puede ser anterior a la inicial', desde
    return modo, desde, hasta, error


def _armar_corte(desde, hasta):
    todos = boletos_en_periodo('venta', desde, hasta)
    lista = [b for b in todos if b.estado == ESTADO_VENDIDO]        # lo que cuenta como venta
    cancelados = [b for b in todos if b.estado == ESTADO_CANCELADO]  # vendidos en el periodo y cancelados despues

    por_ruta = {rid: [0, 0] for rid in RUTAS}
    por_dia = {}
    por_usuario = {}
    for b in lista:
        if b.ruta in por_ruta:
            por_ruta[b.ruta][0] += 1
            por_ruta[b.ruta][1] += b.precio
        acum = por_dia.setdefault(b.fecha_registro.date(), [0, 0])
        acum[0] += 1
        acum[1] += b.precio
        acum = por_usuario.setdefault(b.vendedor or 'Sin registro', [0, 0])
        acum[0] += 1
        acum[1] += b.precio

    return {
        'boletos': len(lista),
        'total': sum(b.precio for b in lista),
        'cancelados': len(cancelados),
        'monto_cancelado': sum(b.precio for b in cancelados),
        'por_ruta': [(RUTAS[rid]['nombre'], c, t) for rid, (c, t) in por_ruta.items()],
        'por_dia': [(d, c, t) for d, (c, t) in sorted(por_dia.items())],
        'por_usuario': [(u, c, t) for u, (c, t) in sorted(por_usuario.items())],
    }


@app.route('/corte')
@admin_requerido
def corte():
    modo, desde, hasta, error = _filtros_corte()
    if error:
        flash(error, 'error')
    return render_template(
        'corte.html',
        modo=modo, desde=desde.isoformat(), hasta=hasta.isoformat(),
        corte=_armar_corte(desde, hasta),
        origen=ORIGEN,
    )


@app.route('/corte/pdf')
@admin_requerido
def corte_pdf():
    modo, desde, hasta, error = _filtros_corte()
    if error:
        flash(error, 'error')
        return redirect(url_for('corte', modo=modo,
                                desde=request.args.get('desde', ''), hasta=request.args.get('hasta', '')))
    pdf = generar_pdf_corte(_armar_corte(desde, hasta), desde, hasta, ORIGEN)
    nombre = f'corte_caja_{desde.isoformat()}' + ('' if desde == hasta else f'_a_{hasta.isoformat()}') + '.pdf'
    return send_file(BytesIO(pdf), mimetype='application/pdf', as_attachment=True, download_name=nombre)


if __name__ == '__main__':
    # el modo debug expone un depurador en la red: solo se activa si lo pides (FLASK_DEBUG=1)
    app.run(host='0.0.0.0', port=5000, debug=os.environ.get('FLASK_DEBUG') == '1')