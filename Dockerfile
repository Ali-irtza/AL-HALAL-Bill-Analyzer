FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY bill_core.py providers.py demo.py final_model.py ./
COPY samples/ samples/
COPY .streamlit/config.toml .streamlit/config.toml
RUN useradd --create-home appuser
USER appuser
EXPOSE 8501
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health', timeout=3)" || exit 1
CMD ["streamlit", "run", "final_model.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
