"""Tabla DIVIPOLA (departamentos y principales municipios de Colombia) para resolver
códigos de nacimiento del PDF417 y validar nombres de lugar de expedición en OCR.
"""

from __future__ import annotations

DEPARTAMENTOS: dict[str, str] = {
    "05": "ANTIOQUIA",
    "08": "ATLÁNTICO",
    "11": "BOGOTÁ D.C.",
    "13": "BOLÍVAR",
    "15": "BOYACÁ",
    "17": "CALDAS",
    "18": "CAQUETÁ",
    "19": "CAUCA",
    "20": "CESAR",
    "23": "CÓRDOBA",
    "25": "CUNDINAMARCA",
    "27": "CHOCÓ",
    "41": "HUILA",
    "44": "LA GUAJIRA",
    "47": "MAGDALENA",
    "50": "META",
    "52": "NARIÑO",
    "54": "NORTE DE SANTANDER",
    "63": "QUINDÍO",
    "66": "RISARALDA",
    "68": "SANTANDER",
    "70": "SUCRE",
    "73": "TOLIMA",
    "76": "VALLE DEL CAUCA",
    "81": "ARAUCA",
    "85": "CASANARE",
    "86": "PUTUMAYO",
    "88": "SAN ANDRÉS Y PROVIDENCIA",
    "91": "AMAZONAS",
    "94": "GUAINÍA",
    "95": "GUAVIARE",
    "97": "VAUPÉS",
    "99": "VICHADA",
}

MUNICIPIOS: dict[str, str] = {
    "05001": "MEDELLÍN",
    "05045": "APARTADÓ",
    "05079": "BARBOSA",
    "05088": "BELLO",
    "05129": "CALDAS",
    "05154": "CAUCASIA",
    "05212": "COPACABANA",
    "05266": "ENVIGADO",
    "05308": "GIRARDOTA",
    "05360": "ITAGÜÍ",
    "05380": "LA ESTRELLA",
    "05440": "MARINILLA",
    "05615": "RIONEGRO",
    "05631": "SABANETA",
    "05837": "TURBO",
    "08001": "BARRANQUILLA",
    "08433": "MALAMBO",
    "08573": "PUERTO COLOMBIA",
    "08638": "SABANALARGA",
    "08758": "SOLEDAD",
    "11001": "BOGOTÁ D.C.",
    "13001": "CARTAGENA",
    "13430": "MAGANGUÉ",
    "13836": "TURBACO",
    "15001": "TUNJA",
    "15176": "CHIQUINQUIRÁ",
    "15238": "DUITAMA",
    "15759": "SOGAMOSO",
    "17001": "MANIZALES",
    "17174": "CHINCHINÁ",
    "17380": "LA DORADA",
    "17873": "VILLAMARÍA",
    "18001": "FLORENCIA",
    "19001": "POPAYÁN",
    "19698": "SANTANDER DE QUILICHAO",
    "20001": "VALLEDUPAR",
    "20011": "AGUACHICA",
    "23001": "MONTERÍA",
    "23162": "CERETÉ",
    "23417": "LORICA",
    "23466": "MONTELÍBANO",
    "23660": "SAHAGÚN",
    "25175": "CHÍA",
    "25269": "FACATATIVÁ",
    "25286": "FUNZA",
    "25290": "FUSAGASUGÁ",
    "25307": "GIRARDOT",
    "25430": "MADRID",
    "25473": "MOSQUERA",
    "25754": "SOACHA",
    "25899": "ZIPAQUIRÁ",
    "27001": "QUIBDÓ",
    "41001": "NEIVA",
    "41298": "GARZÓN",
    "41551": "PITALITO",
    "44001": "RIOHACHA",
    "44430": "MAICAO",
    "47001": "SANTA MARTA",
    "47189": "CIÉNAGA",
    "50001": "VILLAVICENCIO",
    "50006": "ACACÍAS",
    "50313": "GRANADA",
    "52001": "PASTO",
    "52356": "IPIALES",
    "52835": "TUMACO",
    "54001": "CÚCUTA",
    "54405": "LOS PATIOS",
    "54498": "OCAÑA",
    "54518": "PAMPLONA",
    "54874": "VILLA DEL ROSARIO",
    "63001": "ARMENIA",
    "63130": "CALARCÁ",
    "63401": "LA TEBAIDA",
    "63470": "MONTENEGRO",
    "66001": "PEREIRA",
    "66170": "DOSQUEBRADAS",
    "66682": "SANTA ROSA DE CABAL",
    "68001": "BUCARAMANGA",
    "68081": "BARRANCABERMEJA",
    "68276": "FLORIDABLANCA",
    "68307": "GIRÓN",
    "68547": "PIEDECUESTA",
    "68679": "SAN GIL",
    "70001": "SINCELEJO",
    "70215": "COROZAL",
    "73001": "IBAGUÉ",
    "73268": "ESPINAL",
    "73449": "MELGAR",
    "76001": "CALI",
    "76109": "BUENAVENTURA",
    "76111": "BUGA",
    "76147": "CARTAGO",
    "76364": "JAMUNDÍ",
    "76520": "PALMIRA",
    "76834": "TULUÁ",
    "76892": "YUMBO",
    "81001": "ARAUCA",
    "85001": "YOPAL",
    "86001": "MOCOA",
    "88001": "SAN ANDRÉS",
    "91001": "LETICIA",
    "94001": "INÍRIDA",
    "95001": "SAN JOSÉ DEL GUAVIARE",
    "97001": "MITÚ",
    "99001": "PUERTO CARREÑO",
}

