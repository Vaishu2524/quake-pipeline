"""
Streamlit dashboard.   Run:  streamlit run app.py

Tabs: Map (plate boundaries ke saath) | Trends | Findings | Aftershocks | Forecast | SQL
"""

from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import analytics as a
import db
from run_queries import run_all

st.set_page_config(page_title="Earthquake Pipeline", layout="wide")


@st.cache_data(ttl=3600)   # 1 ghante tak cache: har click pe data dobara load nahi hota
def load() -> pd.DataFrame:
    return a.add_features(db.connect().execute("SELECT * FROM quakes").df())


@st.cache_data(ttl=3600)
def forecast_results(df: pd.DataFrame) -> dict:
    return a.forecast_eval(a.weekly_cell_table(df))


df_all = load()
st.title("Earthquake Data Pipeline")
st.caption(f"{len(df_all):,} events (M{df_all['mag'].min():.1f}+) | "
           f"{df_all['time'].min():%d %b %Y} to {df_all['time'].max():%d %b %Y} UTC | source: USGS, updated daily")

# ---------------------------------------------------------------- filters
with st.sidebar:
    st.header("Filters")
    d0, d1 = df_all["time"].min().date(), df_all["time"].max().date()
    dates = st.date_input("Date range", (max(d0, d1 - pd.Timedelta(days=365)), d1), min_value=d0, max_value=d1)
    mag_range = st.slider("Magnitude", 2.5, 9.5, (4.0, 9.5), 0.1)
    depth_max = st.slider("Max depth (km)", 0, 700, 700, 10)
    india_only = st.checkbox("Sirf India region")

start, end = (dates if isinstance(dates, tuple) and len(dates) == 2 else (d0, d1))
df = df_all[(df_all["time"].dt.date.between(start, end)) &
            df_all["mag"].between(*mag_range) & (df_all["depth"] <= depth_max)]
if india_only:
    df = df[df["latitude"].between(*a.INDIA_BOX["lat"]) & df["longitude"].between(*a.INDIA_BOX["lon"])]

c1, c2, c3, c4 = st.columns(4)
c1.metric("Events", f"{len(df):,}")
c2.metric("Strongest", f"M{df['mag'].max():.1f}" if len(df) else "-")
c3.metric("Median depth", f"{df['depth'].median():.0f} km" if len(df) else "-")
c4.metric("Within 100 km of a plate boundary", f"{(df['dist_to_plate_km'] <= 100).mean() * 100:.0f}%" if len(df) else "-")

tab_map, tab_trend, tab_find, tab_after, tab_fc, tab_sql = st.tabs(
    ["Map", "Trends", "Findings", "Aftershocks", "Forecast", "SQL"])

# ---------------------------------------------------------------- map
with tab_map:
    fig = go.Figure()
    for line in a.plate_boundary_lines():
        fig.add_trace(go.Scattergeo(lon=line[:, 0], lat=line[:, 1], mode="lines",
                                    line=dict(width=1, color="#c0392b"), hoverinfo="skip", showlegend=False))
    show = df.nlargest(5000, "mag")   # browser ko 5000 points tak hi do
    fig.add_trace(go.Scattergeo(
        lon=show["longitude"], lat=show["latitude"], mode="markers",
        marker=dict(size=(show["mag"] - 2) ** 1.6, color=show["depth"], colorscale="Viridis_r",
                    cmin=0, cmax=300, colorbar=dict(title="Depth km"), opacity=0.7),
        text=show.apply(lambda r: f"M{r.mag:.1f} | {r.depth:.0f} km | {r.place}", axis=1),
        hoverinfo="text", showlegend=False))
    fig.update_geos(projection_type="natural earth", showland=True, landcolor="#f2f2f2")
    fig.update_layout(height=560, margin=dict(l=0, r=0, t=0, b=0))
    st.plotly_chart(fig, width="stretch")
    st.caption("Laal lines = tectonic plate boundaries (Bird 2003, PB2002). Circle size = magnitude, colour = depth.")

# ---------------------------------------------------------------- trends
with tab_trend:
    weekly = df.set_index("time").resample("W")["mag"].agg(["count", "max"]).reset_index()
    st.plotly_chart(px.line(weekly, x="time", y="count", title="Events per week"), width="stretch")
    st.plotly_chart(px.histogram(df, x="mag", nbins=40, log_y=True,
                                 title="Magnitude distribution (log scale: Gutenberg-Richter law ki seedhi line)"),
                    width="stretch")

# ---------------------------------------------------------------- findings
with tab_find:
    st.subheader("3 findings (poore data pe, statistical tests ke saath)")
    for i, f in enumerate(a.findings(df_all), 1):
        st.markdown(f"**{i}. {f.question}**  \n{f.answer}")
    fig = px.scatter(df_all.sample(min(4000, len(df_all)), random_state=0), x="dist_to_plate_km", y="mag",
                     opacity=0.35, log_x=True, title="Plate boundary se distance vs magnitude")
    st.plotly_chart(fig, width="stretch")

# ---------------------------------------------------------------- aftershocks
with tab_after:
    st.subheader("Aftershock sequences (spatio-temporal DBSCAN)")
    st.caption("50 km aur ~5 din ke andar ke ghane groups. Har sequence ka sabse bada event = mainshock.")
    seq = a.aftershock_clusters(df) if len(df) > 20 else pd.DataFrame()
    if seq.empty:
        st.info("Is filter mein koi sequence nahi mila.")
    else:
        st.dataframe(seq[["mainshock_time", "mainshock_mag", "lat", "lon", "events", "duration_days"]]
                     .round({"lat": 2, "lon": 2, "duration_days": 1}).head(25), width="stretch")

# ---------------------------------------------------------------- forecast
with tab_fc:
    st.subheader("Agle 7 din mein M4.5+? (5° x 5° cells, weekly)")
    r = forecast_results(df_all)
    res = pd.DataFrame({"Baseline (historical rate)": r["baseline"], "Logistic regression": r["logistic"],
                        "Gradient boosting": r["boosting"]}).T
    st.dataframe(res.round(3), width="stretch")
    st.caption(f"Time-based split: train {r['train_rows']:,} rows, test {r['test_rows']:,} rows "
               f"(last 25% weeks). Test positive rate {r['positive_rate_test']:.1%}. "
               "Earthquake prediction mushkil hai: model baseline se kitna aage hai, wahi asli result hai.")
    st.caption("Feature importance (permutation: feature shuffle karne pe PR-AUC kitna gira)")
    st.bar_chart(pd.Series(r["importance"], name="PR-AUC drop").sort_values(ascending=False))

# ---------------------------------------------------------------- sql
with tab_sql:
    results = run_all()
    name = st.selectbox("Query", list(results))
    st.code((Path(__file__).parent / "sql" / f"{name}.sql").read_text(), language="sql")
    st.dataframe(results[name], width="stretch")
