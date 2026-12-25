from html import escape
from urllib.parse import quote_plus

import feedparser
import pandas as pd
import streamlit as st
import yfinance as yf
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

# Si quieres que algo salga siempre en "Invertidos", escríbelo aquí. Ej: ["Apple", "Inditex"]
MIS_INVERSIONES = []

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

# categoría: (icono, color, explicación)
CATEGORIAS = {
    "Muy recomendada": ("🌟", "#1B7F4B", "Variada o tranquila, y con buenas señales"),
    "Recomendada": ("✅", "#5E9C3A", "Buena opción, con algún altibajo"),
    "Cierto Riesgo": ("🟡", "#C99A1E", "Puede subir o bajar bastante"),
    "Bastante Riesgo": ("🟠", "#D2691E", "Muchos altibajos o malas señales"),
    "Locura": ("🔥", "#B23A2E", "Puedes perder mucho en poco tiempo"),
}
analizador = SentimentIntensityAnalyzer()


def noticias(consulta):
    url = ("https://news.google.com/rss/search?q=" + quote_plus(consulta + " when:7d")
           + "&hl=en-US&gl=US&ceid=US:en")
    return feedparser.parse(url).entries[:12]


def animo(entradas):
    if not entradas:
        return 0.0
    return sum(analizador.polarity_scores(e.title)["compound"] for e in entradas) / len(entradas)


def clasificar(tipo, volatilidad, nota):
    if tipo == "cripto":
        return "Locura" if volatilidad > 0.55 or nota < 0 else "Bastante Riesgo"
    if volatilidad > 0.60:
        return "Locura"
    if volatilidad > 0.38 or nota < -0.15:
        return "Bastante Riesgo"
    if volatilidad > 0.25 or nota < 0.05:
        return "Cierto Riesgo"
    # Una sola empresa nunca es "Muy recomendada": no está diversificada
    if tipo == "fondo" and nota >= 0.15:
        return "Muy recomendada"
    return "Recomendada"


def nivel_rentabilidad(x):
    if x is None:
        return "Sin datos"
    if x >= 0.15:
        return "Alta 🚀"
    if x >= 0.05:
        return "Media 📈"
    if x >= 0:
        return "Baja 🐢"
    return "Negativa 📉"


