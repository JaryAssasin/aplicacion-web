"""Alta, edicion, baja y contraseñas de usuarios, con sus reglas de seguridad."""

from sqlalchemy import func
from werkzeug.security import generate_password_hash

from database.models import db, Usuario, Boleto, Movimiento, ROL_ADMIN, ROL_USUARIO, registrar_movimiento


def obtener_por_username(username):
    return Usuario.query.filter_by(username=(username or '').strip().lower()).first()


def admins_activos():
    return Usuario.query.filter_by(rol=ROL_ADMIN, activo=True).count()


def _es_ultimo_admin(usuario):
    return usuario.rol == ROL_ADMIN and usuario.activo and admins_activos() <= 1


def crear_usuario(username, nombre, password, rol, actor=None, debe_cambiar=True):
    """Devuelve (ok, Usuario | mensaje). Las validaciones de formato se hacen antes (validaciones.py)."""
    if obtener_por_username(username):
        return False, 'Ese nombre de usuario ya existe'
    usuario = Usuario(username=username, nombre=nombre, rol=rol,
                      password_hash=generate_password_hash(password), debe_cambiar_password=debe_cambiar)
    db.session.add(usuario)
    db.session.flush()
    if actor:
        registrar_movimiento(actor, 'usuario_creado', f'Creó al usuario {username} ({nombre}) con rol {rol}')
    db.session.commit()
    return True, usuario


def crear_admin_inicial():
    """Si no hay ningun usuario, crea el administrador inicial (obliga a cambiar la contraseña al entrar)."""
    if Usuario.query.count() == 0:
        crear_usuario('admin', 'Administrador', 'Admin2026!', ROL_ADMIN, actor=None, debe_cambiar=True)
        return True
    return False


def actualizar_usuario(usuario, actor, username, nombre, rol, activo):
    """Devuelve (ok, mensaje). Evita que el sistema se quede sin administradores."""
    if usuario.id == actor.id:  # nadie puede quitarse su propio rol ni desactivarse
        rol, activo = usuario.rol, True

    otro = obtener_por_username(username)
    if otro and otro.id != usuario.id:
        return False, 'Ese nombre de usuario ya existe'
    if _es_ultimo_admin(usuario) and (rol != ROL_ADMIN or not activo):
        return False, 'Debe quedar al menos un administrador activo'

    cambios = []
    for campo, nuevo in (('usuario', username), ('nombre', nombre), ('rol', rol), ('activo', activo)):
        atributo = 'username' if campo == 'usuario' else campo
        viejo = getattr(usuario, atributo)
        if viejo != nuevo:
            cambios.append(f'{campo}: {viejo} → {nuevo}')
            setattr(usuario, atributo, nuevo)
    if not cambios:
        return True, 'No hubo cambios'
    registrar_movimiento(actor, 'usuario_editado', f'Editó a {usuario.username}: ' + '; '.join(cambios))
    db.session.commit()
    return True, f'Usuario {usuario.username} actualizado'


def poner_password(usuario, actor, nueva, propia, forzar_cambio=False):
    """Guarda la nueva contraseña y cierra las demas sesiones abiertas de esa cuenta."""
    usuario.password_hash = generate_password_hash(nueva)
    usuario.version_sesion += 1
    usuario.debe_cambiar_password = forzar_cambio
    if propia:
        registrar_movimiento(actor, 'password_cambiada', 'Cambió su propia contraseña')
    else:
        registrar_movimiento(actor, 'password_restablecida', f'Restableció la contraseña de {usuario.username}')
    db.session.commit()


def eliminar_usuario(usuario, actor):
    """Borra la cuenta. Sus movimientos y los boletos que vendio se conservan (con su username)."""
    if usuario.id == actor.id:
        return False, 'No puedes eliminar tu propia cuenta'
    if _es_ultimo_admin(usuario):
        return False, 'Debe quedar al menos un administrador activo'
    username, nombre = usuario.username, usuario.nombre
    Movimiento.query.filter_by(usuario_id=usuario.id).update({'usuario_id': None})
    Boleto.query.filter_by(vendedor_id=usuario.id).update({'vendedor_id': None})
    registrar_movimiento(actor, 'usuario_eliminado', f'Eliminó al usuario {username} ({nombre})')
    db.session.delete(usuario)
    db.session.commit()
    return True, f'Usuario {username} eliminado'


def estadisticas(usuario_id=None, username=None):
    """Ventas y cancelaciones hechas por un usuario, segun la bitacora."""
    q = db.session.query(Movimiento.accion, func.count(Movimiento.id), func.coalesce(func.sum(Movimiento.monto), 0))
    q = q.filter(Movimiento.accion.in_(('venta', 'cancelacion')))
    q = q.filter(Movimiento.usuario_id == usuario_id) if usuario_id is not None else q.filter(Movimiento.username == username)
    datos = {a: (c, int(t)) for a, c, t in q.group_by(Movimiento.accion).all()}
    return {
        'ventas': datos.get('venta', (0, 0))[0], 'monto_ventas': datos.get('venta', (0, 0))[1],
        'cancelaciones': datos.get('cancelacion', (0, 0))[0], 'monto_cancelado': datos.get('cancelacion', (0, 0))[1],
    }


def estadisticas_por_usuario():
    """{usuario_id: {'ventas': n, 'cancelaciones': n}} para la lista de usuarios."""
    filas = (db.session.query(Movimiento.usuario_id, Movimiento.accion, func.count(Movimiento.id))
             .filter(Movimiento.accion.in_(('venta', 'cancelacion')), Movimiento.usuario_id.isnot(None))
             .group_by(Movimiento.usuario_id, Movimiento.accion).all())
    resultado = {}
    for uid, accion, n in filas:
        resultado.setdefault(uid, {'ventas': 0, 'cancelaciones': 0})['ventas' if accion == 'venta' else 'cancelaciones'] = n
    return resultado
