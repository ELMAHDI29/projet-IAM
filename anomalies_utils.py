# anomalies_utils.py — version robuste + prévisualisation
from __future__ import annotations

import io
from datetime import datetime, date
from typing import Any, Dict, Iterable, List, Sequence

import pandas as pd
import streamlit as st

# =============================================================================
# Constantes
# =============================================================================
ETATS_ORDER: Sequence[str] = ("Ouvert", "En cours", "Résolu", "Fermé")
CRITICITE_ORDER: Sequence[str] = ("Faible", "Moyen", "Élevé", "Critique")
SLA_PAR_CRITICITE: Dict[str, int] = {"Faible": 10, "Moyen": 5, "Élevé": 3, "Critique": 1}

REQUIRED_COLS: Dict[str, Any] = {
    "Site": None,
    "ID_Anomalie": None,
    "TypeAnomalie": None,
    "Anomalie": None,
    "DateDetection": pd.NaT,
    "Responsable": None,
    "État": None,
}
OPTIONAL_COLS: Dict[str, Any] = {
    "Criticité": "Moyen",
    "Impact": None,
    "DateClôture": pd.NaT,
}

VISIBLE_COLS: Sequence[str] = (
    "Site", "ID_Anomalie", "TypeAnomalie", "Anomalie",
    "DateDetection", "Responsable", "ÉtatBadge", "Impact",
    "Ouverte", "DuréeJours", "RetardSLA_Jours", "DateClôture",
)

# =============================================================================
# State helpers
# =============================================================================
def _ensure_state() -> None:
    """Initialise les clés de session utilisées par la page."""
    st.session_state.setdefault("anom_uploaded_df", None)    # DataFrame importé (source)
    st.session_state.setdefault("anom_session_adds", [])     # ajouts temporaires (liste de dict)
    st.session_state.setdefault("_anom_file_sig", None)      # (nom, taille) du dernier fichier chargé

