# pages/Planning.py
import io
from pathlib import Path
from datetime import date, timedelta

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st
from pandas.api.types import is_categorical_dtype, is_datetime64_any_dtype

from style import badge, color_rows  
st.set_page_config(page_title="Planning des visites", page_icon="📅", layout="wide")
st.title("📅 Planning des visites")

_STORE_PATH = Path("data/planning_store.parquet")


def _save_store(df: pd.DataFrame) -> None:
    """Sauvegarde robuste pour le refresh."""
    _STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    out = df.copy()
  
    for c in out.select_dtypes(include="category").columns:
        out[c] = out[c].astype(str)
    out.to_parquet(_STORE_PATH, index=False)


def _load_store() -> pd.DataFrame | None:
    """Recharge la sauvegarde si disponible."""
    if not _STORE_PATH.exists():
        return None
    d = pd.read_parquet(_STORE_PATH)

   
    for c in ("ProchaineVisite", "DateVisite"):
        if c in d.columns:
            d[c] = pd.to_datetime(d[c], errors="coerce").dt.normalize()

    # Recatégorise proprement le statut
    if "Statut" in d.columns:
        d["Statut"] = pd.Categorical(d["Statut"],
                                     categories=["EN_RETARD", "A_VENIR"],
                                     ordered=True)

    if "Regle" in d.columns:
        d["Regle"] = d["Regle"].astype(bool)

    return d


def _ensure_col(df: pd.DataFrame, col: str, default=None):
    if col not in df.columns:
        df[col] = default
    return df


@st.cache_data(show_spinner=False)
def load_and_prepare(file_bytes: bytes) -> pd.DataFrame:
    df = pd.read_excel(io.BytesIO(file_bytes))
    df.columns = [c.strip() for c in df.columns]

    if "ProchaineVisite" not in df.columns:
        raise ValueError("La colonne 'ProchaineVisite' est manquante dans le fichier.")

    # Parse dates
    for c in ("ProchaineVisite", "DateVisite"):
        if c in df.columns:
            df[c] = pd.to_datetime(df[c], errors="coerce").dt.normalize()

    # Colonnes utiles
    _ensure_col(df, "Site", None)
    _ensure_col(df, "DC", None)
    _ensure_col(df, "Regle", False)

    return recompute_status(df)


