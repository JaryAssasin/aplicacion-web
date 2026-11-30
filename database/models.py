#SQLAlchemy()
import os
import shutil
from datetime import datetime, time, timedelta  # se usa para guardar la fecha y hora en que se registro el boleto
from flask import has_request_context, request
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from rutas import RUTAS

#Inicializamos la base de datos
db = SQLAlchemy()

TOTAL_ASIENTOS = 40
BASE_DIR = os.path.abspath(os.path.dirname(__file__))

ESTADO_VENDIDO = 'vendido'
ESTADO_CANCELADO = 'cancelado'

ROL_ADMIN = 'admin'
ROL_USUARIO = 'usuario'
ROLES = {ROL_ADMIN: 'Administrador', ROL_USUARIO: 'Usuario'}

# acciones que se guardan en la bitacora de movimientos
ACCIONES = {
    'login': 'Inició sesión',
    'logout': 'Cerró sesión',
    'login_fallido': 'Intento de acceso fallido',
    'venta': 'Vendió boleto',
    'cancelacion': 'Canceló boleto',
    'boleto_editado': 'Editó boleto',
    'boleto_eliminado': 'Eliminó boleto',
    'usuario_creado': 'Creó usuario',
    'usuario_editado': 'Editó usuario',
    'usuario_eliminado': 'Eliminó usuario',
    'password_cambiada': 'Cambió su contraseña',
    'password_restablecida': 'Restableció contraseña',
    'perfil_editado': 'Editó su perfil',
}


#Clase Usuario ---> Tabla usuario
class Usuario(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(20), nullable=False, unique=True, index=True)  # siempre en minusculas
    nombre = db.Column(db.String(100), nullable=False)  # nombre completo
    password_hash = db.Column(db.String(255), nullable=False)  # nunca se guarda la contraseña en texto
    rol = db.Column(db.String(10), nullable=False, default=ROL_USUARIO)  # admin | usuario
    activo = db.Column(db.Boolean, nullable=False, default=True)
    debe_cambiar_password = db.Column(db.Boolean, nullable=False, default=False)
    version_sesion = db.Column(db.Integer, nullable=False, default=0)  # al subirla se cierran sus sesiones abiertas
    fecha_creacion = db.Column(db.DateTime, nullable=False, default=datetime.now)
    ultimo_acceso = db.Column(db.DateTime, nullable=True)

    @property
    def es_admin(self):
        return self.rol == ROL_ADMIN

    @property
    def rol_texto(self):
        return ROLES.get(self.rol, self.rol)

    def __repr__(self):
        return f'<Usuario {self.username} ({self.rol})>'


#Clase Boleto ---> Tabla boleto
class Boleto(db.Model):
    id = db.Column(db.Integer, primary_key=True)  # numero que identifica cada boleto
    fecha_viaje = db.Column(db.Date, nullable=False)  # fecha del viaje
    ruta = db.Column(db.String(20), nullable=False)  # tlaxiaco, tama, oaxaca
    asiento = db.Column(db.Integer, nullable=False)  # numero de asiento (1 a 40)
    pasajero = db.Column(db.String(100), nullable=False)  # nombre del pasajero
    destino = db.Column(db.String(60), nullable=False)  # parada o destino final
    precio = db.Column(db.Integer, nullable=False)  # pasaje en pesos
    fecha_registro = db.Column(db.DateTime, nullable=False, default=datetime.now)  # momento de la reserva
    estado = db.Column(db.String(10), nullable=False, default=ESTADO_VENDIDO)  # vendido | cancelado
    vendedor_id = db.Column(db.Integer, db.ForeignKey('usuario.id'), nullable=True)  # quien lo vendio
    vendedor = db.Column(db.String(20), nullable=True)  # username de quien lo vendio (se conserva si borran al usuario)
    cancelado_por = db.Column(db.String(20), nullable=True)  # username de quien lo cancelo
    fecha_cancelacion = db.Column(db.DateTime, nullable=True)
    motivo_cancelacion = db.Column(db.String(120), nullable=True)

    # un asiento no se puede vender dos veces en la misma fecha y ruta,
    # pero si el boleto se cancela el asiento queda libre otra vez
    __table_args__ = (
        db.Index('uq_asiento_activo', 'fecha_viaje', 'ruta', 'asiento', unique=True,
                 sqlite_where=db.text("estado = 'vendido'")),
    )

    @property
    def cancelado(self):
        return self.estado == ESTADO_CANCELADO

    #mostrar la informacion del boleto
    def __repr__(self):
        return f'<Boleto #{self.asiento} {self.pasajero} - {self.ruta} - {self.fecha_viaje}>'


