FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml .
COPY src ./src
RUN pip install --no-cache-dir .
ENV DATABASE_PATH=/data/diversion.db
VOLUME ["/data"]
EXPOSE 5000
CMD ["python", "-m", "autobrr_diversion"]
