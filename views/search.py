"""Search one movie, actor or director."""

import streamlit as st

from movie import movie_tab
from person import person_tab

st.title("Search")
movie, actor, director = st.tabs(["Movie", "Actor", "Director"])
with movie:
    movie_tab()
with actor:
    person_tab("actors", "actor", "Only the main actors shown at the top of each film's AlloCiné page are counted.")
with director:
    person_tab("directors", "director", "Only films that reached a weekly top 10 are counted.")
