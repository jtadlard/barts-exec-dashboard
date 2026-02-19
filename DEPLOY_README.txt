Deploy this dashboard with a shareable link (Streamlit Community Cloud)
======================================================================

You will end up with a public URL you can send to leadership.

What you need
-------------
- A free GitHub account
- A free Streamlit Community Cloud account (sign in with GitHub)

Step-by-step
------------
1) Create a new GitHub repo
   - Go to GitHub -> New repository
   - Name: barts-exec-dashboard (or anything)
   - Public repo is easiest for Streamlit Community Cloud (you can make it private if your Streamlit plan supports it)

2) Upload the files in this folder to the repo root
   Required:
   - app.py
   - projects_sample.csv
   - pipeline_sample.csv
   - requirements.txt
   Optional but recommended:
   - runtime.txt
   - .streamlit/config.toml

3) Deploy on Streamlit Community Cloud
   - Go to Streamlit Community Cloud -> "Create app"
   - Choose your repo and branch (main)
   - Main file path: app.py
   - Click Deploy

4) Share the link
   - Streamlit will give you a URL like: https://<your-app-name>.streamlit.app
   - Send that link to leadership

Common gotchas
--------------
- If the app fails to build, check the logs and confirm requirements.txt exists at repo root.
- Keep the CSV files in the same folder as app.py (repo root), unless you change load_data() paths.

How to replace the synthetic data later
---------------------------------------
- Replace projects_sample.csv and pipeline_sample.csv with exports from your ERP/WIP system (same column headers)
- Or tell me the fields you can export, and I will adjust the app to match your real schema.
