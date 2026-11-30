"""Sesion, permisos por rol, proteccion CSRF y limite de intentos de login."""
import hmac
import os
import secrets
import time
from collections import defaultdict
from functools import wraps
from urllib.parse import urlsplit

from flask import abort, g, redirect, request, session, url_for, flash, render_template

from database.models import db, Usuario

# paginas que se pueden ver sin iniciar sesion
ENDPOINTS_PUBLICOS = {'auth.login', 'static'}
# paginas que se pueden ver aunque la cuenta deba cambiar su contraseña
ENDPOINTS_CAMBIO_PASSWORD = {'auth.perfil', 'auth.cambiar_password', 'auth.logout', 'static'}


# ---------------------------------------------------------------- Clave secreta
def clave_secreta(app):
    """Usa SECRET_KEY del entorno o crea una clave aleatoria guardada en instance/secret.key."""
    if os.environ.get('SECRET_KEY'):
        return os.environ['SECRET_KEY']
    os.makedirs(app.instance_path, exist_ok=True)
    ruta = os.path.join(app.instance_path, 'secret.key')
    if not os.path.exists(ruta):
        with open(os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as f:
            f.write(secrets.token_hex(32))
    with open(ruta) as f:
        return f.read().strip()


# ---------------------------------------------------------------- CSRF
def csrf_token():
    if 'csrf' not in session:
        session['csrf'] = secrets.token_hex(16)
    return session['csrf']


def _verificar_csrf():
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        enviado = request.form.get('csrf_token', '')
        esperado = session.get('csrf', '')
        if not esperado or not hmac.compare_digest(enviado, esperado):
            abort(400, 'Tu sesión del formulario expiró. Regresa, recarga la página e inténtalo de nuevo.')


# ---------------------------------------------------------------- Limite de intentos de login
class LimitadorIntentos:
    """Bloquea temporalmente despues de demasiados intentos fallidos (se guarda en memoria)."""

    def __init__(self, maximo, ventana_segundos):
        self.maximo = maximo
        self.ventana = ventana_segundos
        self._fallos = defaultdict(list)

    def _limpiar(self, clave):
        limite = time.monotonic() - self.ventana
        self._fallos[clave] = [t for t in self._fallos[clave] if t > limite]
        return self._fallos[clave]

    def bloqueado(self, clave):
        return len(self._limpiar(clave)) >= self.maximo

    def fallo(self, clave):
        self._limpiar(clave).append(time.monotonic())

    def olvidar(self, clave):
        self._fallos.pop(clave, None)


limite_usuario = LimitadorIntentos(maximo=5, ventana_segundos=600)   # por IP + usuario
limite_ip = LimitadorIntentos(maximo=20, ventana_segundos=600)       # por IP


# ---------------------------------------------------------------- Redirecciones seguras
def destino_seguro(destino, por_defecto):
    """Solo acepta rutas internas ('/algo'), para que ?next= no mande a otro sitio."""
    if destino:
        partes = urlsplit(destino)
        if not partes.scheme and not partes.netloc and destino.startswith('/') \
                and not destino.startswith('//') and '\\' not in destino:
            return destino
    return por_defecto


# ---------------------------------------------------------------- Decoradores
def admin_requerido(vista):
    @wraps(vista)
    def envoltura(*args, **kwargs):
        if not g.usuario or not g.usuario.es_admin:
            abort(403)
        return vista(*args, **kwargs)
    return envoltura


# ---------------------------------------------------------------- Registro en la app
def configurar(app):
    @app.before_request
    def cargar_usuario():
        g.usuario = None
        uid = session.get('uid')
        if uid is not None:
            usuario = db.session.get(Usuario, uid)
            # la sesion solo vale si la cuenta existe, esta activa y no cambio su contraseña desde entonces
            if usuario and usuario.activo and usuario.version_sesion == session.get('sv'):
                g.usuario = usuario
            else:
                session.clear()

        _verificar_csrf()

        if request.endpoint is None:  # ruta inexistente: que responda el 404
            return None
        if g.usuario is None:
            if request.endpoint in ENDPOINTS_PUBLICOS:
                return None
            if request.endpoint != 'index' and request.method == 'GET':
                return redirect(url_for('auth.login', next=request.full_path.rstrip('?')))
            return redirect(url_for('auth.login'))
        if g.usuario.debe_cambiar_password and request.endpoint not in ENDPOINTS_CAMBIO_PASSWORD:
            flash('Antes de continuar debes cambiar tu contraseña', 'error')
            return redirect(url_for('auth.perfil') + '#password')
        return None

    @app.context_processor
    def variables_de_plantilla():
        return {'usuario_actual': g.get('usuario'), 'csrf_token': csrf_token}

    @app.after_request
    def no_guardar_en_cache(respuesta):
        # evita que el navegador muestre paginas privadas con el boton "atras" despues de salir
        if g.get('usuario') is not None:
            respuesta.headers['Cache-Control'] = 'no-store'
        return respuesta

    def _error(codigo, titulo, mensaje):
        return render_template('error.html', codigo=codigo, titulo=titulo, mensaje=mensaje), codigo

    @app.errorhandler(400)
    def error_400(e):
        return _error(400, 'Solicitud no válida', getattr(e, 'description', None) or 'La solicitud no es válida.')

    @app.errorhandler(403)
    def error_403(e):
        return _error(403, 'Acceso denegado', 'Tu rol no tiene permiso para entrar a esta página.')

    @app.errorhandler(404)
    def error_404(e):
        return _error(404, 'No encontrado', 'La página o el registro que buscas no existe.')
