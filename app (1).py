import json
import random
import re
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import escape, unescape
from urllib.parse import quote_plus

import altair as alt
import feedparser
import pandas as pd
import streamlit as st
import yfinance as yf
from yfinance import EquityQuery, screen
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

# nombre: (símbolo en Yahoo, tipo, explicación sencilla, búsqueda de noticias)
ACTIVOS = {
    "Todo el mundo (VWCE)": ("VWCE.DE", "fondo", "Miles de empresas de todo el mundo", "global stock market"),
    "500 grandes de EE. UU. (SXR8)": ("SXR8.DE", "fondo", "Las mayores empresas de EE. UU.", "S&P 500"),
    "Europa (EXSA)": ("EXSA.DE", "fondo", "600 empresas europeas", "STOXX 600"),
    "Emergentes (IS3N)": ("IS3N.DE", "fondo", "Países en crecimiento", "emerging markets stocks"),
    "Apple": ("AAPL", "empresa", "iPhone y ordenadores", "Apple stock"),
    "Microsoft": ("MSFT", "empresa", "Programas y servicios en internet", "Microsoft stock"),
    "Nvidia": ("NVDA", "empresa", "Chips para inteligencia artificial", "Nvidia stock"),
    "Amazon": ("AMZN", "empresa", "Tienda online y servidores", "Amazon stock"),
    "Google": ("GOOGL", "empresa", "Buscador y YouTube", "Alphabet stock"),
    "Tesla": ("TSLA", "empresa", "Coches eléctricos", "Tesla stock"),
    "Coca-Cola": ("KO", "empresa", "Bebidas", "Coca-Cola stock"),
    "Inditex": ("ITX.MC", "empresa", "Zara y otras tiendas", "Inditex shares"),
    "Iberdrola": ("IBE.MC", "empresa", "Electricidad", "Iberdrola shares"),
    "Santander": ("SAN.MC", "empresa", "Banco", "Banco Santander shares"),
    "Bitcoin": ("BTC-EUR", "cripto", "La criptomoneda más conocida", "bitcoin"),
    "Ethereum": ("ETH-EUR", "cripto", "Segunda criptomoneda más conocida", "ethereum"),
}




# Las seis categorías de siempre, ahora en clave de riesgo
CATEGORIAS = {
    "Núcleo estable": ("#B0367F", "Fondo muy variado, pensado para el dinero de cada mes"),
    "Recomendada": ("#8E5FC0", "Buena opción, con algún altibajo"),
    "Vigilar": ("#A8821F", "Merece un ojo antes de entrar"),
    "Volátil": ("#C4642A", "Sube y baja mucho"),
    "Especulativa": ("#9E4A3C", "Solo con dinero que no necesites"),
    "Muy arriesgada": ("#8C2F4A", "Puedes perder buena parte de lo invertido"),
}
DIAS = {"1 mes": 30, "3 meses": 91, "6 meses": 182, "1 año": 365, "5 años": 1826}
REGIONES = {
    "Estados Unidos": ["us"], "España": ["es"], "Reino Unido": ["gb"], "Alemania": ["de"],
    "Francia": ["fr"], "Italia": ["it"], "Países Bajos": ["nl"], "Canadá": ["ca"],
}
SECTORES = {
    "Tecnología": "Technology", "Salud": "Healthcare", "Bancos": "Financial Services",
    "Energía": "Energy", "Industrial": "Industrials", "Consumo": "Consumer Cyclical",
    "Alimentación": "Consumer Defensive", "Comunicación": "Communication Services",
}
analizador = SentimentIntensityAnalyzer()


def euros(x):
    return f"{x:,.2f} €".replace(",", "#").replace(".", ",").replace("#", ".")


def precio_txt(x, moneda):
    return euros(x).replace("€", moneda)


def nombre_corto(n):
    return n.split(" (")[0]


def titulares_en_ingles(consulta):
    url = ("https://news.google.com/rss/search?q=" + quote_plus(consulta + " when:7d")
           + "&hl=en-US&gl=US&ceid=US:en")
    return feedparser.parse(url).entries[:12]


def animo(entradas):
    if not entradas:
        return 0.0
    return sum(analizador.polarity_scores(e.title)["compound"] for e in entradas) / len(entradas)


