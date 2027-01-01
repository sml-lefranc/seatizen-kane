"""TODO list, saved to todo.json. Shown only when ENVIRONMENT=local."""

import json
from pathlib import Path

import pandas as pd
import streamlit as st

TODO_FILE = Path(__file__).parent.parent / "todo.json"

st.title("TODO")

tasks = json.loads(TODO_FILE.read_text(encoding="utf-8")) if TODO_FILE.exists() else []
table = pd.DataFrame(tasks, columns=["done", "task"]).astype({"done": bool, "task": str})

edited = st.data_editor(
    table,
    num_rows="dynamic",
    hide_index=True,
    width=600,
    column_config={
        "done": st.column_config.CheckboxColumn("Done", default=False, width=60),
        "task": st.column_config.TextColumn("Task", required=True, width=500),
    },
)

if st.button("Save"):
    kept = edited.dropna(subset="task").fillna({"done": False}).to_dict("records")
    TODO_FILE.write_text(json.dumps(kept, ensure_ascii=False, indent=2), encoding="utf-8")
    st.rerun()
