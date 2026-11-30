"""Panel del administrador: usuarios, movimientos y edicion/eliminacion de boletos."""
from datetime import date, datetime, time, timedelta

from flask import Blueprint, abort, flash, g, redirect, render_template, request, session, url_for
from sqlalchemy import func

from database.models import (db, Usuario, Boleto, Movimiento, ACCIONES, ROLES, TOTAL_ASIENTOS,
                             actualizar_boleto, eliminar_boleto, nombre_ruta)
from database.usuarios import (actualizar_usuario, crear_usuario, eliminar_usuario, estadisticas,
                               estadisticas_por_usuario, poner_password)
from rutas import ORIGEN, RUTAS, opciones
from seguridad import admin_requerido
from validaciones import (parsear_fecha, validar_asiento, validar_nombre, validar_nombre_usuario, validar_password,
                          validar_rol, validar_username)

bp = Blueprint('admin', __name__, url_prefix='/admin')


@bp.before_request
@admin_requerido
def solo_admin():
    """Todo lo que cuelga de /admin es solo para administradores."""
    return None


# ================================================================ Usuarios
@bp.route('/usuarios')
def usuarios():
    lista = Usuario.query.order_by(Usuario.rol, Usuario.username).all()
    return render_template('usuarios.html', usuarios=lista, stats=estadisticas_por_usuario(), ROLES=ROLES)


def _leer_formulario_usuario(editando=None):
    """Valida los campos del formulario. Devuelve (datos, errores)."""
    errores = []
    ok_u, username = validar_username(request.form.get('username'))
    ok_n, nombre = validar_nombre_usuario(request.form.get('nombre'))
    ok_r, rol = validar_rol(request.form.get('rol'))
    for ok, mensaje in ((ok_u, username), (ok_n, nombre), (ok_r, rol)):
        if not ok:
            errores.append(mensaje)
    datos = {'username': username if ok_u else (request.form.get('username') or '').strip(),
             'nombre': nombre if ok_n else (request.form.get('nombre') or '').strip(),
             'rol': rol if ok_r else 'usuario',
             'activo': request.form.get('activo') == 'on'}
    return datos, errores


@bp.route('/usuarios/nuevo', methods=['GET', 'POST'])
def usuario_nuevo():
    datos = {'username': '', 'nombre': '', 'rol': 'usuario', 'activo': True}
    if request.method == 'POST':
        datos, errores = _leer_formulario_usuario()
        password = request.form.get('password') or ''
        if request.form.get('confirmar') != password:
            errores.append('La confirmación no coincide con la contraseña')
        ok_p, mensaje_p = validar_password(password, datos['username'])
        if not ok_p:
            errores.append(mensaje_p)
        if not errores:
            ok, resultado = crear_usuario(datos['username'], datos['nombre'], password, datos['rol'], actor=g.usuario)
            if ok:
                flash(f'Usuario {resultado.username} creado. Deberá cambiar su contraseña al entrar.', 'ok')
                return redirect(url_for('admin.usuarios'))
            errores.append(resultado)
        for e in errores:
            flash(e, 'error')
    return render_template('usuario_form.html', u=None, datos=datos, ROLES=ROLES)


def _usuario_o_404(uid):
    u = db.session.get(Usuario, uid)
    if u is None:
        abort(404)
    return u


@bp.route('/usuarios/<int:uid>/editar', methods=['GET', 'POST'])
def usuario_editar(uid):
    u = _usuario_o_404(uid)
    datos = {'username': u.username, 'nombre': u.nombre, 'rol': u.rol, 'activo': u.activo}
    if request.method == 'POST':
        datos, errores = _leer_formulario_usuario(u)
        if not errores:
            ok, mensaje = actualizar_usuario(u, g.usuario, datos['username'], datos['nombre'], datos['rol'], datos['activo'])
            if ok:
                flash(mensaje, 'ok')
                return redirect(url_for('admin.usuarios'))
            errores.append(mensaje)
        for e in errores:
            flash(e, 'error')
    return render_template('usuario_form.html', u=u, datos=datos, ROLES=ROLES, stats=estadisticas(usuario_id=u.id))


