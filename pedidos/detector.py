"""Detección de mensajes que parecen un pedido, por palabras clave.

No distingue mayúsculas ni acentos: "Cuánto", "cuanto" y "CUANTO" son lo mismo.
Las palabras se comparan completas ("res" no coincide con "tres") y se aceptan
frases de varias palabras ("cuanto cuesta").
"""
import re
import unicodedata


def normalizar(texto):
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto.lower()).strip()


def parsear_palabras(valor):
    """'carne, precio,  Pedido' -> ['carne', 'precio', 'pedido'] (sin duplicados)."""
    vistas = []
    for p in re.split(r"[,\n;]+", valor or ""):
        p = normalizar(p)
        if p and p not in vistas:
            vistas.append(p)
    return vistas


def detectar(texto, palabras):
    """Devuelve la lista de palabras clave encontradas en el texto (vacía si ninguna)."""
    t = normalizar(texto)
    if not t:
        return []
    encontradas = []
    for p in palabras:
        patron = r"(?<![a-z0-9])" + re.escape(p).replace(r"\ ", r"\s+") + r"(?![a-z0-9])"
        if re.search(patron, t):
            encontradas.append(p)
    # Cantidades tipo "2 kg", "medio kilo", "1/2 kilo" cuentan como señal de pedido
    if re.search(r"\b(\d+([.,]\d+)?|\d+/\d+|medio|un|una|dos|tres)\s*(kg|kilo|kilos|kgs|gr|gramos)\b", t):
        if "cantidad" not in encontradas:
            encontradas.append("cantidad")
    return encontradas
