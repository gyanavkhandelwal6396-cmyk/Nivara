web: python -m src.db_migrations && gunicorn api.app:app -c gunicorn.conf.py --bind 0.0.0.0:$PORT
dashboard: streamlit run dashboard/app.py --server.port $PORT --server.address 0.0.0.0 --server.headless true
