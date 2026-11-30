from datetime import datetime
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

AZUL_OSCURO = colors.HexColor('#0b3c7a')
AZUL = colors.HexColor('#1e6fd9')
CELESTE = colors.HexColor('#e3f2fd')


def _tabla(datos, anchos, alinear_derecha=(), total=False):
    t = Table(datos, colWidths=anchos, repeatRows=1)
    estilo = [
        ('BACKGROUND', (0, 0), (-1, 0), AZUL_OSCURO),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8.5),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, CELESTE]),
        ('GRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#b6d4f2')),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]
    for col in alinear_derecha:
        estilo.append(('ALIGN', (col, 0), (col, -1), 'RIGHT'))
    if total:
        estilo += [
            ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
            ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#cfe8fb')),
        ]
    t.setStyle(TableStyle(estilo))
    return t


def generar_pdf_corte(corte, desde, hasta, origen):
    """Devuelve los bytes del PDF del corte de caja."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=landscape(letter),
        leftMargin=36, rightMargin=36, topMargin=30, bottomMargin=30,
        title='Corte de Caja', author='Sistema de Venta de Boletos',
    )
    estilos = getSampleStyleSheet()
    titulo = ParagraphStyle('titulo', parent=estilos['Title'], textColor=AZUL_OSCURO, fontSize=20, spaceAfter=2)
    sub = ParagraphStyle('sub', parent=estilos['Normal'], alignment=1, textColor=colors.HexColor('#4b5563'), fontSize=9.5, leading=13)
    h2 = ParagraphStyle('h2', parent=estilos['Heading2'], textColor=AZUL_OSCURO, fontSize=12.5, spaceBefore=12, spaceAfter=5)

    if desde == hasta:
        periodo = desde.strftime('%d/%m/%Y')
    else:
        periodo = f"{desde.strftime('%d/%m/%Y')} al {hasta.strftime('%d/%m/%Y')}"

    historia = [
        Paragraph('Corte de Caja', titulo),
        Paragraph('Venta de Boletos de Autobús', sub),
        Paragraph(f'Salida: {origen}', sub),
        Paragraph(f'<b>Periodo:</b> {periodo} (por fecha de venta)', sub),
        Paragraph(f"Generado el {datetime.now().strftime('%d/%m/%Y %H:%M')}", sub),
        Spacer(1, 10),
    ]

    # resumen
    resumen = [
        ['Boletos vendidos', 'Ganancia total', 'Boletos cancelados', 'Monto cancelado'],
        [str(corte['boletos']), f"${corte['total']:,.2f}", str(corte['cancelados']), f"${corte['monto_cancelado']:,.2f}"],
    ]
    t = Table(resumen, colWidths=[150, 150, 150, 150])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), AZUL_OSCURO),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 9.5),
        ('FONTSIZE', (0, 1), (-1, 1), 17),
        ('FONTNAME', (0, 1), (-1, 1), 'Helvetica-Bold'),
        ('TEXTCOLOR', (0, 1), (-1, 1), AZUL_OSCURO),
        ('BACKGROUND', (0, 1), (-1, 1), CELESTE),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('TOPPADDING', (0, 1), (-1, 1), 8),
        ('BOTTOMPADDING', (0, 1), (-1, 1), 8),
        ('BOX', (0, 0), (-1, -1), 0.5, AZUL),
    ]))
    t.hAlign = 'LEFT'
    historia += [t]

    # por ruta
    historia.append(Paragraph('Ventas por ruta', h2))
    filas = [['Ruta', 'Boletos', 'Ganancia']]
    for nombre, cant, subtotal in corte['por_ruta']:
        filas.append([f'Teposcolula → {nombre}', str(cant), f'${subtotal:,.2f}'])
    filas.append(['Total', str(corte['boletos']), f"${corte['total']:,.2f}"])
    historia.append(_tabla(filas, [260, 80, 110], alinear_derecha=(1, 2), total=True))
    historia[-1].hAlign = 'LEFT'

    # por dia (solo si el periodo abarca varios dias)
    if len(corte['por_dia']) > 1:
        historia.append(Paragraph('Ventas por día', h2))
        filas = [['Día', 'Boletos', 'Ganancia']]
        for dia, cant, subtotal in corte['por_dia']:
            filas.append([dia.strftime('%d/%m/%Y'), str(cant), f'${subtotal:,.2f}'])
        filas.append(['Total', str(corte['boletos']), f"${corte['total']:,.2f}"])
        historia.append(_tabla(filas, [260, 80, 110], alinear_derecha=(1, 2), total=True))
        historia[-1].hAlign = 'LEFT'

    # por usuario (quien vendio cada boleto)
    if corte['por_usuario']:
        historia.append(Paragraph('Ventas por usuario', h2))
        filas = [['Usuario', 'Boletos', 'Ganancia']]
        for usuario, cant, subtotal in corte['por_usuario']:
            filas.append([usuario, str(cant), f'${subtotal:,.2f}'])
        filas.append(['Total', str(corte['boletos']), f"${corte['total']:,.2f}"])
        historia.append(_tabla(filas, [260, 80, 110], alinear_derecha=(1, 2), total=True))
        historia[-1].hAlign = 'LEFT'

    doc.build(historia)
    return buffer.getvalue()