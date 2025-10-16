"""
Streamlit app: Extorsiones en el Perú (datos oficiales).

Instrucciones:
- Requiere: pip install streamlit pandas altair requests
- Ejecutar: streamlit run streamlit_extorsiones_peru.py

Fuentes (usar en README/GitHub):
- Dataset "Denuncias Policiales" (SIDPOL) - Plataforma Nacional de Datos Abiertos (MININTER):
  https://datosabiertos.gob.pe/dataset/denuncias-policiales-1
  (CSV directo usado en este script).
- Observatorio Nacional de Seguridad Ciudadana - MININTER (reportes y base SIDPOL):
  https://observatorio.mininter.gob.pe/
- INEI - Estadísticas de Seguridad Ciudadana (boletines e informes técnicos):
  https://m.inei.gob.pe/biblioteca-virtual/boletines/estadisticas-de-seguridad-ciudadana/

Este script NO inventa datos: descarga el CSV oficial y filtra registros relacionados
con extorsión (buscando la palabra 'extors' en texto). Hágase responsable al interpretar
los resultados (denuncias != total de delitos ocurridos; hay subregistro).
"""

import streamlit as st
import pandas as pd
import altair as alt
import requests
from io import BytesIO
import datetime

st.set_page_config(page_title="Extorsiones en el Perú (SIDPOL)", layout="wide")

DATA_URL = (
    "https://datosabiertos.gob.pe/sites/default/files/DATASET_Denuncias_Policiales_Enero%202018%20a%20Setiembre%202025.csv"
)

@st.cache_data(ttl=3600)
def load_data(url):
    # intenta descargar el CSV y cargarlo en pandas
    resp = requests.get(url, timeout=60)
    resp.raise_for_status()
    # Detectar encoding común (los CSV oficiales suelen venir en latin-1)
    try:
        df = pd.read_csv(BytesIO(resp.content), encoding='utf-8')
    except Exception:
        df = pd.read_csv(BytesIO(resp.content), encoding='latin-1')
    return df

st.title("Extorsiones en el Perú — visualizador (datos oficiales SIDPOL)")
st.markdown(
    "Este app descarga el dataset público de `Denuncias Policiales (SIDPOL)` y filtra registros relacionados con *extorsión*.\n"
    "Las cifras mostradas son denuncias registradas y provienen de fuentes oficiales listadas en el código."
)

with st.spinner("Descargando datos oficiales..."):
    try:
        df_raw = load_data(DATA_URL)
    except Exception as e:
        st.error(f"No se pudo descargar o leer el CSV oficial: {e}")
        st.stop()

st.sidebar.header("Controles")
min_year = int(df_raw['ANIO'].min()) if 'ANIO' in df_raw.columns else None
max_year = int(df_raw['ANIO'].max()) if 'ANIO' in df_raw.columns else None
if min_year and max_year:
    year_range = st.sidebar.slider("Rango de años", min_year, max_year, (max_year-2, max_year))
else:
    year_range = None

st.subheader("Vista previa del dataset original (columnas y primeras filas)")
with st.expander("Mostrar columnas y muestra de datos"):
    st.write("Columnas detectadas:")
    st.write(list(df_raw.columns))
    st.dataframe(df_raw.head(10))

# --- Filtrado genérico por texto que contenga 'extors' para capturar 'extorsión' y variantes
st.subheader("Filtrado: registros que mencionan 'extors' en cualquier campo de texto")
# convertir columnas de texto a str y buscar
string_cols = df_raw.select_dtypes(include=['object']).columns.tolist()
if len(string_cols) == 0:
    st.warning("El dataset no contiene columnas de texto detectadas. Revise el CSV o diccionario de datos.")

mask = pd.Series([False] * len(df_raw))
for col in string_cols:
    # buscar la subcadena 'extors' en modo insensible
    mask = mask | df_raw[col].astype(str).str.lower().str.contains('extors')

df_ext = df_raw[mask].copy()

st.write(f"Registros que contienen 'extors' (todas las columnas): {len(df_ext):,}")
if len(df_ext) == 0:
    st.info("No se encontraron registros que mencionen 'extors' en el CSV. Intente explorar manualmente o revise el diccionario de datos.")
