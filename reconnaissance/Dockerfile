FROM python:3.12-slim
RUN pip install --no-cache-dir --root-user-action=ignore faster-whisper==1.2.1
RUN useradd -m reco && mkdir /modele && chown reco /modele
COPY serveur.py /app/serveur.py
USER reco
CMD ["python", "-I", "-u", "/app/serveur.py"]
