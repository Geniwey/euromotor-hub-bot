import os
import re
import csv
import html
import json
import math
import time
import random
import base64
import statistics
import datetime
import requests
import numpy as np
import imageio.v2 as imageio
import xml.etree.ElementTree as ET
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw, ImageFont
from io import BytesIO

# ==============================================================================
# INTERRUPTOR MAESTRO Y LÍMITES DE CUENTA PARTICULAR
# ==============================================================================
PAUSAR_PUBLICACIONES = False      # False = Publica 1 accesorio ganador de motor por ejecución
ANUNCIOS_POR_CICLO = 1            # Exactamente 1 anuncio publicado por ejecución
MAX_ANUNCIOS_ACTIVOS = 25         # Techo simultáneo (con rotación 10d usa ~90 de los 150 gratis/mes)
STOCK_POR_ANUNCIO = 1             # 1 ud. por anuncio: maximiza el límite de unidades de cuentas nuevas
DIAS_PODA_SIN_VENTAS = 10         # Rotación rápida: si en 10 días no vende, libera hueco y mete otro producto
MAX_RONDAS_REPARACION_IA = 3      # Intentos quirúrgicos de Groq por producto si eBay devuelve algún error
OBJETIVO_CANDIDATOS_IDEALES = 6   # Corta el radar en cuanto tiene 6 productos top con demanda en eBay ES
MAX_CONSULTAS_CJ_POR_RONDA = 32   # Tope de peticiones de catálogo a CJ para que el ciclo dure ~3 min

# ==============================================================================
# CONFIGURACIÓN Y CREDENCIALES DESDE GITHUB SECRETS
# ==============================================================================
CJ_TOKEN = os.environ.get("CJ_TOKEN", "").strip()
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

EBAY_APP_ID = os.environ.get("EBAY_APP_ID", "").strip()
EBAY_DEV_ID = os.environ.get("EBAY_DEV_ID", "").strip()
EBAY_CERT_ID = os.environ.get("EBAY_CERT_ID", "").strip()
EBAY_REFRESH_TOKEN = os.environ.get("EBAY_REFRESH_TOKEN", "").strip()
EBAY_STATIC_TOKEN = os.environ.get("EBAY_TOKEN", "").strip()

EBAY_XML_URL = "https://api.ebay.com/ws/api.dll"
EBAY_OAUTH_URL = "https://api.ebay.com/identity/v1/oauth2/token"

# Blindaje financiero Particular (0,00€ inserción + Logística UE real + Techo 49,00€)
TARIFA_INSERCION_EBAY = 0.00      # Cuenta Particular: 0,00€ (verificado antes de publicar con VerifyAddFixedPriceItem)
TASA_PROMO_EBAY = 0.025           # Colchón de seguridad del 2.5% para margen extra o futuras campañas
COLCHON_SEGURIDAD_ENVIO = 0.50    # Margen extra ante variaciones de tarifa postal
ENVIO_RESPALDO_CONSERVADOR = 5.50 # Si CJ no devuelve tarifa exacta, asume 5.50€
ENVIO_MAXIMO_UE = 11.50           # Techo realista para mensajería UE -> España
BENEFICIO_MINIMO_OBJETIVO = 1.80  # Suelo mínimo estándar (en mini-accesorios baja a 1,20€)
MARGEN_PROPORCIONAL_COSTE = 0.24  # 24% mínimo sobre coste total CJ+envío
PRECIO_MAXIMO_IDEAL = 27.95       # Rango dulce de compra impulsiva en accesorios de coche/moto
PRECIO_MAXIMO_FLEXIBLE = 49.00    # Techo máximo mantenido en 49,00€

# Almacenes UE activos para envío a España (DE incluido: mayor stock motor UE en CJ)
ALMACENES_UE_FUERA_ES = ["DE", "PL", "FR", "IT", "CZ", "NL", "BE"]
ALMACENES_UE_PERMITIDOS = ["ES", "DE", "PL", "FR", "IT", "CZ", "NL", "BE"]
INFO_ALMACENES_UE = {
    "ES": {"nombre": "España", "ubicacion": "Barcelona, España", "cp": "08001", "dispatch": 2},
    "DE": {"nombre": "Alemania", "ubicacion": "Berlín, Alemania", "cp": None, "dispatch": 3},
    "FR": {"nombre": "Francia", "ubicacion": "París, Francia", "cp": None, "dispatch": 3},
    "PL": {"nombre": "Polonia", "ubicacion": "Varsovia, Polonia", "cp": None, "dispatch": 3},
    "IT": {"nombre": "Italia", "ubicacion": "Milán, Italia", "cp": None, "dispatch": 3},
    "CZ": {"nombre": "República Checa", "ubicacion": "Praga, República Checa", "cp": None, "dispatch": 3},
    "BE": {"nombre": "Bélgica", "ubicacion": "Bruselas, Bélgica", "cp": None, "dispatch": 3},
    "NL": {"nombre": "Países Bajos", "ubicacion": "Ámsterdam, Países Bajos", "cp": None, "dispatch": 3},
}

# Anclas explícitas de vehículo (coche / moto / scooter)
PALABRAS_ANCLA_VEHICULO = {
    "car", "cars", "auto", "automobile", "automobiles", "automotive", "vehicle", "vehicles",
    "truck", "trucks", "suv", "van", "camper", "jeep",
    "motorcycle", "motorcycles", "motorbike", "motorbikes", "moto", "scooter", "scooters",
    "biker", "motocross", "atv", "utv"
}

# Piezas y accesorios específicos de coche/moto
PALABRAS_PIEZA_MOTOR = {
    "dashboard", "windshield", "windscreen", "sunvisor", "sunshade", "sunshades",
    "trunk", "backseat", "headrest", "armrest", "steering", "shifter", "handbrake",
    "tire", "tires", "tyre", "tyres", "hubcap", "valve",
    "bumper", "fender", "mudguard", "mudflap", "spoiler", "grille", "rearview", "blindspot",
    "wiper", "wipers", "detailing", "dashcam", "obd", "obd2", "tpms",
    "saddlebag", "saddlebags", "handlebar", "handlebars", "kickstand", "fairing", "footpeg", "footpegs",
    "towing", "hitch", "cupholder", "weatherstrip", "seatbelt", "fob",
    "glovebox", "taillight", "headlight"
}

# Bloqueo estricto solo de artículos ilegales en eBay, adultos, armas, juguetes y marcas registradas
PALABRAS_PROHIBIDAS_SIEMPRE = {
    "toy", "toys", "doll", "plush", "stuffed", "teddy", "diecast", "miniature", "figurine",
    "condom", "condoms", "condomerie", "erotic", "adult", "sex",
    "knife", "knives", "blade", "navaja", "cuchillo",
    "laser", "medical", "therapy", "supplement", "vitamin", "medico", "terapia",
    "cream", "serum", "perfume", "cbd", "vape", "weapon", "gun",
    "airbag", "jammer", "inhibidor", "radar",
    "lego", "disney", "marvel", "pokemon", "nike", "adidas", "gucci", "rolex", "dyson",
    "aerosol", "inflamable", "peluche", "peluches", "juguete", "juguetes"
}

# Palabras exclusivas de ropa/hogar doméstico o camping sin relación con vehículos
PALABRAS_HOGAR_ROPA = {
    "bedroom", "closet", "wardrobe", "bookshelf", "shelves",
    "laundry", "clothes", "clothing", "underbed", "pantry", "fridge", "refrigerator",
    "dining", "dinner", "ceramic", "porcelain", "mattress", "pillowcase", "soap",
    "bathroom", "bath", "toilet", "shower", "polyresin", "bedding", "duvet",
    "sofa", "couch", "stationery", "mousepad", "keyboard",
    "kitchen", "baking", "cookware", "rice", "bread",
    "jewelry", "jewellery", "necklace", "bracelet", "makeup", "lipstick",
    "shoe", "shoes", "sneakers", "dress", "shirt", "tshirt", "pants", "jeans",
    "toddler", "hamster", "litter", "aquarium", "flower", "vase", "wedding",
    "headlamp", "hiking", "fishing", "camping", "tent",
    "dormitorio", "cocina", "armario", "escritorio", "zapato", "zapatos", "bano"
}

# Arquetipos funcionales estrictos (evita repetir el mismo accesorio)
REGLAS_ARQUETIPOS_MOTOR = [
    ("PARABRISAS_NIEVE", [("windshield", "snow"), ("windshield", "ice"), ("windscreen", "snow"), ("parabrisas", "hielo"), ("parabrisas", "nieve"), ("luna", "heladas")]),
    ("PARASOL_COCHE", [("sunshade",), ("parasol",), ("parasoles",), ("windshield", "sun"), ("windscreen", "sun"), ("car", "sun", "visor")]),
    ("FUNDA_MOTO_EXTERIOR", [("motorcycle", "cover"), ("motorbike", "cover"), ("scooter", "cover"), ("funda", "moto"), ("cubierta", "moto")]),
    ("FUNDA_COCHE_EXTERIOR", [("car", "cover"), ("auto", "cover"), ("suv", "cover"), ("funda", "coche"), ("cubierta", "coche")]),
    ("ORGANIZADOR_MALETERO", [("trunk", "organizer"), ("trunk", "storage"), ("trunk", "box"), ("boot", "organizer"), ("organizador", "maletero")]),
    ("RED_CARGA_MALETERO", [("cargo", "net"), ("trunk", "net"), ("car", "mesh", "net"), ("red", "maletero"), ("red", "carga"), ("malla", "equipaje")]),
    ("RANURA_ASIENTO", [("seat", "gap"), ("gap", "filler"), ("car", "crevice"), ("seat", "crevice"), ("ranura", "asiento"), ("hueco", "asiento")]),
    ("COJIN_ASIENTO", [("car", "seat", "cushion"), ("lumbar", "car"), ("car", "neck", "pillow"), ("headrest", "pillow"), ("cojin", "asiento"), ("almohada", "coche")]),
    ("FUNDA_ASIENTO", [("car", "seat", "cover"), ("auto", "seat", "cover"), ("funda", "asiento"), ("protector", "asiento")]),
    ("GANCHO_REPOSACABEZAS", [("headrest", "hook"), ("car", "seat", "hook"), ("seat", "hanger"), ("gancho", "reposacabezas"), ("ganchos", "asiento"), ("percha", "coche")]),
    ("ORGANIZADOR_RESPALDO", [("backseat", "organizer"), ("car", "kick", "mat"), ("organizador", "respaldo"), ("protector", "respaldo")]),
    ("SOPORTE_MOVIL_COCHE", [("car", "phone"), ("car", "phone", "mount"), ("air", "vent", "holder"), ("dashboard", "holder"), ("soporte", "movil"), ("soporte", "telefono")]),
    ("SOPORTE_MOVIL_MOTO", [("motorcycle", "phone"), ("motorbike", "phone"), ("handlebar", "phone"), ("handlebar", "holder"), ("soporte", "manillar")]),
    ("BOLSA_MANILLAR_MOTO", [("handlebar", "bag"), ("motorcycle", "fork", "bag"), ("motorcycle", "tank", "bag"), ("bolsa", "manillar"), ("bolsa", "deposito")]),
    ("ALFORJAS_MOTO", [("saddlebag",), ("saddlebags",), ("alforja",), ("alforjas",)]),
    ("BASE_CABALLETE_MOTO", [("kickstand",), ("motorcycle", "side", "stand"), ("moto", "side", "stand"), ("caballete",), ("pata", "cabra")]),
    ("FUNDA_VOLANTE", [("steering", "wheel"), ("funda", "volante")]),
    ("ESPEJO_ANGULO_MUERTO", [("blind", "spot"), ("blindspot",), ("angulo", "muerto"), ("punto", "ciego")]),
    ("TAPONES_VALVULA", [("valve", "cap"), ("valve", "caps"), ("tire", "valve"), ("tapones", "valvula"), ("tapon", "valvula")]),
    ("PORTAVASOS_COCHE", [("car", "cup", "holder"), ("cupholder",), ("car", "drink", "holder"), ("portavasos",)]),
    ("PAPELERA_COCHE", [("car", "trash"), ("car", "garbage"), ("trash", "bin", "car"), ("papelera", "coche"), ("basura", "coche")]),
    ("KIT_LIMPIEZA_DETAILING", [("car", "cleaning"), ("car", "wash"), ("car", "wash", "mitt"), ("detailing",), ("cepillo", "coche"), ("guante", "lavado"), ("mopa", "coche")]),
    ("BAYETA_MICROFIBRA_COCHE", [("microfiber", "car"), ("car", "drying", "towel"), ("car", "towel"), ("bayeta", "coche"), ("gamuza", "coche")]),
    ("ESCOBILLAS_LIMPIAPARABRISAS", [("wiper",), ("wipers",), ("escobilla",), ("escobillas",), ("limpiaparabrisas",)]),
    ("ALFOMBRILLA_SALPICADERO", [("dashboard", "mat"), ("car", "anti", "slip", "mat"), ("dashboard", "nonslip"), ("alfombrilla", "salpicadero"), ("antideslizante", "salpicadero")]),
    ("FUNDA_LLAVE_COCHE", [("key", "fob"), ("car", "key", "cover"), ("car", "key", "case"), ("funda", "llave"), ("carcasa", "llave")]),
    ("LLAVERO_MOTOR", [("keychain", "car"), ("keychain", "motorcycle"), ("keyring", "car"), ("llavero", "coche"), ("llavero", "moto")]),
    ("REPOSABRAZOS_CONSOLA", [("armrest",), ("car", "console", "pad"), ("reposabrazos",), ("apoyabrazos",)]),
    ("ESLINGA_REMOLQUE", [("tow", "strap"), ("towing",), ("eslinga",), ("remolque",)]),
    ("CANDADO_RED_CASCO", [("helmet", "lock"), ("helmet", "net"), ("helmet", "bag"), ("candado", "casco"), ("red", "casco")]),
    ("PROTECTOR_PUERTA_PARAGOLPES", [("car", "door", "guard"), ("bumper", "protector"), ("door", "edge", "guard"), ("scuff", "plate"), ("protector", "puerta"), ("protector", "paragolpes")]),
    ("GUANTES_MOTO", [("motorcycle", "gloves"), ("motorbike", "gloves"), ("riding", "gloves"), ("guantes", "moto")]),
    ("MANOMETRO_NEUMATICOS", [("tire", "pressure"), ("tire", "gauge"), ("manometro",)]),
    ("ALMOHADILLA_CINTURON", [("seatbelt", "pad"), ("seatbelt", "cover"), ("seatbelt", "cushion"), ("almohadilla", "cinturon"), ("protector", "cinturon")]),
    ("CLIPS_CABLE_COCHE", [("cable", "clip", "car"), ("wire", "holder", "car"), ("organizer", "clip", "car"), ("clip", "cable")]),
    ("CUBIERTA_PALANCA_CAMBIOS", [("shift", "knob", "cover"), ("gear", "shift", "cover"), ("handbrake", "cover"), ("funda", "palanca"), ("funda", "cambio")]),
    ("CARGADOR_USB_COCHE", [("car", "charger"), ("cigarette", "lighter", "usb"), ("cargador", "coche"), ("cargador", "mechero")]),
    ("ASPIRADORA_COCHE", [("car", "vacuum"), ("aspiradora", "coche"), ("aspirador", "coche")]),
    ("ALFOMBRILLAS_SUELO_COCHE", [("car", "floor", "mat"), ("car", "carpet"), ("alfombrilla", "suelo"), ("alfombrillas", "coche")]),
]

# Consultas reales en español para espiar demanda y rivales en eBay España
QUERIES_ARQUETIPO_ES = {
    "PARABRISAS_NIEVE": "protector parabrisas hielo coche",
    "PARASOL_COCHE": "parasol parabrisas coche",
    "FUNDA_MOTO_EXTERIOR": "funda moto exterior impermeable",
    "FUNDA_COCHE_EXTERIOR": "funda coche exterior impermeable",
    "ORGANIZADOR_MALETERO": "organizador maletero coche",
    "RED_CARGA_MALETERO": "red maletero coche",
    "RANURA_ASIENTO": "organizador ranura asiento coche",
    "COJIN_ASIENTO": "cojin asiento coche",
    "FUNDA_ASIENTO": "funda asiento coche",
    "GANCHO_REPOSACABEZAS": "gancho reposacabezas coche",
    "ORGANIZADOR_RESPALDO": "organizador respaldo asiento coche",
    "SOPORTE_MOVIL_COCHE": "soporte movil coche",
    "SOPORTE_MOVIL_MOTO": "soporte movil moto",
    "BOLSA_MANILLAR_MOTO": "bolsa manillar moto",
    "ALFORJAS_MOTO": "alforjas moto",
    "BASE_CABALLETE_MOTO": "base caballete moto",
    "FUNDA_VOLANTE": "funda volante coche",
    "ESPEJO_ANGULO_MUERTO": "espejo angulo muerto coche",
    "TAPONES_VALVULA": "tapones valvula rueda coche",
    "PORTAVASOS_COCHE": "portavasos coche",
    "PAPELERA_COCHE": "papelera coche",
    "KIT_LIMPIEZA_DETAILING": "cepillo limpieza coche",
    "BAYETA_MICROFIBRA_COCHE": "bayeta microfibra coche",
    "ESCOBILLAS_LIMPIAPARABRISAS": "escobillas limpiaparabrisas",
    "ALFOMBRILLA_SALPICADERO": "alfombrilla antideslizante salpicadero",
    "FUNDA_LLAVE_COCHE": "funda llave coche",
    "LLAVERO_MOTOR": "llavero coche moto",
    "REPOSABRAZOS_CONSOLA": "reposabrazos consola coche",
    "ESLINGA_REMOLQUE": "eslinga remolque coche",
    "CANDADO_RED_CASCO": "red casco moto",
    "PROTECTOR_PUERTA_PARAGOLPES": "protector puerta coche",
    "GUANTES_MOTO": "guantes moto",
    "MANOMETRO_NEUMATICOS": "manometro presion neumaticos",
    "ALMOHADILLA_CINTURON": "almohadilla cinturon coche",
    "CLIPS_CABLE_COCHE": "clip cable coche",
    "CUBIERTA_PALANCA_CAMBIOS": "funda palanca cambios coche",
    "CARGADOR_USB_COCHE": "cargador usb coche",
    "ASPIRADORA_COCHE": "aspiradora coche",
    "ALFOMBRILLAS_SUELO_COCHE": "alfombrillas coche",
}

