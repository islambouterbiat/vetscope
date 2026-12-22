# Image de DÉMONSTRATION pour Render (service web gratuit, runtime Docker).
# Une seule application : l'API FastAPI sert aussi l'interface web compilée.
# Les données de démonstration sont incluses dans l'image ; ce que les testeurs
# créent est perdu à chaque redémarrage (disque non permanent sur l'offre gratuite).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    VETSCOPE_ENV=production \
    VETSCOPE_COOKIE_SECURE=true \
    VETSCOPE_FRONTEND_DIST=/app/frontend/dist

WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . /app
RUN useradd -m vetscope && chown -R vetscope /app
USER vetscope

# Render fournit le port dans $PORT. VETSCOPE_SECRET_KEY est généré par Render (render.yaml).
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000} --proxy-headers --forwarded-allow-ips='*'"]
