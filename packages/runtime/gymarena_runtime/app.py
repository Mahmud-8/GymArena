"""Operational foundation for independently deployed GymArena services."""
import logging
import os
from dataclasses import dataclass
from pathlib import Path

import time

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

log = logging.getLogger("gymarena.readiness")

# Prometheus metrics (PM3). Labels stay low-cardinality: the route template, never the raw path.
HTTP_REQUESTS = Counter(
    "gymarena_http_requests_total", "HTTP requests handled", ["service", "method", "route", "status"])
HTTP_LATENCY = Histogram(
    "gymarena_http_request_duration_seconds", "HTTP request latency", ["service", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5))
BUILD_INFO = Gauge(
    "gymarena_build_info", "Running image version (always 1)", ["service", "version"])
DATABASE_READY = Gauge(
    "gymarena_database_ready", "1 when the owned database passed the last readiness check", ["service"])


@dataclass(frozen=True)
class DatabaseSettings:
    host: str
    port: int
    name: str
    user: str
    password_file: Path

    @classmethod
    def from_environment(cls):
        return cls(
            host=os.environ["DB_HOST"],
            port=int(os.environ.get("DB_PORT", "5432")),
            name=os.environ["DB_NAME"],
            user=os.environ["DB_USER"],
            password_file=Path(os.environ["DB_PASSWORD_FILE"]),
        )

    def connect(self):
        password = self.password_file.read_text(encoding="utf-8").strip()
        if not password:
            raise ValueError("The database credential file is empty")
        return psycopg.connect(
            host=self.host,
            port=self.port,
            dbname=self.name,
            user=self.user,
            password=password,
            connect_timeout=3,
            options="-c statement_timeout=2000",
            application_name="gymarena-foundation",
        )


def create_app(config: dict, *, lifespan=None) -> FastAPI:
    settings = DatabaseSettings.from_environment()
    implemented = config.get("implemented_operations", [])
    app = FastAPI(
        title=config["name"] + (" service" if implemented else " foundation"),
        version=os.environ.get("APP_VERSION", "0.2.0" if implemented else "0.1.0"),
        lifespan=lifespan,
        description=("Registration/profile slice with the remaining business operations planned." if implemented else
            "Operational service skeleton. The named business interface is planned; "
            "its functional operations are not implemented."
        ),
    )

    service = config["folder"]
    BUILD_INFO.labels(service, app.version).set(1)

    @app.middleware("http")
    async def record_metrics(request: Request, call_next):
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            template = getattr(route, "path", "unmatched")
            if template != "/metrics":
                HTTP_REQUESTS.labels(service, request.method, template, str(status)).inc()
                HTTP_LATENCY.labels(service, template).observe(time.perf_counter() - started)

    @app.get("/metrics", tags=["health"], include_in_schema=False)
    def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.get("/", tags=["foundation"])
    def metadata():
        return {
            "service": config["folder"],
            "stage": "functional_slice" if implemented else "foundation",
            "version": app.version,
            "implemented": ["service_metadata", "liveness", "database_readiness", *implemented],
            "functional_operations_implemented": bool(implemented),
            "functional_interface_complete": False,
            "planned_interface": config["interface"],
            "planned_requirements": config["requirements"],
            "planned_service_dependencies": config["dependencies"],
            "planned_external_interfaces": config["external_interfaces"],
        }

    @app.get("/health/live", tags=["health"])
    def live():
        return {"service": config["folder"], "status": "alive"}

    @app.get("/health/ready", tags=["health"], responses={503: {"description": "Owned database is unavailable or incomplete"}})
    def ready():
        try:
            with settings.connect() as connection:
                database, role = connection.execute(
                    "SELECT current_database(), current_user"
                ).fetchone()
                if database != settings.name or role != settings.user:
                    raise ValueError("Unexpected database identity")
                relations = dict(connection.execute(
                    "SELECT table_name, table_type FROM information_schema.tables "
                    "WHERE table_schema = 'public'"
                ).fetchall())
                if any(relations.get(t) != "BASE TABLE" for t in config["tables"]):
                    raise ValueError("Owned database tables are incomplete")
                if any(relations.get(v) != "VIEW" for v in config["views"]):
                    raise ValueError("Owned database views are incomplete")
            DATABASE_READY.labels(service).set(1)
            return {"service": config["folder"], "status": "ready", "database": "ready"}
        except (psycopg.Error, OSError, ValueError):
            # Keep connection details, password paths and provider messages out of HTTP responses.
            log.warning("Owned database is not ready for %s", config["folder"])
            DATABASE_READY.labels(service).set(0)
            return JSONResponse(
                status_code=503,
                content={"service": config["folder"], "status": "not_ready", "database": "unavailable"},
            )

    return app