def recompute_status(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    today = pd.to_datetime(date.today())
    out["DelaiJours"] = (pd.to_datetime(out["ProchaineVisite"]) - today).dt.days
    out["Statut"] = np.where(out["DelaiJours"].ge(0) | out["DelaiJours"].isna(),
                             "A_VENIR", "EN_RETARD")
    out["Statut"] = pd.Categorical(out["Statut"], ["EN_RETARD", "A_VENIR"], ordered=True)
    return out


def regle_badge_text(row: pd.Series) -> str:
    return "✅ Réglé" if bool(row.get("Regle", False)) else ""


def badge_text(row: pd.Series, seuil_orange: int, seuil_rouge: int) -> str:
    """Normalise n'importe quel retour de style.badge en simple texte (1 seule cellule)."""
    b = badge(row, seuil_orange, seuil_rouge)
    if isinstance(b, (list, tuple)):
        return "" if len(b) == 0 else str(b[0])
    if isinstance(b, dict):
        for k in ("Alerte", "label", "text", "badge"):
            if k in b:
                return str(b[k])
        return str(next(iter(b.values()))) if b else ""
    if isinstance(b, pd.Series):
        return str(b.get("Alerte", " ".join(map(str, b.values))))
    return "" if b is None else str(b)


def _append_or_update_site(df: pd.DataFrame,
                           site: str,
                           dc: str,
                           prochaine: date | None,
                           derniere: date | None) -> pd.DataFrame:
    """Crée / met à jour un site par son nom (case-insensitive)."""
    if not site or pd.isna(site):
        return df

    d = df.copy()
    _ensure_col(d, "Site", None)
    _ensure_col(d, "DC", None)
    _ensure_col(d, "ProchaineVisite", pd.NaT)
    _ensure_col(d, "DateVisite", pd.NaT)
    _ensure_col(d, "Regle", False)

    site_norm = str(site).strip().lower()
    idx = d.index[d["Site"].astype(str).str.strip().str.lower() == site_norm]

    val_prochaine = pd.to_datetime(prochaine) if prochaine else pd.NaT
    val_derniere = pd.to_datetime(derniere) if derniere else pd.NaT

    if len(idx) > 0:
        i = idx[0]
        if dc is not None:
            d.at[i, "DC"] = dc
        if not pd.isna(val_prochaine):
            d.at[i, "ProchaineVisite"] = val_prochaine.normalize()
        if not pd.isna(val_derniere):
            d.at[i, "DateVisite"] = val_derniere.normalize()
    else:
        new_row = {col: None for col in d.columns}
        new_row["Site"] = site
        new_row["DC"] = dc
        new_row["ProchaineVisite"] = val_prochaine.normalize() if not pd.isna(val_prochaine) else pd.NaT
        new_row["DateVisite"] = val_derniere.normalize() if not pd.isna(val_derniere) else pd.NaT
        new_row["Regle"] = False
        d = pd.concat([d, pd.DataFrame([new_row])], ignore_index=True)

    return recompute_status(d)


def df_for_preview(df: pd.DataFrame) -> pd.DataFrame:
    """Copie pour l'affichage uniquement (cat→str, dates→texte, fillna colonne par colonne)."""
    d = df.copy()
    for c in d.columns:
        s = d[c]
        if is_categorical_dtype(s):
            d[c] = s.astype(str)
        elif is_datetime64_any_dtype(s):
            d[c] = s.dt.strftime("%Y-%m-%d %H:%M:%S")
        d[c] = d[c].fillna("")
    return d


# ------------------------------------------------------------
# Source de vérité en session (+ rechargement persistant)
# ------------------------------------------------------------
if "planning_df" not in st.session_state:
    persisted = _load_store()
    st.session_state.planning_df = persisted


# ------------------------------------------------------------
# Barre utilitaire persistance
# ------------------------------------------------------------
ut_a, ut_b = st.columns(2)
if ut_a.button("🔄 Recharger depuis la sauvegarde locale", use_container_width=True):
    persisted = _load_store()
    if persisted is not None:
        st.session_state.planning_df = persisted
        st.success("Rechargé depuis la sauvegarde locale.")
    else:
        st.info("Aucune sauvegarde locale trouvée.")

if ut_b.button("🗑️ Effacer la sauvegarde locale", use_container_width=True):
    if _STORE_PATH.exists():
        _STORE_PATH.unlink()
    st.session_state.planning_df = None
    st.warning("Sauvegarde effacée. Réimportez votre Excel pour repartir.")


# ------------------------------------------------------------
# Upload initial (si aucune persistance chargée)
# ------------------------------------------------------------
uploaded = st.file_uploader("Importer un fichier Excel (sites_delai.xlsx)", type=["xlsx"])
if uploaded and st.session_state.planning_df is None:
    try:
        df_loaded = load_and_prepare(uploaded.getvalue())
        st.session_state.planning_df = df_loaded
        _save_store(df_loaded)  # <<< on persiste tout de suite
        st.success("Fichier chargé et enregistré localement.")
    except Exception as e:
        st.error(f"Erreur de lecture : {e}")

df = st.session_state.planning_df
if df is None or df.empty:
    st.info("👉 Charge un fichier `sites_delai.xlsx` (ou recharge la sauvegarde) pour commencer.")
    st.stop()


# ------------------------------------------------------------
# Onglets
# ------------------------------------------------------------
tab_visites, tab_ajout = st.tabs(["📋 Visites des sites", "➕ Ajouter / modifier un site"])


# =========================
# Onglet Ajouter / modifier
# =========================
with tab_ajout:
    st.subheader("➕ Ajouter / modifier un site")

    col1, col2 = st.columns(2)
    with col1:
        site_name = st.text_input("Nom du site *", value="")
    with col2:
        dc_value = st.text_input("DC (ville / région)", value="")

    col3, col4 = st.columns(2)
    with col3:
        prochaine_visite = st.date_input("Prochaine visite", value=date.today() + timedelta(days=30))
    with col4:
        # Si ta version de Streamlit n'accepte pas None, mets une date par défaut
        derniere_visite = st.date_input("Dernière visite (optionnel)", value=None)

    st.radio("Action", ["Créer / Mettre à jour (par nom de site)"], horizontal=True, index=0, key="aj_action")

    if st.button("Enregistrer le site", type="primary"):
        if not site_name.strip():
            st.warning("Le nom du site est obligatoire.")
        else:
            dd = _append_or_update_site(
                st.session_state.planning_df,
                site=site_name.strip(),
                dc=dc_value.strip(),
                prochaine=prochaine_visite,
                derniere=derniere_visite,
            )
            st.session_state.planning_df = dd
            _save_store(dd)  # <<< PERSISTE
            st.success(f"Site « {site_name} » enregistré / mis à jour.")

    st.caption("Aperçu des données en session (lecture seule) :")
    st.dataframe(df_for_preview(st.session_state.planning_df), use_container_width=True)


# =========================
# Onglet Visites des sites
# =========================
with tab_visites:
    # --- Marquer visité
    with st.expander("✅ Marquer des sites comme VISITÉS (et définir la prochaine visite)"):
        options = (
            df.reset_index()
              .assign(lbl=lambda d: d.apply(
                  lambda r: f"[{r['index']}] {r.get('Site','?')} — "
                            f"{r['ProchaineVisite'].date() if pd.notna(r['ProchaineVisite']) else '—'}",
                  axis=1))
              ["lbl"].tolist()
        )
        labels = st.multiselect("Sélectionne les lignes à mettre à jour :", options)

        visit_date = st.date_input("Date de visite", value=date.today(), key="date_visite_marquage")
        how = st.radio("Prochaine visite :", ["Décaler de N jours", "Fixer une date", "Ne pas changer"],
                       horizontal=True, index=0)

        n_days = None
        next_date = None
        if how == "Décaler de N jours":
            n_days = st.number_input("Fréquence (jours)", min_value=1, value=30, step=1)
        elif how == "Fixer une date":
            next_date = st.date_input("Prochaine visite (date)", value=date.today() + timedelta(days=30),
                                      key="date_prochaine_fixe")

        if st.button("Appliquer", type="primary", disabled=(len(labels) == 0)):
            idxs = [int(x.split("]")[0][1:]) for x in labels]
            dd = st.session_state.planning_df.copy()
            dd.loc[idxs, "DateVisite"] = pd.to_datetime(visit_date)
            if how == "Décaler de N jours":
                dd.loc[idxs, "ProchaineVisite"] = pd.to_datetime(visit_date) + pd.to_timedelta(int(n_days), unit="D")
            elif how == "Fixer une date":
                dd.loc[idxs, "ProchaineVisite"] = pd.to_datetime(next_date)
            dd = recompute_status(dd)
            st.session_state.planning_df = dd
            _save_store(dd)  # <<< PERSISTE
            st.success(f"{len(idxs)} ligne(s) mises à jour.")

    # --- Marquer/annuler 'Réglé'
    with st.expander("🛠️ Marquer des sites comme 'Réglé'"):
        options2 = (
            df.reset_index()
              .assign(lbl=lambda d: d.apply(
                  lambda r: f"[{r['index']}] {r.get('Site','?')} — "
                            f"{'✅' if bool(r.get('Regle', False)) else '❌'}",
                  axis=1))
              ["lbl"].tolist()
        )
        labels2 = st.multiselect("Sélectionne les lignes :", options2, key="sel_regle")

        cA, cB = st.columns(2)
        if cA.button("✅ Marquer 'Réglé'", use_container_width=True, disabled=(len(labels2) == 0)):
            idxs = [int(x.split("]")[0][1:]) for x in labels2]
            dd = st.session_state.planning_df.copy()
            dd.loc[idxs, "Regle"] = True
            st.session_state.planning_df = dd
            _save_store(dd)  # <<< PERSISTE
            st.success(f"{len(idxs)} ligne(s) marquées 'Réglé'.")

        if cB.button("↩️ Annuler 'Réglé'", use_container_width=True, disabled=(len(labels2) == 0)):
            idxs = [int(x.split("]")[0][1:]) for x in labels2]
            dd = st.session_state.planning_df.copy()
            dd.loc[idxs, "Regle"] = False
            st.session_state.planning_df = dd
            _save_store(dd)  # <<< PERSISTE
            st.info(f"{len(idxs)} ligne(s) repassées en non réglées.")

    # Recharger pour l'affichage
    df = st.session_state.planning_df.copy()

    # --- Seuils & badges
    col_a, col_b = st.columns(2)
    seuil_orange = col_a.number_input("Seuil retard 🟠 (jours)", min_value=1, value=7, step=1)
    seuil_rouge = col_b.number_input("Seuil retard 🔴 (jours)", min_value=seuil_orange, value=30, step=1)

    df["Alerte"] = df.apply(lambda r: badge_text(r, seuil_orange, seuil_rouge), axis=1)
    df["RegleBadge"] = df.apply(regle_badge_text, axis=1)

    # --- KPIs
    is_retard = (df["Statut"] == "EN_RETARD")
    c1, c2, c3 = st.columns(3)
    c1.metric("À venir", int((df["Statut"] == "A_VENIR").sum()))
    c2.metric("En retard (≥🟠)", int((is_retard & (-df["DelaiJours"] >= seuil_orange)).sum()))
    c3.metric("Retard fort (≥🔴)", int((is_retard & (-df["DelaiJours"] >= seuil_rouge)).sum()))

    # --- Tableau
    st.subheader("📊 Tableau des visites")
    cols_aff = [c for c in ["Site", "DC", "ProchaineVisite", "DelaiJours", "Statut", "Alerte", "RegleBadge"]
                if c in df.columns]
    df_sorted = df.sort_values(["Statut", "DelaiJours", "ProchaineVisite"], ascending=[True, True, True])

    use_styler = st.checkbox("Colorer les lignes (plus lent)", value=False)
    if use_styler:
        styled = df_sorted[cols_aff].assign(
            ProchaineVisite=lambda x: pd.to_datetime(x["ProchaineVisite"]).dt.date
        ).style.apply(lambda r: color_rows(r, seuil_orange, seuil_rouge), axis=1)
        st.write(styled)
    else:
        df_show = df_sorted[cols_aff].copy()
        if "ProchaineVisite" in df_show:
            df_show["ProchaineVisite"] = pd.to_datetime(df_show["ProchaineVisite"]).dt.date
        st.dataframe(df_show, use_container_width=True, hide_index=True)

    st.download_button(
        "⬇️ Export CSV (filtré)",
        df_sorted[["Site", "DC", "ProchaineVisite", "DelaiJours", "Statut", "Regle"]]
        .assign(ProchaineVisite=lambda x: pd.to_datetime(x["ProchaineVisite"]).dt.date)
        .to_csv(index=False).encode("utf-8"),
        "planning_mis_a_jour.csv",
        "text/csv",
    )

    # --- Graphiques
    st.subheader("Échéances des prochaines visites")
    periode = st.radio("Grouper par :", ["Semaine", "Mois"], horizontal=True)

    df_dates = df_sorted.dropna(subset=["ProchaineVisite"]).copy()
    if not df_dates.empty:
        if periode == "Semaine":
            df_dates["Groupe"] = df_dates["ProchaineVisite"].dt.to_period("W").apply(lambda r: r.start_time)
            serie = df_dates.groupby("Groupe").size().reset_index(name="Nombre")
            serie["Label"] = serie["Groupe"].dt.strftime("%Y-%m-%d")
        else:
            df_dates["Groupe"] = df_dates["ProchaineVisite"].dt.to_period("M").dt.to_timestamp()
            serie = df_dates.groupby("Groupe").size().reset_index(name="Nombre")
            serie["Label"] = serie["Groupe"].dt.strftime("%Y-%m")

        fig = px.bar(serie, x="Label", y="Nombre", template="plotly_white")
        fig.update_layout(
            xaxis=dict(type="category", categoryorder="array", categoryarray=serie["Label"].tolist()),
            bargap=0.35,
            margin=dict(l=0, r=0, t=10, b=0),
            xaxis_title="Période", yaxis_title="Nombre de visites prévues",
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("Aucune date valide pour tracer le graphique.")
