import json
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

# categoría: (color, explicación)
CATEGORIAS = {
    "Muy recomendada": ("#1F5C43", "Fondo variado, con pocos altibajos y buenas señales"),
    "Recomendada": ("#4F7A52", "Buena opción, con algún altibajo"),
    "Cierto Riesgo": ("#9A7B24", "Puede subir o bajar bastante"),
    "Bastante Riesgo": ("#A35A26", "Muchos altibajos o malas señales"),
    "Locura": ("#8C2F27", "Puedes perder mucho en poco tiempo"),
}
# Regiones en las que Revolut suele tener acciones y fondos
REGIONES = {
    "Estados Unidos": ["us"],
    "España": ["es"],
    "Reino Unido": ["gb"],
    "Alemania": ["de"],
    "Francia": ["fr"],
    "Italia": ["it"],
    "Países Bajos": ["nl"],
    "Canadá": ["ca"],
}
SECTORES = {
    "Tecnología": "Technology",
    "Salud": "Healthcare",
    "Bancos": "Financial Services",
    "Energía": "Energy",
    "Industrial": "Industrials",
    "Consumo": "Consumer Cyclical",
    "Alimentación": "Consumer Defensive",
    "Comunicación": "Communication Services",
}

PERIODOS = {"1 mes": 30, "3 meses": 91, "6 meses": 182, "1 año": 365, "5 años": 1826}
analizador = SentimentIntensityAnalyzer()


def euros(x):
    return f"{x:,.2f} €".replace(",", "#").replace(".", ",").replace("#", ".")


def precio_txt(x, moneda):
    return euros(x).replace("€", moneda)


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


@st.cache_data(ttl=6 * 3600, show_spinner="Buscando empresas...")
def buscar_empresas(texto, regiones, sector, solo_dividendo, tamano):
    condiciones = [EquityQuery("eq", ["region", list(regiones)])]
    if sector != "Todos":
        condiciones.append(EquityQuery("eq", ["sector", SECTORES[sector]]))
    if texto.strip():
        condiciones.append(EquityQuery("or", [
            EquityQuery("contains", ["longname", texto.strip()]),
            EquityQuery("contains", ["intradaymarketcap", texto.strip()]),
        ]))
    if solo_dividendo:
        condiciones.append(EquityQuery("gt", ["forward_dividend_yield", 0.005]))
    if tamano != "Cualquiera":
        minimo = {"Grandes": 10_000_000_000, "Medianas": 2_000_000_000}.get(tamano, 0)
        maximo = {"Pequeñas": 2_000_000_000}.get(tamano)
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
                            "marketCap", "forwardDividendYield", "regularMarketPrice")
                if c in tabla.columns]
    return tabla[columnas]


def perfil_empresa(simbolo):
    base = simbolo.split(".")[0]
    paises = {"MC": "es-ES", "DE": "de-DE", "F": "de-DE", "PA": "fr-FR", "MI": "it-IT",
              "AS": "nl-NL", "L": "en-GB", "TO": "en-CA"}
    locale = paises.get(simbolo.split(".")[1].upper(), "en-US") if "." in simbolo else "en-US"
    h = yf.Ticker(simbolo).history(period="5y", locale=locale)
    return base, h, f"https://finance.yahoo.com/quote/{base}"


def clasificar(tipo, volatilidad, nota):
    if tipo == "cripto":
        return "Locura" if volatilidad > 0.55 or nota < 0 else "Bastante Riesgo"
    if volatilidad > 0.60:
        return "Locura"
    if volatilidad > 0.38 or nota < -0.15:
        return "Bastante Riesgo"
    if volatilidad > 0.25 or nota < 0.05:
        return "Cierto Riesgo"
    if tipo == "fondo" and nota >= 0.15:
        return "Muy recomendada"
    return "Recomendada"


def nivel(x):
    if x is None:
        return "Sin datos"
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
            "posible": posible, "fuente": fuente, "precios": precios,
            "splits": h["Stock Splits"] if "Stock Splits" in h else precios * 0,
        }
    return resultado


@st.cache_data(ttl=3600)
def cambio_dolar():
    """Cuántos dólares vale 1 euro, por fecha."""
    return historico("EURUSD=X")["Close"]


def en_fecha(serie, dia):
    anteriores = serie[serie.index <= pd.Timestamp(dia)]
    return float(anteriores.iloc[-1]) if len(anteriores) else float(serie.iloc[0])