else:
    with st.expander("Tabla de registros filtrados (mostrar primeras 200 filas)"):
        st.dataframe(df_ext.head(200))

    # --- Normalizar columnas de tiempo ---
    # Intentar detectar columnas de año/mes o fecha
    if 'ANIO' in df_ext.columns and 'MES' in df_ext.columns:
        df_ext['ANIO'] = pd.to_numeric(df_ext['ANIO'], errors='coerce')
        df_ext['MES'] = pd.to_numeric(df_ext['MES'], errors='coerce')
        df_ext['fecha'] = df_ext.apply(lambda r: datetime.date(int(r['ANIO']), int(max(1, int(r['MES']))), 1), axis=1)
    else:
        # tratar de detectar una columna de fecha
        date_cols = [c for c in df_ext.columns if 'fecha' in c.lower() or 'date' in c.lower()]
        if date_cols:
            parsed = pd.to_datetime(df_ext[date_cols[0]], errors='coerce')
            df_ext['fecha'] = parsed.dt.to_period('M').dt.to_timestamp()
        else:
            # sin fechas, crear índice numérico
            df_ext['fecha'] = pd.NaT

    # aplicar filtro de años si el usuario seleccionó
    if year_range and 'fecha' in df_ext.columns and df_ext['fecha'].notna().any():
        start_year, end_year = year_range
        df_ext = df_ext[df_ext['fecha'].dt.year.between(start_year, end_year)]

    # serie temporal: conteos por mes
    if df_ext['fecha'].notna().any():
        ts = df_ext.groupby(pd.Grouper(key='fecha', freq='M')).size().reset_index(name='denuncias')
        st.subheader('Serie temporal: denuncias por mes (registros filtrados)')
        chart = alt.Chart(ts).mark_line(point=True).encode(
            x=alt.X('fecha:T', title='Fecha (mes)'),
            y=alt.Y('denuncias:Q', title='Número de denuncias'),
            tooltip=['fecha', 'denuncias']
        ).properties(width=900, height=350)
        st.altair_chart(chart, use_container_width=True)
    else:
        st.info('No fue posible construir una serie temporal (no se detectaron fechas válidas).')

    # Top departamentos/provincias
    geo_cols = [c for c in df_ext.columns if any(x in c.upper() for x in ['DEPART', 'PROVIN', 'DISTR', 'UBIGEO', 'REGION'])]
    if geo_cols:
        geo = geo_cols[0]
        st.subheader(f'Top por {geo} (departamento/provincia/distrito detectado)')
        top_geo = df_ext[geo].value_counts().reset_index().rename(columns={'index':geo, geo:'count'}).head(20)
        st.table(top_geo)
    else:
        st.info('No se detectó una columna geográfica típica (departamento/provincia/distrito). Revise las columnas del dataset.')

    # Descargar subset filtrado
    csv_bytes = df_ext.to_csv(index=False).encode('utf-8')
    st.download_button('Descargar registros filtrados (CSV)', data=csv_bytes, file_name='extorsiones_filtradas_sidpol.csv', mime='text/csv')

st.markdown("---")
st.header('Fuentes y notas metodológicas')
st.markdown(
    "- Dataset principal: 'Denuncias Policiales' (SIDPOL) — Plataforma Nacional de Datos Abiertos (MININTER).\n"
    "- Complementario: Observatorio Nacional de Seguridad Ciudadana (MININTER) y los informes técnicos del INEI.\n"
    "- Importante: estas cifras corresponden a *denuncias registradas*; el subregistro puede ser alto en delitos como la extorsión. \n"
)

st.markdown('**Enlaces útiles (copiar/pegar en README):**')
st.write('- https://datosabiertos.gob.pe/dataset/denuncias-policiales-1')
st.write('- https://observatorio.mininter.gob.pe/')
st.write('- https://m.inei.gob.pe/biblioteca-virtual/boletines/estadisticas-de-seguridad-ciudadana/')

st.caption('App generada por ChatGPT — descargue el CSV oficial para reproducir y cite las fuentes originales al publicar.')