def normalizar_texto_sin_tildes(texto):
    reemplazos = (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u"), ("ü", "u"), ("ñ", "n"))
    t = str(texto or "").lower()
    for a, b in reemplazos:
        t = t.replace(a, b)
    return t

def parsear_precio_cj(valor, tomar_maximo=False):
    nums = re.findall(r"\d+(?:\.\d+)?", str(valor or ""))
    if not nums:
        return 0.0
    valores = [float(x) for x in nums]
    return max(valores) if tomar_maximo else min(valores)

def extraer_arquetipos_motor(titulo):
    t = normalizar_texto_sin_tildes(titulo)
    palabras = set(re.findall(r"[a-z0-9]+", t))
    detectados = set()
    for nombre_arq, combinaciones in REGLAS_ARQUETIPOS_MOTOR:
        for combo in combinaciones:
            if all(w in palabras for w in combo):
                detectados.add(nombre_arq)
                break
    return detectados

def construir_query_ebay_es(titulo_en):
    """Convierte el título en inglés de CJ en una búsqueda limpia en español para EBAY_ES."""
    arqs = extraer_arquetipos_motor(titulo_en)
    for a in arqs:
        if a in QUERIES_ARQUETIPO_ES:
            return QUERIES_ARQUETIPO_ES[a]

    t = normalizar_texto_sin_tildes(titulo_en)
    palabras = re.findall(r"[a-z0-9]+", t)
    mapa_es = {
        "organizer": "organizador", "storage": "organizador", "bag": "bolsa",
        "holder": "soporte", "mount": "soporte", "bracket": "soporte",
        "cover": "funda", "protector": "protector", "guard": "protector",
        "mat": "alfombrilla", "pad": "almohadilla", "cushion": "cojin",
        "light": "luz", "lights": "luces", "lamp": "luz", "led": "led",
        "charger": "cargador", "adapter": "adaptador", "cable": "cable",
        "mirror": "espejo", "hook": "gancho", "hooks": "ganchos",
        "brush": "cepillo", "clean": "limpieza", "cleaning": "limpieza",
        "lock": "candado", "gloves": "guantes", "net": "red",
        "pump": "inflador", "gauge": "manometro", "repair": "reparacion",
        "sticker": "adhesivo", "trim": "moldura", "seal": "goma",
        "cup": "portavasos", "trash": "papelera", "vacuum": "aspiradora",
        "sunshade": "parasol", "wiper": "limpiaparabrisas", "key": "llave"
    }
    es_moto = any(w in palabras for w in ("motorcycle", "motorbike", "moto", "scooter", "handlebar", "saddlebag"))
    vehiculo_es = "moto" if es_moto else "coche"

    encontradas = []
    for w in palabras:
        if w in mapa_es and mapa_es[w] not in encontradas:
            encontradas.append(mapa_es[w])
        if len(encontradas) >= 2:
            break

    if encontradas:
        return f"{' '.join(encontradas)} {vehiculo_es}"
    return f"accesorios {vehiculo_es}"

def es_producto_repetido(titulo_candidato, lista_titulos_existentes):
    arq_cand = extraer_arquetipos_motor(titulo_candidato)
    stop_words = {
        "para", "con", "sin", "por", "los", "las", "del", "una", "uno", "coche", "moto",
        "universal", "ajuste", "capas", "uds", "pack", "car", "auto", "motorcycle",
        "vehicle", "accessories", "accessory", "for", "and", "the", "with", "mini", "negro",
        "accesorio", "accesorios", "protector", "resistente", "antideslizante", "impermeable",
        "plegable", "ajustable", "vehiculo", "automovil", "motocicleta", "scooter",
        "interior", "exterior", "delantero", "trasero", "color", "gris", "azul", "rojo",
        "plata", "metal", "plastico", "silicona", "cuero", "piel", "alta", "calidad",
        "facil", "instalacion", "rapida", "pieza", "piezas", "juego", "kit", "set",
        "magnetico", "magnetica", "sujecion", "fuerte", "doble", "multifuncion"
    }
    palabras_cand = {
        w for w in re.findall(r"[a-z0-9]+", normalizar_texto_sin_tildes(titulo_candidato))
        if len(w) >= 4 and w not in stop_words
    }

    for tit_ex in lista_titulos_existentes:
        arq_ex = extraer_arquetipos_motor(tit_ex)
        if arq_cand and arq_ex and len(arq_cand.intersection(arq_ex)) > 0:
            return True
        if arq_cand and arq_ex and len(arq_cand.intersection(arq_ex)) == 0:
            continue

        palabras_ex = {
            w for w in re.findall(r"[a-z0-9]+", normalizar_texto_sin_tildes(tit_ex))
            if len(w) >= 4 and w not in stop_words
        }
        if palabras_cand and palabras_ex:
            comunes_lex = palabras_cand.intersection(palabras_ex)
            ratio = len(comunes_lex) / min(len(palabras_cand), len(palabras_ex))
            if len(comunes_lex) >= 3 and ratio >= 0.70:
                return True

    return False

# ==============================================================================
# MÓDULO 0: AUTO-DETECCIÓN DE CREDENCIALES, MODELOS IA Y UTILIDADES
# ==============================================================================
def es_token_auth_n_auth(token):
    return token.startswith("AgAAAA")

def verificar_formato_secretos():
    print(f"🔎 [Diagnóstico] EBAY_APP_ID len={len(EBAY_APP_ID)} | inicio={EBAY_APP_ID[:12]}...")
    print(f"🔎 [Diagnóstico] EBAY_CERT_ID len={len(EBAY_CERT_ID)} | inicio={EBAY_CERT_ID[:8]}...fin={EBAY_CERT_ID[-4:]}")
    print(f"🔎 [Diagnóstico] EBAY_REFRESH_TOKEN len={len(EBAY_REFRESH_TOKEN)} | inicio={EBAY_REFRESH_TOKEN[:16]}...fin={EBAY_REFRESH_TOKEN[-6:]}")

def obtener_token_ebay_vivo():
    verificar_formato_secretos()
    if not EBAY_REFRESH_TOKEN:
        return EBAY_STATIC_TOKEN
    if es_token_auth_n_auth(EBAY_REFRESH_TOKEN):
        print("🔑 [Seguridad] Detectado Token clásico Auth'n'Auth de eBay.")
        return EBAY_REFRESH_TOKEN
    if "#f^0#r^0#" in EBAY_REFRESH_TOKEN or len(EBAY_REFRESH_TOKEN) > 1500:
        print("🔑 [Seguridad] Detectado User Access Token directo de eBay. Conectando...")
        return EBAY_REFRESH_TOKEN

    if EBAY_APP_ID and EBAY_CERT_ID:
        credenciales = f"{EBAY_APP_ID}:{EBAY_CERT_ID}"
        b64_auth = base64.b64encode(credenciales.encode("utf-8")).decode("utf-8")
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": f"Basic {b64_auth}"
        }
        data = {"grant_type": "refresh_token", "refresh_token": EBAY_REFRESH_TOKEN}
        try:
            res = requests.post(EBAY_OAUTH_URL, headers=headers, data=data, timeout=15)
            if res.status_code == 200 and res.json().get("access_token"):
                print("🔑 [Seguridad] Access Token OAuth de eBay generado con éxito desde Refresh Token.")
                return res.json()["access_token"]
            else:
                print(f"⚠️ Error renovando token eBay ({res.status_code}): {res.text}")
        except Exception as e:
            print(f"⚠️ Aviso red renovando token eBay: {e}")
    return EBAY_STATIC_TOKEN

EBAY_ACTIVE_TOKEN = obtener_token_ebay_vivo()
_EBAY_PUBLIC_TOKEN_CACHE = None

def obtener_token_publico_ebay():
    global _EBAY_PUBLIC_TOKEN_CACHE
    if _EBAY_PUBLIC_TOKEN_CACHE:
        return _EBAY_PUBLIC_TOKEN_CACHE
    if EBAY_APP_ID and EBAY_CERT_ID:
        try:
            credenciales = f"{EBAY_APP_ID}:{EBAY_CERT_ID}"
            b64_auth = base64.b64encode(credenciales.encode("utf-8")).decode("utf-8")
            headers = {
                "Content-Type": "application/x-www-form-urlencoded",
                "Authorization": f"Basic {b64_auth}"
            }
            data = {"grant_type": "client_credentials", "scope": "https://api.ebay.com/oauth/api_scope"}
            res = requests.post(EBAY_OAUTH_URL, headers=headers, data=data, timeout=15)
            if res.status_code == 200 and res.json().get("access_token"):
                _EBAY_PUBLIC_TOKEN_CACHE = res.json()["access_token"]
                return _EBAY_PUBLIC_TOKEN_CACHE
        except Exception:
            pass
    _EBAY_PUBLIC_TOKEN_CACHE = EBAY_ACTIVE_TOKEN
    return _EBAY_PUBLIC_TOKEN_CACHE

def obtener_modelos_groq_activos():
    preferidos = [
        "llama-3.3-70b-versatile",
        "qwen/qwen3-32b",
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
        "llama-3.1-8b-instant"
    ]
    if not GROQ_API_KEY:
        return preferidos
    try:
        res = requests.get(
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
            timeout=15
        ).json()
        disponibles = [
            m["id"] for m in res.get("data", [])
            if not any(x in m["id"].lower() for x in ["whisper", "guard", "tts", "orpheus", "playai"])
        ]
        ordenados = [p for p in preferidos if p in disponibles]
        for d in disponibles:
            if d not in ordenados:
                ordenados.append(d)
        if ordenados:
            print(f"🧠 [Groq IA] Cadena de modelos lista: {ordenados[0]} (respaldos: {', '.join(ordenados[1:3])})")
            return ordenados
    except Exception as e:
        print(f"⚠️ Aviso detectando modelos Groq: {e}")
    return preferidos

GROQ_MODELOS_ACTIVOS = obtener_modelos_groq_activos()

def obtener_access_token_cj():
    try:
        url = "https://developers.cjdropshipping.com/api2.0/v1/authentication/getAccessToken"
        res = requests.post(url, json={"apiKey": CJ_TOKEN}, timeout=15).json()
        time.sleep(1.05)
        if res.get("result") and res.get("data", {}).get("accessToken"):
            print("🔑 [CJ Dropshipping] Access Token obtenido correctamente.")
            return res["data"]["accessToken"]
        print(f"⚠️ Aviso token CJ: {res.get('message', 'Usando API Key directa')}")
    except Exception as e:
        print(f"⚠️ Aviso conectando con CJ: {e}")
    return CJ_TOKEN

CJ_ACCESS_TOKEN = obtener_access_token_cj()

def cj_request_seguro(method, url, json_body=None, reintentos=2):
    headers = {"CJ-Access-Token": CJ_ACCESS_TOKEN, "Content-Type": "application/json"}
    for intento in range(reintentos + 1):
        try:
            time.sleep(1.02 if intento == 0 else 1.80)
            if method == "GET":
                resp = requests.get(url, headers=headers, timeout=18)
            else:
                resp = requests.post(url, headers=headers, json=json_body, timeout=18)
            data = resp.json()
            msg = str(data.get("message", "")).lower()
            if "disabled" in msg:
                raise Exception("CJ tiene la API deshabilitada: entra en CJ > Authorization > API y pulsa Unfreeze/Reactivate.")
            if not data.get("result") and ("many" in msg or "frequent" in msg or "limit" in msg or resp.status_code == 429):
                continue
            return data
        except Exception as e:
            if "disabled" in str(e).lower():
                raise
            if intento == reintentos:
                return {}
    return {}

def llamar_groq(system_prompt, user_prompt, json_mode=True, temperatura=0.22):
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
    instruccion_extra = "\nResponde ÚNICAMENTE con un objeto JSON válido, sin texto adicional ni bloques markdown." if json_mode else ""

    for modelo in GROQ_MODELOS_ACTIVOS[:3]:
        payload = {
            "model": modelo,
            "temperature": temperatura,
            "max_tokens": 3000,
            "messages": [
                {"role": "system", "content": system_prompt + instruccion_extra},
                {"role": "user", "content": user_prompt}
            ]
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=22)
            res = resp.json()
        except Exception as e:
            print(f"⚠️ Error de red llamando a Groq ({modelo}): {e}")
            continue

        if "choices" not in res:
            print(f"⚠️ Cambio automático de modelo Groq tras aviso en {modelo}...")
            continue

        contenido = res["choices"][0]["message"]["content"].strip()
        contenido = re.sub(r"<think>.*?</think>", "", contenido, flags=re.DOTALL).strip()

        if not json_mode:
            if contenido:
                return contenido
            continue

        contenido_limpio = re.sub(r"^```(?:json)?|```$", "", contenido, flags=re.MULTILINE).strip()
        try:
            return json.loads(contenido_limpio)
        except Exception:
            match = re.search(r"\{.*\}", contenido_limpio, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group(0))
                except Exception:
                    pass
            print(f"⚠️ JSON incompleto en {modelo}, probando siguiente modelo Groq...")

    print("⚠️ Todos los modelos Groq fallaron en esta llamada, usando respaldo automático.")
    return {} if json_mode else ""

def limpiar_xml(texto):
    return (
        str(texto)
        .replace("&", "y")
        .replace("<", "")
        .replace(">", "")
        .replace('"', "")
        .replace("'", "")
        .strip()
    )

def extraer_errores_xml(res_xml):
    errores_reales = []
    try:
        root = ET.fromstring(res_xml)
        ns = {"eb": "urn:ebay:apis:eBLBaseComponents"}
        for err in root.findall(".//eb:Errors", ns):
            sev = (err.findtext("eb:SeverityCode", default="Error", namespaces=ns) or "").strip()
            code = (err.findtext("eb:ErrorCode", default="", namespaces=ns) or "").strip()
            msg = (
                err.findtext("eb:LongMessage", default="", namespaces=ns)
                or err.findtext("eb:ShortMessage", default="", namespaces=ns)
            ).strip()
            params = []
            for p in err.findall("eb:ErrorParameters", ns):
                pval = (p.findtext("eb:Value", default="", namespaces=ns) or "").strip()
                if pval:
                    params.append(html.unescape(pval))
            if msg and sev.lower() == "error":
                prefijo = f"[Código eBay {code}] " if code else ""
                sufijo = f" [{', '.join(params[:3])}]" if params else ""
                errores_reales.append(prefijo + html.unescape(msg) + sufijo)
    except Exception:
        pass

    if not errores_reales:
        brutos = [html.unescape(e) for e in re.findall(r"<LongMessage>(.*?)</LongMessage>", res_xml)]
        errores_reales = [e for e in brutos if "pending-payments" not in e.lower() and "retenidos durante un tiempo" not in e.lower()]

    return " | ".join(errores_reales) if errores_reales else html.unescape(res_xml[:400])

def es_error_desajuste_ubicacion(mensaje_error):
    msg = str(mensaje_error or "").lower()
    return (
        "lp_itemlocationmisrep" in msg
        or "shippingmismatch" in msg
        or "falsedad en la ubicación" in msg
        or "falsedad en la ubicacion" in msg
        or "fuera de españa" in msg
        or "fuera de espana" in msg
        or "1032425" in msg
    )

def es_error_limite_vendedor(mensaje_error):
    msg = str(mensaje_error or "").lower()
    claves_limite = [
        "selling limit", "límite de venta", "limite de venta",
        "superado el límite", "superado el limite", "selling privileges",
        "allowance", "cantidad máxima", "cantidad maxima",
        "monthly limit", "límite mensual"
    ]
    return any(k in msg for k in claves_limite)

def es_error_alta_vendedor(mensaje_error):
    msg = str(mensaje_error or "").lower()
    claves_alta = [
        "necesitamos información adicional", "necesitamos informacion adicional",
        "crear una cuenta de vendedor", "create a seller account",
        "seller registration", "managed payments"
    ]
    return any(k in msg for k in claves_alta)

def es_error_politica_texto(mensaje_error):
    if es_error_desajuste_ubicacion(mensaje_error):
        return False
    msg = str(mensaje_error or "").lower()
    return (
        "palabras prohibidas" in msg
        or "no se puede poner en venta ni modificar" in msg
        or "infringiendo la política" in msg
        or "infringiendo la politica" in msg
        or "código ebay 240" in msg
    )

def ebay_xml_call(call_name, xml_body):
    headers = {
        "X-EBAY-API-SITEID": "186",
        "X-EBAY-API-CALL-NAME": call_name,
        "X-EBAY-API-COMPATIBILITY-LEVEL": "1149",
        "Content-Type": "text/xml; charset=utf-8"
    }
    if es_token_auth_n_auth(EBAY_ACTIVE_TOKEN):
        cred_xml = f"<RequesterCredentials><eBayAuthToken>{EBAY_ACTIVE_TOKEN}</eBayAuthToken></RequesterCredentials>"
        xml_body = xml_body.replace(
            'xmlns="urn:ebay:apis:eBLBaseComponents">',
            f'xmlns="urn:ebay:apis:eBLBaseComponents">{cred_xml}',
            1
        )
    else:
        headers["X-EBAY-API-IAF-TOKEN"] = EBAY_ACTIVE_TOKEN

    resp = requests.post(EBAY_XML_URL, headers=headers, data=xml_body.encode("utf-8"), timeout=25)
    resp.encoding = "utf-8"
    return resp.text

def subir_fotos_a_ebay_eps(lista_urls):
    urls_ebay = []
    urls_respaldo = []
    ultimo_error_eps = ""
    fallos_seguidos = 0

    for url in lista_urls[:6]:
        url_limpia = str(url or "").strip()
        if not url_limpia.startswith("http"):
            continue
        urls_respaldo.append(url_limpia)
        if "ebayimg.com" in url_limpia:
            urls_ebay.append(url_limpia)
            continue

        if fallos_seguidos >= 2 and not urls_ebay:
            continue

        xml_eps = f"""<?xml version="1.0" encoding="utf-8"?>
        <UploadSiteHostedPicturesRequest xmlns="urn:ebay:apis:eBLBaseComponents">
          <ExternalPictureURL>{html.escape(url_limpia)}</ExternalPictureURL>
          <PictureSet>Supersize</PictureSet>
        </UploadSiteHostedPicturesRequest>"""
        try:
            res_eps = ebay_xml_call("UploadSiteHostedPictures", xml_eps)
            match_full = re.search(r"<FullURL>(https?://[^<]+)</FullURL>", res_eps)
            if match_full:
                urls_ebay.append(match_full.group(1).strip())
                fallos_seguidos = 0
            else:
                fallos_seguidos += 1
                ultimo_error_eps = extraer_errores_xml(res_eps)
        except Exception as e:
            fallos_seguidos += 1
            ultimo_error_eps = str(e)

    if urls_ebay:
        print(f"🖼️ [EPS eBay] {len(urls_ebay)} imágenes alojadas en servidores oficiales i.ebayimg.com.")
        return urls_ebay, urls_respaldo, True

    if ultimo_error_eps:
        print(f"⚠️ [EPS eBay] Usando URLs directas HTTPS de CJ ({len(urls_respaldo)} fotos).")
    return urls_respaldo, urls_respaldo, False

