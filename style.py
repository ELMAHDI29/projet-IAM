# style.py
def badge(row, seuil_orange=7, seuil_rouge=30):
    """Retourne un badge texte selon le retard."""
    if row["Statut"] == "EN_RETARD":
        retard = -int(row["DelaiJours"])
        if retard >= seuil_rouge:
            return "🔴 Retard fort"
        elif retard >= seuil_orange:
            return "🟠 Retard"
        else:
            return "🟡 Léger retard"
    elif row["Statut"] == "A_VENIR":
        return "🟦 À venir"
    return "✅ Réalisée"

def color_rows(r, seuil_orange=7, seuil_rouge=30):
    """Retourne un style CSS par ligne en fonction du statut."""
    if r["Statut"] == "EN_RETARD":
        retard = -int(r["DelaiJours"])
        if retard >= seuil_rouge:
            return ["background-color: rgba(255, 0, 0, 0.15);"] * len(r)  
        elif retard >= seuil_orange:
            return ["background-color: rgba(255, 165, 0, 0.20);"] * len(r) 
        else:
            return ["background-color: rgba(255, 215, 0, 0.15);"] * len(r) 
    elif r["Statut"] == "A_VENIR":
        return ["background-color: rgba(0, 120, 255, 0.08);"] * len(r)     
    return [""] * len(r)