@bp.route('/usuarios/<int:uid>/password', methods=['POST'])
def usuario_password(uid):
    u = _usuario_o_404(uid)
    nueva = request.form.get('nueva') or ''
    error = None
    if request.form.get('confirmar') != nueva:
        error = 'La confirmación no coincide con la nueva contraseña'
    else:
        ok, mensaje = validar_password(nueva, u.username)
        if not ok:
            error = mensaje
    if error:
        flash(error, 'error')
        return redirect(url_for('admin.usuario_editar', uid=u.id) + '#password')

    propia = u.id == g.usuario.id
    poner_password(u, g.usuario, nueva, propia=propia, forzar_cambio=not propia)
    if propia:
        session['sv'] = u.version_sesion
        flash('Tu contraseña fue actualizada', 'ok')
    else:
        flash(f'Contraseña de {u.username} restablecida. Deberá cambiarla en su próximo acceso.', 'ok')
    return redirect(url_for('admin.usuario_editar', uid=u.id))


@bp.route('/usuarios/<int:uid>/eliminar', methods=['GET', 'POST'])
def usuario_eliminar(uid):
    u = _usuario_o_404(uid)
    if request.method == 'POST':
        ok, mensaje = eliminar_usuario(u, g.usuario)
        flash(mensaje, 'ok' if ok else 'error')
        return redirect(url_for('admin.usuarios'))
    st = estadisticas(usuario_id=u.id)
    return render_template(
        'confirmar.html', titulo='Eliminar usuario', peligro=True, boton='Sí, eliminar usuario',
        accion=url_for('admin.usuario_eliminar', uid=u.id), volver=url_for('admin.usuarios'),
        mensaje=f'Vas a eliminar la cuenta de {u.nombre} ({u.username}). Ya no podrá iniciar sesión.',
        detalles=[('Rol', u.rol_texto), ('Boletos vendidos', st['ventas']), ('Boletos cancelados', st['cancelaciones'])],
        nota='Su historial de movimientos y los boletos que vendió se conservan.')


# ================================================================ Movimientos
POR_PAGINA = 25


@bp.route('/movimientos')
def movimientos():
    usernames = [r[0] for r in db.session.query(Movimiento.username).distinct().order_by(Movimiento.username).all()]

    username = request.args.get('usuario', '')
    if username not in usernames:
        username = ''
    accion = request.args.get('accion', '')
    if accion not in ACCIONES:
        accion = ''

    desde = hasta = None
    for campo in ('desde', 'hasta'):
        texto = request.args.get(campo, '')
        if texto:
            ok, valor = parsear_fecha(texto)
            if ok:
                desde, hasta = (valor, hasta) if campo == 'desde' else (desde, valor)
            else:
                flash(f'La fecha "{campo}" no es válida', 'error')
    if desde and hasta and hasta < desde:
        flash('La fecha final no puede ser anterior a la inicial', 'error')
        hasta = desde

    q = Movimiento.query
    if username:
        q = q.filter(Movimiento.username == username)
    if accion:
        q = q.filter(Movimiento.accion == accion)
    if desde:
        q = q.filter(Movimiento.fecha >= datetime.combine(desde, time.min))
    if hasta:
        q = q.filter(Movimiento.fecha < datetime.combine(hasta + timedelta(days=1), time.min))

    resumen = None
    if username:  # resumen de lo que vendio y cancelo ese usuario con los filtros de fecha
        r = db.session.query(Movimiento.accion, func.count(Movimiento.id), func.coalesce(func.sum(Movimiento.monto), 0))
        r = r.filter(Movimiento.username == username, Movimiento.accion.in_(('venta', 'cancelacion')))
        if desde:
            r = r.filter(Movimiento.fecha >= datetime.combine(desde, time.min))
        if hasta:
            r = r.filter(Movimiento.fecha < datetime.combine(hasta + timedelta(days=1), time.min))
        datos = {a: (c, int(t)) for a, c, t in r.group_by(Movimiento.accion).all()}
        resumen = {'ventas': datos.get('venta', (0, 0)), 'cancelaciones': datos.get('cancelacion', (0, 0))}

    try:
        pagina = max(1, int(request.args.get('pagina', 1)))
    except ValueError:
        pagina = 1
    paginado = q.order_by(Movimiento.fecha.desc(), Movimiento.id.desc()).paginate(page=pagina, per_page=POR_PAGINA, error_out=False)

    filtros = {'usuario': username, 'accion': accion,
               'desde': desde.isoformat() if desde else '', 'hasta': hasta.isoformat() if hasta else ''}
    return render_template('movimientos.html', paginado=paginado, usernames=usernames, ACCIONES=ACCIONES,
                           filtros=filtros, resumen=resumen)