@st.cache_data(ttl=3600, show_spinner="Buscando noticias...")
def noticias_es(nombre, tipo="empresa"):
    limpio = re.sub(r" \(.*?\)", "", nombre)
    consulta = quote_plus(limpio + " bolsa acciones")
    if tipo == "cripto":
        consulta = quote_plus(limpio + " criptomoneda precio")
    entradas = feedparser.parse(
        f"https://www.bing.com/news/search?q={consulta}&format=rss&setlang=es&cc=ES&mkt=es-ES").entries
    con_resumen = bool(entradas)
    if not entradas:
        entradas = feedparser.parse(
            f"https://news.google.com/rss/search?q={consulta}&hl=es&gl=ES&ceid=ES:es").entries
    limite = datetime.now(timezone.utc) - timedelta(days=30)
    lista = []
    for e in entradas:
        try:
            fecha = parsedate_to_datetime(e.published)
            if fecha < limite:
                continue
        except (AttributeError, TypeError, ValueError):
            continue
        resumen = ""
        if con_resumen:
            resumen = unescape(re.sub(r"<[^>]+>", " ", getattr(e, "summary", ""))).strip()[:320]
        lista.append({"titulo": e.title, "resumen": resumen, "fecha": fecha, "enlace": e.link})
    return sorted(lista, key=lambda n: n["fecha"], reverse=True)[:6]


def clasificar(tipo, volatilidad, nota):
    if tipo == "cripto":
        return "Muy arriesgada" if volatilidad > 0.55 or nota < 0 else "Especulativa"
    if volatilidad > 0.60:
        return "Muy arriesgada"
    if volatilidad > 0.38 or nota < -0.15:
        return "Especulativa"
    if volatilidad > 0.25 or nota < 0.05:
        return "Volátil"
    if tipo == "fondo" and nota >= 0.15:
        return "Núcleo estable"
    return "Recomendada"


def nivel(x):
    if x is None:
        return "Sin previsión"
    if x >= 0.15:
        return "Alta"
    if x >= 0.05:
        return "Media"
    if x >= 0:
        return "Baja"
    return "Negativa"


def historico(simbolo):
    h = yf.Ticker(simbolo).history(period="5y", auto_adjust=False)
    h = h[h["Close"].notna()]
    h.index = pd.to_datetime(h.index.date)
    return h