def datos_de(compra):
    """Los datos del activo, aunque sea una empresa añadida con el buscador."""
    if compra["activo"] in datos:
        return datos[compra["activo"]]
    base, h, _ = perfil_empresa(compra["simbolo"])
    precios = h["Close"].dropna()
    actual = float(precios.iloc[-1])
    volatilidad = float(precios.pct_change().tail(126).std()) * (252 ** 0.5)
    return {"tipo": "empresa", "explicacion": "Empresa añadida con el buscador",
            "precio": actual, "moneda": "$" if "." not in compra["simbolo"] else "€",
            "dia": 0.0, "categoria": clasificar("empresa", volatilidad, 0.0), "nota": 0.0,
            "posible": None, "fuente": "el precio de hoy", "precios": precios,
            "splits": h["Stock Splits"] * 0 if "Stock Splits" in h else precios * 0}


def valorar(compra, d):
    """Devuelve cuánto vale hoy una compra, en euros."""
    cambio_compra = cambio_hoy = 1.0
    if d["moneda"] == "$":
        cambio = cambio_dolar()
        cambio_compra, cambio_hoy = en_fecha(cambio, compra["fecha"]), float(cambio.iloc[-1])
    acciones = compra["euros"] * cambio_compra / compra["precio"]
    # Si la empresa dividió sus acciones después de comprar, ahora tienes más
    for factor in d["splits"][d["splits"].index > pd.Timestamp(compra["fecha"])]:
        if factor > 0:
            acciones *= float(factor)
    return acciones, acciones * d["precio"] / cambio_hoy


def grafica(nombre, d, dias, compras):
    serie = d["precios"][d["precios"].index >= d["precios"].index[-1] - pd.Timedelta(days=dias)]
    tabla = pd.DataFrame({"Fecha": serie.index, "Precio": serie.values})
    escala = alt.Scale(zero=False)
    linea = alt.Chart(tabla).mark_line(color="#1F5C43", strokeWidth=2).encode(
        x=alt.X("Fecha:T", title=None),
        y=alt.Y("Precio:Q", scale=escala, title=f"Precio ({d['moneda']})"),
        tooltip=["Fecha:T", alt.Tooltip("Precio:Q", format=",.2f")])
    mias = [c["precio"] for c in compras if c["activo"] == nombre]
    if mias:
        linea += alt.Chart(pd.DataFrame({"Precio": mias})).mark_rule(
            color="#A8842C", strokeDash=[6, 4], strokeWidth=2).encode(y=alt.Y("Precio:Q", scale=escala))
    st.altair_chart(linea)
    cambio = serie.iloc[-1] / serie.iloc[0] - 1
    st.markdown(f"En este periodo el precio ha **{'subido' if cambio >= 0 else 'bajado'} un {abs(cambio):.1%}**.")
    if mias:
        st.caption("Las líneas doradas discontinuas marcan el precio al que compraste.")


@st.dialog("Ficha detallada", width="large")
def ficha(nombre, d, compras=None):
    if compras is None:
        compras = st.session_state.get("compras") or []
    st.subheader(nombre)
    st.write(d["explicacion"])
    a, b, c = st.columns(3)
    a.metric("Precio actual", precio_txt(d["precio"], d["moneda"]), f"{d['dia']:+.2%} hoy")
    b.metric("Clasificación", d["categoria"])
    c.metric("Rentabilidad posible", nivel(d["posible"]),
             "Sin previsión" if d["posible"] is None else f"{d['posible']:+.0%}", delta_color="off")
    st.caption(f"{CATEGORIAS[d['categoria']][1]}. La rentabilidad se basa en {d['fuente']} y no está garantizada.")
    periodo = st.radio("Periodo del gráfico", list(PERIODOS), index=3, horizontal=True)
    grafica(nombre, d, PERIODOS[periodo], compras)
    st.markdown("#### Noticias recientes")
    lista = noticias_es(nombre, d["tipo"])
    if not lista:
        st.info("No he encontrado noticias recientes en español.")
    for n in lista:
        with st.container(border=True):
            st.markdown(f"<b>{escape(n['titulo'])}</b>", unsafe_allow_html=True)
            st.caption(n["fecha"].strftime("%d/%m/%Y"))
            st.text(n["resumen"] or "Esta fuente no ofrece resumen.")
            if n["enlace"].startswith("http"):
                st.link_button("Leer la noticia completa", n["enlace"])


