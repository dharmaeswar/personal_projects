"""Streamlit front-end: run scenarios without reading code.

Launch with:  streamlit run app.py
"""

import streamlit as st

from funnel_sim.service import run_scenario, search

st.set_page_config(page_title="Demand Funnel Simulation", layout="wide")
st.title("Demand Funnel Simulation")
st.write("Simulate the reservation-to-delivery funnel, compare metering "
         "scenarios, and search for the plan that delivers the most volume "
         "without overloading end-of-quarter inventory.")

col1, col2, col3 = st.columns(3)
with col1:
    cap = st.slider("Weekly invite cap", 100, 900, 400, step=50)
with col2:
    invite_rate = st.slider("Invite rate", 0.5, 1.0, 0.85, step=0.05)
with col3:
    order_rate = st.slider("Invite-to-order conversion", 0.3, 0.9, 0.62, step=0.02)

if st.button("Run scenario"):
    result = run_scenario(
        {"weekly_invite_cap": cap, "invite_rate": invite_rate,
         "order_rate": order_rate}, n_reservations=5000, seed=42, n_reps=50)
    single = result["single_run"]
    st.subheader("Single run")
    st.json(single)
    st.subheader("Replications (50 seeds)")
    st.json(result["replications"])

if st.button("Search for the best metering plan"):
    with st.spinner("Searching the scenario space..."):
        found = search("maximize delivered volume", inventory_cap=800)
    st.subheader("Best plan found")
    st.json(found)