@st.cache_data(ttl=3600, show_spinner="Actualizando cotizaciones y noticias...")
def analizar():
    resultado = {}
    for nombre, (simbolo, tipo, explicacion, tema) in ACTIVOS.items():
        try:
            h = historico(simbolo)
            precios = h["Close"]
            if len(precios) < 260:
                continue
            actual = float(precios.iloc[-1])
            un_ano = 365 if tipo == "cripto" else 252
            ultimo = actual / float(precios.iloc[-min(un_ano, len(precios))]) - 1
            volatilidad = float(precios.pct_change().tail(un_ano // 2).std()) * un_ano ** 0.5
            tendencia = max(-1.0, min(1.0, (actual / float(precios.tail(200).mean()) - 1) * 4))
            nota = (0.4 * tendencia + 0.3 * animo(titulares_en_ingles(tema + " news"))
                    + 0.3 * animo(titulares_en_ingles(tema + " analyst forecast")))
        except Exception:
            continue
        posible, fuente = ultimo, "lo que hizo en el último año"
        if tipo == "empresa":
            try:
                info = yf.Ticker(simbolo).info
                if info.get("targetMeanPrice") and info.get("currentPrice"):
                    posible = info["targetMeanPrice"] / info["currentPrice"] - 1
                    fuente = "la previsión media de analistas a 12 meses"
            except Exception:
                pass
        resultado[nombre] = {
            "tipo": tipo, "explicacion": explicacion, "precio": actual,
            "moneda": "$" if tipo == "empresa" and "." not in simbolo else "€",
            "dia": actual / float(precios.iloc[-2]) - 1,
            "categoria": clasificar(tipo, volatilidad, nota), "nota": nota,
            "volatilidad": volatilidad, "posible": posible, "fuente": fuente,
            "precios": precios, "titulares": [],
            "splits": h["Stock Splits"] if "Stock Splits" in h else precios * 0,
        }
    return resultado


@st.cache_data(ttl=3600)
def cambio_dolar():
    return historico("EURUSD=X")["Close"]


def en_fecha(serie, dia):
    anteriores = serie[serie.index <= pd.Timestamp(dia)]
    return float(anteriores.iloc[-1]) if len(anteriores) else float(serie.iloc[0])


def datos_de(compra):
    """Los datos del activo, aunque sea una empresa añadida con el buscador."""
    if compra["activo"] in datos:
        return datos[compra["activo"]]
    h = historico(compra["simbolo"])
    precios = h["Close"].dropna()
    volatilidad = float(precios.pct_change().tail(126).std()) * (252 ** 0.5)
    return {"tipo": "empresa", "explicacion": "Empresa añadida con el buscador",
            "precio": float(precios.iloc[-1]), "moneda": "$" if "." not in compra["simbolo"] else "€",
            "dia": 0.0, "categoria": clasificar("empresa", volatilidad, 0.0), "nota": 0.0,
            "volatilidad": volatilidad, "posible": None, "fuente": "el precio de hoy",
            "precios": precios, "titulares": [],
            "splits": h["Stock Splits"] if "Stock Splits" in h else precios * 0}


def valorar(compra, d):
    """Cuánto vale hoy una compra, en euros."""
    cambio_compra = cambio_hoy = 1.0
    if d["moneda"] == "$":
        cambio = cambio_dolar()
        cambio_compra, cambio_hoy = en_fecha(cambio, compra["fecha"]), float(cambio.iloc[-1])
    acciones = compra["euros"] * cambio_compra / compra["precio"]
    for factor in d["splits"][d["splits"].index > pd.Timestamp(compra["fecha"])]:
        if factor > 0:
            acciones *= float(factor)
    return acciones, acciones * d["precio"] / cambio_hoy


def grafica(nombre, d, dias, compras):
    serie = d["precios"][d["precios"].index >= d["precios"].index[-1] - pd.Timedelta(days=dias)]
    tabla = pd.DataFrame({"Fecha": serie.index, "Precio": serie.values})
    escala = alt.Scale(zero=False)
    capa = alt.Chart(tabla).mark_line(color="#E24C9B", strokeWidth=2).encode(
        x=alt.X("Fecha:T", title=None),
        y=alt.Y("Precio:Q", scale=escala, title=f"Precio ({d['moneda']})"),
        tooltip=["Fecha:T", alt.Tooltip("Precio:Q", format=",.2f")])
    mias = [c["precio"] for c in compras if c["activo"] == nombre]
    if mias:
        capa += alt.Chart(pd.DataFrame({"Precio": mias})).mark_rule(
            color="#D9B65A", strokeDash=[6, 4], strokeWidth=2).encode(y=alt.Y("Precio:Q", scale=escala))
    st.altair_chart(capa, theme=None)
    cambio = serie.iloc[-1] / serie.iloc[0] - 1
    st.markdown(f"En este periodo el precio ha **{'subido' if cambio >= 0 else 'bajado'} un {abs(cambio):.1%}**.")
    if mias:
        st.caption("Las líneas doradas marcan el precio al que compraste.")


@st.dialog("Ficha de la empresa", width="large")
def ficha(nombre, d, compras=None):
    if compras is None:
        compras = st.session_state.get("compras") or []
    st.subheader(nombre)
    st.write(d["explicacion"])
    a, b, c, e = st.columns(4)
    a.metric("Precio", precio_txt(d["precio"], d["moneda"]), f"{d['dia']:+.2%} hoy")
    b.metric("Clasificación", d["categoria"])
    c.metric("Rentabilidad posible", nivel(d["posible"]),
             None if d["posible"] is None else f"{d['posible']:+.0%}", delta_color="off")
    e.metric("Volatilidad anual", f"{d['volatilidad']:.0%}")
    st.caption(f"{CATEGORIAS[d['categoria']][1]}. La rentabilidad se basa en {d['fuente']} y no está garantizada.")
    periodo = st.radio("Periodo del gráfico", list(DIAS), index=3, horizontal=True)
    grafica(nombre, d, DIAS[periodo], compras)
    st.markdown("#### Noticias")
    lista = noticias_es(nombre, d["tipo"])
    if not lista:
        st.info("No hay noticias recientes en español sobre esta empresa.")
    for n in lista:
        with st.container(border=True):
            st.markdown(f"**{escape(n['titulo'])}**")
            st.caption(n["fecha"].strftime("%d/%m/%Y"))
            st.text(n["resumen"] or "Esta fuente no ofrece resumen.")
            if n["enlace"].startswith("http"):
                st.link_button("Leer completa", n["enlace"])


@st.cache_data(ttl=6 * 3600, show_spinner="Buscando empresas...")
def buscar_empresas(texto, regiones, sector, solo_dividendo, tamano):
    condiciones = [EquityQuery("eq", ["region", list(regiones)])]
    if sector != "Todos":
        condiciones.append(EquityQuery("eq", ["sector", SECTORES[sector]]))
    if texto.strip():
        condiciones.append(EquityQuery("contains", ["longname", texto.strip()]))
    if solo_dividendo:
        condiciones.append(EquityQuery("gt", ["forward_dividend_yield", 0.005]))
    if tamano != "Cualquiera":
        minimo = {"Grandes": 10_000_000_000, "Medianas": 2_000_000_000}.get(tamano, 0)
        maximo = {"Medianas": 10_000_000_000, "Pequeñas": 2_000_000_000}.get(tamano)
        condiciones.append(EquityQuery("gt", ["intradaymarketcap", minimo]))
        if maximo:
            condiciones.append(EquityQuery("lt", ["intradaymarketcap", maximo]))
    try:
        tabla = screen(EquityQuery("and", condiciones), size=25)
    except Exception:
        return None
    if tabla is None or tabla.empty:
        return tabla
    columnas = [c for c in ("symbol", "shortName", "longName", "exchange", "sector",
                            "marketCap", "regularMarketPrice") if c in tabla.columns]
    return tabla[columnas]


@st.cache_data(ttl=6 * 3600)
def perfil_empresa(simbolo):
    base = simbolo.split(".")[0]
    paises = {"MC": "es-ES", "DE": "de-DE", "F": "de-DE", "PA": "fr-FR", "MI": "it-IT",
              "AS": "nl-NL", "L": "en-GB", "TO": "en-CA"}
    locale = paises.get(simbolo.split(".")[1].upper(), "en-US") if "." in simbolo else "en-US"
    h = yf.Ticker(simbolo).history(period="5y", locale=locale)
    return base, h, f"https://finance.yahoo.com/quote/{base}"


def fila(nombre, d, clave, compras):
    color = CATEGORIAS[d["categoria"]][0]
    with st.container(border=True):
        izq, der = st.columns([4, 1])
        izq.markdown(
            f"""<div class="nombre">{escape(nombre)}</div>
            <div class="suave">{escape(d['explicacion'])}</div>
            <div><span class="chapa" style="color:{color};border-color:{color}">{d['categoria']}</span>
            <span class="suave">Precio</span> <b>{precio_txt(d['precio'], d['moneda'])}</b>
            &nbsp;·&nbsp; <span class="suave">Posible rentabilidad</span> <b>{nivel(d['posible'])}</b></div>""",
            unsafe_allow_html=True)
        if der.button("Abrir ficha", key=clave + nombre):
            ficha(nombre, d, compras)


def guardar_compras():
    st.session_state.guardado = json.dumps(st.session_state.compras)


almacen = st.components.v2.component("almacen", js="""
export default function({ data, setTriggerValue }) {
  const clave = "pzynversor_compras";
  if (data.guardar === null) {
    setTriggerValue("cargado", window.localStorage.getItem(clave) || "[]");
  } else {
    window.localStorage.setItem(clave, data.guardar);
  }
}""")


def guardar_juego():
    st.session_state.guardado = json.dumps({"compras": st.session_state.compras,
                                            "juego": st.session_state.get("mejor", 0)})




# ---------------------------------------------------------------- InvGame
PIEZAS = [("Microsoft", "#B0367F"), ("Apple", "#8E5FC0"), ("Nvidia", "#A8821F"),
          ("Amazon", "#C4642A"), ("Alphabet", "#9E4A3C"), ("Tesla", "#E24C9B"),
          ("Bitcoin", "#D9B65A"), ("Ethereum", "#6C5CE7"), ("Inditex", "#4F7A52"),
          ("Santander", "#8C2F4A")]
# Cada forma ocupa 4 huecos de una rejilla de 6 columnas
FORMAS = {
    "Barra horizontal": [0, 1, 2, 3],
    "Barra vertical": [0, 6, 12, 18],
    "Cuadrado": [0, 1, 6, 7],
    "Escalón": [0, 1, 7, 8],
    "Larga": [0, 1, 6, 12],
}


def pintar_tablero(tablero, piezas):
    celdas = ['<div class="tablero">']
    for c in tablero:
        if c is None:
            celdas.append('<div class="celda vacia"></div>')
        else:
            logo, color = piezas[c]
            celdas.append(f'<div class="celda" style="border-color:{color};color:{color}">{logo[:2].upper()}</div>')
    celdas.append("</div>")
    st.markdown("".join(celdas), unsafe_allow_html=True)


def lineas_completas(tablero):
    filas = 0
    for f in range(5):
        trozo = tablero[f * 6:f * 6 + 6]
        if None not in trozo and len(set(trozo)) == 1:
            filas += 1
            for i in range(6):
                tablero[f * 6 + i] = None
    return filas


def hay_sitio(tablero, forma, columna):
    return all(tablero[h] is None and (h % 6) + (columna % 6) <= 5
               for h in [h + columna for h in forma] if h < 30)


def generar_piezas():
    return [random.randrange(len(PIEZAS)) for _ in range(3)]


st.set_page_config(page_title="PZYNVERSOR", page_icon="📈", layout="wide")
st.markdown("""<style>
.marca{display:flex;align-items:baseline;gap:12px;border-bottom:1px solid #2A2A33;padding-bottom:10px;
 margin-bottom:18px}
.logo{font-family:Georgia,serif;font-size:1.5rem;font-weight:700;color:#E8E4DA;letter-spacing:.06em}
.logo .mono{display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;
 margin-right:10px;border:1px solid #D9B65A;border-radius:6px;color:#D9B65A;font-size:.95rem}
.lema{font-size:.72rem;letter-spacing:.24em;color:#8A8794;text-transform:uppercase}
.panel{background:linear-gradient(135deg,#141419,#1E1E26);border:1px solid #2E2E38;
 border-left:3px solid #E24C9B;border-radius:8px;padding:16px 20px;margin-bottom:14px}
.cifra{font-family:Georgia,serif;font-size:2rem;color:#F3EFE6}
.detalle{color:#C9A54E;font-size:.85rem}
.nombre{font-family:Georgia,serif;font-size:1.05rem;font-weight:700;color:#EFEBE2}
.suave{font-size:.8rem;color:#8F8C99}
.chapa{border:1px solid;border-radius:3px;padding:1px 8px;margin-right:8px;font-size:.74rem;font-weight:700}
</style>

.tablero{display:grid;grid-template-columns:repeat(6,44px);grid-gap:6px;justify-content:center;
 margin:14px 0}
.celda{width:44px;height:44px;display:flex;align-items:center;justify-content:center;
 font-family:Georgia,serif;font-size:.72rem;font-weight:700;border:1px solid #2E2E38;border-radius:6px;
 background:#17171C}
.celda.vacia{background:#101015;border-style:dashed;opacity:.5}
<div class="marca"><span class="logo"><span class="mono">P</span>PZYNVERSOR</span>
<span class="lema">Análisis · Cartera · Seguimiento</span></div>""", unsafe_allow_html=True)

with st.sidebar:
    seccion = st.radio("Menú", ["◧  Cartera", "▤  Buscador", "◆  Mercado", "₿  Criptomonedas",
                                "▨  InvGame", "?  Ayuda"])

if "compras" not in st.session_state:
    respuesta = almacen(data={"guardar": None}, key="almacen", on_cargado_change=lambda: None)
    if respuesta.cargado is not None:
        try:
            cargado = json.loads(respuesta.cargado)
        except ValueError:
            cargado = {}
        if isinstance(cargado, list):
            cargado = {"compras": cargado}
        st.session_state.compras = cargado.get("compras", [])
        st.session_state.mejor = int(cargado.get("juego", 0))
        st.rerun()
else:
    almacen(data={"guardar": json.dumps({"compras": st.session_state.compras,
                                         "juego": st.session_state.get("mejor", 0)})}, key="almacen",
            on_cargado_change=lambda: None)

datos = analizar()
if not datos:
    analizar.clear()
    st.error("No se han podido descargar datos. Prueba más tarde.")
    st.stop()
compras = st.session_state.get("compras")

# --- Dinero del inversor y su evolución ---
invertido = valor = 0.0
valoradas, sin_datos = [], False
for i, compra in enumerate(compras or []):
    try:
        acciones, hoy = valorar(compra, datos_de(compra))
    except Exception:
        sin_datos = True
        continue
    invertido += compra["euros"]
    valor += hoy
    valoradas.append((i, compra, acciones, hoy))
ganancia = valor - invertido
porcentaje = ganancia / invertido if invertido else 0

if seccion.startswith("◧"):
    st.markdown(f"""<div class="panel"><div class="suave">Valor de tu cartera hoy</div>
    <div class="cifra">{euros(valor)}</div>
    <div class="detalle">Invertido {euros(invertido)} · {'Ganas' if ganancia >= 0 else 'Pierdes'}
    {euros(abs(ganancia))} ({porcentaje:+.1%})</div></div>""", unsafe_allow_html=True)
    if sin_datos:
        st.warning("Falta el precio de alguna compra: la cifra no la incluye.")

if st.button("Actualizar precios"):
    st.cache_data.clear()
    st.rerun()

orden = list(CATEGORIAS)
todos = sorted(datos.items(), key=lambda x: (orden.index(x[1]["categoria"]), -x[1]["nota"]))

if seccion.startswith("◧"):
    if compras:
        # Evolución de toda la cartera: cuánto valdría en cada fecha del último año
        cambio = cambio_dolar()
        dias = cambio.index[-365:]
        historial = []
        for dia in dias:
            total = 0.0
            for _, compra, _, _ in valoradas:
                d = datos_de(compra)
                if pd.Timestamp(compra["fecha"]) > dia:
                    continue
                serie = d["precios"][d["precios"].index <= dia]
                if not len(serie):
                    continue
                factor = en_fecha(cambio, compra["fecha"]) if d["moneda"] == "$" else 1.0
                acciones = compra["euros"] * factor / compra["precio"]
                for f in d["splits"][(d["splits"].index > pd.Timestamp(compra["fecha"]))
                                     & (d["splits"].index <= dia)]:
                    if f > 0:
                        acciones *= float(f)
                total += acciones * float(serie.iloc[-1]) / (float(cambio[dia]) if d["moneda"] == "$" else 1.0)
            historial.append({"Fecha": dia, "Valor": total})
        tabla = pd.DataFrame(historial)
        tabla["Invertido"] = [sum(c["euros"] for _, c, _, _ in valoradas
                                  if pd.Timestamp(c["fecha"]) <= f) for f in tabla["Fecha"]]
        base = alt.Chart(tabla).encode(x=alt.X("Fecha:T", title=None))
        capa = (base.mark_area(color="#E24C9B", opacity=0.18, line={"color": "#E24C9B", "strokeWidth": 2})
                .encode(y=alt.Y("Valor:Q", title="Euros"), tooltip=["Fecha:T",
                        alt.Tooltip("Valor:Q", format=",.2f")])
                + base.mark_line(color="#D9B65A", strokeDash=[6, 4])
                .encode(y=alt.Y("Invertido:Q", title="Euros")))
        st.altair_chart(capa, theme=None)
        st.caption("En rosa, lo que vale tu cartera. En dorado, el dinero que has ido metiendo.")

    with st.expander("Registrar una compra", expanded=not compras):
        buscado = None
        with st.expander("La empresa no está en la lista: buscarla en todo el mercado"):
            st.caption("Revolut no publica su catálogo, así que busca la empresa aquí y comprueba "
                       "después en la app que puedes comprarla.")
            col1, col2 = st.columns(2)
            texto = col1.text_input("Nombre o parte del nombre")
            regiones = col2.multiselect("Mercados", list(REGIONES), default=["Estados Unidos", "España"])
            col3, col4, col5 = st.columns(3)
            sector = col3.selectbox("Sector", ["Todos"] + list(SECTORES))
            tamano = col4.selectbox("Tamaño", ["Cualquiera", "Grandes", "Medianas", "Pequeñas"])
            dividendo = col5.checkbox("Con dividendo")
            if st.button("Buscar"):
                if not regiones:
                    st.warning("Elige al menos un mercado.")
                else:
                    resultados = buscar_empresas(texto, [c for r in regiones for c in REGIONES[r]],
                                                 sector, dividendo, tamano)
                    if resultados is None:
                        st.error("La búsqueda no ha funcionado. Prueba otra vez en un rato.")
                    elif resultados.empty:
                        st.warning("No he encontrado nada con esos filtros.")
                    else:
                        etiquetas = {f"{r['symbol']} · {r.get('longName') or r.get('shortName')} "
                                     f"({r.get('exchange', '')})": r["symbol"]
                                     for _, r in resultados.iterrows()}
                        elegida = st.selectbox("Elige una empresa", list(etiquetas))
                        if st.button("Usar esta empresa"):
                            st.session_state.elegida = etiquetas[elegida]
                            st.rerun()
            buscado = st.session_state.get("elegida")

        if buscado:
            simbolo, nombre_libre = buscado, buscado
            base, h, enlace = perfil_empresa(simbolo)
            st.info(f"Empresa elegida: {base}. Comprueba en Revolut que puedes comprarla.")
            st.link_button("Ver su cotización", enlace)
        else:
            activo = st.selectbox("¿Qué compraste?", list(datos))
            simbolo, nombre_libre = None, activo
        if simbolo is None:
            d = datos[activo]
        else:
            d = {"precios": h["Close"].dropna(), "moneda": "$" if "." not in simbolo else "€"}
        dia = st.date_input("¿Qué día?", date.today(), max_value=date.today(),
                            min_value=d["precios"].index[0].date(), format="DD/MM/YYYY")
        cantidad = st.number_input("¿Cuántos euros invertiste? (sin la comisión)", min_value=1.0, value=20.0)
        sugerido = en_fecha(d["precios"], dia)
        for factor in d["splits"][d["splits"].index > pd.Timestamp(dia)] if "splits" in d else []:
            if factor > 0:
                sugerido *= float(factor)
        precio = st.number_input(f"Precio por acción al que compraste ({d['moneda']})", min_value=0.01,
                                 value=round(sugerido, 2), key=f"precio_{nombre_libre}_{dia}")
        st.caption("Te propongo el precio de cierre de ese día. Cámbialo por el que te muestre Revolut.")
        if st.button("Guardar compra", type="primary"):
            compra = {"activo": nombre_libre, "fecha": dia.isoformat(), "euros": cantidad, "precio": precio}
            if simbolo is not None:
                compra["simbolo"] = simbolo
                st.session_state.pop("elegida", None)
            compras.append(compra)
            guardar_compras()
            st.rerun()

    st.markdown("#### Compré a…")
    if not compras:
        st.info("Todavía no has registrado ninguna compra.")
    for i, compra, acciones, hoy in valoradas:
        d = datos_de(compra)
        with st.container(border=True):
            st.markdown(f'<div class="nombre">{escape(compra["activo"])}</div>', unsafe_allow_html=True)
            st.caption(f"Comprado el {date.fromisoformat(compra['fecha']):%d/%m/%Y} · {acciones:.4f} acciones")
            a, b, c = st.columns(3)
            a.metric("Compré a", precio_txt(compra["precio"], d["moneda"]))
            b.metric("Precio ahora", precio_txt(d["precio"], d["moneda"]))
            c.metric("Vale hoy", euros(hoy), f"{hoy / compra['euros'] - 1:+.1%}")
            x, y = st.columns(2)
            if x.button("Abrir ficha", key=f"ver{i}"):
                ficha(compra["activo"], d, compras)
            if y.button("Borrar", key=f"borrar{i}"):
                compras.pop(i)
                guardar_compras()
                st.rerun()

    with st.expander("Copia de seguridad"):
        st.download_button("Descargar mis compras", json.dumps(compras), "mis_compras.json")
        archivo = st.file_uploader("Recuperar una copia", type="json")
        if archivo and st.button("Recuperar (sustituye la lista)"):
            try:
                nuevas = [{"activo": str(c["activo"]), "fecha": date.fromisoformat(c["fecha"]).isoformat(),
                           "euros": float(c["euros"]), "precio": float(c["precio"]), **(
                               {"simbolo": str(c["simbolo"])} if c.get("simbolo") else {})}
                          for c in json.loads(archivo.getvalue())]
            except (ValueError, KeyError, TypeError):
                st.error("Ese archivo no es una copia válida.")
            else:
                st.session_state.compras = nuevas
                guardar_compras()
                st.rerun()

elif seccion.startswith("▤"):
    st.markdown("### Buscador de empresas")
    st.caption("Encuentra acciones de los principales mercados y ábrelas para ver su ficha.")
    col1, col2 = st.columns(2)
    texto = col1.text_input("Nombre de la empresa")
    regiones = col2.multiselect("Mercados", list(REGIONES), default=["Estados Unidos", "España"])
    col3, col4, col5 = st.columns(3)
    sector = col3.selectbox("Sector", ["Todos"] + list(SECTORES), key="sec2")
    tamano = col4.selectbox("Tamaño", ["Cualquiera", "Grandes", "Medianas", "Pequeñas"], key="tam2")
    dividendo = col5.checkbox("Con dividendo", key="div2")
    if st.button("Buscar", type="primary"):
        if not regiones:
            st.warning("Elige al menos un mercado.")
        else:
            resultados = buscar_empresas(texto, [c for r in regiones for c in REGIONES[r]],
                                         sector, dividendo, tamano)
            if resultados is None:
                st.error("La búsqueda no ha funcionado. Prueba otra vez en un rato.")
            elif resultados.empty:
                st.warning("No he encontrado nada con esos filtros.")
            else:
                st.session_state.resultados = resultados
    tabla = st.session_state.get("resultados")
    if tabla is not None and not tabla.empty:
        for _, r in tabla.iterrows():
            with st.container(border=True):
                izq, der = st.columns([4, 1])
                nombre = r.get("longName") or r.get("shortName") or r["symbol"]
                izq.markdown(f'<div class="nombre">{escape(str(nombre))}</div>'
                             f'<div class="suave">{r["symbol"]} · {r.get("exchange", "")}'
                             f'{" · " + str(r.get("sector")) if r.get("sector") else ""}</div>',
                             unsafe_allow_html=True)
                if r.get("regularMarketPrice"):
                    izq.markdown(f"Precio aproximado: **{r['regularMarketPrice']:,.2f}**")
                if der.button("Abrir ficha", key=f"b{r['symbol']}"):
                    simbolo = r["symbol"]
                    base, h, enlace = perfil_empresa(simbolo)
                    d = datos_de({"activo": base, "simbolo": simbolo, "fecha": "2000-01-01",
                                  "euros": 1, "precio": 1})
                    ficha(base, d, compras)

elif seccion.startswith("◆"):
    fondos = [x for x in todos if x[1]["tipo"] == "fondo"]
    if fondos:
        nombre, d = max(fondos, key=lambda x: x[1]["nota"])
        if d["categoria"] in ("Núcleo estable", "Recomendada"):
            st.success(f"Idea para tus 20 € de este mes: **{nombre}**")
        else:
            st.warning("Hoy ningún fondo da señales claras. No hay prisa por comprar.")
    filtro = st.multiselect("Filtrar por clasificación", orden, placeholder="Todas")
    que = st.radio("Mostrar", ["Todo", "Fondos", "Empresas"], horizontal=True)
    for nombre, d in todos:
        if (d["tipo"] != "cripto" and (not filtro or d["categoria"] in filtro)
                and (que == "Todo" or d["tipo"] + "s" == que.lower())):
            fila(nombre, d, "m", compras)

elif seccion.startswith("₿"):
    st.warning("Las criptomonedas son muy arriesgadas. Usa solo dinero que puedas perder entero.")
    for nombre, d in todos:
        if d["tipo"] == "cripto":
            fila(nombre, d, "c", compras)

elif seccion.startswith("▨"):
    st.markdown("### InvGame")
    st.caption("Elige forma, logo y columna, y coloca la pieza. Completa una fila entera con "
               "el mismo logo y la fila se vacía y suma 60 puntos de golpe.")
    if "tablero" not in st.session_state:
        st.session_state.tablero = [None] * 30
        st.session_state.piezas = generar_piezas()
    tablero, piezas = st.session_state.tablero, st.session_state.piezas

    col1, col2, col3 = st.columns(3)
    forma_elegida = col1.selectbox("Forma de la pieza", list(FORMAS))
    logo_elegido = col2.selectbox("Logo", [p[0] for p in PIEZAS])
    columna = col3.selectbox("Columna (1 = izquierda)", list(range(1, 7)))
    accion = st.columns(3)
    colocar = accion[0].button("Colocar pieza", type="primary")
    nueva = accion[1].button("Piezas nuevas")
    vaciar = accion[2].button("Vaciar tablero")

    forma = [h + columna - 1 for h in FORMAS[forma_elegida]]
    if colocar:
        if hay_sitio(tablero, FORMAS[forma_elegida], columna - 1):
            indice = [p[0] for p in PIEZAS].index(logo_elegido)
            for h in forma:
                if h < 30:
                    tablero[h] = indice
            st.session_state.filas = lineas_completas(tablero)
        else:
            st.warning("Ahí no cabe la pieza. Prueba otra columna.")
    if nueva:
        st.session_state.piezas = generar_piezas()
    if vaciar:
        st.session_state.tablero = [None] * 30
        st.session_state.filas = 0

    pintar_tablero(tablero, PIEZAS)
    ocupadas = sum(1 for c in tablero if c is not None)
    puntos = ocupadas * 10 + int(st.session_state.get("filas", 0)) * 60
    mejor = max(int(st.session_state.get("mejor", 0)), puntos)
    a, b, c = st.columns(3)
    a.metric("Puntos", puntos)
    b.metric("Récord", mejor)
    c.metric("Filas completas", int(st.session_state.get("filas", 0)))
    if puntos > int(st.session_state.get("mejor", 0)):
        st.session_state.mejor = mejor
        guardar_juego()
    st.caption("Sugerencia: las piezas que llevan tu empresa favorita valen lo mismo que las demás. "
               "Lo importante es dejar huecos para la siguiente forma.")

else:
    for categoria, (_, texto) in CATEGORIAS.items():
        st.markdown(f"**{categoria}:** {texto.lower()}.")
    st.markdown("""
**Fondo:** un paquete con muchas empresas. Si una va mal, las otras compensan.

**Acción:** un trocito de una empresa.

**Rentabilidad posible:** cuánto podría crecer el dinero. No es una promesa.

**Volatilidad:** cuánto se mueve el precio. Más volatilidad, más riesgo.

**Tu dinero hoy:** lo que valdrían tus compras al último precio, sin comisiones ni impuestos.

Los dieciséis activos analizados son los de la lista fija de la app. Con el buscador puedes
encontrar cualquier otra acción de los mercados disponibles y añadirla a tu cartera.

Esta app orienta, pero no es un asesor profesional. Puedes perder dinero.
""")
