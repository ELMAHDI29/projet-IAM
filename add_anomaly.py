
from anomalies_utils import (
    add_anomaly, compute_fields, ensure_optional_columns,
    ETATS_ORDER, CRITICITE_ORDER
)
# … à l’intérieur de ton st.form(…)
if submitted:
    try:
        st.session_state["anom_df"] = add_anomaly(
            st.session_state["anom_df"],
            {
                "Site": site,
                "ID_Anomalie": int(id_anom) if id_anom else None,  # tu peux laisser None
                "TypeAnomalie": type_anom,
                "Anomalie": anomalie,
                "DateDetection": pd.to_datetime(date_det),
                "Responsable": responsable,
                "État": etat,            # 'Ouvert', 'En cours', 'Résolu', 'Fermé' (variantes tolérées)
                "Criticité": criticite,  # optionnel
                "Impact": impact or None,
                "DateClôture": pd.to_datetime(date_cloture) if date_cloture else pd.NaT,
            },
            id_policy="auto",  # auto-génère un ID si vide/NaN/0
        )
        st.success("Anomalie ajoutée ✅")
        st.rerun()
    except Exception as e:
        st.error(f"Ajout impossible : {e}")
