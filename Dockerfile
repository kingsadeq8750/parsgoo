FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py normalize.py tts_engine.py ./
COPY static ./static

ENV AUDIO_DIR=/app/audio
RUN mkdir -p /app/audio

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
