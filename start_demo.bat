@echo off
cd /d "%~dp0"
echo Starting AML Alert Adjudication Agent...
echo The browser opens automatically at http://localhost:8501
echo Keep this window open during the demo. Close it to stop the app.
python -m streamlit run app.py --server.port 8501
pause
