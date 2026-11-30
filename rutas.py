ORIGEN = 'San Pedro y San Pablo Teposcolula'

# paradas = (nombre, precio). El destino final se agrega solo al final.
RUTAS = {
    'tlaxiaco': {
        'nombre': 'Tlaxiaco',
        'precio': 45,
        'paradas': [
            ('San Pedro Mártir Yucuxaco', 20),
            ('San Martín Huamelúlpam', 35),
        ],
    },
    'tama': {
        'nombre': 'Tamazulapan',
        'precio': 80,
        'paradas': [
            ('San Juan Teposcolula', 15),
            ('Santo Domingo Tonaltepec', 40),
            ('Santiago Tejupan', 55),
        ],
    },
    'oaxaca': {
        'nombre': 'Oaxaca',
        'precio': 150,
        'paradas': [
            ('Santo Domingo Yanhuitlán', 30),
            ('Asunción Nochixtlán', 50),
            ('Santiago Telixtlahuaca', 105),
            ('San Pablo Huitzo', 115),
            ('Villa de Etla', 130),
        ],
    },
}


def opciones(ruta_id):
    """Paradas intermedias + destino final: [(nombre, precio), ...]"""
    r = RUTAS[ruta_id]
    return list(r['paradas']) + [(r['nombre'], r['precio'])]