@st.cache_data(ttl=6 * 3600, show_spinner="Contando monedas y leyendo noticias... 💰")
def analizar():
    resultado = {}
    for nombre, (simbolo, tipo, explicacion, tema) in ACTIVOS.items():
        try:
            ticker = yf.Ticker(simbolo)
            precios = ticker.history(period="2y")["Close"].dropna()
        except Exception:
            continue
        if len(precios) < 260:
            continue
        actual = float(precios.iloc[-1])
        un_ano = 365 if tipo == "cripto" else 252
        ultimo_ano = actual / float(precios.iloc[-un_ano]) - 1 if len(precios) >= un_ano else None
        volatilidad = float(precios.pct_change().tail(un_ano // 2).std()) * un_ano ** 0.5
        tendencia = max(-1.0, min(1.0, (actual / float(precios.tail(200).mean()) - 1) * 4))

        prensa = noticias(tema + " news")
        expertos = noticias(tema + " analyst forecast")
        nota = 0.4 * tendencia + 0.3 * animo(prensa) + 0.3 * animo(expertos)

        # En empresas usamos el precio objetivo medio de los analistas
        posible, fuente = ultimo_ano, "lo que hizo en el último año"
        if tipo == "empresa":
            try:
                info = ticker.info
                objetivo = info.get("targetMeanPrice")
                precio = info.get("currentPrice")
                if objetivo and precio:
                    posible, fuente = objetivo / precio - 1, "previsión de analistas a 12 meses"
            except Exception:
                pass

        resultado[nombre] = {
            "tipo": tipo, "explicacion": explicacion, "precio": actual,
            "moneda": "$" if tipo == "empresa" and "." not in simbolo else "€",
            "categoria": clasificar(tipo, volatilidad, nota),
            "nota": nota, "posible": posible, "fuente": fuente,
            "historia": precios.tail(un_ano),
            "titulares": [(e.title, e.link) for e in prensa[:3] + expertos[:3]],
        }
    return resultado


def tarjeta(nombre, d):
    icono, color, texto = CATEGORIAS[d["categoria"]]
    posible = "—" if d["posible"] is None else f"{d['posible']:+.0%}"
    st.markdown(
        f"""<div class="tarjeta" style="border-left-color:{color}">
        <div class="nombre">{escape(nombre)}</div>
        <div class="suave">{escape(d['explicacion'])}</div>
        <span class="chapa" style="background:{color}">{icono} {d['categoria']}</span>
        <div>💶 Precio: <b>{d['precio']:,.2f} {d['moneda']}</b></div>
        <div>💰 Rentabilidad posible: <b>{nivel_rentabilidad(d['posible'])}</b> ({posible})</div>
        <div class="suave">Basada en {d['fuente']}. No está garantizada.</div>
        </div>""",
        unsafe_allow_html=True,
    )
    with st.expander("Ver gráfico y noticias"):
        st.caption(texto)
        st.line_chart(d["historia"], color="#C99A1E")
        for titulo, enlace in d["titulares"]:
            st.markdown(f"- [{titulo}]({enlace})")


def mostrar(lista):
    if not lista:
        st.info("No hay nada que mostrar aquí.")
    columnas = st.columns(2)
    for i, (nombre, d) in enumerate(lista):
        with columnas[i % 2]:
            tarjeta(nombre, d)


st.set_page_config(page_title="PZYNVERSOR", page_icon="💰", layout="centered")
st.markdown("""<style>
.cabecera{background:linear-gradient(135deg,#0F3D2E,#1B6B4A);color:#FFF6E0;
 padding:24px;border-radius:18px;border-bottom:5px solid #D4A72C;margin-bottom:16px}
.cabecera h1{color:#FFF6E0;margin:0;padding:0}
.tarjeta{background:#FFFDF7;color:#2B2418;border-left:8px solid;border-radius:14px;
 padding:14px 16px;margin:12px 0 6px;box-shadow:0 3px 10px rgba(80,60,20,.15);
 transition:transform .2s,box-shadow .2s}
.tarjeta:hover{transform:translateY(-4px);box-shadow:0 8px 18px rgba(80,60,20,.25)}
.nombre{font-size:1.15rem;font-weight:700}
.suave{font-size:.82rem;color:#6E6350}
.chapa{display:inline-block;color:#fff;border-radius:20px;padding:2px 12px;margin:8px 0;
 font-size:.85rem;font-weight:600}
</style>
<div class="cabecera"><h1>💰 PZYNVERSOR</h1>Tu dinero, paso a paso</div>""",
            unsafe_allow_html=True)

if st.button("🔄 Actualizar datos"):
    st.cache_data.clear()

datos = analizar()
if not datos:
    st.error("No se han podido descargar datos. Prueba más tarde.")
    st.stop()

# La lista de invertidos se guarda en la dirección de la página (?inv=...)
if "invertidos" not in st.session_state:
    guardados = st.query_params.get_all("inv") + MIS_INVERSIONES
    st.session_state.invertidos = [n for n in dict.fromkeys(guardados) if n in datos]
st.session_state.invertidos = [n for n in st.session_state.invertidos if n in datos]


def guardar():
    st.query_params["inv"] = st.session_state.invertidos


orden = list(CATEGORIAS)
todos = sorted(datos.items(), key=lambda x: (orden.index(x[1]["categoria"]), -x[1]["nota"]))
mios = st.session_state.invertidos
libres = [x for x in todos if x[0] not in mios]

pest_inicio, pest_mios, pest_cripto, pest_ayuda = st.tabs(
    ["🏠 Oportunidades", "💼 Invertidos", "🪙 Criptos", "❓ Ayuda"])

with pest_inicio:
    fondos = [x for x in todos if x[1]["tipo"] == "fondo"]
    if fondos:
        nombre, d = max(fondos, key=lambda x: x[1]["nota"])
        if d["categoria"] in ("Muy recomendada", "Recomendada"):
            st.success(f"💡 Idea para tus 20 € este mes: **{nombre}**")
        else:
            st.warning("💡 Hoy no hay ningún fondo con señales claras. No tengas prisa.")
    filtro = st.multiselect("Filtrar por categoría", orden,
                            format_func=lambda c: f"{CATEGORIAS[c][0]} {c}",
                            placeholder="Todas")
    que = st.radio("Mostrar", ["Todo", "Fondos", "Empresas"], horizontal=True)
    lista = [x for x in libres if x[1]["tipo"] != "cripto"
             and (not filtro or x[1]["categoria"] in filtro)
             and (que == "Todo" or x[1]["tipo"] + "s" == que.lower())]
    mostrar(lista)

with pest_mios:
    st.multiselect("¿En qué has invertido ya?", list(datos), key="invertidos",
                   on_change=guardar, placeholder="Elige una o varias")
    st.caption("Para no perder la lista, guarda esta página en favoritos después de elegir.")
    mostrar([x for x in todos if x[0] in mios])

with pest_cripto:
    st.warning("⚠️ Las criptos son muy arriesgadas. Usa solo dinero que puedas perder entero.")
    mostrar([x for x in libres if x[1]["tipo"] == "cripto"])

with pest_ayuda:
    for categoria, (icono, _, texto) in CATEGORIAS.items():
        st.markdown(f"{icono} **{categoria}:** {texto.lower()}.")
    st.markdown("""
**Fondo:** un paquete con muchas empresas. Si una va mal, las otras compensan.

**Rentabilidad posible:** cuánto podría crecer tu dinero. +10 % sobre 20 € serían 2 € más, antes de comisiones.

**Ojo:** esto es una orientación automática, no un consejo profesional. Puedes perder dinero.
""")
