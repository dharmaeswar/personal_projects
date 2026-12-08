"""Streamlit front end for the supply-chain analytics application.

Run with:  streamlit run app.py

The app renders the dashboard spec from
``analytics_solutions.supply_chain_app`` — KPI cards, filters, the
forecast-vs-actual chart and the exception workflow queue. All data is
synthetic and seeded; Streamlit is the only extra dependency.
"""

import streamlit as st

from analytics_solutions.supply_chain_app import (
    build_dashboard,
    seed_records,
)

st.set_page_config(page_title="Supply Chain Analytics", layout="wide")

records = seed_records()
dashboard = build_dashboard(records)

st.title(dashboard["title"])

kpis = dashboard["kpis"]
cols = st.columns(len(kpis))
for col, card in zip(cols, kpis):
    col.metric(card["title"], card["value"])

filters = dashboard["filters"]
domain = st.selectbox("Domain", ["All"] + filters["domains"])
plant = st.selectbox("Plant", ["All"] + filters["plants"])

chart = dashboard["charts"][0]
st.line_chart(
    {"Forecast": chart["series"]["forecast"],
     "Actual": chart["series"]["actual"]},
)

st.subheader("Exceptions — action queue")
st.dataframe(dashboard["exceptions"], use_container_width=True)
