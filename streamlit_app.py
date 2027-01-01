"""Box office dashboard: the pages and the navigation between them."""

import streamlit as st

from settings import LOCAL

st.set_page_config(page_title="Seatizen Kane", page_icon="🎬", layout="wide")

pages = [
    st.Page("views/all_movies.py", title="All Movies", default=True),
    st.Page("views/week.py", title="Week"),
    st.Page("views/search.py", title="Search"),
    st.Page("views/articles.py", title="Articles"),
]
if LOCAL:
    pages.append(st.Page("views/todo.py", title="TODO"))

st.navigation(pages, position="top").run()