def fila(nombre, d, clave):
    color = CATEGORIAS[d["categoria"]][0]
    with st.container(border=True):
        izq, der = st.columns([4, 1])
        izq.markdown(
            f"""<div class="nombre">{escape(nombre)}</div>
            <div class="suave">{escape(d['explicacion'])}</div>
            <div><span class="chapa" style="color:{color};border-color:{color}">{d['categoria']}</span>
            Precio: <b>{precio_txt(d['precio'], d['moneda'])}</b> · Rentabilidad posible: <b>{nivel(d['posible'])}</b></div>""",
            unsafe_allow_html=True)
        if der.button("Ver ficha", key=clave + nombre):
            ficha(nombre)


# Guarda las compras en la memoria del navegador de tu móvil
almacen = st.components.v2.component("almacen", js="""
export default function({ data, setTriggerValue }) {
  const clave = "pzynversor_compras";
  if (data.guardar === null) {
    setTriggerValue("cargado", window.localStorage.getItem(clave) || "[]");
  } else {
    window.localStorage.setItem(clave, data.guardar);
  }
}""")

st.set_page_config(page_title="PZYNVERSOR", layout="centered")
st.markdown("""<style>
.marca{font-family:Georgia,serif;font-size:1.25rem;letter-spacing:.18em;color:#1F5C43;
 border-bottom:2px solid #A8842C;padding-bottom:6px;margin-bottom:14px}
.panel{background:#16382B;color:#F7F1E1;border-radius:10px;padding:18px 22px;margin-bottom:14px}
.panel .cifra{font-family:Georgia,serif;font-size:2.1rem}
.panel .detalle{color:#E3CF98;font-size:.9rem}
.nombre{font-family:Georgia,serif;font-size:1.05rem;font-weight:700}
.suave{font-size:.82rem;opacity:.7;margin-bottom:6px}
.chapa{border:1px solid;border-radius:4px;padding:1px 8px;margin-right:8px;font-size:.78rem;font-weight:700}
</style><div class="marca">PZYNVERSOR</div>""", unsafe_allow_html=True)

if "compras" not in st.session_state:
    respuesta = almacen(data={"guardar": None}, key="almacen", on_cargado_change=lambda: None)
    if respuesta.cargado is not None:
        try:
            st.session_state.compras = json.loads(respuesta.cargado)
        except ValueError:
            st.session_state.compras = []
        st.rerun()
else:
    almacen(data={"guardar": json.dumps(st.session_state.compras)}, key="almacen",
            on_cargado_change=lambda: None)

datos = analizar()
if not datos:
    analizar.clear()
    st.error("No se han podido descargar datos. Prueba más tarde.")
    st.stop()
compras = st.session_state.get("compras")

# Dinero del inversor, arriba del todo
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
st.markdown(
    f"""<div class="panel"><div class="detalle">Tu dinero hoy</div><div class="cifra">{euros(valor)}</div>
    <div class="detalle">Has invertido {euros(invertido)} · {'Ganas' if ganancia >= 0 else 'Pierdes'}
    {euros(abs(ganancia))} ({porcentaje:+.1%})</div></div>""", unsafe_allow_html=True)
if sin_datos:
    st.warning("Falta el precio de alguna compra: la cifra de arriba no la incluye.")

if st.button("Actualizar precios"):
    st.cache_data.clear()
    st.rerun()

orden = list(CATEGORIAS)
todos = sorted(datos.items(), key=lambda x: (orden.index(x[1]["categoria"]), -x[1]["nota"]))
p_cartera, p_mercado, p_cripto, p_ayuda = st.tabs(["Mi cartera", "Mercado", "Criptomonedas", "Ayuda"])

