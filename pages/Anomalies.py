# pages/Anomalies.py
import streamlit as st
from anomalies_utils import render_anomalies_page

# IMPORTANT : set_page_config doit être appelé UNE SEULE fois sur la page
st.set_page_config(page_title="Anomalies", page_icon="🛠️", layout="wide")

def main():
    render_anomalies_page()

if __name__ == "__main__":
    main()
