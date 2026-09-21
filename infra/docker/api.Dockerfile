FROM python:3.12.7-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN addgroup --system carryscope && adduser --system --ingroup carryscope carryscope
ARG INSTALL_BROWSER=false
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
RUN if [ "$INSTALL_BROWSER" = "true" ]; then pip install playwright==1.62.0 && python -m playwright install --with-deps chromium && chmod -R a+rX /opt/playwright; fi
COPY pyproject.toml requirements.lock alembic.ini ./
RUN pip install --no-cache-dir -r requirements.lock
COPY packages ./packages
COPY apps ./apps
COPY services ./services
COPY migrations ./migrations
COPY tests/fixtures ./tests/fixtures
COPY docs/validation ./docs/validation
RUN pip install --no-cache-dir --no-deps .
USER carryscope
EXPOSE 8000
CMD ["uvicorn", "apps.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
