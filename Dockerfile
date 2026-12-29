FROM python:3.11-slim
WORKDIR /app
COPY requirements-api.txt .
RUN pip install --no-cache-dir -r requirements-api.txt
COPY config config
COPY src src
COPY api api
COPY models/*.joblib models/metadata.json models/
COPY data/processed/cechy_dzienne.csv data/processed/blad_horyzont.csv data/processed/wplyw_nastaw.csv data/processed/oddanie.json data/processed/
ENV ENERGIA_RAW_DIR=/dane
RUN useradd --create-home api
USER api
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
