from urllib.parse import quote_plus

import feedparser
import pandas as pd
import streamlit as st
import yfinance as yf
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

# nombre: (símbolo en Yahoo, ISIN, búsqueda de noticias)
ETFS = {
    "Mundo (VWCE)": ("VWCE.DE", "IE00BK5BQT80", "global stock market"),
    "S&P 500 (SXR8)": ("SXR8.DE", "IE00B5BMR087", "S&P 500"),
    "Países desarrollados (EUNL)": ("EUNL.DE", "IE00B4L5Y983", "MSCI World stocks"),
    "Europa (EXSA)": ("EXSA.DE", "DE0002635307", "STOXX 600"),
    "Emergentes (IS3N)": ("IS3N.DE", "IE00BKM4GZ66", "emerging markets stocks"),
    "Tecnología Nasdaq (SXRV)": ("SXRV.DE", "IE00B53SZB19", "Nasdaq 100"),
}
BASE = "Mundo (VWCE)"
analizador = SentimentIntensityAnalyzer()

def noticias(consulta):
    url = ("https://news.google.com/rss/search?q=" + quote_plus(consulta + " when:7d")
           + "&hl=en-US&gl=US&ceid=US:en")
    return feedparser.parse(url).entries[:20]

def sentimiento(entradas):
    if not entradas:
        return 0.0
    return sum(analizador.polarity_scores(e.title)["compound"] for e in entradas) / len(entradas)

def limitar(x):
    return max(-1.0, min(1.0, x))

@st.cache_data(ttl=6 * 3600, show_spinner="Analizando mercados...")
def analizar():
    filas, titulares = [], {}
    for nombre, (simbolo, isin, tema) in ETFS.items():
        try:
            precios = yf.Ticker(simbolo).history(period="2y")["Close"].dropna()
        except Exception:
            continue
        if len(precios) < 200:
            continue
        actual = precios.iloc[-1]
        media200 = precios.tail(200).mean()
        cambio6m = actual / precios.iloc[-126] - 1
        volatilidad = precios.pct_change().tail(126).std() * (252 ** 0.5)

        prensa = noticias(tema + " news")
        expertos = noticias(tema + " forecast analysts outlook")

        tendencia = limitar((actual / media200 - 1) * 5 + cambio6m * 2)
        s_prensa = sentimiento(prensa)
        s_expertos = sentimiento(expertos)
        riesgo = limitar(volatilidad * 2)
        nota = 0.4 * tendencia + 0.25 * s_prensa + 0.25 * s_expertos - 0.1 * riesgo

        filas.append({
            "ETF": nombre, "ISIN": isin, "Precio (€)": round(actual, 2),
            "6 meses (%)": round(cambio6m * 100, 1),
            "Volatilidad (%)": round(volatilidad * 100, 1),
            "Noticias": round(s_prensa, 2), "Expertos": round(s_expertos, 2),
            "Nota": round(nota, 2), "Datos hasta": precios.index[-1].date(),
        })
        titulares[nombre] = [(e.title, e.link) for e in (prensa[:4] + expertos[:4])]
    return pd.DataFrame(filas), titulares

st.set_page_config(page_title="PZYNVERSOR", page_icon="📈")
st.title("📈 PZYNVERSOR")

if st.button("Actualizar ahora"):
    st.cache_data.clear()

tabla, titulares = analizar()
if tabla.empty:
    st.error("No se han podido descargar datos. Prueba más tarde.")
    st.stop()

tabla = tabla.sort_values("Nota", ascending=False).reset_index(drop=True)
mejor = tabla.iloc[0]
base = tabla[tabla["ETF"] == BASE]

# Solo se aparta del fondo mundial si otro le saca una ventaja clara
if not base.empty and mejor["Nota"] - base.iloc[0]["Nota"] < 0.15:
    mejor = base.iloc[0]

st.subheader("Señal de hoy")
st.success(f"{mejor['ETF']} · ISIN {mejor['ISIN']}")
if mejor["Nota"] < 0:
    st.warning("El ambiente es negativo. Mantén una aportación pequeña y no uses dinero que puedas necesitar.")
st.caption("Orientación automática, no es asesoramiento financiero. Compra como máximo una vez al mes (20 €).")

st.dataframe(tabla, hide_index=True)

eleccion = st.selectbox("Ver titulares de", tabla["ETF"])
for titulo, enlace in titulares[eleccion]:
    st.markdown(f"- [{titulo}]({enlace})")
