"""Login, logout y perfil del usuario."""
from datetime import datetime

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database.models import db, Usuario, Movimiento, registrar_movimiento
from database.usuarios import estadisticas, poner_password
from seguridad import (csrf_token, destino_seguro, limite_ip, limite_usuario)
from validaciones import validar_nombre_usuario, validar_password

bp = Blueprint('auth', __name__)

# se compara contra este hash cuando el usuario no existe, para que tarde lo mismo y no se pueda adivinar quien existe
_HASH_FALSO = generate_password_hash('contraseña-que-nadie-usa-1')


@bp.route('/login', methods=['GET', 'POST'])
def login():
    siguiente = request.values.get('next', '')
    if g.usuario:
        return redirect(url_for('index'))

    if request.method == 'POST':
        username = (request.form.get('username') or '').strip().lower()[:50]
        password = request.form.get('password') or ''
        ip = request.remote_addr or '?'

        if limite_usuario.bloqueado((ip, username)) or limite_ip.bloqueado(ip):
            flash('Demasiados intentos fallidos. Espera unos minutos e inténtalo de nuevo.', 'error')
            return render_template('login.html', siguiente=siguiente, username=username), 429
        if not username or not password:
            flash('Escribe tu usuario y tu contraseña', 'error')
            return render_template('login.html', siguiente=siguiente, username=username)

        usuario = Usuario.query.filter_by(username=username).first()
        correcto = check_password_hash(usuario.password_hash if usuario else _HASH_FALSO, password)
        if not usuario or not correcto:
            limite_usuario.fallo((ip, username))
            limite_ip.fallo(ip)
            if usuario:
                registrar_movimiento(usuario, 'login_fallido', 'Contraseña incorrecta')
                db.session.commit()
            flash('Usuario o contraseña incorrectos', 'error')
            return render_template('login.html', siguiente=siguiente, username=username)
        if not usuario.activo:
            flash('Tu cuenta está desactivada. Habla con un administrador.', 'error')
            return render_template('login.html', siguiente=siguiente, username=username)

        limite_usuario.olvidar((ip, username))
        session.clear()  # sesion nueva despues de entrar
        session.permanent = True
        session['uid'] = usuario.id
        session['sv'] = usuario.version_sesion
        csrf_token()
        usuario.ultimo_acceso = datetime.now()
        registrar_movimiento(usuario, 'login', 'Inicio de sesión')
        db.session.commit()

        if usuario.debe_cambiar_password:
            flash('Es tu primer acceso: cambia tu contraseña para continuar', 'error')
            return redirect(url_for('auth.perfil') + '#password')
        return redirect(destino_seguro(siguiente, url_for('index')))

    return render_template('login.html', siguiente=siguiente, username='')


@bp.route('/logout', methods=['POST'])
def logout():
    if g.usuario:
        registrar_movimiento(g.usuario, 'logout', 'Cierre de sesión')
        db.session.commit()
    session.clear()
    flash('Sesión cerrada', 'ok')
    return redirect(url_for('auth.login'))


@bp.route('/perfil')
def perfil():
    u = g.usuario
    recientes = (Movimiento.query.filter_by(usuario_id=u.id)
                 .order_by(Movimiento.fecha.desc(), Movimiento.id.desc()).limit(10).all())
    return render_template('perfil.html', u=u, stats=estadisticas(usuario_id=u.id), recientes=recientes)


@bp.route('/perfil/nombre', methods=['POST'])
def editar_nombre():
    ok, nombre = validar_nombre_usuario(request.form.get('nombre'))
    if not ok:
        flash(nombre, 'error')
    elif nombre == g.usuario.nombre:
        flash('No hubo cambios en tu nombre', 'ok')
    else:
        registrar_movimiento(g.usuario, 'perfil_editado', f'Cambió su nombre: {g.usuario.nombre} → {nombre}')
        g.usuario.nombre = nombre
        db.session.commit()
        flash('Nombre actualizado', 'ok')
    return redirect(url_for('auth.perfil'))


@bp.route('/perfil/password', methods=['POST'])
def cambiar_password():
    u = g.usuario
    actual = request.form.get('actual') or ''
    nueva = request.form.get('nueva') or ''
    confirmar = request.form.get('confirmar') or ''

    error = None
    if not check_password_hash(u.password_hash, actual):
        error = 'La contraseña actual no es correcta'
    elif nueva != confirmar:
        error = 'La confirmación no coincide con la nueva contraseña'
    elif nueva == actual:
        error = 'La nueva contraseña debe ser diferente a la actual'
    else:
        ok, mensaje = validar_password(nueva, u.username)
        if not ok:
            error = mensaje
    if error:
        flash(error, 'error')
        return redirect(url_for('auth.perfil') + '#password')

    estaba_forzado = u.debe_cambiar_password
    poner_password(u, u, nueva, propia=True)
    session['sv'] = u.version_sesion  # esta sesion sigue valida; las demas se cierran
    flash('Contraseña actualizada', 'ok')
    return redirect(url_for('index') if estaba_forzado else url_for('auth.perfil'))