# =============================================================================
# Data helpers
# =============================================================================
def _ensure_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Crée toutes les colonnes nécessaires si manquantes (REQUIRED + OPTIONAL)."""
    if df is None or df.empty:
        cols = {**REQUIRED_COLS, **OPTIONAL_COLS}
        return pd.DataFrame({k: pd.Series(dtype="object") for k in cols})
    out = df.copy()
    for col, default in {**REQUIRED_COLS, **OPTIONAL_COLS}.items():
        if col not in out.columns:
            out[col] = default
    return out

def _parse_dates(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for c in ("DateDetection", "DateClôture"):
        if c in out.columns:
            out[c] = pd.to_datetime(out[c], errors="coerce")
    return out

def _collect_unique(df: pd.DataFrame, col: str, extra: Iterable[str] = ()) -> List[str]:
    """Liste triée des valeurs non vides de df[col] + ajouts en session."""
    vals: List[pd.Series] = []
    if col in df.columns:
        vals.append(df[col])
    adds = st.session_state.get("anom_session_adds", [])
    if adds:
        vals.append(pd.Series([r.get(col) for r in adds]))
    if not vals:
        base = list(extra)
    else:
        ser = pd.concat(vals, ignore_index=True)
        base = (
            ser.dropna().astype(str).str.strip()
               .replace({"": pd.NA}).dropna().unique().tolist()
        )
    return sorted(set([*base, *extra]))

def _with_computed_fields(df: pd.DataFrame) -> pd.DataFrame:
    """Ajoute Ouverte, DuréeJours, SLA, badges, etc."""
    if df is None or df.empty:
        return pd.DataFrame()
    d = _parse_dates(df)

    # statut ouvert/encours
    etat_str = d["État"].astype(str).str.strip().str.lower()
    d["Ouverte"] = etat_str.isin(("ouvert", "en cours"))

    # SLA / Durée / Retard
    today = pd.to_datetime(datetime.now().date())
    d["DuréeJours"] = ((d["DateClôture"].fillna(today)) - d["DateDetection"]).dt.days
    d["SLA_Jours"] = d["Criticité"].astype(str).map(SLA_PAR_CRITICITE).fillna(10).astype(int)
    d["RetardSLA_Jours"] = (d["DuréeJours"] - d["SLA_Jours"]).clip(lower=0)

    # Badges
    d["ÉtatBadge"] = d["État"].astype(str).map({
        "Ouvert": "🟥 Ouvert",
        "En cours": "🟧 En cours",
        "Résolu": "🟩 Résolu",
        "Fermé": "⬜ Fermé",
    }).fillna(d["État"].astype(str))

    d["CriticitéBadge"] = d["Criticité"].astype(str).map({
        "Faible": "🟢 Faible", "Moyen": "🟡 Moyen",
        "Élevé": "🟠 Élevé", "Critique": "🔴 Critique",
    }).fillna(d["Criticité"].astype(str))

    return d

def _get_base_df() -> pd.DataFrame:
    """
    Fusionne le df importé et les ajouts de session, puis garantit les colonnes.
    (pas de champs calculés ici)
    """
    uploaded = st.session_state["anom_uploaded_df"]
    adds: List[Dict[str, Any]] = st.session_state["anom_session_adds"]

    base = uploaded if (uploaded is not None and not uploaded.empty) else pd.DataFrame()
    if adds:
        adds_df = pd.DataFrame(adds)
        base = adds_df if base.empty else pd.concat([base, adds_df], ignore_index=True)

    base = _ensure_columns(base)
    if "Site" in base.columns:
        base["Site"] = base["Site"].astype(str).str.strip()   # normalisation site
    return base

def _combined_with_calcs() -> pd.DataFrame:
    return _with_computed_fields(_get_base_df())

def _kpis(df: pd.DataFrame) -> Dict[str, Any]:
    if df.empty:
        return {"total": 0, "ouvertes": 0, "depassements": 0, "duree_moy_fermees": None}
    total = int(len(df))
    ouvertes = int(df["Ouverte"].sum())
    depass = int(((df["DuréeJours"] - df["SLA_Jours"]) > 0).sum())
    closed = df.loc[~df["Ouverte"], "DuréeJours"]
    duree_moy = None if closed.empty else float(closed.mean())
    return {
        "total": total,
        "ouvertes": ouvertes,
        "depassements": depass,
        "duree_moy_fermees": duree_moy,
    }

def _export_xlsx_button(df: pd.DataFrame, filename: str, label: str) -> None:
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    st.download_button(
        label=label,
        data=buf.getvalue(),
        file_name=filename,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

# =============================================================================
# UI Blocks
# =============================================================================
def _bloc_import_modele() -> None:
    st.subheader("📥 Import / Modèle")

    up = st.file_uploader("Importer un fichier Excel d'anomalies", type=["xlsx"])
    col1, col2 = st.columns([1, 1])
    force_reload = col2.button("🔄 Recharger depuis le fichier", use_container_width=True)

    if up:
        current_sig = (up.name, up.size)
        if force_reload or st.session_state["_anom_file_sig"] != current_sig:
            try:
                df = pd.read_excel(up)
                missing = [c for c in REQUIRED_COLS if c not in df.columns]
                if missing:
                    st.error(f"Colonnes manquantes : {missing}")
                else:
                    st.session_state["anom_uploaded_df"] = _parse_dates(df)
                    st.session_state["_anom_file_sig"] = current_sig
                    st.success("Fichier chargé ✅")
            except Exception as e:
                st.error(f"Erreur de lecture : {e}")
        else:
            st.caption("Fichier déjà chargé — pas de réimportation automatique.")
    else:
        st.caption("Aucun fichier sélectionné.")

    # modèle (vide)
    model = _ensure_columns(pd.DataFrame())
    _export_xlsx_button(model, "modele_anomalies.xlsx", "⬇️ Télécharger modèle (vide)")

def _bloc_ajouter() -> None:
    st.subheader("➕ Ajouter une anomalie")
    base_df = _get_base_df()

    c1, c2, c3 = st.columns([1.2, .6, 1.2])

    # Site (liste + option "Autre…")
    site_opts = _collect_unique(base_df, "Site") + ["➕ Autre…"]
    site_choice = c1.selectbox("Site*", site_opts, index=0)
    site_custom = c1.text_input("Site personnalisé*", "") if site_choice == "➕ Autre…" else ""
    site_val = site_custom.strip() if site_choice == "➕ Autre…" else site_choice

    # ID / Type
    id_anom = c2.number_input("ID_Anomalie*", min_value=1, step=1, value=1)

    type_opts = _collect_unique(
        base_df, "TypeAnomalie",
        extra=("Environnement", "Électrique", "Climatisation", "Sécurité")
    ) + ["➕ Autre…"]
    type_choice = c3.selectbox("TypeAnomalie*", type_opts, index=0)
    type_custom = c3.text_input("Type personnalisé*", "") if type_choice == "➕ Autre…" else ""
    type_val = type_custom.strip() if type_choice == "➕ Autre…" else type_choice

    anomalie = st.text_input("Anomalie (description)*", "")

    d1, d2, d3 = st.columns(3)
    date_det = d1.date_input("DateDetection*", value=date.today())
    resp = d2.text_input("Responsable*", "")
    etat = d3.selectbox("État*", ETATS_ORDER, index=0)

    e1, e2, _ = st.columns(3)
    criticite = e1.selectbox("Criticité", CRITICITE_ORDER, index=1)
    impact = e2.selectbox("Impact (service)", ["None", "Oui", "Non"], index=0)

    with st.expander("Date de clôture (optionnelle)"):
        use_close = st.checkbox("Renseigner DateClôture ?", value=False)
        date_close = st.date_input("DateClôture", value=date.today()) if use_close else None

    if st.button("Ajouter à la table"):
        if not site_val or not anomalie or not resp:
            st.warning("Merci de remplir les champs obligatoires (*).")
            return
        if site_choice == "➕ Autre…" and not site_custom.strip():
            st.warning("Merci de saisir un site personnalisé.")
            return
        if type_choice == "➕ Autre…" and not type_custom.strip():
            st.warning("Merci de saisir un type personnalisé.")
            return

        st.session_state["anom_session_adds"].append({
            "Site": site_val,
            "ID_Anomalie": int(id_anom),
            "TypeAnomalie": type_val,
            "Anomalie": anomalie.strip(),
            "DateDetection": pd.to_datetime(date_det),
            "Responsable": resp.strip(),
            "État": etat,
            "Criticité": criticite,
            "Impact": None if impact == "None" else impact,
            "DateClôture": pd.to_datetime(date_close) if use_close else pd.NaT,
        })
        st.success("✅ Ajouté à la session.")
def _bloc_valider_site() -> None:
    st.subheader("✅ Valider un site (clôturer une anomalie ou tout le site)")
    df = _combined_with_calcs()
    if df.empty:
        st.info("Aucune donnée pour l’instant.")
        return

    # Liste propre des sites
    sites = sorted(df["Site"].dropna().astype(str).str.strip().unique().tolist())
    c1, c2, c3 = st.columns([1.2, .8, 1])
    site_sel = c1.selectbox("Site", sites)
    new_state = c2.selectbox("Nouvel état", ["Résolu", "Fermé"], index=0)
    close_date = c3.date_input("Date de clôture", value=date.today())

    scope = st.radio("Portée de la validation", ["Une anomalie", "Tout le site"], index=0, horizontal=True)

    # Prépare la liste des anomalies ouvertes pour ce site
    base_now = _get_base_df()
    cur_calc = _with_computed_fields(base_now)
    site_norm = site_sel.strip().casefold()

    mask_site_all = cur_calc["Site"].astype(str).str.strip().str.casefold().eq(site_norm)
    mask_open_site = mask_site_all & cur_calc["Ouverte"].fillna(False)

    open_rows = cur_calc.loc[mask_open_site].copy()

    selected_id = None
    if scope == "Une anomalie":
        if open_rows.empty:
            st.warning(f"Aucune anomalie ouverte pour « {site_sel} ».")
        else:
            # Options d’affichage : "ID — Type — Description"
            options = (
                open_rows.assign(
                    _label=lambda d: d["ID_Anomalie"].astype(str) + " — " +
                                     d["TypeAnomalie"].astype(str) + " — " +
                                     d["Anomalie"].astype(str)
                )[["_label", "ID_Anomalie"]]
                .values.tolist()
            )
            # selectbox avec (label) mais on garde l'ID sélectionné
            labels = [lbl for lbl, _id in options]
            default_idx = 0
            label_choice = st.selectbox("Anomalie à clôturer", labels, index=default_idx)
            # récupérer l'ID à partir du label choisi
            for lbl, _id in options:
                if lbl == label_choice:
                    selected_id = _id
                    break

        n_preview = 0 if open_rows.empty else 1
        st.info(f"{n_preview} anomalie sera clôturée pour « {site_sel} »." if n_preview == 1
                else f"Aucune anomalie à clôturer pour « {site_sel} ».")
    else:
        n_preview = int(mask_open_site.sum())
        st.info(f"{n_preview} anomalie(s) ouverte(s) pour « {site_sel} » seront clôturées.")

    apply_when_closed = st.checkbox(
        "Aussi poser la DateClôture si déjà Résolu/Fermé mais vide",
        value=False
    )

    if st.button("Valider"):
        base = _get_base_df()

        # Masques normalisés
        base_site_norm = base["Site"].astype(str).str.strip().str.casefold()
        m_site = base_site_norm.eq(site_norm)

        # Recalcule Ouverte sur base courante
        cur2 = _with_computed_fields(base)
        m_open = cur2["Ouverte"].fillna(False)

        if scope == "Une anomalie":
            if selected_id is None:
                st.warning("Sélectionne une anomalie ouverte d’abord.")
                return
            # Comparaison d'ID robuste (int/str)
            m_id = base["ID_Anomalie"].astype(str).eq(str(selected_id))
            target = m_site & m_open & m_id
        else:
            target = m_site & m_open

        n_updates = int(target.sum())
        if n_updates == 0:
            st.info("Rien à mettre à jour.")
            return

        base.loc[target, "État"] = new_state
        base.loc[target, "DateClôture"] = pd.to_datetime(close_date)

        if apply_when_closed:
            cur3 = _with_computed_fields(base)
            m_closed_empty = m_site & (~cur3["Ouverte"].fillna(False)) & base["DateClôture"].isna()
            if m_closed_empty.any():
                base.loc[m_closed_empty, "DateClôture"] = pd.to_datetime(close_date)

        # Sauvegarde en session (sans colonnes calculées) + reset des ajouts
        st.session_state["anom_uploaded_df"] = base.drop(
            columns=["Ouverte", "DuréeJours", "SLA_Jours", "RetardSLA_Jours", "ÉtatBadge", "CriticitéBadge"],
            errors="ignore",
        )
        st.session_state["anom_session_adds"] = []

        if scope == "Une anomalie":
            st.success(f"Anomalie #{selected_id} du site « {site_sel} » mise à jour ({new_state}).")
        else:
            st.success(f"Site « {site_sel} » mis à jour ({n_updates} anomalie(s) clôturée(s), état {new_state}).")


def _bloc_tableau_suivi() -> None:
    st.subheader("📋 Tableau des anomalies")
    df = _combined_with_calcs()
    if df.empty:
        st.info("Aucune donnée pour l’instant. Importe un fichier (onglet *Visites / Suivi*) ou utilise *Ajouter*.")
        return

    k = _kpis(df)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total anomalies", k["total"])
    c2.metric("Ouvertes", k["ouvertes"])
    c3.metric("Dépassements SLA", k["depassements"])
    c4.metric("Durée moy. (fermées)", "—" if k["duree_moy_fermees"] is None else f"{k['duree_moy_fermees']:.1f} j")

    cols = [c for c in VISIBLE_COLS if c in df.columns]
    df_show = df.sort_values(["Ouverte", "DuréeJours"], ascending=[False, False])[cols].reset_index(drop=True)
    st.dataframe(df_show, use_container_width=True)

    _export_xlsx_button(df_show, "anomalies_filtrees.xlsx", "⬇️ Export Excel (filtres appliqués)")

    if st.button("🧹 Vider les ajouts de la session"):
        st.session_state["anom_session_adds"] = []
        st.success("Ajouts de session vidés.")

# =============================================================================
# Entrée principale
# =============================================================================
def render_anomalies_page() -> None:
    _ensure_state()
    tabs = st.tabs(["📊 Visites / Suivi", "➕ Ajouter", "✅ Valider un site"])

    with tabs[0]:
        _bloc_import_modele()
        st.divider()
        _bloc_tableau_suivi()

    with tabs[1]:
        _bloc_ajouter()

    with tabs[2]:
        _bloc_valider_site()
