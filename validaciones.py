import re
from datetime import date, datetime


_NOMBRE_VALIDO = re.compile(r'^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+(?:[ -][A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+)*$')


def validar_fecha(texto: str | None) -> tuple[bool, date | str]:
    if not texto:
        return False, 'Selecciona una fecha'
    try:
        fecha = datetime.strptime(texto, '%Y-%m-%d').date()
    except ValueError:
        return False, 'La fecha no es válida'
    if fecha < date.today():
        return False, 'La fecha no puede ser anterior a hoy'
    return True, fecha


def validar_asiento(valor: str | None) -> tuple[bool, int | str]:
    try:
        asiento = int(valor or '')
    except ValueError:
        return False, 'El asiento no es válido'
    if not 1 <= asiento <= 40:
        return False, 'El asiento debe estar entre 1 y 40'
    return True, asiento


def validar_nombre(nombre: str | None) -> tuple[bool, str]:
    nombre_limpio = ' '.join((nombre or '').split())
    if not nombre_limpio:
        return False, 'Escribe el nombre del pasajero'
    if len(nombre_limpio) > 100 or not _NOMBRE_VALIDO.fullmatch(nombre_limpio):
        return False, 'El nombre solo puede contener letras y espacios'
    return True, nombre_limpio


def parsear_fecha(texto: str | None) -> tuple[bool, date | str]:
    """Convierte 'YYYY-MM-DD' a date (acepta fechas pasadas; sirve para el corte de caja)."""
    try:
        return True, datetime.strptime(texto or '', '%Y-%m-%d').date()
    except ValueError:
        return False, 'La fecha no es válida'

# ---------------------------------------------------------------- Usuarios
_USERNAME_VALIDO = re.compile(r'^[a-z][a-z0-9._]{3,19}$')
_CONTRASENAS_COMUNES = {
    'password1', 'password123', 'contrasena1', 'contrasena123', 'admin1234',
    'admin12345', 'qwerty123', '12345678a', 'abc12345', 'a1234567',
}
_CARACTERES_CONTROL = re.compile(r'[\x00-\x1f\x7f]')


def validar_username(texto: str | None) -> tuple[bool, str]:
    """Devuelve (ok, username en minusculas) o (False, mensaje)."""
    username = (texto or '').strip().lower()
    if not username:
        return False, 'Escribe el nombre de usuario'
    if not _USERNAME_VALIDO.fullmatch(username):
        return False, ('El usuario debe tener de 4 a 20 caracteres, empezar con una letra '
                       'y usar solo letras, números, punto o guion bajo')
    return True, username


def validar_nombre_usuario(texto: str | None) -> tuple[bool, str]:
    """Nombre completo de la persona que usa el sistema (mismas reglas que el pasajero, minimo 3 letras)."""
    ok, resultado = validar_nombre(texto)
    if not ok:
        return False, resultado.replace('del pasajero', 'completo')
    if len(resultado) < 3:
        return False, 'El nombre debe tener al menos 3 caracteres'
    return True, resultado


def validar_password(password: str | None, username: str | None = None) -> tuple[bool, str]:
    """Devuelve (True, '') o (False, mensaje). La contraseña no se recorta ni se modifica."""
    if not password:
        return False, 'Escribe una contraseña'
    if len(password) < 8:
        return False, 'La contraseña debe tener al menos 8 caracteres'
    if len(password) > 64:
        return False, 'La contraseña no puede tener más de 64 caracteres'
    if password != password.strip():
        return False, 'La contraseña no puede empezar ni terminar con espacios'
    if _CARACTERES_CONTROL.search(password):
        return False, 'La contraseña tiene caracteres no permitidos'
    if not re.search(r'[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]', password) or not re.search(r'\d', password):
        return False, 'La contraseña debe tener al menos una letra y un número'
    if username and username.lower() in password.lower():
        return False, 'La contraseña no puede contener el nombre de usuario'
    if password.lower() in _CONTRASENAS_COMUNES:
        return False, 'Esa contraseña es muy común, elige otra'
    return True, ''


def validar_rol(valor: str | None) -> tuple[bool, str]:
    if valor not in ('admin', 'usuario'):
        return False, 'El rol no es válido'
    return True, valor


def validar_motivo(texto: str | None) -> tuple[bool, str]:
    """Motivo opcional de cancelacion. Devuelve (True, texto_limpio_o_vacio) o (False, mensaje)."""
    limpio = ' '.join((texto or '').split())
    if _CARACTERES_CONTROL.search(texto or '') and not limpio:
        return False, 'El motivo tiene caracteres no permitidos'
    if len(limpio) > 120:
        return False, 'El motivo no puede tener más de 120 caracteres'
    return True, limpio