def enviar_telegram(texto, botones=None):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        return
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        payload = {"chat_id": TELEGRAM_CHAT_ID, "text": texto}
        if botones:
            payload["reply_markup"] = {"inline_keyboard": botones}
        requests.post(url, json=payload, timeout=15)
    except Exception as e:
        print(f"⚠️ Aviso enviando Telegram: {e}")

def enviar_video_telegram(ruta_mp4, caption=""):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID or not os.path.exists(ruta_mp4):
        return
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendVideo"
        with open(ruta_mp4, "rb") as f_vid:
            requests.post(
                url,
                data={"chat_id": TELEGRAM_CHAT_ID, "caption": caption[:1000]},
                files={"video": f_vid},
                timeout=45
            )
    except Exception as e:
        print(f"⚠️ Aviso enviando vídeo a Telegram: {e}")

def consultar_envio_real_cj(vid, origen_ue, destino_ue="ES"):
    if not vid:
        return None, None
    try:
        url = "https://developers.cjdropshipping.com/api2.0/v1/logistic/freightCalculate"
        payload = {
            "startCountryCode": origen_ue,
            "endCountryCode": destino_ue,
            "products": [{"quantity": 1, "vid": vid}]
        }
        res = cj_request_seguro("POST", url, json_body=payload, reintentos=1)
        opciones = res.get("data") or []
        if res.get("result") and isinstance(opciones, list) and opciones:
            validas = []
            for op in opciones:
                try:
                    precio = parsear_precio_cj(op.get("logisticPrice", 0))
                    nombre = str(op.get("logisticName", "Standard"))
                    if precio > 0:
                        validas.append((precio, nombre))
                except (ValueError, TypeError):
                    continue
            if validas:
                validas.sort(key=lambda x: x[0])
                return validas[0][0], validas[0][1]
    except Exception as e:
        print(f"⚠️ Aviso consultando envío real CJ ({origen_ue}->{destino_ue}): {e}")
    return None, None

def espiar_competencia_ebay_es(query_busqueda):
    """Mide demanda real en EBAY_ES (total de anuncios activos UE, anuncios promocionados y precios)."""
    token_pub = obtener_token_publico_ebay()
    if not token_pub or not query_busqueda:
        return None

    try:
        headers = {
            "Authorization": f"Bearer {token_pub}",
            "X-EBAY-C-MARKETPLACE-ID": "EBAY_ES",
            "Accept": "application/json"
        }
        q_clean = re.sub(r"[^a-zA-Z0-9áéíóúñÁÉÍÓÚÑ\s]", " ", str(query_busqueda))
        q_corta = " ".join(q_clean.split()[:5])
        url = (
            f"https://api.ebay.com/buy/browse/v1/item_summary/search"
            f"?q={requests.utils.quote(q_corta)}&limit=10"
            f"&filter=buyingOptions:%7BFIXED_PRICE%7D,itemLocationRegion:EUROPEAN_UNION"
        )
        res = requests.get(url, headers=headers, timeout=12)

        if res.status_code == 200:
            data_json = res.json()
            total_mercado = int(data_json.get("total") or 0)
            items = data_json.get("itemSummaries") or []
            precios_totales = []
            titulos_top = []
            patrocinados = 0

            for it in items:
                if it.get("priorityListing"):
                    patrocinados += 1
                p_obj = it.get("price") or {}
                if p_obj.get("currency") != "EUR":
                    continue
                try:
                    p_base = float(p_obj.get("value", 0))
                    envio = 0.0
                    ship_opts = it.get("shippingOptions") or []
                    if ship_opts and ship_opts[0].get("shippingCost"):
                        envio = float(ship_opts[0]["shippingCost"].get("value", 0))
                    total_comp = round(p_base + envio, 2)
                    if 4.5 <= total_comp <= 95.0:
                        precios_totales.append(total_comp)
                        if it.get("title"):
                            titulos_top.append(it["title"].strip())
                except (ValueError, TypeError):
                    continue

            if len(precios_totales) >= 1:
                mediana = round(statistics.median(precios_totales), 2)
                minimo = round(min(precios_totales), 2)
                print(
                    f"🕵️ [Demanda eBay ES] '{q_corta}' -> {total_mercado} activos UE ({patrocinados} promocionados) | "
                    f"Mín: {minimo}€ | Mediana: {mediana}€"
                )
                return {
                    "mediana": mediana,
                    "minimo": minimo,
                    "muestras": len(precios_totales),
                    "total_mercado": total_mercado,
                    "patrocinados": patrocinados,
                    "titulos_top": titulos_top[:5]
                }
    except Exception as e:
        print(f"⚠️ Aviso en Radar eBay UE (modo respaldo activo): {e}")

    return None

def calcular_economia_blindada(coste_prod_real, envio_real_ue, mediana_competencia=None):
    envio_asegurado = round(envio_real_ue + COLCHON_SEGURIDAD_ENVIO, 2)
    coste_total_cj = round(coste_prod_real + envio_asegurado, 2)
    tasa_total_ebay = (0.115 + TASA_PROMO_EBAY) * 1.21
    fijo_ebay = 0.35 * 1.21

    suelo_beneficio = 1.20 if coste_prod_real <= 2.20 else BENEFICIO_MINIMO_OBJETIVO
    beneficio_objetivo = max(suelo_beneficio, round(coste_total_cj * MARGEN_PROPORCIONAL_COSTE, 2))
    precio_bruto = (coste_total_cj + fijo_ebay + TARIFA_INSERCION_EBAY + beneficio_objetivo) / (1.0 - tasa_total_ebay)
    precio_minimo_psicologico = math.floor(precio_bruto) + 0.95
    if precio_minimo_psicologico < precio_bruto - 0.05:
        precio_minimo_psicologico += 1.00
    precio_minimo_psicologico = round(precio_minimo_psicologico, 2)

    precio_venta = precio_minimo_psicologico

    if mediana_competencia and mediana_competencia > precio_minimo_psicologico + 1.00:
        objetivo_comp = min(mediana_competencia - 0.50, PRECIO_MAXIMO_FLEXIBLE)
        precio_comp = math.floor(objetivo_comp) + 0.95
        if precio_comp > objetivo_comp:
            precio_comp -= 1.00
        if precio_comp > precio_minimo_psicologico:
            precio_venta = round(precio_comp, 2)
    elif mediana_competencia is None:
        extra_sin_rival = 1.00 if precio_minimo_psicologico <= 14.95 else (2.00 if precio_minimo_psicologico <= 25.95 else 3.00)
        if precio_minimo_psicologico + extra_sin_rival <= PRECIO_MAXIMO_FLEXIBLE:
            precio_venta = round(precio_minimo_psicologico + extra_sin_rival, 2)

    comision_ebay = round((precio_venta * 0.115 + 0.35) * 1.21, 2)
    coste_promo = round((precio_venta * TASA_PROMO_EBAY) * 1.21, 2)

    beneficio_neto_1a = round(precio_venta - comision_ebay - coste_promo - coste_total_cj - TARIFA_INSERCION_EBAY, 2)
    beneficio_neto_siguientes = round(precio_venta - comision_ebay - coste_promo - coste_total_cj, 2)

    margen_min_oferta = max(1.05, round(beneficio_neto_1a * 0.72, 2))
    oferta_minima = round(max(precio_venta - 2.00, coste_total_cj + comision_ebay + coste_promo + TARIFA_INSERCION_EBAY + margen_min_oferta), 2)
    oferta_autoaceptar = round(max(precio_venta - 1.00, oferta_minima + 0.40), 2)

    return {
        "coste_cj": round(coste_prod_real, 2),
        "envio_real_ue": round(envio_real_ue, 2),
        "envio_asegurado": envio_asegurado,
        "coste_total_cj": coste_total_cj,
        "precio_minimo": precio_minimo_psicologico,
        "precio_venta": precio_venta,
        "comision_ebay": comision_ebay,
        "coste_promo": coste_promo,
        "beneficio_neto": beneficio_neto_1a,
        "beneficio_siguientes": beneficio_neto_siguientes,
        "oferta_minima": oferta_minima,
        "oferta_autoaceptar": oferta_autoaceptar
    }

# ==============================================================================
# AGENTE 6 (DATOS, PODADOR Y ESCUDO STOCK/PRECIO CJ): Rotación rápida 0,00€
# ==============================================================================
def obtener_detalle_variante_cj(pid):
    try:
        url = f"https://developers.cjdropshipping.com/api2.0/v1/product/query?pid={pid}"
        res = cj_request_seguro("GET", url, reintentos=1)
        if not res.get("result"):
            return None, None, 0.0
        data = res.get("data") or {}
        variantes = data.get("variants") or []
        vid_elegido = None
        precio_max = 0.0

        for v in variantes:
            p = parsear_precio_cj(v.get("variantSellPrice", "0"), tomar_maximo=True)
            if p >= precio_max:
                precio_max = p
                vid_elegido = v.get("vid")

        if not vid_elegido and variantes:
            vid_elegido = variantes[0].get("vid")
        if precio_max <= 0:
            precio_max = parsear_precio_cj(data.get("sellPrice", "0"), tomar_maximo=True)

        return data, vid_elegido, precio_max
    except Exception as e:
        print(f"⚠️ Aviso consultando detalle CJ ({pid}): {e}")
        return None, None, 0.0

def inspeccionar_configuracion_anuncios_activos(item_ids):
    paises_verificados = []
    ship_profiles_verificados = []
    for iid in item_ids[:4]:
        xml = f"""<?xml version="1.0" encoding="utf-8"?>
        <GetItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
          <ItemID>{iid}</ItemID>
        </GetItemRequest>"""
        res_xml = ebay_xml_call("GetItem", xml)
        try:
            root = ET.fromstring(res_xml)
            ns = {"eb": "urn:ebay:apis:eBLBaseComponents"}
            c_txt = root.findtext(".//eb:Item/eb:Country", default="", namespaces=ns).strip().upper()
            loc_txt = root.findtext(".//eb:Item/eb:Location", default="", namespaces=ns).strip()
            sp_txt = root.findtext(".//eb:Item/eb:SellerProfiles/eb:SellerShippingProfile/eb:ShippingProfileID", default="", namespaces=ns).strip()
            if c_txt:
                if c_txt not in paises_verificados:
                    paises_verificados.append(c_txt)
                if sp_txt and sp_txt not in ship_profiles_verificados:
                    ship_profiles_verificados.append(sp_txt)
                print(f"✅ [Anuncio Activo Auditado] ItemID={iid} | País={c_txt} ({loc_txt}) | PolíticaEnvío={sp_txt or 'directa'}")
        except Exception:
            continue
    return paises_verificados, ship_profiles_verificados

def agente_6_datos_podar_catalogo():
    print(f"📊 [Agente 6 - Datos] Auditando catálogo activo e historial 30d en eBay (rotación {DIAS_PODA_SIN_VENTAS}d + escudo CJ)...")
    if not EBAY_ACTIVE_TOKEN:
        print("⚠️ Sin token activo de eBay, saltando auditoría inicial.")
        return [], [], [], 0, [], {}, [], []

    xml = """<?xml version="1.0" encoding="utf-8"?>
    <GetMyeBaySellingRequest xmlns="urn:ebay:apis:eBLBaseComponents">
      <ActiveList>
        <Include>true</Include>
        <Pagination>
          <EntriesPerPage>200</EntriesPerPage>
          <PageNumber>1</PageNumber>
        </Pagination>
      </ActiveList>
      <EndedList>
        <Include>true</Include>
        <DurationInDays>30</DurationInDays>
        <Pagination>
          <EntriesPerPage>200</EntriesPerPage>
          <PageNumber>1</PageNumber>
        </Pagination>
      </EndedList>
    </GetMyeBaySellingRequest>"""

    res_xml = ebay_xml_call("GetMyeBaySelling", xml)
    skus_excluidos = []
    titulos_activos = []
    precios_activos = []
    ids_activos = []
    eliminados = 0
    podados_motivos = []
    ganadores = []
    cupo_real = {"qty_rem": None, "amt_rem": None}

    try:
        root = ET.fromstring(res_xml)
        ns = {"eb": "urn:ebay:apis:eBLBaseComponents"}
        ahora = datetime.datetime.now(datetime.timezone.utc)

        qty_rem_txt = root.findtext(".//eb:Summary/eb:QuantityLimitRemaining", default="", namespaces=ns).strip()
        amt_rem_txt = root.findtext(".//eb:Summary/eb:AmountLimitRemaining", default="", namespaces=ns).strip()
        if qty_rem_txt.isdigit():
            cupo_real["qty_rem"] = int(qty_rem_txt)
        if amt_rem_txt:
            try:
                cupo_real["amt_rem"] = float(amt_rem_txt)
            except ValueError:
                pass
        if cupo_real["qty_rem"] is not None or cupo_real["amt_rem"] is not None:
            print(f"📏 [Cupo Real Vendedor eBay] Unidades restantes: {cupo_real['qty_rem']} | Importe restante: {cupo_real['amt_rem']}€")

        for ended_item in root.findall(".//eb:EndedList//eb:Item", ns):
            sku_end = ended_item.findtext("eb:SKU", default="", namespaces=ns).strip()
            if sku_end and sku_end not in skus_excluidos:
                skus_excluidos.append(sku_end)

        for item in root.findall(".//eb:ActiveList//eb:Item", ns):
            item_id_el = item.find("eb:ItemID", ns)
            if item_id_el is None or not item_id_el.text:
                continue
            item_id = item_id_el.text.strip()

            titulo_el = item.find("eb:Title", ns)
            titulo_item = titulo_el.text.strip() if (titulo_el is not None and titulo_el.text) else item_id

            sku_el = item.find("eb:SKU", ns)
            sku_txt = sku_el.text.strip() if (sku_el is not None and sku_el.text) else ""
            if sku_txt and sku_txt not in skus_excluidos:
                skus_excluidos.append(sku_txt)

            precio_el = item.find(".//eb:CurrentPrice", ns)
            precio_ebay = float(precio_el.text.strip()) if (precio_el is not None and precio_el.text) else 0.0

            start_el = item.find("eb:StartTime", ns)
            dias = 0
            if start_el is not None and start_el.text:
                start_dt = datetime.datetime.fromisoformat(start_el.text.strip().replace("Z", "+00:00"))
                dias = (ahora - start_dt).days

            vendidos_el = item.find("eb:QuantitySold", ns)
            vendidos = int(vendidos_el.text.strip()) if (vendidos_el is not None and vendidos_el.text) else 0

            if vendidos > 0:
                ganadores.append(f"{titulo_item[:28]}... ({vendidos} v.)")

            motivo_cierre = None

            if dias >= DIAS_PODA_SIN_VENTAS and vendidos == 0:
                motivo_cierre = f"{DIAS_PODA_SIN_VENTAS} días sin ventas (rotando producto a coste 0€)"
            elif sku_txt and precio_ebay > 0 and CJ_ACCESS_TOKEN:
                data_cj, vid_cj, coste_actual_cj = obtener_detalle_variante_cj(sku_txt)
                if data_cj is not None:
                    if not vid_cj or coste_actual_cj <= 0:
                        motivo_cierre = "Producto agotado/descatalogado en CJ"
                    else:
                        ingreso_neto_est = precio_ebay - ((precio_ebay * (0.115 + TASA_PROMO_EBAY) + 0.35) * 1.21)
                        if coste_actual_cj > ingreso_neto_est - 2.80:
                            motivo_cierre = f"Subida de coste en CJ ({coste_actual_cj}€) rompe margen"

            if motivo_cierre:
                end_xml = f"""<?xml version="1.0" encoding="utf-8"?>
                <EndFixedPriceItemRequest xmlns="urn:ebay:apis:eBLBaseComponents">
                  <ItemID>{item_id}</ItemID>
                  <EndingReason>NotAvailable</EndingReason>
                </EndFixedPriceItemRequest>"""
                ebay_xml_call("EndFixedPriceItem", end_xml)
                eliminados += 1
                podados_motivos.append(f"• {titulo_item[:38]} → {motivo_cierre}")
                print(f"✂️ [Agente 6] Retirado ({motivo_cierre}): {titulo_item[:45]}")
            else:
                ids_activos.append(item_id)
                titulos_activos.append(titulo_item.lower())
                if precio_ebay > 0:
                    precios_activos.append(precio_ebay)

        if eliminados > 0:
            lista_txt = "\n".join(podados_motivos)
            enviar_telegram(
                f"✂️ ROTACIÓN AUTOMÁTICA EUROMOTOR HUB\n\n"
                f"Se han cerrado {eliminados} anuncio(s) a coste 0,00 € para meter productos nuevos:\n"
                f"{lista_txt}"
            )
    except Exception as e:
        print(f"Aviso en lectura de catálogo activo: {e}")

    paises_probados, ship_profiles_probados = inspeccionar_configuracion_anuncios_activos(ids_activos)
    print(f"📋 [Agente 6] Anuncios activos: {len(titulos_activos)}/{MAX_ANUNCIOS_ACTIVOS} | Rotados hoy: {eliminados} | SKUs en cuarentena 30d: {len(skus_excluidos)}")
    return skus_excluidos, titulos_activos, precios_activos, eliminados, ganadores, cupo_real, paises_probados, ship_profiles_probados

