"""Box office dashboard: the pages and the navigation between them."""

import streamlit as st

from collect import YEAR

st.set_page_config(page_title=f"French box office {YEAR}", page_icon="🎬", layout="wide")

st.navigation(
    [
        st.Page("views/all_movies.py", title="All Movies", default=True),
        st.Page("views/articles.py", title="Articles"),
    ],
    position="top",
).run()