# ================================================================ Boletos (editar y eliminar)
def _boleto_o_404(bid):
    b = db.session.get(Boleto, bid)
    if b is None:
        abort(404)
    return b


@bp.route('/boletos/<int:bid>/editar', methods=['GET', 'POST'])
def boleto_editar(bid):
    b = _boleto_o_404(bid)
    if b.cancelado:
        flash('No se puede editar un boleto cancelado', 'error')
        return redirect(url_for('boletos'))
    paradas = opciones(b.ruta) if b.ruta in RUTAS else []
    precios = dict(paradas)
    datos = {'fecha': b.fecha_viaje.isoformat(), 'asiento': b.asiento, 'pasajero': b.pasajero, 'destino': b.destino}

    if request.method == 'POST':
        errores = []
        datos = {'fecha': request.form.get('fecha', ''), 'asiento': request.form.get('asiento', ''),
                 'pasajero': request.form.get('pasajero', ''), 'destino': request.form.get('destino', '')}
        ok_f, fecha = parsear_fecha(datos['fecha'])
        if not ok_f:
            errores.append(fecha)
        elif fecha != b.fecha_viaje and fecha < date.today():
            errores.append('La fecha no puede ser anterior a hoy')
        ok_a, asiento = validar_asiento(datos['asiento'])
        if not ok_a:
            errores.append(asiento)
        ok_n, pasajero = validar_nombre(datos['pasajero'])
        if not ok_n:
            errores.append(pasajero)
        if datos['destino'] not in precios:
            errores.append('La parada de bajada no es válida para esta ruta')
        if not errores:
            ok, mensaje = actualizar_boleto(b, g.usuario, fecha, asiento, pasajero, datos['destino'], precios[datos['destino']])
            flash(mensaje, 'ok' if ok else 'error')
            if ok:
                return redirect(url_for('boletos'))
        else:
            for e in errores:
                flash(e, 'error')
    return render_template('boleto_editar.html', b=b, datos=datos, paradas=paradas, ruta_nombre=nombre_ruta(b.ruta),
                           origen=ORIGEN, total_asientos=TOTAL_ASIENTOS)


@bp.route('/boletos/<int:bid>/eliminar', methods=['GET', 'POST'])
def boleto_eliminar(bid):
    b = _boleto_o_404(bid)
    if request.method == 'POST':
        ok, mensaje = eliminar_boleto(b, g.usuario)
        flash(mensaje, 'ok' if ok else 'error')
        return redirect(url_for('boletos'))
    return render_template(
        'confirmar.html', titulo='Eliminar boleto', peligro=True, boton='Sí, eliminar boleto',
        accion=url_for('admin.boleto_eliminar', bid=b.id), volver=url_for('boletos'),
        mensaje='El boleto se borrará de la base de datos y dejará de contar en el corte de caja.',
        detalles=[('Boleto', f'#{b.id}'), ('Pasajero', b.pasajero), ('Asiento', f'#{b.asiento}'),
                  ('Viaje', f'{b.fecha_viaje.strftime("%d/%m/%Y")} · {nombre_ruta(b.ruta)} → {b.destino}'),
                  ('Precio', f'${b.precio}'), ('Estado', b.estado)],
        nota='Si solo quieres liberar el asiento, mejor cancela el boleto: así queda el registro.')