with p_cartera:
    if compras is None:
        st.info("Cargando tus compras...")
    else:
        with st.expander("Añadir una compra", expanded=not compras):
            buscado = None

            with st.expander("No encuentro la empresa: buscarla en todo el mercado"):
                st.caption("Puedes encontrar acciones que no estén en la lista, como las que ofrecen "
                           "acción fraccionada en Revolut desde 1 €.")
                col1, col2 = st.columns(2)
                texto = col1.text_input("Nombre o parte del nombre")
                regiones = col2.multiselect("Mercados", list(REGIONES), default=["Estados Unidos", "España"])
                col3, col4, col5 = st.columns([2, 1, 1])
                sector = col3.selectbox("Sector", ["Todos"] + list(SECTORES))
                tamano = col4.selectbox("Tamaño", ["Cualquiera", "Grandes", "Medianas", "Pequeñas"])
                dividendo = col5.checkbox("Con dividendo")
                if st.button("Buscar", type="primary"):
                    if not regiones:
                        st.warning("Elige al menos un mercado.")
                    else:
                        codigos = [c for r in regiones for c in REGIONES[r]]
                        resultados = buscar_empresas(texto, codigos, sector, dividendo, tamano)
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
                simbolo = buscado
                nombre_libre = simbolo
                base, h, enlace = perfil_empresa(simbolo)
                st.info(f"Empresa elegida: {base}. Comprueba en Revolut que realmente puedes comprarla.")
                st.link_button("Ver su cotización", enlace)
            else:
                activo = st.selectbox("¿Qué compraste?", list(datos))
                d = datos[activo]
                simbolo, nombre_libre = None, activo
            dia = st.date_input("¿Qué día?", date.today(), max_value=date.today(),
                                min_value=d["precios"].index[0].date(), format="DD/MM/YYYY")
            cantidad = st.number_input("¿Cuántos euros invertiste? (sin la comisión)", min_value=1.0, value=20.0)
            sugerido = en_fecha(d["precios"], dia)
            for factor in d["splits"][d["splits"].index > pd.Timestamp(dia)]:
                if factor > 0:
                    sugerido *= float(factor)
            precio = st.number_input(f"Precio por acción al que compraste ({d['moneda']})", min_value=0.01,
                                     value=round(sugerido, 2), key=f"precio_{nombre_libre}_{dia}")
            st.caption("Te propongo el precio de cierre de ese día. Cámbialo por el que te muestre Revolut.")
            if st.button("Guardar compra", type="primary"):
                compra = {"activo": nombre_libre, "fecha": dia.isoformat(),
                          "euros": cantidad, "precio": precio}
                if simbolo is not None:
                    compra["simbolo"] = simbolo
                    st.session_state.pop("elegida", None)
                compras.append(compra)
                st.rerun()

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
                if x.button("Ver ficha", key=f"ver{i}"):
                    ficha(compra["activo"], d, compras)
                if y.button("Borrar compra", key=f"borrar{i}"):
                    compras.pop(i)
                    st.rerun()

        with st.expander("Copia de seguridad"):
            st.download_button("Descargar mis compras", json.dumps(compras), "mis_compras.json")
            archivo = st.file_uploader("Recuperar una copia", type="json")
            if archivo and st.button("Recuperar (sustituye la lista actual)"):
                try:
                    nuevas = [{"activo": str(c["activo"]), "fecha": date.fromisoformat(c["fecha"]).isoformat(),
                               "euros": float(c["euros"]), "precio": float(c["precio"])}
                              for c in json.loads(archivo.getvalue())]
                except (ValueError, KeyError, TypeError):
                    st.error("Ese archivo no es una copia válida.")
                else:
                    st.session_state.compras = nuevas
                    st.rerun()

with p_mercado:
    fondos = [x for x in todos if x[1]["tipo"] == "fondo"]
    if fondos:
        nombre, d = max(fondos, key=lambda x: x[1]["nota"])
        if d["categoria"] in ("Muy recomendada", "Recomendada"):
            st.success(f"Idea para tus 20 € de este mes: **{nombre}**")
        else:
            st.warning("Hoy ningún fondo da señales claras. No hay prisa por comprar.")
    filtro = st.multiselect("Filtrar por clasificación", orden, placeholder="Todas")
    que = st.radio("Mostrar", ["Todo", "Fondos", "Empresas"], horizontal=True)
    for nombre, d in todos:
        if (d["tipo"] != "cripto" and (not filtro or d["categoria"] in filtro)
                and (que == "Todo" or d["tipo"] + "s" == que.lower())):
            fila(nombre, d, "m")

with p_cripto:
    st.warning("Las criptomonedas son muy arriesgadas. Usa solo dinero que puedas perder entero.")
    for nombre, d in todos:
        if d["tipo"] == "cripto":
            fila(nombre, d, "c")

with p_ayuda:
    for categoria, (_, texto) in CATEGORIAS.items():
        st.markdown(f"**{categoria}:** {texto.lower()}.")
    st.markdown("""
**Fondo:** un paquete con muchas empresas. Si una va mal, las otras compensan.

**Acción:** un trocito de una empresa.

**Rentabilidad posible:** cuánto podría crecer el dinero. No es una promesa.

**Tu dinero hoy:** lo que valdrían tus compras al último precio. No incluye comisiones ni impuestos.

**Buscador:** encuentra acciones de varios mercados. Revolut no publica su catálogo completo,
así que comprueba en la app que la empresa está disponible antes de comprarla.

Esta app orienta, pero no es un asesor profesional. Puedes perder dinero.
""")
