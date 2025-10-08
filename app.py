# app.py
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Dashboard Stage", page_icon="📊", layout="wide")
st.title("📊 Accueil du Dashboard")

# ------------------------------------------------------------
# (Optionnel mais recommandé) : utiliser anomalies_utils s'il existe
# ------------------------------------------------------------
USE_ANOM_UTILS = False
try:
    # Si tu as anomalies_utils.py dans le projet, on réutilise la même source que la page Anomalies
    from anomalies_utils import (
        _init_state as anom_init,
        _get_combined_df as anom_get_df,
        compute_kpis as anom_compute_kpis,
    )
    USE_ANOM_UTILS = True
except Exception:
    USE_ANOM_UTILS = False  # on bascule sur les fonctions fallback ci-dessous


# ------------------------------------------------------------
# Helpers génériques
# ------------------------------------------------------------
def _get_session_df(possible_keys):
    """Récupère un DataFrame stocké dans st.session_state sous l'une des clés proposées."""
    for k in possible_keys:
        v = st.session_state.get(k)
        if isinstance(v, pd.DataFrame):
            return v
    return pd.DataFrame()

def _planning_counts(df: pd.DataFrame):
    """
    Retourne (total_visites, a_venir, en_retard)
    1) si 'Statut' existe (A_VENIR / EN_RETARD) => on l'utilise,
    2) sinon on calcule à partir de 'ProchaineVisite'.
    """
    if df.empty:
        return 0, 0, 0

    # 1) Statut présent (cas page Planning)
    if "Statut" in df.columns:
        s = df["Statut"].astype(str)
        total = int(len(df))
        a_venir = int((s == "A_VENIR").sum())
        en_retard = int((s == "EN_RETARD").sum())
        return total, a_venir, en_retard

    # 2) Pas de 'Statut' -> calcul avec ProchaineVisite
    if "ProchaineVisite" not in df.columns:
        return int(len(df)), 0, 0

    d = df.copy()
    d["ProchaineVisite"] = pd.to_datetime(d["ProchaineVisite"], errors="coerce")
    d = d.dropna(subset=["ProchaineVisite"])
    if d.empty:
        return 0, 0, 0

    today = pd.Timestamp.today().normalize()
    delai = (d["ProchaineVisite"].dt.normalize() - today).dt.days
    total = int(len(d))
    a_venir = int((delai >= 0).sum())
    en_retard = int((delai < 0).sum())
    return total, a_venir, en_retard

def _anomalies_counts_fallback(df: pd.DataFrame):
    """Repli si anomalies_utils n'est pas dispo : (total, ouvertes) via la colonne État."""
    if df.empty:
        return 0, 0
    total = int(len(df))
    ouvertes = 0
    if "État" in df.columns:
        etat = df["État"].astype(str).str.lower().str.strip().replace({"encours": "en cours"})
        ouvertes = int(etat.isin(["ouvert", "en cours"]).sum())
    return total, ouvertes


# ------------------------------------------------------------
# Charger les DF depuis la session (déposés par les pages Planning / Anomalies)
# ------------------------------------------------------------
planning_df = _get_session_df(["planning_df", "planning_raw", "sites_df"])
anomalies_df_session = _get_session_df(["anomalies_df", "anom_uploaded_df", "anomalies_raw"])

# ------------------------------------------------------------
# KPIs Planning
# ------------------------------------------------------------
v_total, v_avenir, v_retard = _planning_counts(planning_df)

# ------------------------------------------------------------
# KPIs Anomalies
# ------------------------------------------------------------
if USE_ANOM_UTILS:
    # On réutilise EXACTEMENT la même source que la page Anomalies
    anom_init()
    df_anom = anom_get_df()
    kpis = anom_compute_kpis(df_anom) if not df_anom.empty else {
        "total": 0, "ouvertes": 0, "depassements": 0, "duree_moy_fermees": None,
        "resolues": 0, "fermees": 0
    }
    a_total = kpis["total"]
    a_ouvertes = kpis["ouvertes"]
else:
    # Repli : on utilise ce qui se trouve déjà dans la session
    a_total, a_ouvertes = _anomalies_counts_fallback(anomalies_df_session)

# ------------------------------------------------------------
# Bandeau de KPIs
# ------------------------------------------------------------
k1, k2, k3, k4 = st.columns(4)
k1.metric("Visites (total)", v_total)
k2.metric("À venir", v_avenir)
k3.metric("En retard", v_retard)
k4.metric("Anomalies (total)", a_total)

k5, _ = st.columns([1, 3])
k5.metric("Anomalies ouvertes", a_ouvertes)

st.divider()

# ------------------------------------------------------------
# Mini graphique : prochaines visites par semaine (si dispo)
# ------------------------------------------------------------
if not planning_df.empty and "ProchaineVisite" in planning_df.columns:
    df_dates = planning_df.copy()
    df_dates["ProchaineVisite"] = pd.to_datetime(df_dates["ProchaineVisite"], errors="coerce")
    df_dates = df_dates.dropna(subset=["ProchaineVisite"])
    if not df_dates.empty:
        grp = df_dates["ProchaineVisite"].dt.to_period("W").dt.start_time
        serie = df_dates.groupby(grp).size().reset_index(name="Nombre").rename(
            columns={"ProchaineVisite": "Semaine"}
        )
        st.subheader("Prochaines visites (par semaine)")
        fig = px.bar(serie, x="Semaine", y="Nombre", template="plotly_white")
        fig.update_layout(margin=dict(l=0, r=0, t=10, b=0))
        st.plotly_chart(fig, use_container_width=True)

# ------------------------------------------------------------
# Aides si pas de données
# ------------------------------------------------------------
with st.expander("ℹ️ Comment alimenter ce tableau ?", expanded=False):
    st.markdown(
        """
        **Anomalies**  
        - Ouvre la page **Anomalies** (menu gauche)  
        - Importe ton Excel (colonnes usuelles : `Site`, `ID_Anomalie`, `TypeAnomalie`, `Anomalie`, `DateDetection`, `Responsable`, `État`, ...)  
        - Les KPIs se mettront à jour ici automatiquement.

        **Planning des visites**  
        - Ouvre la page **Planning**, importe l’Excel contenant au moins `Site` et `ProchaineVisite`.  
        - Les KPIs *Visites* se mettront à jour automatiquement.  
        """
    )
