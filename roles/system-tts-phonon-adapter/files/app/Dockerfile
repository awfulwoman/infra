# TTS Phonon adapter: OpenAI-format proxy in front of Ollama Phonon.
# Built via roles/system-tts-phonon-adapter (awfulwoman/infra) with the
# compose file rendered from that role. Renovate tracks the base image.
FROM python:3.15-slim

# ffmpeg (with libopus/libmp3lame) does the response_format transcoding
# (wav -> opus/mp3/aac/flac); libopus lives in the debian repo packages.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv/adapter

COPY requirements.txt translation.py main.py ./
RUN pip install --no-cache-dir -r requirements.txt

ENV PYTHONUNBUFFERED=1
EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
