# One image for every Spanlight Python service; the command picks the role.
# The dashboard is built in a separate stage and served by the API.

FROM node:22-alpine AS dashboard
WORKDIR /web
COPY dashboard/package.json dashboard/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY dashboard/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install . && useradd --create-home --uid 10001 spanlight
COPY --from=dashboard /web/dist ./dashboard/dist
ENV SPANLIGHT_DASHBOARD_DIR=/app/dashboard/dist
USER spanlight
CMD ["spanlight-api"]