# ==============================================================================
# AGENTE 4 (PEDIDOS + PAGO CJ WALLET + TRACKING): Automatiza compras y envíos
# ==============================================================================
def agente_4_pedidos_y_tracking_automatico():
    print("🚚 [Agente 4 - Pedidos y Tracking] Comprobando ventas pendientes en eBay...")
    if not EBAY_ACTIVE_TOKEN or not CJ_ACCESS_TOKEN:
        return 0, 0

    ahora = datetime.datetime.now(datetime.timezone.utc)
    desde = (ahora - datetime.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    hasta = ahora.strftime("%Y-%m-%dT%H:%M:%S.000Z")

    xml_orders = f"""<?xml version="1.0" encoding="utf-8"?>
    <GetOrdersRequest xmlns="urn:ebay:apis:eBLBaseComponents">
      <CreateTimeFrom>{desde}</CreateTimeFrom>
      <CreateTimeTo>{hasta}</CreateTimeTo>
      <OrderRole>Seller</OrderRole>
      <OrderStatus>Completed</OrderStatus>
    </GetOrdersRequest>"""

    res_xml = ebay_xml_call("GetOrders", xml_orders)
    pedidos_tramitados = 0
    trackings_subidos = 0

    try:
        root = ET.fromstring(res_xml)
        ns = {"eb": "urn:ebay:apis:eBLBaseComponents"}

        for order in root.findall(".//eb:Order", ns):
            order_id = order.findtext("eb:OrderID", default="", namespaces=ns).strip()
            paid_time = order.findtext("eb:PaidTime", default="", namespaces=ns).strip()
            shipped_time = order.findtext("eb:ShippedTime", default="", namespaces=ns).strip()
            total_pagado = float(order.findtext("eb:AmountPaid", default="0", namespaces=ns) or 0)

            if not order_id or not paid_time or shipped_time:
                continue

            tx = order.find(".//eb:Transaction", ns)
            if tx is None:
                continue

            sku_pid = tx.findtext("eb:Item/eb:SKU", default="", namespaces=ns).strip()
            cantidad = int(tx.findtext("eb:QuantityPurchased", default="1", namespaces=ns) or 1)
            origen_almacen = tx.findtext("eb:Item/eb:Country", default="PL", namespaces=ns).strip() or "PL"

            if not sku_pid:
                continue

            det_cj = cj_request_seguro(
                "GET",
                f"https://developers.cjdropshipping.com/api2.0/v1/shopping/order/getOrderDetail?orderId={requests.utils.quote(order_id)}"
            )

            if det_cj.get("result") and det_cj.get("data"):
                cj_data = det_cj["data"]
                if isinstance(cj_data, list) and cj_data:
                    cj_data = cj_data[0]
                if isinstance(cj_data, dict):
                    track_num = str(cj_data.get("trackNumber") or "").strip()
                    carrier = str(cj_data.get("logisticName") or "Standard").strip()
                    cj_oid = str(cj_data.get("orderId") or order_id).strip()

                    if track_num:
                        complete_xml = f"""<?xml version="1.0" encoding="utf-8"?>
                        <CompleteSaleRequest xmlns="urn:ebay:apis:eBLBaseComponents">
                          <OrderID>{html.escape(order_id)}</OrderID>
                          <Shipped>true</Shipped>
                          <Shipment>
                            <ShipmentTrackingDetails>
                              <ShipmentTrackingNumber>{html.escape(track_num)}</ShipmentTrackingNumber>
                              <ShippingCarrierUsed>{html.escape(carrier[:30])}</ShippingCarrierUsed>
                            </ShipmentTrackingDetails>
                          </Shipment>
                        </CompleteSaleRequest>"""
                        ebay_xml_call("CompleteSale", complete_xml)
                        trackings_subidos += 1
                        enviar_telegram(f"📦 TRACKING EUROMOTOR SUBIDO A EBAY\nPedido: {order_id}\nTracking: {track_num} ({carrier})")
                        continue

                    if str(cj_data.get("orderStatus", "")).upper() in ("CREATED", "UNPAID"):
                        pay_res = cj_request_seguro(
                            "POST",
                            "https://developers.cjdropshipping.com/api2.0/v1/shopping/order/payBalance",
                            json_body={"orderId": cj_oid}
                        )
                        if pay_res.get("result"):
                            enviar_telegram(f"💸 PEDIDO EUROMOTOR PAGADO CON CJ WALLET\nPedido eBay: {order_id}\nID CJ: {cj_oid}")
                    continue

            addr = order.find(".//eb:ShippingAddress", ns)
            if addr is None:
                continue

            nombre_cliente = addr.findtext("eb:Name", default="", namespaces=ns)
            calle1 = addr.findtext("eb:Street1", default="", namespaces=ns)
            calle2 = addr.findtext("eb:Street2", default="", namespaces=ns)
            ciudad = addr.findtext("eb:CityName", default="", namespaces=ns)
            provincia = addr.findtext("eb:StateOrProvince", default="", namespaces=ns) or ciudad
            cp = addr.findtext("eb:PostalCode", default="", namespaces=ns)
            pais_destino = addr.findtext("eb:Country", default="ES", namespaces=ns)
            telefono = addr.findtext("eb:Phone", default="600000000", namespaces=ns) or "600000000"

            _, vid, coste_unit_real = obtener_detalle_variante_cj(sku_pid)
            envio_real, nombre_logistica = consultar_envio_real_cj(vid, origen_almacen, pais_destino)
            if envio_real is None:
                envio_real = ENVIO_RESPALDO_CONSERVADOR
                nombre_logistica = "Standard Shipping"

            coste_total_cj_pedido = round((coste_unit_real * cantidad) + envio_real, 2)
            comision_ebay_est = round((total_pagado * (0.115 + TASA_PROMO_EBAY) + 0.35) * 1.21, 2)
            ingreso_neto_ebay = round(total_pagado - comision_ebay_est, 2)

            if coste_total_cj_pedido > ingreso_neto_ebay - 0.50:
                enviar_telegram(
                    f"🛑 BLOQUEO ANTI-PÉRDIDAS EN PEDIDO {order_id}\n"
                    f"Ingreso neto eBay: {ingreso_neto_ebay}€ vs Coste real CJ: {coste_total_cj_pedido}€.\n"
                    f"Revisa este pedido manualmente antes de pagarlo."
                )
                continue

            payload_cj = {
                "orderNumber": order_id,
                "shippingZip": cp,
                "shippingCountryCode": pais_destino,
                "shippingCountry": pais_destino,
                "shippingProvince": provincia,
                "shippingCity": ciudad,
                "shippingAddress": f"{calle1} {calle2}".strip(),
                "shippingCustomerName": nombre_cliente,
                "shippingPhone": telefono,
                "logisticName": nombre_logistica,
                "fromCountryCode": origen_almacen,
                "products": [{"vid": vid, "quantity": cantidad}]
            }

            create_res = cj_request_seguro(
                "POST",
                "https://developers.cjdropshipping.com/api2.0/v1/shopping/order/createOrderV2",
                json_body=payload_cj
            )

            if create_res.get("result") and create_res.get("data"):
                raw_data = create_res["data"]
                if isinstance(raw_data, dict):
                    cj_order_id = str(raw_data.get("orderId") or raw_data.get("id") or order_id).strip()
                else:
                    cj_order_id = str(raw_data).strip()
                pedidos_tramitados += 1

                pay_res = cj_request_seguro(
                    "POST",
                    "https://developers.cjdropshipping.com/api2.0/v1/shopping/order/payBalance",
                    json_body={"orderId": cj_order_id}
                )

                beneficio_pedido = round(ingreso_neto_ebay - coste_total_cj_pedido, 2)
                if pay_res.get("result"):
                    enviar_telegram(
                        f"🎉 VENTA EUROMOTOR TRAMITADA Y PAGADA\n\n"
                        f"🧾 Pedido eBay: {order_id}\n"
                        f"🏭 Almacén salida: {origen_almacen}\n"
                        f"💶 Cobrado neto eBay: {ingreso_neto_ebay}€\n"
                        f"🏭 Pagado CJ Wallet: -{coste_total_cj_pedido}€\n"
                        f"💰 Beneficio limpio real: +{beneficio_pedido}€"
                    )
                else:
                    enviar_telegram(
                        f"🛒 NUEVA VENTA EUROMOTOR — PEDIDO CREADO EN CJ\n\n"
                        f"🧾 Pedido eBay: {order_id}\n"
                        f"👤 Cliente: {nombre_cliente} ({pais_destino}) | Salida: {origen_almacen}\n"
                        f"💶 Coste CJ a pagar: {coste_total_cj_pedido}€ (Ganancia limpia: +{beneficio_pedido}€)\n"
                        f"👉 Entra en CJ Dropshipping > Orders y pulsa Pay."
                    )
    except Exception as e:
        print(f"⚠️ Aviso en Agente 4 (Pedidos): {e}")

    return pedidos_tramitados, trackings_subidos

# ==============================================================================
# AGENTE 1 (CAZADOR DE MOTOR UE): Rápido, top ventas CJ + demanda real EBAY_ES
# ==============================================================================
def obtener_categorias_cj_motor():
    res = cj_request_seguro("GET", "https://developers.cjdropshipping.com/api2.0/v1/product/getCategory", reintentos=1)
    cat_ids_hoja = []
    cat_ids_nivel2 = []
    if not res.get("result"):
        return []

    claves_ok = ("automobile", "motorcycle", "car ", "cars", "auto ", "vehicle", "scooter")
    claves_no = ("toy", "rc ", "model", "doll", "diecast")

    def recorrer_nodo(nodo, es_rama_motor=False):
        if isinstance(nodo, list):
            for el in nodo:
                recorrer_nodo(el, es_rama_motor=es_rama_motor)
            return
        if not isinstance(nodo, dict):
            return

        nombre = (
            str(nodo.get("categoryFirstName") or "")
            + " "
            + str(nodo.get("categorySecondName") or "")
            + " "
            + str(nodo.get("categoryName") or "")
        ).lower()

        rama_activa = es_rama_motor or (any(k in nombre for k in claves_ok) and not any(x in nombre for x in claves_no))

        cid_hoja = str(nodo.get("categoryId") or "").strip()
        cid_n2 = str(nodo.get("categorySecondId") or "").strip()

        if rama_activa and not any(x in nombre for x in claves_no):
            if cid_hoja and cid_hoja not in cat_ids_hoja:
                cat_ids_hoja.append(cid_hoja)
            if cid_n2 and cid_n2 not in cat_ids_nivel2:
                cat_ids_nivel2.append(cid_n2)

        for k_sub in ("categoryFirstList", "categorySecondList", "categoryThirdList", "children"):
            if nodo.get(k_sub):
                recorrer_nodo(nodo[k_sub], es_rama_motor=rama_activa)

    recorrer_nodo(res.get("data"))
    todas = []
    for c in cat_ids_hoja + cat_ids_nivel2:
        if c and c not in todas:
            todas.append(c)

    if todas:
        print(f"🗂️ [Árbol Categorías CJ] {len(todas)} categorías oficiales de Motor detectadas en CJ.")
    return todas

def es_categoria_oficial_motor(cat_cj):
    c = normalizar_texto_sin_tildes(cat_cj)
    if not c:
        return False
    if any(no in c for no in ("toy", "rc ", "diecast", "doll", "figure")):
        return False
    return any(ok in c for ok in ("automobile", "motorcycle", "automotive", "car ", "cars", "auto ", "vehicle", "scooter"))

def evaluar_filtro_motor_ue(titulo_en, categoria_cj=""):
    """Exige ancla real de coche/moto en el título para evitar productos genéricos de camping o hogar."""
    titulo_norm = normalizar_texto_sin_tildes(titulo_en)
    palabras_titulo = set(re.findall(r"[a-z0-9]+", titulo_norm))

    if "helmet" in palabras_titulo or "helmets" in palabras_titulo:
        accesorios_casco = {"lock", "net", "bag", "holder", "rack", "strap", "hook", "liner", "pad", "visor"}
        if len(palabras_titulo.intersection(accesorios_casco)) == 0:
            return False, "veto_seguridad"

    if len(palabras_titulo.intersection(PALABRAS_PROHIBIDAS_SIEMPRE)) > 0:
        return False, "veto_seguridad"

    cat_es_motor = es_categoria_oficial_motor(categoria_cj)
    tiene_ancla_vehiculo = len(palabras_titulo.intersection(PALABRAS_ANCLA_VEHICULO)) > 0
    tiene_pieza_motor = len(palabras_titulo.intersection(PALABRAS_PIEZA_MOTOR)) > 0
    tiene_arquetipo = len(extraer_arquetipos_motor(titulo_en)) > 0

    if not cat_es_motor and len(palabras_titulo.intersection(PALABRAS_HOGAR_ROPA)) > 0:
        return False, "hogar_ropa"

    if not (tiene_ancla_vehiculo or tiene_pieza_motor or tiene_arquetipo):
        return False, "sin_ancla_motor"

    return True, "ok"

def extraer_urls_fotos_cj(det_data, prod):
    brutas = []
    if isinstance(det_data, dict):
        img_set = det_data.get("productImageSet")
        if isinstance(img_set, list):
            brutas.extend(img_set)
        elif isinstance(img_set, str) and img_set.strip():
            txt = img_set.strip()
            if txt.startswith("["):
                try:
                    parsed = json.loads(txt)
                    if isinstance(parsed, list):
                        brutas.extend(parsed)
                except Exception:
                    pass
            if not brutas:
                brutas.extend([p.strip() for p in txt.split(",") if p.strip()])

        for campo in ("productImage", "bigImage", "bigImg"):
            val = str(det_data.get(campo) or "").strip()
            if val.startswith("http") and val not in brutas:
                brutas.append(val)

    for campo in ("productImage", "bigImage", "bigImg"):
        val = str(prod.get(campo) or "").strip()
        if val.startswith("http") and val not in brutas:
            brutas.append(val)

    limpias = []
    for f in brutas:
        u = str(f or "").strip()
        if u.startswith("http://"):
            u = "https://" + u[7:]
        if u.startswith("https://") and u not in limpias:
            limpias.append(u)
    return limpias[:10]

def consultar_catalogo_cj_ue(pais, kw="", pagina=1, cat_id=""):
    productos_normalizados = []
    total_registros = 0

    url_v2 = f"https://developers.cjdropshipping.com/api2.0/v1/product/listV2?countryCode={pais}&page={pagina}&size=100"
    if cat_id:
        url_v2 += f"&categoryId={requests.utils.quote(cat_id)}"
    if kw:
        url_v2 += f"&keyWord={requests.utils.quote(kw)}"

    res_v2 = cj_request_seguro("GET", url_v2, reintentos=1)
    if res_v2.get("result"):
        data_v2 = res_v2.get("data") or {}
        try:
            total_registros = int(data_v2.get("totalRecords") or data_v2.get("total") or 0)
        except (ValueError, TypeError):
            total_registros = 0

        bloques = data_v2.get("content") or []
        if isinstance(bloques, list):
            for b in bloques:
                plist = (b or {}).get("productList") or []
                for it in plist:
                    cat_completa = " / ".join(filter(None, [
                        str(it.get("oneCategoryName") or "").strip(),
                        str(it.get("twoCategoryName") or "").strip(),
                        str(it.get("threeCategoryName") or "").strip()
                    ]))
                    productos_normalizados.append({
                        "pid": it.get("id") or it.get("pid"),
                        "productNameEn": it.get("nameEn") or it.get("productNameEn") or "",
                        "categoryName": cat_completa,
                        "sellPrice": it.get("sellPrice") or it.get("nowPrice") or "0",
                        "productImage": it.get("bigImage") or it.get("productImage") or "",
                        "listedNum": it.get("listedNum") or 0
                    })
        if isinstance(data_v2.get("list"), list):
            productos_normalizados.extend(data_v2["list"])

    if not productos_normalizados:
        url_v1 = f"https://developers.cjdropshipping.com/api2.0/v1/product/list?countryCode={pais}&pageNum={pagina}&pageSize=100"
        if cat_id:
            url_v1 += f"&categoryId={requests.utils.quote(cat_id)}"
        if kw:
            url_v1 += f"&keyword={requests.utils.quote(kw)}"
        res_v1 = cj_request_seguro("GET", url_v1, reintentos=1)
        if res_v1.get("result"):
            d1 = res_v1.get("data") or {}
            productos_normalizados.extend(d1.get("list") or [])
            if not total_registros:
                try:
                    total_registros = int(d1.get("total") or len(productos_normalizados))
                except (ValueError, TypeError):
                    total_registros = len(productos_normalizados)

    if not total_registros and productos_normalizados:
        total_registros = len(productos_normalizados)

    return productos_normalizados, total_registros

def calcular_score_oportunidad(cand, prio_set, precios_activos=None):
    score = 0.0
    score += cand["beneficio_neto"] * 4.2

    total_mercado = cand.get("total_mercado", 0)
    patrocinados = cand.get("patrocinados", 0)

    if cand["mediana_comp"] is None or total_mercado == 0:
        score -= 5.0
    else:
        score += min(math.log1p(max(0, total_mercado)) * 2.5, 11.0)
        score += min(max(0, patrocinados) * 2.0, 8.0)
        if cand["ventaja_precio"] >= 0:
            score += 6.0 + min(cand["ventaja_precio"] * 2.8, 12.0)
        else:
            score -= min(abs(cand["ventaja_precio"]) * 2.5, 10.0)

    if cand["envio_real_ue"] <= 5.50:
        score += 5.0
    elif cand["envio_real_ue"] <= 8.00:
        score += 2.5

    score += min(math.log1p(max(0, cand["listed_num"])) * 2.6, 15.0)
    if cand["almacen"] in prio_set:
        score += 4.0

    activos = precios_activos or []
    num_eco = sum(1 for p in activos if p <= 16.95)
    num_norm = sum(1 for p in activos if 16.95 < p <= PRECIO_MAXIMO_IDEAL)
    num_prem = sum(1 for p in activos if p > PRECIO_MAXIMO_IDEAL)

    pvp = cand["precio_venta"]
    if pvp <= 16.95 and num_eco <= min(num_norm, num_prem) + 1:
        score += 7.5
    elif 16.95 < pvp <= PRECIO_MAXIMO_IDEAL and num_norm <= min(num_eco, num_prem) + 1:
        score += 6.0
    elif pvp > PRECIO_MAXIMO_IDEAL and num_prem <= min(num_eco, num_norm):
        score += 4.5

    return round(score, 2)

def ordenar_candidatos_mix_inteligente(candidatos, precios_activos, paises_prioritarios=None):
    prio_set = set(paises_prioritarios or ALMACENES_UE_FUERA_ES)
    for c in candidatos:
        c["score_oportunidad"] = calcular_score_oportunidad(c, prio_set, precios_activos)

    candidatos.sort(key=lambda x: x["score_oportunidad"], reverse=True)
    if candidatos:
        top = candidatos[0]
        print(
            f"🏆 [Top #1 Ideal Seleccionado] ({top['almacen']}) {top['titulo_en'][:45]} | "
            f"Demanda eBay: {top.get('total_mercado', 0)} ({top.get('patrocinados', 0)} ads) | "
            f"PVP: {top['precio_venta']}€ | Beneficio: +{top['beneficio_neto']}€ | Score: {top['score_oportunidad']}"
        )
    return candidatos

def agente_1_cazar_candidatos_motor(
    skus_excluidos,
    titulos_excluidos,
    precios_activos,
    perfiles=None,
    paises_probados=None,
    almacenes_excluidos=None,
    max_candidatos=12
):
    excluidos = set(almacenes_excluidos or [])
    paises_activos = [p for p in ALMACENES_UE_PERMITIDOS if p not in excluidos]

    orden_paises = []
    for p in (paises_probados or []):
        if p in paises_activos and p not in orden_paises:
            orden_paises.append(p)
    for p in ALMACENES_UE_PERMITIDOS:
        if p in paises_activos and p not in orden_paises:
            orden_paises.append(p)

    print(f"🔍 [Agente 1 - Motor UE] Escaneando almacenes: {', '.join(orden_paises)} (meta rápida: {OBJETIVO_CANDIDATOS_IDEALES} ideales)...")
    cat_ids_motor = obtener_categorias_cj_motor()
    random.shuffle(cat_ids_motor)

    keywords_motor_nucleo = [
        "car", "motorcycle", "auto", "scooter",
        "trunk", "seat cover", "phone holder", "sunshade",
        "valve cap", "key cover", "microfiber", "saddlebag",
        "car brush", "car hook", "seat gap", "blind spot",
        "steering wheel", "car mat", "armrest", "wiper",
        "motorcycle gloves", "handlebar", "kickstand", "car trash",
        "car charger", "car led", "car light", "car mirror"
    ]
    random.shuffle(keywords_motor_nucleo)

    candidatos_ideales = []
    candidatos_viables = []
    vistos = set(skus_excluidos)
    titulos_referencia = list(titulos_excluidos)
    stats = {
        "consultas_cj": 0,
        "revisados": 0,
        "sin_motor": 0,
        "veto_seg": 0,
        "duplicados": 0,
        "precio_fuera": 0,
        "calidad_fotos": 0,
        "envio_caro": 0,
        "margen_bajo": 0,
        "caro_vs_ebay": 0
    }
    muestras_vetadas = []

    def radar_listo():
        return (
            len(candidatos_ideales) >= OBJETIVO_CANDIDATOS_IDEALES
            or (len(candidatos_ideales) + len(candidatos_viables)) >= max_candidatos
            or stats["consultas_cj"] >= MAX_CONSULTAS_CJ_POR_RONDA
        )

    def procesar_lote_productos(pais, productos_lista):
        def _listed_val(item):
            try:
                return int(item.get("listedNum") or 0)
            except (ValueError, TypeError):
                return 0

        productos_ordenados = sorted(productos_lista, key=_listed_val, reverse=True)

        for prod in productos_ordenados:
            if radar_listo():
                break
            if sum(1 for c in candidatos_ideales if c["almacen"] == pais) >= 4:
                break

            pid = str(prod.get("pid") or "").strip()
            titulo_en = str(prod.get("productNameEn") or "").strip()
            cat_cj = str(prod.get("categoryName") or "").strip()
            if not pid or not titulo_en or pid in vistos:
                continue

            vistos.add(pid)
            stats["revisados"] += 1

            ok_motor, motivo_filtro = evaluar_filtro_motor_ue(titulo_en, cat_cj)
            if not ok_motor:
                if motivo_filtro == "sin_ancla_motor":
                    stats["sin_motor"] += 1
                else:
                    stats["veto_seg"] += 1
                    if len(muestras_vetadas) < 5:
                        muestras_vetadas.append(f"{titulo_en[:45]} ({motivo_filtro})")
                continue

            if es_producto_repetido(titulo_en, titulos_referencia):
                stats["duplicados"] += 1
                continue

            coste_base = parsear_precio_cj(prod.get("sellPrice", "0"), tomar_maximo=False)
            if not (0.25 <= coste_base <= 31.00):
                stats["precio_fuera"] += 1
                continue

            listed_num = _listed_val(prod)

            det_data, vid, coste_variante_max = obtener_detalle_variante_cj(pid)
            if not det_data or not vid:
                stats["calidad_fotos"] += 1
                continue

            if not cat_cj:
                cat_cj = str(det_data.get("categoryName") or "").strip()

            coste_prod_real = max(coste_base, coste_variante_max)
            if coste_prod_real > 31.00:
                stats["precio_fuera"] += 1
                continue

            fotos_limpias = extraer_urls_fotos_cj(det_data, prod)
            if len(fotos_limpias) < 1:
                stats["calidad_fotos"] += 1
                continue

            envio_es, _ = consultar_envio_real_cj(vid, pais, "ES")
            if envio_es is not None and envio_es > ENVIO_MAXIMO_UE:
                stats["envio_caro"] += 1
                continue

            envio_prev = envio_es if envio_es is not None else ENVIO_RESPALDO_CONSERVADOR
            eco_base = calcular_economia_blindada(coste_prod_real, envio_prev, None)
            suelo_min_aceptado = 1.15 if coste_prod_real <= 2.20 else 1.70
            if eco_base["precio_minimo"] > PRECIO_MAXIMO_FLEXIBLE or eco_base["beneficio_neto"] < suelo_min_aceptado:
                stats["margen_bajo"] += 1
                continue

            query_es_radar = construir_query_ebay_es(titulo_en)
            comp = espiar_competencia_ebay_es(query_es_radar)
            mediana_comp = comp["mediana"] if comp else None
            total_mercado = comp["total_mercado"] if comp else 0
            patrocinados = comp["patrocinados"] if comp else 0
            titulos_rivales = comp["titulos_top"] if comp else []

            if mediana_comp and eco_base["precio_minimo"] > mediana_comp + 2.50:
                stats["caro_vs_ebay"] += 1
                continue

            envio_fr, _ = consultar_envio_real_cj(vid, pais, "FR")
            tarifas_validas = [t for t in (envio_es, envio_fr) if t is not None]
            envio_real_ue = max(tarifas_validas) if tarifas_validas else ENVIO_RESPALDO_CONSERVADOR
            if envio_real_ue > ENVIO_MAXIMO_UE:
                stats["envio_caro"] += 1
                continue

            eco = calcular_economia_blindada(coste_prod_real, envio_real_ue, mediana_comp)
            if eco["precio_minimo"] > PRECIO_MAXIMO_FLEXIBLE or eco["beneficio_neto"] < suelo_min_aceptado:
                stats["margen_bajo"] += 1
                continue

            ventaja_precio = round((mediana_comp - eco["precio_venta"]), 2) if mediana_comp else 0.0
            etiqueta_gama = "Mini-Accesorio" if eco["precio_venta"] <= 16.95 else ("Normal" if eco["precio_venta"] <= PRECIO_MAXIMO_IDEAL else "Premium <=49€")

            es_ideal = (mediana_comp is not None and total_mercado >= 2 and eco["precio_venta"] <= mediana_comp + 1.00)
            destino_lista = candidatos_ideales if es_ideal else candidatos_viables
            marca_nivel = "Ideal" if es_ideal else "Viable"

            print(
                f"✅ [Candidato {marca_nivel} {etiqueta_gama} #{len(destino_lista)+1}] ({pais}) {titulo_en[:40]} | "
                f"Demanda eBay: {total_mercado} ({patrocinados} ads) | PVP: {eco['precio_venta']}€ (+{eco['beneficio_neto']}€)"
            )
            titulos_referencia.append(titulo_en)
            destino_lista.append({
                "sku": pid,
                "vid": vid,
                "almacen": pais,
                "listed_num": listed_num,
                "titulo_en": titulo_en,
                "descripcion_en": det_data.get("description") or titulo_en,
                "fotos": fotos_limpias,
                "coste_cj": eco["coste_cj"],
                "envio_real_ue": eco["envio_real_ue"],
                "envio_asegurado": eco["envio_asegurado"],
                "coste_total_cj": eco["coste_total_cj"],
                "precio_venta": eco["precio_venta"],
                "comision_ebay": eco["comision_ebay"],
                "coste_promo": eco["coste_promo"],
                "beneficio_neto": eco["beneficio_neto"],
                "beneficio_siguientes": eco["beneficio_siguientes"],
                "oferta_minima": eco["oferta_minima"],
                "oferta_autoaceptar": eco["oferta_autoaceptar"],
                "mediana_comp": mediana_comp,
                "total_mercado": total_mercado,
                "patrocinados": patrocinados,
                "ventaja_precio": ventaja_precio,
                "titulos_rivales": titulos_rivales,
                "gama": etiqueta_gama
            })

    # Comprobar qué almacenes tienen inventario real en CJ
    almacenes_con_stock = []
    lotes_iniciales = {}
    for pais in orden_paises:
        stats["consultas_cj"] += 1
        lote_p1, total_p1 = consultar_catalogo_cj_ue(pais, kw="", pagina=1)
        if not lote_p1:
            print(f"⚪ CJ Almacén {pais}: 0 productos en stock (omitido al instante).")
            continue
        almacenes_con_stock.append(pais)
        lotes_iniciales[pais] = (lote_p1, total_p1)
        print(f"🟢 CJ Almacén {pais}: activo con {total_p1} productos disponibles.")

    # Fase 1 (PRIORITARIA): Categorías oficiales de Automoción y Moto en almacenes activos
    for pais in almacenes_con_stock:
        if radar_listo():
            break
        for cid_cj in cat_ids_motor[:6]:
            if radar_listo():
                break
            for pag_cat in (1, 2):
                if radar_listo():
                    break
                stats["consultas_cj"] += 1
                lote_cat, _ = consultar_catalogo_cj_ue(pais, kw="", pagina=pag_cat, cat_id=cid_cj)
                if not lote_cat:
                    break
                procesar_lote_productos(pais, lote_cat)
                if len(lote_cat) < 100:
                    break

    # Fase 2: Búsqueda directa por términos núcleo de coche y moto
    for pais in almacenes_con_stock:
        if radar_listo():
            break
        for kw in keywords_motor_nucleo[:12]:
            if radar_listo():
                break
            stats["consultas_cj"] += 1
            lote_kw, _ = consultar_catalogo_cj_ue(pais, kw=kw, pagina=1)
            if lote_kw:
                procesar_lote_productos(pais, lote_kw)

    # Fase 3: Barrido rápido de inventario general del almacén (p.1 a p.3)
    for pais in almacenes_con_stock:
        if radar_listo():
            break
        for pag in range(1, 4):
            if radar_listo():
                break
            if pag == 1 and pais in lotes_iniciales:
                lote_pg, total_pg = lotes_iniciales[pais]
            else:
                stats["consultas_cj"] += 1
                lote_pg, total_pg = consultar_catalogo_cj_ue(pais, kw="", pagina=pag)
            if not lote_pg:
                break
            print(f"📦 CJ Almacén {pais} (inventario p.{pag}): {len(lote_pg)}/{total_pg} productos.")
            procesar_lote_productos(pais, lote_pg)
            if len(lote_pg) < 100:
                break

    if muestras_vetadas:
        print(f"🧪 [Muestra descartada seguridad/hogar]: {' | '.join(muestras_vetadas)}")

    resumen_stats = (
        f"Consultas UE: {stats['consultas_cj']} | Revisados: {stats['revisados']} | "
        f"SinMotor: {stats['sin_motor']} | VetoSeg/Hogar: {stats['veto_seg']} | "
        f"Repetidos: {stats['duplicados']} | EnvíoCaro: {stats['envio_caro']} | "
        f"Precio/Fotos: {stats['precio_fuera'] + stats['calidad_fotos']} | "
        f"Margen/Rival: {stats['margen_bajo'] + stats['caro_vs_ebay']}"
    )
    print(f"📊 [Resumen Radar CJ] {resumen_stats}")

    ideales_ordenados = ordenar_candidatos_mix_inteligente(candidatos_ideales, precios_activos, paises_prioritarios=paises_probados or ALMACENES_UE_PERMITIDOS)
    viables_ordenados = ordenar_candidatos_mix_inteligente(candidatos_viables, precios_activos, paises_prioritarios=paises_probados or ALMACENES_UE_PERMITIDOS) if candidatos_viables else []
    combinados = (ideales_ordenados + viables_ordenados)[:max_candidatos]
    return combinados, resumen_stats

# ==============================================================================
# AGENTE 2 (DISEÑO): 10 Imágenes + Vídeo Vertical .MP4 enviado a Telegram
# ==============================================================================
def cargar_fuente_legible(tamano):
    try:
        return ImageFont.load_default(size=tamano)
    except TypeError:
        return ImageFont.load_default()

def agente_2_diseno_multimedia(producto, titulo_es=""):
    print("🎨 [Agente 2 - Diseño] Creando 10 anuncios Motor + Vídeo Vertical MP4 + Lote CSV para Canva...")
    pais_cod = producto.get("almacen", "PL")
    nombre_pais = INFO_ALMACENES_UE.get(pais_cod, INFO_ALMACENES_UE["PL"])["nombre"]

    disenos = llamar_groq(
        "Eres un director creativo de accesorios de automoción y moto en Europa.",
        f"Producto motor: {producto['titulo_en']}. Precio: {producto['precio_venta']}€. Genera un JSON con una lista 'variantes' de exactamente 10 versiones de anuncio. Cada ítem debe tener: 'id' (1 a 10), 'gancho' (máx 3 palabras cortas en español, ej: TOP MOTOR UE), 'angulo' (frase persuasiva para conductores/moteros) y 'color_hex' (color oscuro elegante ej: #0F172A, #1E293B, #991B1B, #1D4ED8)."
    )

    os.makedirs("anuncios_generados", exist_ok=True)
    lista_variantes = disenos.get("variantes") or [
        {"id": i + 1, "gancho": "EQUIPAMIENTO MOTOR", "angulo": f"Envío rápido desde {nombre_pais}", "color_hex": "#0F172A"}
        for i in range(10)
    ]
    lista_variantes = lista_variantes[:10]

    with open("anuncios_generados/canva_lote_10_versiones.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["ID", "Gancho_Principal", "Frase_Persuasiva", "Precio", "Imagen_URL"])
        for idx, v in enumerate(lista_variantes):
            foto_url = producto["fotos"][idx % len(producto["fotos"])]
            writer.writerow([v.get("id", idx+1), v.get("gancho", ""), v.get("angulo", ""), f"{producto['precio_venta']}€", foto_url])

    fuente_top = cargar_fuente_legible(28)
    fuente_bot = cargar_fuente_legible(26)
    frames_video = []
    ruta_mp4 = "anuncios_generados/reel_euromotor_viral.mp4"

    try:
        for idx, v in enumerate(lista_variantes):
            foto_url = producto["fotos"][idx % len(producto["fotos"])]
            img_bytes = requests.get(foto_url, timeout=12).content
            img_base = Image.open(BytesIO(img_bytes)).convert("RGBA").resize((1080, 1080))

            lienzo = img_base.copy()
            draw = ImageDraw.Draw(lienzo)
            color_fondo = v.get("color_hex", "#0F172A")
            draw.rectangle([(0, 0), (1080, 130)], fill=color_fondo)
            texto_cabecera = f"{v.get('gancho', 'TOP MOTOR').upper()[:26]} | {producto['precio_venta']} EUR"
            draw.text((32, 48), texto_cabecera, fill="#FFFFFF", font=fuente_top)
            draw.rectangle([(0, 960), (1080, 1080)], fill="#111827")
            draw.text((32, 1004), f"ENVIO UE DESDE {nombre_pais.upper()} (3-7 DIAS)", fill="#10B981", font=fuente_bot)

            ruta_jpg = f"anuncios_generados/anuncio_v{v.get('id', idx+1)}.jpg"
            lienzo_rgb = lienzo.convert("RGB")
            lienzo_rgb.save(ruta_jpg, quality=92)

            if idx < 5:
                frame_vert = Image.new("RGB", (1088, 1920), color_fondo)
                frame_vert.paste(lienzo_rgb, (4, 420))
                arr_frame = np.array(frame_vert)
                for _ in range(30):
                    frames_video.append(arr_frame)

        if frames_video:
            imageio.mimsave(ruta_mp4, frames_video, fps=15)
            print("🎬 [Agente 2] Vídeo vertical MP4 generado y enviando a Telegram...")
            enviar_video_telegram(
                ruta_mp4,
                caption=f"🎬 Reel listo para TikTok / Shorts / Reels:\n{titulo_es or producto['titulo_en']} ({producto['precio_venta']}€)"
            )
    except Exception as e:
        print(f"Aviso en renderizado multimedia: {e}")

    return lista_variantes

# ==============================================================================
# AGENTE 3 (TIENDA MOTOR UE): Validación Pre-Vuelo + Cirujano IA Groq + HTML Pro
# ==============================================================================
def obtener_categorias_hoja_ebay_es(query_es, titulo_es=""):
    print("📂 [Agente 3] Buscando subcategorías hoja válidas en eBay España (Tree 186)...")
    categorias_validas = []
    vistos = set()

    token_tax = obtener_token_publico_ebay()
    consultas = [query_es, titulo_es[:45], "accesorios interior coche", "accesorios moto", "tuning exterior coche"]

    if token_tax:
        headers_tax = {
            "Authorization": f"Bearer {token_tax}",
            "Accept": "application/json",
            "Accept-Language": "es-ES"
        }
        for q in consultas:
            q_clean = str(q).strip()
            if not q_clean:
                continue
            try:
                url_tax = f"https://api.ebay.com/commerce/taxonomy/v1/category_tree/186/get_category_suggestions?q={requests.utils.quote(q_clean)}"
                r = requests.get(url_tax, headers=headers_tax, timeout=12)
                if r.status_code == 200:
                    data = r.json()
                    for sug in data.get("categorySuggestions", [])[:4]:
                        cat = sug.get("category", {})
                        cid = str(cat.get("categoryId", "")).strip()
                        cname = cat.get("categoryName", "")
                        if cid and cid not in vistos:
                            vistos.add(cid)
                            categorias_validas.append((cid, cname))
                if len(categorias_validas) >= 5:
                    break
            except Exception as e:
                print(f"⚠️ Aviso Taxonomy API: {e}")

    respaldo_seguro = [
        ("63693", "Otros accesorios interior coche"),
        ("179697", "Otros accesorios para moto"),
        ("33742", "Organizadores para coche"),
        ("33696", "Fundas exteriores para coche"),
        ("179695", "Fundas para moto")
    ]
    for cid, cname in respaldo_seguro:
        if cid not in vistos:
            categorias_validas.append((cid, cname))

    resumen = ", ".join([f"{cid} ({cname})" for cid, cname in categorias_validas[:3]])
    print(f"✅ [Agente 3] Subcategorías hoja listas en eBay ES: {resumen}")
    return categorias_validas

def obtener_politicas_vendedor_ebay(ship_profiles_probados=None):
    xml = """<?xml version="1.0" encoding="utf-8"?>
    <GetUserPreferencesRequest xmlns="urn:ebay:apis:eBLBaseComponents">
      <ShowSellerProfilePreferences>true</ShowSellerProfilePreferences>
    </GetUserPreferencesRequest>"""
    res_xml = ebay_xml_call("GetUserPreferences", xml)
    perfiles = {
        "opted_in": False,
        "shipping": None,
        "shipping_es": None,
        "shipping_ue": None,
        "all_shipping": [],
        "return": None,
        "payment": None
    }

    try:
        root = ET.fromstring(res_xml)
        ns = {"eb": "urn:ebay:apis:eBLBaseComponents"}
        opted = root.find(".//eb:SellerProfilePreferences/eb:SellerProfileOptedIn", ns)
        if opted is not None and opted.text == "true":
            perfiles["opted_in"] = True

        for prof in root.findall(".//eb:SupportedSellerProfile", ns):
            ptype = prof.find("eb:ProfileType", ns)
            pid = prof.find("eb:ProfileID", ns)
            pname_el = prof.find("eb:ProfileName", ns)
            summary_el = prof.find("eb:ShortSummary", ns)
            if ptype is None or pid is None:
                continue

            pid_txt = pid.text.strip()
            pname_txt = pname_el.text.strip() if (pname_el is not None and pname_el.text) else ""
            sum_txt = summary_el.text.strip() if (summary_el is not None and summary_el.text) else ""
            desc_lower = f"{pname_txt} {sum_txt}".lower()

            if ptype.text == "SHIPPING":
                perfiles["all_shipping"].append((pid_txt, pname_txt, sum_txt))
                if not perfiles["shipping"]:
                    perfiles["shipping"] = pid_txt
                if any(k in desc_lower for k in ("extranjero", "abroad", "outside", "internacional", "europa", "ue")):
                    perfiles["shipping_ue"] = pid_txt
                elif any(k in desc_lower for k in ("españa", "espana", "nacional", "correos", "seur", "gls", "domestico")):
                    perfiles["shipping_es"] = pid_txt
            elif ptype.text == "RETURN_POLICY" and not perfiles["return"]:
                perfiles["return"] = pid_txt
            elif ptype.text == "PAYMENT" and not perfiles["payment"]:
                perfiles["payment"] = pid_txt

        if ship_profiles_probados:
            perfiles["shipping_ue"] = ship_profiles_probados[0]
            perfiles["shipping"] = ship_profiles_probados[0]
        if not perfiles["shipping_ue"]:
            perfiles["shipping_ue"] = perfiles["shipping"]
        if not perfiles["shipping_es"]:
            for pid_txt, _, _ in perfiles["all_shipping"]:
                if pid_txt != perfiles["shipping_ue"]:
                    perfiles["shipping_es"] = pid_txt
                    break
        if not perfiles["shipping_es"]:
            perfiles["shipping_es"] = perfiles["shipping"]

        if perfiles["opted_in"]:
            resumen_env = ", ".join([f"{p[0]} ({p[1]})" for p in perfiles["all_shipping"]]) or str(perfiles["shipping"])
            print(f"📋 [Agente 3] Políticas comerciales de eBay: Envío=[{resumen_env}] | Devolución={perfiles['return']} | Pago={perfiles['payment']}")
    except Exception as e:
        print(f"Aviso leyendo políticas del vendedor: {e}")

    return perfiles

def limpiar_texto_politica_ebay(texto):
    t = str(texto or "")
    t = re.sub(r"https?://\S+|www\.\S+|\S+@\S+", "", t)
    palabras_vetadas_texto = [
        "gratis", "free", "regalo", "gift", "oferta", "descuento", "barato", "100%",
        "garantia", "garantía", "garantizado", "warranty", "reembolso", "original",
        "oem", "genuine", "homologado", "homologada", "certificado", "certificada",
        "militar", "tactico", "táctico", "policia", "policía",
        "laser", "láser", "radar", "inhibidor", "airbag",
        "navaja", "cuchillo", "medico", "médico", "terapeutico", "terapéutico",
        "dropshipping", "ebay", "amazon", "aliexpress", "paypal", "whatsapp",
        "iphone", "samsung", "apple", "xiaomi", "magsafe", "bmw", "audi", "mercedes", "benz",
        "volkswagen", "vw", "ford", "toyota", "honda", "yamaha", "kawasaki", "ducati",
        "suzuki", "ktm", "vespa", "piaggio", "peugeot", "renault", "cupra", "citroen",
        "opel", "nissan", "hyundai", "kia", "porsche", "ferrari", "lamborghini", "tesla",
        "bosch", "brembo", "akrapovic", "michelin", "pirelli"
    ]
    for pv in palabras_vetadas_texto:
        t = re.sub(rf"\b{re.escape(pv)}\b", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\b(?:para|con|de|en)\s+(?:y|e|o|u)\b", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\b(?:y|e|o|u)\s+(?:para|con|de|en)\b", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\b(?:con|de|en|para)\s+(?=[.,;:]|$)", "", t, flags=re.IGNORECASE)
    t = re.sub(r"[ \t]+", " ", t).strip()
    return t

def construir_html_descripcion_pro(titulo, subtitulo, intro, beneficios, ficha, contenido_paquete, nombre_pais, modo_ultra_limpio=False):
    t_esc = html.escape(titulo)
    sub_esc = html.escape(subtitulo)
    intro_esc = html.escape(intro)
    pais_esc = html.escape(nombre_pais)
    paquete_esc = html.escape(contenido_paquete)

    if modo_ultra_limpio:
        items_li = "".join([f"<li>{html.escape(str(b).strip())}</li>" for b in beneficios[:5] if str(b).strip()])
        ficha_li = "".join([f"<li><strong>{html.escape(str(k))}:</strong> {html.escape(str(v))}</li>" for k, v in ficha.items() if k and v])
        return f"""<div>
  <h2>{t_esc}</h2>
  <p><strong>{sub_esc}</strong></p>
  <p>{intro_esc}</p>
  <h3>Caracter&iacute;sticas principales</h3>
  <ul>{items_li}</ul>
  <h3>Especificaciones</h3>
  <ul>
    {ficha_li}
    <li><strong>Contenido del paquete:</strong> {paquete_esc}</li>
  </ul>
  <p><strong>Env&iacute;o europeo:</strong> Despacho desde {pais_esc} con seguimiento en 3 a 7 d&iacute;as laborables y devoluci&oacute;n en 30 d&iacute;as.</p>
</div>"""

    items_beneficios = ""
    for b in beneficios[:6]:
        b_clean = html.escape(str(b).strip())
        if b_clean:
            items_beneficios += (
                f'<li style="margin-bottom:8px;line-height:1.5;color:#1E293B;">'
                f'<strong style="color:#0F172A;">&#10004;</strong> {b_clean}</li>'
            )

    filas_ficha = ""
    for k, v in ficha.items():
        k_esc = html.escape(str(k).strip())
        v_esc = html.escape(str(v).strip())
        if k_esc and v_esc:
            filas_ficha += (
                f'<tr>'
                f'<td style="padding:8px 12px;border-bottom:1px solid #E2E8F0;font-weight:bold;color:#0F172A;width:36%;background-color:#F8FAFC;">{k_esc}</td>'
                f'<td style="padding:8px 12px;border-bottom:1px solid #E2E8F0;color:#334155;">{v_esc}</td>'
                f'</tr>'
            )

    return f"""<div style="font-family:Arial,Helvetica,sans-serif;max-width:820px;margin:0 auto;color:#1E293B;background-color:#FFFFFF;border:1px solid #CBD5E1;border-radius:8px;overflow:hidden;">
  <div style="background-color:#0F172A;padding:22px 24px;color:#FFFFFF;">
    <div style="font-size:12px;letter-spacing:1.2px;text-transform:uppercase;color:#38BDF8;font-weight:bold;margin-bottom:6px;">EuroMotor Hub &bull; Equipamiento y Accesorios de Veh&iacute;culo</div>
    <h2 style="margin:0 0 8px 0;font-size:21px;line-height:1.3;color:#FFFFFF;">{t_esc}</h2>
    <p style="margin:0;font-size:14px;color:#CBD5E1;">{sub_esc}</p>
  </div>

  <div style="padding:22px 24px;">
    <h3 style="margin:0 0 10px 0;font-size:16px;color:#0F172A;border-bottom:2px solid #0F172A;padding-bottom:6px;">Descripci&oacute;n del Accesorio</h3>
    <p style="margin:0 0 18px 0;font-size:14px;line-height:1.65;color:#334155;">{intro_esc}</p>

    <h3 style="margin:0 0 10px 0;font-size:16px;color:#0F172A;border-bottom:2px solid #0F172A;padding-bottom:6px;">Ventajas y Caracter&iacute;sticas Principales</h3>
    <ul style="margin:0 0 20px 0;padding-left:18px;list-style-type:none;font-size:14px;">
      {items_beneficios}
    </ul>

    <h3 style="margin:0 0 10px 0;font-size:16px;color:#0F172A;border-bottom:2px solid #0F172A;padding-bottom:6px;">Ficha T&eacute;cnica</h3>
    <table style="width:100%;border-collapse:collapse;margin-bottom:20px;font-size:13px;border:1px solid #E2E8F0;">
      {filas_ficha}
      <tr>
        <td style="padding:8px 12px;font-weight:bold;color:#0F172A;width:36%;background-color:#F8FAFC;">Contenido del paquete</td>
        <td style="padding:8px 12px;color:#334155;">{paquete_esc}</td>
      </tr>
    </table>

    <div style="background-color:#F1F5F9;border-left:4px solid #0284C7;padding:14px 16px;border-radius:4px;font-size:13px;line-height:1.55;color:#334155;">
      <strong style="color:#0F172A;">Env&iacute;o desde la Uni&oacute;n Europea y Atenci&oacute;n al Comprador:</strong><br/>
      Despacho r&aacute;pido desde nuestro centro log&iacute;stico en {pais_esc} con c&oacute;digo de seguimiento activo en cada pedido. Entrega estimada en 3 a 7 d&iacute;as laborables y devoluci&oacute;n sencilla dentro de los 30 d&iacute;as posteriores a la recepci&oacute;n.
    </div>
  </div>
</div>"""

def normalizar_seo_listing(seo_raw, producto, texto_limpio, modo_ultra_limpio=False):
    if not isinstance(seo_raw, dict):
        seo_raw = {}

    pais_cod = producto.get("almacen", "PL")
    nombre_pais = INFO_ALMACENES_UE.get(pais_cod, INFO_ALMACENES_UE["PL"])["nombre"]

    titulo = (
        seo_raw.get("titulo")
        or seo_raw.get("title")
        or seo_raw.get("Title")
        or "Accesorio Practico Universal para Coche y Moto Negro"
    ).strip()

    titulo = limpiar_texto_politica_ebay(titulo)
    titulo = re.sub(r"[^a-zA-Z0-9áéíóúñÁÉÍÓÚÑ\s\-/()]", " ", titulo)
    titulo = re.sub(r"\s+", " ", titulo).strip()
    titulo = re.sub(r"(?:\s+(?:y|e|o|u|de|del|para|con|sin|por|en|a|al|el|la|los|las|un|una))+$", "", titulo, flags=re.IGNORECASE).strip()

    if len(titulo) < 15:
        titulo = "Accesorio Practico Universal para Interior de Coche Negro"
    if len(titulo) > 78:
        titulo = titulo[:78].rsplit(" ", 1)[0]
        titulo = re.sub(r"(?:\s+(?:y|e|o|u|de|del|para|con|sin|por|en|a|al|el|la|los|las|un|una))+$", "", titulo, flags=re.IGNORECASE).strip()

    subtitulo = limpiar_texto_politica_ebay(
        seo_raw.get("subtitulo_gancho")
        or "Diseno funcional, ajuste universal y materiales de alta resistencia para uso diario."
    )
    intro = limpiar_texto_politica_ebay(
        seo_raw.get("introduccion_persuasiva")
        or f"Accesorio disenado para mejorar el orden, la comodidad y la proteccion en tus trayectos diarios en coche o moto. {texto_limpio[:240]}"
    )

    beneficios_raw = seo_raw.get("beneficios_clave") or [
        "Ajuste universal pensado para adaptarse con facilidad a la mayoria de vehiculos.",
        "Fabricado con materiales resistentes al desgaste diario y facil de limpiar.",
        "Instalacion rapida en pocos segundos sin necesidad de herramientas.",
        "Acabado discreto y funcional que mantiene el espacio ordenado y protegido.",
        "Ideal para desplazamientos urbanos, viajes largos y uso cotidiano."
    ]
    beneficios = [limpiar_texto_politica_ebay(b) for b in beneficios_raw if limpiar_texto_politica_ebay(b)]

    contenido_paquete = limpiar_texto_politica_ebay(
        seo_raw.get("contenido_paquete") or f"1x {titulo}"
    )

    query_cat = (
        seo_raw.get("query_categoria")
        or seo_raw.get("category_query")
        or construir_query_ebay_es(producto.get("titulo_en", ""))
    )

    specifics = seo_raw.get("specifics")
    if not isinstance(specifics, dict) or not specifics:
        specifics = {
            "Marca": "Sin marca",
            "Tipo": "Accesorio universal",
            "Color": "Negro",
            "Material": "Alta resistencia"
        }

    specifics_limpios = {}
    for k, v in specifics.items():
        k_clean = limpiar_xml(k)
        v_clean = limpiar_texto_politica_ebay(v)
        if k_clean and v_clean:
            specifics_limpios[k_clean] = v_clean[:50]

    defaults_seguros = {
        "Marca": "Sin marca",
        "Modelo": "Universal",
        "Marca compatible": "Universal",
        "Tipo": "Accesorio para vehiculo",
        "Color": "Negro",
        "Material": "Polimero resistente"
    }
    for k_def, v_def in defaults_seguros.items():
        if k_def not in specifics_limpios or not specifics_limpios[k_def]:
            specifics_limpios[k_def] = v_def

    ficha_tabla = {
        "Aplicacion": limpiar_texto_politica_ebay(seo_raw.get("uso_recomendado") or "Coche, SUV, furgoneta o motocicleta"),
        "Compatibilidad": specifics_limpios.get("Modelo", "Universal"),
        "Material principal": specifics_limpios.get("Material", "Polimero resistente"),
        "Color": specifics_limpios.get("Color", "Negro"),
        "Instalacion": limpiar_texto_politica_ebay(seo_raw.get("instalacion") or "Colocacion directa sin herramientas")
    }

    usar_html_simple = bool(seo_raw.get("simplificar_html", False)) or modo_ultra_limpio
    descripcion_html = construir_html_descripcion_pro(
        titulo=titulo,
        subtitulo=subtitulo,
        intro=intro,
        beneficios=beneficios,
        ficha=ficha_tabla,
        contenido_paquete=contenido_paquete,
        nombre_pais=nombre_pais,
        modo_ultra_limpio=usar_html_simple
    )

    dispatch_ia = seo_raw.get("dispatch_time")
    try:
        dispatch_override = int(dispatch_ia) if dispatch_ia in (1, 2, 3, "1", "2", "3") else None
    except (ValueError, TypeError):
        dispatch_override = None

    return {
        "es_accesorio_motor": bool(seo_raw.get("es_accesorio_motor", True)),
        "query_categoria": str(query_cat),
        "titulo": titulo,
        "subtitulo_gancho": subtitulo,
        "introduccion_persuasiva": intro,
        "beneficios_clave": beneficios,
        "uso_recomendado": ficha_tabla["Aplicacion"],
        "instalacion": ficha_tabla["Instalacion"],
        "contenido_paquete": contenido_paquete,
        "descripcion_html": descripcion_html,
        "specifics": specifics_limpios,
        "simplificar_html": usar_html_simple,
        "omitir_ean_mpn": bool(seo_raw.get("omitir_ean_mpn", True)),
        "dispatch_override": dispatch_override
    }

def reparar_anuncio_con_groq_ia(producto, seo_actual, error_ebay, cat_fallida="", ronda=1):
    print(f"🩺 [Cirujano IA Groq — Ronda {ronda}/{MAX_RONDAS_REPARACION_IA}] Diagnosticando fallo eBay para salvar producto ideal...")
    especs_json = json.dumps(seo_actual.get("specifics", {}), ensure_ascii=False)
    forzar_html_limpio = ronda >= 2 or es_error_politica_texto(error_ebay)

    res_ia = llamar_groq(
        "Eres el Ingeniero Jefe de Integración API de eBay España (Trading API XML, Site 186). Tu misión es analizar el error exacto devuelto por eBay y devolver un JSON reparado que supere el filtro y las validaciones de eBay ES al 100%.",
        f"""eBay España ha devuelto este error al intentar publicar nuestro producto estrella:
ERROR EXACTO DE EBAY:
"{error_ebay}"

Categoría usada: {cat_fallida}
Título actual: {seo_actual.get('titulo')}
Atributos (ItemSpecifics) actuales: {especs_json}
Producto real del proveedor: {producto.get('titulo_en')}
Ronda de reparación: {ronda} de {MAX_RONDAS_REPARACION_IA}

DIAGNOSTICA Y REPARA SEGÚN EL ERROR:
1. Si eBay pide un atributo obligatorio en ItemSpecifics (ej. 'Ubicación en el vehículo', 'Tipo', 'Material', 'Color', 'Marca compatible', 'País/Región de fabricación', etc.), AÑÁDELO en "specifics" con un valor válido en español (ej. 'Interior', 'Universal', 'No aplicable', 'Sin marca', 'Negro', 'Plástico ABS').
2. Si eBay rechaza el valor de algún atributo actual, CORRÍGELO por un valor neutro estándar.
3. Si eBay dice que la categoría no es válida, no es hoja o cobra tarifa, propón una nueva "query_categoria" de 2 palabras en español distinta a "{seo_actual.get('query_categoria')}".
4. Si eBay marca Error 240, palabras prohibidas o infracción de políticas, reescribe el título y los textos usando SOLO vocabulario cotidiano, descriptivo y neutro en español (sin marcas, sin términos promocionales ni enlaces) y pon "simplificar_html": true.
5. Si el error menciona tiempo de manipulación (DispatchTimeMax), sugiere "dispatch_time": 3 (o 2).

Devuelve ÚNICAMENTE este JSON válido:
{{
  "es_accesorio_motor": true,
  "query_categoria": "2 palabras en español para categoria eBay",
  "titulo": "Título limpio y natural en español de 46 a 68 caracteres",
  "subtitulo_gancho": "Subtitulo descriptivo y neutro de 1 frase",
  "introduccion_persuasiva": "Parrafo claro y persuasivo de 3 lineas sobre su utilidad en el coche o moto.",
  "beneficios_clave": [
    "Beneficio 1 claro y neutro",
    "Beneficio 2 sobre material resistente",
    "Beneficio 3 sobre colocacion sencilla",
    "Beneficio 4 sobre organizacion o proteccion",
    "Beneficio 5 sobre limpieza y durabilidad"
  ],
  "uso_recomendado": "Interior o exterior de vehiculo",
  "instalacion": "Colocacion rapida sin herramientas",
  "contenido_paquete": "1 unidad completa",
  "simplificar_html": {str(forzar_html_limpio).lower()},
  "omitir_ean_mpn": true,
  "dispatch_time": null,
  "specifics": {{
    "Marca": "Sin marca",
    "Tipo": "Accesorio universal",
    "Color": "Negro",
    "Material": "Polimero resistente",
    "Modelo": "Universal",
    "Marca compatible": "Universal",
    "Ubicación en el vehículo": "Interior"
  }}
}}""",
        temperatura=0.18
    )

    seo_reparado = normalizar_seo_listing(
        res_ia,
        producto,
        "Accesorio universal resistente para uso diario en vehiculo.",
        modo_ultra_limpio=forzar_html_limpio
    )
    print(f"🧠 [Cirujano IA Groq] Ficha reparada -> Título: '{seo_reparado['titulo']}' | Specifics: {len(seo_reparado['specifics'])} campos | HTML simple: {seo_reparado['simplificar_html']}")
    return seo_reparado

def construir_xml_publicacion(
    producto,
    seo,
    cat_id,
    specifics_xml,
    fotos_xml,
    perfiles_vendedor,
    incluir_mejor_oferta=True,
    root_tag="AddFixedPriceItemRequest",
    shipping_override_id=None,
    dispatch_override=None
):
    titulo_xml = limpiar_xml(seo["titulo"])
    pais_cod = producto.get("almacen", "PL")
    if pais_cod not in INFO_ALMACENES_UE:
        pais_cod = "PL"
    info_alm = INFO_ALMACENES_UE[pais_cod]
    dispatch_final = dispatch_override or seo.get("dispatch_override") or info_alm["dispatch"]

    bloque_cp = f"<PostalCode>{info_alm['cp']}</PostalCode>" if info_alm.get("cp") else ""

    bloque_politicas = ""
    if perfiles_vendedor and perfiles_vendedor.get("opted_in"):
        partes_perfil = []
        ship_id = shipping_override_id or (
            perfiles_vendedor.get("shipping_es") if pais_cod == "ES" else perfiles_vendedor.get("shipping_ue")
        ) or perfiles_vendedor.get("shipping")
        if ship_id:
            partes_perfil.append(f"<SellerShippingProfile><ShippingProfileID>{ship_id}</ShippingProfileID></SellerShippingProfile>")
        if perfiles_vendedor.get("return"):
            partes_perfil.append(f"<SellerReturnProfile><ReturnProfileID>{perfiles_vendedor['return']}</ReturnProfileID></SellerReturnProfile>")
        if perfiles_vendedor.get("payment"):
            partes_perfil.append(f"<SellerPaymentProfile><PaymentProfileID>{perfiles_vendedor['payment']}</PaymentProfileID></SellerPaymentProfile>")
        if partes_perfil:
            bloque_politicas = f"<SellerProfiles>{''.join(partes_perfil)}</SellerProfiles>"

    bloque_mejor_oferta = ""
    if incluir_mejor_oferta and producto["precio_venta"] >= 11.95 and producto["oferta_autoaceptar"] < producto["precio_venta"]:
        bloque_mejor_oferta = f"""
        <BestOfferDetails>
          <BestOfferEnabled>true</BestOfferEnabled>
        </BestOfferDetails>
        <ListingDetails>
          <BestOfferAutoAcceptPrice currencyID="EUR">{producto['oferta_autoaceptar']}</BestOfferAutoAcceptPrice>
          <MinimumBestOfferPrice currencyID="EUR">{producto['oferta_minima']}</MinimumBestOfferPrice>
        </ListingDetails>"""

    bloque_catalog = ""
    if not seo.get("omitir_ean_mpn", True):
        bloque_catalog = """
        <ProductListingDetails>
          <EAN>No aplicable</EAN>
          <BrandMPN>
            <Brand>Sin marca</Brand>
            <MPN>No aplicable</MPN>
          </BrandMPN>
        </ProductListingDetails>"""

    return f"""<?xml version="1.0" encoding="utf-8"?>
    <{root_tag} xmlns="urn:ebay:apis:eBLBaseComponents">
      <Item>
        <SKU>{producto['sku']}</SKU>
        <Title>{titulo_xml}</Title>
        <Description><![CDATA[{seo['descripcion_html']}]]></Description>
        <PrimaryCategory><CategoryID>{cat_id}</CategoryID></PrimaryCategory>
        <StartPrice>{producto['precio_venta']}</StartPrice>
        <ConditionID>1000</ConditionID>
        <Country>{pais_cod}</Country>
        {bloque_cp}
        <Location>{info_alm['ubicacion']}</Location>
        <Currency>EUR</Currency>
        <DispatchTimeMax>{dispatch_final}</DispatchTimeMax>
        <ListingDuration>GTC</ListingDuration>
        <ListingType>FixedPriceItem</ListingType>
        <Quantity>{STOCK_POR_ANUNCIO}</Quantity>
        <PictureDetails>{fotos_xml}</PictureDetails>
        <ItemSpecifics>{specifics_xml}</ItemSpecifics>
        {bloque_catalog}
        {bloque_mejor_oferta}
        {bloque_politicas}
        <Site>Spain</Site>
      </Item>
    </{root_tag}>"""

def generar_specifics_xml(specifics_dict, incluir_ean_mpn=True):
    xml_out = ""
    for k, v in specifics_dict.items():
        k_limpio = limpiar_xml(k)
        val_limpio = limpiar_xml(v)
        if k_limpio and val_limpio:
            xml_out += f"<NameValueList><Name>{k_limpio}</Name><Value>{val_limpio}</Value></NameValueList>"
    if incluir_ean_mpn:
        if "MPN" not in specifics_dict:
            xml_out += "<NameValueList><Name>MPN</Name><Value>No aplicable</Value></NameValueList>"
        if "EAN" not in specifics_dict:
            xml_out += "<NameValueList><Name>EAN</Name><Value>No aplicable</Value></NameValueList>"
    return xml_out

def verificar_tarifa_cero_ebay(xml_verify):
    res = ebay_xml_call("VerifyAddFixedPriceItem", xml_verify)
    if "<Ack>Failure</Ack>" in res:
        return False, extraer_errores_xml(res)

    try:
        root = ET.fromstring(res)
        ns = {"eb": "urn:ebay:apis:eBLBaseComponents"}
        for fee_node in root.findall(".//eb:Fees/eb:Fee", ns):
            name_el = fee_node.find("eb:Name", ns)
            val_el = fee_node.find("eb:Fee", ns)
            if name_el is not None and val_el is not None and name_el.text in ("InsertionFee", "ListingFee"):
                importe = float(val_el.text or 0)
                if importe > 0.0:
                    return False, f"Tarifa de inserción detectada ({importe}€ > 0,00€) en esta categoría"
    except Exception:
        pass

    return True, None

def intentar_subida_en_categorias(producto, seo_actual, candidatos_cat, fotos_xml, perfiles, fotos_respaldo_xml=None):
    specifics_xml = generar_specifics_xml(seo_actual["specifics"], incluir_ean_mpn=True)
    ultimo_error = "No se pudo validar categoría a coste 0,00€."
    ultima_cat = candidatos_cat[0][0]

    for cid, cname in candidatos_cat[:4]:
        ultima_cat = cid
        print(f"🛡️ [Pre-Vuelo eBay] Verificando tarifa 0,00€ y reglas en subcategoría {cid} ({cname})...")

        usar_mejor_oferta = producto["precio_venta"] >= 11.95
        dispatch_alt = None
        ship_alt_usado = None
        fotos_activas_xml = fotos_xml

        xml_verify = construir_xml_publicacion(producto, seo_actual, cid, specifics_xml, fotos_activas_xml, perfiles, incluir_mejor_oferta=usar_mejor_oferta, root_tag="VerifyAddFixedPriceItemRequest")
        tarifa_ok, error_verify = verificar_tarifa_cero_ebay(xml_verify)

        if not tarifa_ok and fotos_respaldo_xml and fotos_respaldo_xml != fotos_activas_xml and error_verify and ("picture" in error_verify.lower() or "imagen" in error_verify.lower() or "url" in error_verify.lower()):
            print("🔧 [Auto-Reparación Pre-Vuelo] Revalidando con URLs directas de imagen...")
            fotos_activas_xml = fotos_respaldo_xml
            xml_verify = construir_xml_publicacion(producto, seo_actual, cid, specifics_xml, fotos_activas_xml, perfiles, incluir_mejor_oferta=usar_mejor_oferta, root_tag="VerifyAddFixedPriceItemRequest")
            tarifa_ok, error_verify = verificar_tarifa_cero_ebay(xml_verify)

        if not tarifa_ok and error_verify and ("bestoffer" in error_verify.lower() or "mejor oferta" in error_verify.lower()):
            print("🔧 [Auto-Reparación Pre-Vuelo] Desactivando Mejor Oferta en esta categoría y revalidando...")
            usar_mejor_oferta = False
            xml_verify = construir_xml_publicacion(producto, seo_actual, cid, specifics_xml, fotos_activas_xml, perfiles, incluir_mejor_oferta=False, root_tag="VerifyAddFixedPriceItemRequest")
            tarifa_ok, error_verify = verificar_tarifa_cero_ebay(xml_verify)

        if not tarifa_ok and error_verify and ("dispatch" in error_verify.lower() or "manipulación" in error_verify.lower() or "manipulacion" in error_verify.lower()):
            for d_test in (3, 2, 1):
                xml_d = construir_xml_publicacion(producto, seo_actual, cid, specifics_xml, fotos_activas_xml, perfiles, incluir_mejor_oferta=usar_mejor_oferta, root_tag="VerifyAddFixedPriceItemRequest", dispatch_override=d_test)
                ok_d, err_d = verificar_tarifa_cero_ebay(xml_d)
                if ok_d:
                    tarifa_ok = True
                    error_verify = None
                    dispatch_alt = d_test
                    print(f"🔧 [Auto-Reparación Pre-Vuelo] Tiempo de manipulación ajustado a {d_test} días.")
                    break

        if not tarifa_ok and es_error_desajuste_ubicacion(error_verify) and perfiles and len(perfiles.get("all_shipping", [])) > 1:
            for alt_id, alt_name, _ in perfiles["all_shipping"]:
                xml_alt = construir_xml_publicacion(producto, seo_actual, cid, specifics_xml, fotos_activas_xml, perfiles, incluir_mejor_oferta=usar_mejor_oferta, root_tag="VerifyAddFixedPriceItemRequest", shipping_override_id=alt_id, dispatch_override=dispatch_alt)
                ok_alt, err_alt = verificar_tarifa_cero_ebay(xml_alt)
                if ok_alt:
                    tarifa_ok = True
                    error_verify = None
                    ship_alt_usado = alt_id
                    print(f"🔄 [Auto-Reparación Pre-Vuelo] Política de envío compatible encontrada: {alt_id} ({alt_name})")
                    break

        if not tarifa_ok:
            ultimo_error = error_verify
            print(f"⚠️ Descartada subcategoría {cid}: {ultimo_error}")
            if (
                es_error_alta_vendedor(ultimo_error)
                or es_error_limite_vendedor(ultimo_error)
                or es_error_desajuste_ubicacion(ultimo_error)
                or es_error_politica_texto(ultimo_error)
            ):
                break
            continue

        print(f"🚀 [Pre-Vuelo OK] Tarifa 0,00€ y reglas validadas. Publicando en {cid} ({cname})...")
        xml_pub = construir_xml_publicacion(
            producto,
            seo_actual,
            cid,
            specifics_xml,
            fotos_activas_xml,
            perfiles,
            incluir_mejor_oferta=usar_mejor_oferta,
            root_tag="AddFixedPriceItemRequest",
            shipping_override_id=ship_alt_usado,
            dispatch_override=dispatch_alt
        )
        res = ebay_xml_call("AddFixedPriceItem", xml_pub)

        match_id = re.search(r"<ItemID>(\d+)</ItemID>", res)
        if match_id:
            return match_id.group(1), cid, None

        ultimo_error = extraer_errores_xml(res)
        print(f"⚠️ Aviso eBay en {cid}: {ultimo_error}")
        if (
            es_error_alta_vendedor(ultimo_error)
            or es_error_limite_vendedor(ultimo_error)
            or es_error_desajuste_ubicacion(ultimo_error)
            or es_error_politica_texto(ultimo_error)
        ):
            break

    return "ERROR_EBAY", ultima_cat, ultimo_error

def agente_3_publicar_tienda_europa(producto, perfiles, titulos_activos=None):
    pais_cod = producto.get("almacen", "PL")
    nombre_pais = INFO_ALMACENES_UE.get(pais_cod, INFO_ALMACENES_UE["PL"])["nombre"]
    print(f"🛒 [Agente 3 - EuroMotor Hub ({nombre_pais})] Evaluando y redactando ficha comercial de motor...")

    texto_limpio = BeautifulSoup(producto["descripcion_en"], "html.parser").get_text(" ", strip=True)[:1000]
    rivales_txt = "\n".join([f"- {t}" for t in producto.get("titulos_rivales", [])]) or "Sin referencias previas"
    activos_resumen = "\n".join([f"- {t}" for t in (titulos_activos or [])[:25]]) or "Ninguno"

    seo_raw = llamar_groq(
        "Eres el Director de Producto y Copywriter Senior de EuroMotor Hub en eBay España, una tienda especializada exclusivamente en accesorios y equipamiento de coches, motos, furgonetas y scooters. Aprueba solo productos cuyo uso principal sea en vehículos (coche, moto, scooter, furgoneta) y descarta artículos genéricos de acampada, deportes, hogar, ropa o bricolaje doméstico. Prohibido usar marcas registradas (BMW, Audi, Yamaha, Apple, iPhone, Samsung, MagSafe, etc.), palabras promocionales ('gratis', 'oferta', '100%', 'garantia', 'original', 'OEM', 'homologado') o URLs. Devuelve únicamente JSON válido.",
        f"""Analiza este producto y redacta una ficha comercial muy cuidada, persuasiva y detallada para conductores o motoristas en eBay España.

Producto del proveedor: {producto['titulo_en']}
Detalles técnicos del proveedor: {texto_limpio}
Títulos más relevantes de competidores reales en eBay España:
{rivales_txt}

Anuncios YA ACTIVOS en nuestra tienda (no elijas productos repetidos ni títulos iguales):
{activos_resumen}

PASO 1 (FILTRO DE TIENDA): Pon "es_accesorio_motor": false si el producto es un artículo genérico de acampada, senderismo, pesca, ropa, calzado, cosmética, menaje o decoración doméstica sin uso específico en vehículos. Si es un accesorio, luz, herramienta, soporte, organizador o equipamiento específico para coche, moto, camper o scooter, pon "es_accesorio_motor": true.

PASO 2 (REDACCIÓN COMERCIAL RICA Y SEGURA): Si es de motor ("es_accesorio_motor": true), redacta textos completos, claros y convincentes en español neutro sin marcas ni palabras prohibidas, usando las palabras clave con las que compran en eBay España:
- "titulo": título SEO natural de 55 a 74 caracteres incluyendo explícitamente "Coche" o "Moto" (o "Vehiculo"), función exacta del accesorio, compatibilidad universal y color/material.
- "subtitulo_gancho": 1 frase atractiva que resuma el beneficio principal para el vehículo.
- "introduccion_persuasiva": párrafo completo de 3 a 4 líneas explicando qué problema resuelve en el coche o la moto, cómo mejora la comodidad o protección y por qué es práctico en el día a día.
- "beneficios_clave": lista de exactamente 5 ventajas concretas y bien redactadas.
- "uso_recomendado": zona del coche o moto donde se utiliza.
- "instalacion": explicación breve de cómo se coloca.
- "contenido_paquete": qué incluye exactamente el envío.

Devuelve este JSON exacto:
{{
  "es_accesorio_motor": true,
  "query_categoria": "2 o 3 palabras en español con las que buscan este accesorio en eBay España",
  "titulo": "Título descriptivo universal para coche o moto de 55 a 74 caracteres",
  "subtitulo_gancho": "Subtitulo comercial atractivo en espanol",
  "introduccion_persuasiva": "Parrafo persuasivo y detallado de 3-4 lineas.",
  "beneficios_clave": [
    "Ventaja 1",
    "Ventaja 2",
    "Ventaja 3",
    "Ventaja 4",
    "Ventaja 5"
  ],
  "uso_recomendado": "Interior o exterior del vehiculo",
  "instalacion": "Montaje directo en segundos sin herramientas",
  "contenido_paquete": "1x Accesorio completo",
  "specifics": {{
    "Marca": "Sin marca",
    "Tipo": "Accesorio universal",
    "Color": "Negro",
    "Material": "Polimero resistente",
    "Modelo": "Universal",
    "Marca compatible": "Universal",
    "Ubicación en el vehículo": "Interior"
  }}
}}"""
    )

    seo = normalizar_seo_listing(seo_raw, producto, texto_limpio)

    if not seo.get("es_accesorio_motor", True):
        print(f"🚫 [Aduana IA Nicho] Descartado por no ser accesorio específico de coche/moto: {producto['titulo_en'][:45]}")
        return seo, "ERROR_EBAY", "0", "Descartado por filtro de nicho EuroMotor (no es accesorio específico de coche/moto).", False, False

    print(f"📝 [Agente 3] Título SEO generado: {seo['titulo']}")

    if titulos_activos and es_producto_repetido(seo["titulo"], titulos_activos):
        print(f"🔁 [Agente 3] Título SEO bloqueado por similitud con anuncio ya activo: {seo['titulo']}")
        return seo, "ERROR_EBAY", "0", "Producto repetido detectado tras generar título SEO.", False, False

    comp_es = espiar_competencia_ebay_es(seo["query_categoria"])
    if comp_es and comp_es.get("mediana"):
        eco_es = calcular_economia_blindada(producto["coste_cj"], producto["envio_real_ue"], comp_es["mediana"])
        if eco_es["precio_venta"] <= PRECIO_MAXIMO_FLEXIBLE:
            producto["precio_venta"] = eco_es["precio_venta"]
            producto["comision_ebay"] = eco_es["comision_ebay"]
            producto["coste_promo"] = eco_es["coste_promo"]
            producto["beneficio_neto"] = eco_es["beneficio_neto"]
            producto["beneficio_siguientes"] = eco_es["beneficio_siguientes"]
            producto["oferta_minima"] = eco_es["oferta_minima"]
            producto["oferta_autoaceptar"] = eco_es["oferta_autoaceptar"]
            producto["mediana_comp"] = comp_es["mediana"]
            producto["total_mercado"] = comp_es.get("total_mercado", producto.get("total_mercado", 0))
            producto["patrocinados"] = comp_es.get("patrocinados", producto.get("patrocinados", 0))
            producto["ventaja_precio"] = round(comp_es["mediana"] - eco_es["precio_venta"], 2)

    candidatos_cat = obtener_categorias_hoja_ebay_es(seo["query_categoria"], seo["titulo"])

    fotos_eps, fotos_respaldo, eps_ok = subir_fotos_a_ebay_eps(producto["fotos"][:6])
    fotos_xml = "".join([f"<PictureURL>{url}</PictureURL>" for url in fotos_eps])
    fotos_respaldo_xml = "".join([f"<PictureURL>{url}</PictureURL>" for url in fotos_respaldo])

    item_id, cat_id, error_ebay = intentar_subida_en_categorias(producto, seo, candidatos_cat, fotos_xml, perfiles, fotos_respaldo_xml=fotos_respaldo_xml)
    if not error_ebay and item_id != "ERROR_EBAY":
        print(f"🎉 [Agente 3] ¡PUBLICADO EN EUROMOTOR HUB! ItemID: {item_id}")
        return seo, item_id, cat_id, None, eps_ok, False

    seo_trabajo = seo
    cat_actual = cat_id
    error_actual = error_ebay

    for ronda in range(1, MAX_RONDAS_REPARACION_IA + 1):
        if (
            es_error_alta_vendedor(error_actual)
            or es_error_limite_vendedor(error_actual)
            or es_error_desajuste_ubicacion(error_actual)
        ):
            break

        query_anterior = seo_trabajo.get("query_categoria", "")
        seo_trabajo = reparar_anuncio_con_groq_ia(producto, seo_trabajo, error_actual, cat_actual, ronda=ronda)

        if seo_trabajo.get("query_categoria") and seo_trabajo["query_categoria"].lower() != query_anterior.lower():
            cats_ronda = obtener_categorias_hoja_ebay_es(seo_trabajo["query_categoria"], seo_trabajo["titulo"])
        else:
            cats_ronda = candidatos_cat + [("63693", "Otros accesorios interior coche"), ("179697", "Otros accesorios para moto"), ("33742", "Organizadores para coche")]
            vistos_c = set()
            cats_unicas = []
            for c_id, c_nom in cats_ronda:
                if c_id not in vistos_c:
                    vistos_c.add(c_id)
                    cats_unicas.append((c_id, c_nom))
            cats_ronda = cats_unicas

        item_id_r, cat_id_r, error_r = intentar_subida_en_categorias(producto, seo_trabajo, cats_ronda, fotos_xml, perfiles, fotos_respaldo_xml=fotos_respaldo_xml)
        if not error_r and item_id_r != "ERROR_EBAY":
            print(f"🎉 [Agente 3] ¡PUBLICADO TRAS AUTO-REPARACIÓN GROQ (Ronda {ronda})! ItemID: {item_id_r}")
            return seo_trabajo, item_id_r, cat_id_r, None, eps_ok, True

        cat_actual = cat_id_r
        error_actual = error_r

    return seo_trabajo, "ERROR_EBAY", cat_actual, error_actual, eps_ok, False

# ==============================================================================
# AGENTE 7 (RESUMEN DE CANALES ACTIVOS): Prepara distribución orgánica
# ==============================================================================
def agente_7_resumen_canales(producto, seo, item_id):
    pais_cod = producto.get("almacen", "PL")
    nombre_pais = INFO_ALMACENES_UE.get(pais_cod, INFO_ALMACENES_UE["PL"])["nombre"]
    canales_activos = [
        f"eBay ES + UE (Salida {nombre_pais})",
        "Mejor Oferta Automática" if producto["precio_venta"] >= 11.95 else "Precio Directo Rápido",
        "Pack 10 Anuncios + Reel MP4 enviado a Telegram"
    ]
    return ", ".join(canales_activos)

# ==============================================================================
# AGENTE 5 (CLIENTES): Atención automática 24/7
# ==============================================================================
def agente_5_atencion_clientes():
    if not EBAY_ACTIVE_TOKEN:
        return
    try:
        xml = """<?xml version="1.0" encoding="utf-8"?>
        <GetMemberMessagesRequest xmlns="urn:ebay:apis:eBLBaseComponents">
          <MailMessageType>AskSellerQuestion</MailMessageType>
          <MessageStatus>Unanswered</MessageStatus>
        </GetMemberMessagesRequest>"""
        res_xml = ebay_xml_call("GetMemberMessages", xml)

        root = ET.fromstring(res_xml)
        ns = {"eb": "urn:ebay:apis:eBLBaseComponents"}
        for msg in root.findall(".//eb:MemberMessageExchange", ns):
            try:
                msg_id = msg.find(".//eb:MessageID", ns).text
                sender = msg.find(".//eb:SenderID", ns).text
                item_id = msg.find(".//eb:ItemID", ns).text
                pregunta = msg.find(".//eb:Body", ns).text

                borrador = llamar_groq(
                    "Eres soporte de EuroMotor Hub en eBay España. Sé amable, claro y directo. Enviamos desde nuestros almacenes de la Unión Europea (Alemania, Polonia, Francia, Italia, República Checa, Bélgica, Países Bajos o España) con seguimiento en 3-7 días laborables y 30 días de devolución.",
                    f"El comprador '{sender}' pregunta: '{pregunta}'. Redacta la respuesta lista para enviar:",
                    json_mode=False
                )

                if borrador:
                    reply_xml = f"""<?xml version="1.0" encoding="utf-8"?>
                    <AddMemberMessageRTQRequest xmlns="urn:ebay:apis:eBLBaseComponents">
                      <ItemID>{item_id}</ItemID>
                      <MemberMessage>
                        <Body>{limpiar_xml(borrador)}</Body>
                        <ParentMessageID>{msg_id}</ParentMessageID>
                        <RecipientID>{sender}</RecipientID>
                      </MemberMessage>
                    </AddMemberMessageRTQRequest>"""
                    ebay_xml_call("AddMemberMessageRTQ", reply_xml)
            except Exception:
                continue
    except Exception:
        pass

# ==============================================================================
# EJECUCIÓN MAESTRA DE LOS 7 AGENTES EUROMOTOR HUB
# ==============================================================================
def ejecutar_intentos_publicacion(
    candidatos,
    perfiles,
    titulos_activos,
    podados,
    pedidos_nuevos,
    trackings_subidos,
    ganadores,
    almacenes_bloqueados_politica,
    meta_subidas=1
):
    publicados_en_ronda = 0
    ultimo_error = ""
    detalle_fallo_diag = ""
    fallos_politica_seguidos = 0
    detener_todo = False

    for cand in candidatos:
        if publicados_en_ronda >= meta_subidas or len(titulos_activos) >= MAX_ANUNCIOS_ACTIVOS:
            break
        if cand["almacen"] in almacenes_bloqueados_politica:
            continue

        seo, item_id, cat_id, error_ebay, eps_ok, reparado_ia = agente_3_publicar_tienda_europa(cand, perfiles, titulos_activos)
        if not error_ebay and item_id != "ERROR_EBAY":
            publicados_en_ronda += 1
            titulos_activos.append(seo["titulo"].lower())
            agente_2_diseno_multimedia(cand, titulo_es=seo["titulo"])
            canales = agente_7_resumen_canales(cand, seo, item_id)

            nombre_alm = INFO_ALMACENES_UE.get(cand["almacen"], INFO_ALMACENES_UE["PL"])["nombre"]
            texto_ganadores = ", ".join(ganadores[:3]) if ganadores else "Calentando primeras ventas"

            if cand.get("mediana_comp"):
                dif_rival = round(abs(cand["ventaja_precio"]), 2)
                if cand["ventaja_precio"] >= 0:
                    txt_comp = f"{cand['mediana_comp']}€ ({dif_rival}€ más barato que rivales UE)"
                else:
                    txt_comp = f"{cand['mediana_comp']}€ (+{dif_rival}€ vs rivales UE)"
            else:
                txt_comp = "Sin rivales directos UE"

            txt_demanda = (
                f"{cand.get('total_mercado', 0)} activos en eBay UE ({cand.get('patrocinados', 0)} promocionados) | "
                f"CJ: {cand.get('listed_num', 0)} tiendas"
            )
            txt_oferta = f"Auto-oferta desde {cand['oferta_autoaceptar']}€" if cand["precio_venta"] >= 11.95 else "Precio directo gancho"
            total_tras_subida = len(titulos_activos)
            badge_ia = "\n🩺 Auto-reparado por Cirujano IA Groq para pasar filtro eBay" if reparado_ia else ""

            informe = (
                f"🟢 EUROMOTOR HUB — NUEVO ANUNCIO PUBLICADO (0,00€)\n\n"
                f"🏍️ Producto: {seo['titulo']} ({STOCK_POR_ANUNCIO} ud.)\n"
                f"🏷️ Gama: {cand.get('gama', 'Top')} | Score: {cand.get('score_oportunidad', 0)} | Cupo: {total_tras_subida}/{MAX_ANUNCIOS_ACTIVOS}\n"
                f"🔥 Demanda real: {txt_demanda}\n"
                f"🏭 Almacén real: {cand['almacen']} ({nombre_alm})\n"
                f"💶 PVP: {cand['precio_venta']}€ (Rivales: {txt_comp} | {txt_oferta})\n"
                f"🧾 Costes cubiertos: Prod {cand['coste_cj']}€ + Envío {cand['envio_real_ue']}€ + Colchón comisiones {round(cand['comision_ebay'] + cand['coste_promo'], 2)}€\n"
                f"💰 Beneficio limpio garantizado: +{cand['beneficio_neto']}€{badge_ia}\n"
                f"🌍 Activo en: {canales}\n"
                f"✂️ Rotados hoy: {podados} | 🚚 Pedidos: {pedidos_nuevos} | 📦 Trackings: {trackings_subidos}\n"
                f"👑 Ganadores: {texto_ganadores}"
            )
            enviar_telegram(
                informe,
                botones=[[
                    {"text": "🚀 Ver Anuncio en EuroMotor Hub", "url": f"https://www.ebay.es/itm/{item_id}"}
                ]]
            )
            break

        ultimo_error = error_ebay
        txt_eps = "EPS eBay OK" if eps_ok else "Fotos URL CJ"
        detalle_fallo_diag = f"Producto: {seo.get('titulo', cand['titulo_en'])[:42]} | Almacén: {cand['almacen']} | {txt_eps}"

        if es_error_alta_vendedor(ultimo_error):
            print("🛑 [Alta Vendedor Incompleta] eBay exige completar IBAN/DNI/SMS en ebay.es antes de usar la API.")
            detener_todo = True
            break
        if es_error_limite_vendedor(ultimo_error):
            print(f"📊 [Límite Inicial Particular] eBay ha frenado en {len(titulos_activos)} anuncios activos.")
            detener_todo = True
            break
        if es_error_desajuste_ubicacion(ultimo_error):
            almacenes_bloqueados_politica.add(cand["almacen"])
            print(f"🔄 [Salto Instantáneo de Almacén] Almacén {cand['almacen']} incompatible con tu política de envío de eBay; saltando a almacenes UE...")
            continue
        if es_error_politica_texto(ultimo_error):
            fallos_politica_seguidos += 1
            if fallos_politica_seguidos >= 4:
                print("🛑 [Filtro de Cuenta Nueva eBay] 4 productos seguidos frenados por Error 240 tras reparación IA; deteniendo intentos.")
                detener_todo = True
                break
        print("⏭️ Probando siguiente candidato válido del ranking...")

    return publicados_en_ronda, ultimo_error, detalle_fallo_diag, detener_todo

if __name__ == "__main__":
    t_inicio = time.time()
    print("=== ARRANCANDO EUROMOTOR HUB PRO: 1 ANUNCIO PERFECTO POR CICLO <=49€ ===")

    skus_excluidos, titulos_activos, precios_activos, podados, ganadores, cupo_real, paises_probados, ship_profiles_probados = agente_6_datos_podar_catalogo()
    pedidos_nuevos, trackings_subidos = agente_4_pedidos_y_tracking_automatico()
    agente_5_atencion_clientes()

    if PAUSAR_PUBLICACIONES:
        print("⏸️ [Modo Solo Vigilancia] PAUSAR_PUBLICACIONES=True: 0€ gasto en anuncios nuevos.")
    elif cupo_real.get("qty_rem") == 0:
        print(f"📊 [Cupo Real Agotado] eBay marca QuantityLimitRemaining=0 en cuenta nueva ({len(titulos_activos)} activos).")
        enviar_telegram(
            f"📊 LÍMITE DE VENDEDOR NUEVO ALCANZADO ({len(titulos_activos)} anuncios activos)\n\n"
            f"Aunque hoy tengas los 150 anuncios sin tarifa de inserción, eBay ha fijado tu límite mensual de cuenta nueva en 0 unidades restantes hasta que completes tus primeras ventas.\n"
            f"El bot sigue vigilando ventas, trackings y rotando los que lleven {DIAS_PODA_SIN_VENTAS} días sin vender."
        )
    elif len(titulos_activos) >= MAX_ANUNCIOS_ACTIVOS:
        print(f"🛑 [Cupo Particular Completo] Ya hay {len(titulos_activos)}/{MAX_ANUNCIOS_ACTIVOS} anuncios activos. Esperando venta o rotación 10d.")
    else:
        huecos_disponibles = MAX_ANUNCIOS_ACTIVOS - len(titulos_activos)
        if cupo_real.get("qty_rem") is not None:
            huecos_disponibles = min(huecos_disponibles, cupo_real["qty_rem"])
        meta_ciclo = max(1, min(ANUNCIOS_POR_CICLO, huecos_disponibles))

        perfiles = obtener_politicas_vendedor_ebay(ship_profiles_probados)
        almacenes_bloqueados_politica = set()

        candidatos_r1, resumen_radar = agente_1_cazar_candidatos_motor(
            skus_excluidos,
            titulos_activos,
            precios_activos,
            perfiles=perfiles,
            paises_probados=paises_probados,
            almacenes_excluidos=almacenes_bloqueados_politica,
            max_candidatos=12
        )

        publicados_total, ultimo_error, detalle_fallo_diag, detener_todo = ejecutar_intentos_publicacion(
            candidatos_r1,
            perfiles,
            titulos_activos,
            podados,
            pedidos_nuevos,
            trackings_subidos,
            ganadores,
            almacenes_bloqueados_politica,
            meta_subidas=meta_ciclo
        )

        if publicados_total < meta_ciclo and not detener_todo and almacenes_bloqueados_politica:
            print(f"🔁 [Ronda 2 Auto-Rescate UE] Relanzando radar excluyendo {sorted(almacenes_bloqueados_politica)}...")
            skus_vistos_r2 = list(set(skus_excluidos + [c["sku"] for c in candidatos_r1]))
            candidatos_r2, resumen_radar_2 = agente_1_cazar_candidatos_motor(
                skus_vistos_r2,
                titulos_activos,
                precios_activos,
                perfiles=perfiles,
                paises_probados=paises_probados,
                almacenes_excluidos=almacenes_bloqueados_politica,
                max_candidatos=10
            )
            resumen_radar = resumen_radar_2
            if candidatos_r2:
                pub2, err2, diag2, _ = ejecutar_intentos_publicacion(
                    candidatos_r2,
                    perfiles,
                    titulos_activos,
                    podados,
                    pedidos_nuevos,
                    trackings_subidos,
                    ganadores,
                    almacenes_bloqueados_politica,
                    meta_subidas=meta_ciclo - publicados_total
                )
                publicados_total += pub2
                if err2:
                    ultimo_error = err2
                if diag2:
                    detalle_fallo_diag = diag2

        if publicados_total == 0:
            if not ultimo_error:
                ultimo_error = (
                    f"CJ Dropshipping no tiene ahora mismo más artículos de motor nuevos en stock en almacenes UE "
                    f"(tienes {len(titulos_activos)}/{MAX_ANUNCIOS_ACTIVOS} activos).\n({resumen_radar})"
                )
            if es_error_alta_vendedor(ultimo_error):
                enviar_telegram(
                    "🔐 COMPLETA TU ALTA DE VENDEDOR EN EBAY.ES\n\n"
                    "eBay bloquea las subidas automáticas hasta que completes tu perfil de cobros (IBAN español, DNI y SMS) desde el navegador.\n"
                    "👉 Entra en ebay.es > Vender > Poner un artículo en venta, completa los datos como Particular y vuelve a lanzar el bot."
                )
            elif es_error_limite_vendedor(ultimo_error):
                enviar_telegram(
                    f"📊 CUPO INICIAL DE CUENTA PARTICULAR ALCANZADO ({len(titulos_activos)} activos)\n\n"
                    f"eBay ha aplicado tu límite inicial de vendedor nuevo.\n"
                    f"El bot sigue activo vigilando pedidos, trackings y rotando los anuncios que lleven {DIAS_PODA_SIN_VENTAS} días sin vender hasta que te amplíen el cupo."
                )
            else:
                info_cupo = f" | Cupo eBay: {cupo_real['qty_rem']} uds." if cupo_real.get("qty_rem") is not None else ""
                extra_diag = f"\n🔎 {detalle_fallo_diag}{info_cupo}" if detalle_fallo_diag else ""
                enviar_telegram(
                    f"⚠️ AVISO DE EUROMOTOR HUB AL PUBLICAR:\n{ultimo_error}{extra_diag}\n\n"
                    f"El bot lo volverá a intentar automáticamente en el próximo ciclo."
                )

    duracion = round(time.time() - t_inicio, 1)
    print(f"=== CICLO EUROMOTOR HUB COMPLETADO EN {duracion}s ===")