#Clase Movimiento ---> Tabla movimiento (bitacora de lo que hace cada usuario)
class Movimiento(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    fecha = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)
    usuario_id = db.Column(db.Integer, nullable=True)  # queda en None si el usuario se elimina
    username = db.Column(db.String(20), nullable=False, index=True)  # se conserva aunque eliminen al usuario
    accion = db.Column(db.String(30), nullable=False, index=True)
    detalle = db.Column(db.String(300), nullable=False, default='')
    boleto_id = db.Column(db.Integer, nullable=True)
    monto = db.Column(db.Integer, nullable=True)  # pesos (ventas, cancelaciones y boletos eliminados)

    @property
    def accion_texto(self):
        return ACCIONES.get(self.accion, self.accion)


def _ruta_db():
    return os.environ.get('BOLETOS_DB') or os.path.join(BASE_DIR, 'boletos.db')


def _migrar_boletos_antiguos(ruta_db):
    """La tabla boleto de la version sin login no tiene estado ni vendedor y su UNIQUE impediria
    revender un asiento cancelado. La reconstruimos conservando todos los boletos (con respaldo)."""
    insp = inspect(db.engine)
    if 'boleto' not in insp.get_table_names():
        return
    if 'estado' in {c['name'] for c in insp.get_columns('boleto')}:
        return
    if os.path.exists(ruta_db):
        shutil.copy2(ruta_db, ruta_db + '.respaldo-antes-de-login')
    with db.engine.begin() as con:
        con.execute(text('ALTER TABLE boleto RENAME TO boleto_antiguo'))
    db.create_all()
    with db.engine.begin() as con:
        con.execute(text(
            "INSERT INTO boleto (id, fecha_viaje, ruta, asiento, pasajero, destino, precio, fecha_registro, estado) "
            "SELECT id, fecha_viaje, ruta, asiento, pasajero, destino, precio, fecha_registro, 'vendido' "
            "FROM boleto_antiguo"))
        con.execute(text('DROP TABLE boleto_antiguo'))


def iniciar_db(app):
    ruta_db = _ruta_db()
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + ruta_db
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    db.init_app(app)
    with app.app_context():
        _migrar_boletos_antiguos(ruta_db)
        db.create_all()


# ---------------------------------------------------------------- Bitacora
def registrar_movimiento(usuario, accion, detalle, boleto_id=None, monto=None, username=None):
    """Agrega un movimiento a la sesion (NO hace commit: se guarda junto con la operacion que lo origina)."""
    if accion in ('login', 'login_fallido') and has_request_context() and request.remote_addr:
        detalle = f'{detalle} (desde {request.remote_addr})'
    db.session.add(Movimiento(
        usuario_id=usuario.id if usuario else None,
        username=usuario.username if usuario else (username or '?'),
        accion=accion,
        detalle=detalle[:300],
        boleto_id=boleto_id,
        monto=monto,
    ))


def nombre_ruta(ruta_id):
    return RUTAS[ruta_id]['nombre'] if ruta_id in RUTAS else ruta_id


def describir_boleto(b):
    return (f'Boleto #{b.id} · asiento #{b.asiento} · Teposcolula → {b.destino} ({nombre_ruta(b.ruta)}) · '
            f'viaje {b.fecha_viaje.strftime("%d/%m/%Y")} · {b.pasajero}')


# ---------------------------------------------------------------- Boletos
def asientos_ocupados(fecha, ruta):
    """Conjunto con los asientos ocupados en esa fecha y ruta (los cancelados quedan libres)."""
    filas = Boleto.query.filter_by(fecha_viaje=fecha, ruta=ruta, estado=ESTADO_VENDIDO).all()
    return {b.asiento for b in filas}


def mapa_asientos(fecha, ruta):
    ocupados = asientos_ocupados(fecha, ruta)
    return [{'numero': n, 'ocupado': n in ocupados} for n in range(1, TOTAL_ASIENTOS + 1)]


def reservar(fecha, ruta, asiento, pasajero, destino, precio, usuario):
    """Guarda el boleto y deja registro de quien lo vendio. Devuelve (ok, mensaje)."""
    if Boleto.query.filter_by(fecha_viaje=fecha, ruta=ruta, asiento=asiento, estado=ESTADO_VENDIDO).first():
        return False, f'El asiento #{asiento} ya está ocupado en esa fecha'
    try:
        boleto = Boleto(fecha_viaje=fecha, ruta=ruta, asiento=asiento, pasajero=pasajero,
                        destino=destino, precio=precio,
                        vendedor_id=usuario.id, vendedor=usuario.username)
        db.session.add(boleto)
        db.session.flush()  # para obtener el id del boleto
        registrar_movimiento(usuario, 'venta', describir_boleto(boleto), boleto_id=boleto.id, monto=precio)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return False, f'El asiento #{asiento} ya está ocupado en esa fecha'
    return True, f'Reserva confirmada: asiento #{asiento} a {destino} (${precio}) para {pasajero}'


