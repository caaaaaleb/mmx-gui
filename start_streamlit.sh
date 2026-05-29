#!/bin/bash
cd /Users/meixintang/Documents/mmx-gui
source .venv/bin/activate
exec python -m streamlit run app_streamlit.py --server.port 7860 2>&1