KNOWN_CITY_TOKENS: set[str] = {
    name.replace("Á", "A")
    .replace("É", "E")
    .replace("Í", "I")
    .replace("Ó", "O")
    .replace("Ú", "U")
    .replace("Ü", "U")
    .replace(" D.C.", "")
    for name in MUNICIPIOS.values()
} | {
    name.replace("Á", "A")
    .replace("É", "E")
    .replace("Í", "I")
    .replace("Ó", "O")
    .replace("Ú", "U")
    .replace(" D.C.", "")
    for name in DEPARTAMENTOS.values()
} | {"BOGOTA", "SANTAFE"}


# Códigos internos DIVIPOL de la Registraduría Nacional (usados en el PDF417 de la cédula amarilla).
# Son distintos a los códigos DANE (ej. en Registraduría: 01=Antioquia, 16=Bogotá D.C., 31=Valle).
REGISTRADURIA_DEPARTAMENTOS: dict[str, str] = {
    "01": "ANTIOQUIA",
    "03": "ATLÁNTICO",
    "05": "BOLÍVAR",
    "07": "BOYACÁ",
    "09": "CALDAS",
    "11": "CAUCA",
    "13": "CÓRDOBA",
    "15": "CUNDINAMARCA",
    "16": "BOGOTÁ D.C.",
    "19": "CHOCÓ",
    "21": "HUILA",
    "23": "MAGDALENA",
    "24": "RISARALDA",
    "25": "NARIÑO",
    "26": "TOLIMA",
    "27": "NORTE DE SANTANDER",
    "28": "SUCRE",
    "29": "QUINDÍO",
    "31": "VALLE DEL CAUCA",
    "44": "CAQUETÁ",
    "52": "META",
    "68": "SANTANDER",
}

REGISTRADURIA_MUNICIPIOS: dict[str, str] = {
    "01001": "MEDELLÍN",
    "03001": "BARRANQUILLA",
    "05001": "CARTAGENA",
    "07001": "TUNJA",
    "09001": "MANIZALES",
    "11001": "POPAYÁN",
    "13001": "MONTERÍA",
    "16001": "BOGOTÁ D.C.",
    "19001": "QUIBDÓ",
    "21001": "NEIVA",
    "23001": "SANTA MARTA",
    "24001": "PEREIRA",
    "25001": "PASTO",
    "26001": "IBAGUÉ",
    "27001": "CÚCUTA",
    "28001": "SINCELEJO",
    "29001": "ARMENIA",
    "31001": "CALI",
    "44001": "FLORENCIA",
    "52001": "VILLAVICENCIO",
    "68001": "BUCARAMANGA",
}


def resolve_divipola(dept_code: str, muni_code: str) -> tuple[str, str]:
    """Devuelve (departamento, municipio) a partir de códigos DIVIPOL de la Registraduría."""
    d = dept_code.strip().zfill(2) if dept_code.strip().isdigit() else ""
    m = muni_code.strip().zfill(3) if muni_code.strip().isdigit() else ""
    dept_name = REGISTRADURIA_DEPARTAMENTOS.get(d) or DEPARTAMENTOS.get(d, "")
    muni_name = REGISTRADURIA_MUNICIPIOS.get(f"{d}{m}") or ""
    return dept_name, muni_name


def find_department_for_city(city_text: str) -> str:
    """Busca el departamento probable a partir del nombre de un municipio (útil para cédula azul)."""
    if not city_text:
        return ""
    import re

    norm = (
        city_text.upper()
        .replace("Á", "A")
        .replace("É", "E")
        .replace("Í", "I")
        .replace("Ó", "O")
        .replace("Ú", "U")
    )

    # 1) Si viene explícito entre paréntesis o en el texto (ej. "MEDELLIN (ANTIOQUIA)" o "MEDELLIN ANTIOQUIA")
    m = re.search(r"\(([^)]+)\)", norm)
    search_dept_text = m.group(1).strip() if m else norm
    for dept in DEPARTAMENTOS.values():
        dept_norm = (
            dept.replace("Á", "A")
            .replace("É", "E")
            .replace("Í", "I")
            .replace("Ó", "O")
            .replace("Ú", "U")
        )
        dept_base = dept_norm.replace(" D.C.", "").strip()
        if dept_base and dept_base in search_dept_text:
            return dept

    # 2) Buscar municipio en el diccionario DIVIPOLA (exacto o por tokens)
    clean_city = re.sub(r"\([^)]*\)", "", norm)
    clean_city = re.sub(r"\b(d\.?\s*c\.?|dc)\b", "", clean_city, flags=re.IGNORECASE).strip()
    city_tokens = [t for t in re.split(r"[\s,.-]+", clean_city) if len(t) >= 4]
    for code, muni_name in MUNICIPIOS.items():
        muni_norm = (
            muni_name.replace("Á", "A")
            .replace("É", "E")
            .replace("Í", "I")
            .replace("Ó", "O")
            .replace("Ú", "U")
        )
        muni_norm = re.sub(r"\b(d\.?\s*c\.?|dc)\b", "", muni_norm, flags=re.IGNORECASE).strip()
        if clean_city == muni_norm or (len(clean_city) >= 4 and clean_city in muni_norm):
            return DEPARTAMENTOS.get(code[:2], "")
        if any(tok == muni_norm for tok in city_tokens):
            return DEPARTAMENTOS.get(code[:2], "")
    return ""