def puede_cancelar(boleto, usuario):
    """Reglas de cancelacion. Devuelve (ok, mensaje_de_error)."""
    if boleto.cancelado:
        return False, 'Ese boleto ya estaba cancelado'
    if not usuario.es_admin and boleto.fecha_viaje < datetime.now().date():
        return False, 'No se puede cancelar un boleto de un viaje que ya pasó'
    return True, ''


def cancelar_boleto(boleto, usuario, motivo=''):
    """Cancela el boleto (queda guardado como cancelado y el asiento se libera). Devuelve (ok, mensaje)."""
    ok, error = puede_cancelar(boleto, usuario)
    if not ok:
        return False, error
    boleto.estado = ESTADO_CANCELADO
    boleto.cancelado_por = usuario.username
    boleto.fecha_cancelacion = datetime.now()
    boleto.motivo_cancelacion = motivo or None
    detalle = describir_boleto(boleto) + (f' · Motivo: {motivo}' if motivo else '')
    registrar_movimiento(usuario, 'cancelacion', detalle, boleto_id=boleto.id, monto=boleto.precio)
    db.session.commit()
    return True, f'Boleto #{boleto.id} cancelado: el asiento #{boleto.asiento} quedó libre'


def actualizar_boleto(boleto, usuario, fecha, asiento, pasajero, destino, precio):
    """(Solo admin) Modifica un boleto vendido. Devuelve (ok, mensaje)."""
    if boleto.cancelado:
        return False, 'No se puede editar un boleto cancelado'
    otro = Boleto.query.filter(Boleto.fecha_viaje == fecha, Boleto.ruta == boleto.ruta,
                               Boleto.asiento == asiento, Boleto.estado == ESTADO_VENDIDO,
                               Boleto.id != boleto.id).first()
    if otro:
        return False, f'El asiento #{asiento} ya está ocupado en esa fecha'

    antes = describir_boleto(boleto)
    precio_antes = boleto.precio
    boleto.fecha_viaje, boleto.asiento, boleto.pasajero = fecha, asiento, pasajero
    boleto.destino, boleto.precio = destino, precio
    try:
        registrar_movimiento(usuario, 'boleto_editado', f'Antes: {antes} · Ahora: {describir_boleto(boleto)}'
                             + (f' · Precio ${precio_antes} → ${precio}' if precio != precio_antes else ''),
                             boleto_id=boleto.id, monto=precio)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return False, f'El asiento #{asiento} ya está ocupado en esa fecha'
    return True, f'Boleto #{boleto.id} actualizado'


def eliminar_boleto(boleto, usuario):
    """(Solo admin) Borra el boleto de la base de datos; la bitacora conserva lo que se borro."""
    detalle = describir_boleto(boleto) + f' · estaba {boleto.estado}'
    registrar_movimiento(usuario, 'boleto_eliminado', detalle, boleto_id=boleto.id, monto=boleto.precio)
    db.session.delete(boleto)
    db.session.commit()
    return True, f'Boleto #{boleto.id} eliminado'


def listar_boletos(estado=None):
    q = Boleto.query
    if estado in (ESTADO_VENDIDO, ESTADO_CANCELADO):
        q = q.filter_by(estado=estado)
    return q.order_by(Boleto.fecha_viaje, Boleto.ruta, Boleto.asiento, Boleto.id).all()


def boletos_en_periodo(base, desde, hasta):
    """Boletos del periodo [desde, hasta] (ambos dias incluidos), de cualquier estado.
    base='venta' usa la fecha en que se registro el boleto; base='viaje' usa la fecha del viaje."""
    q = Boleto.query
    if base == 'viaje':
        q = q.filter(Boleto.fecha_viaje >= desde, Boleto.fecha_viaje <= hasta)
    else:
        inicio = datetime.combine(desde, time.min)
        fin = datetime.combine(hasta + timedelta(days=1), time.min)
        q = q.filter(Boleto.fecha_registro >= inicio, Boleto.fecha_registro < fin)
    return q.order_by(Boleto.fecha_registro, Boleto.id).all()
