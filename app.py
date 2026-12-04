import streamlit as st
import requests
import os
st.title("Agentic Repair Engine")
st.caption("Repair proposals require public and independent verification; no automatic merges.")
api=os.getenv("REPAIR_API","http://127.0.0.1:8000")
case=st.selectbox("Benchmark fixture",["bitcount","gcd","quicksort"])
if st.button("Submit repair"):
    r=requests.post(api+"/jobs",json={"case":case},timeout=10); r.raise_for_status()
    st.session_state.job=r.json()["id"]
if "job" in st.session_state and st.button("Refresh"):
    r=requests.get(api+"/jobs/"+st.session_state.job,timeout=10); r.raise_for_status()
    st.json(r.json())
