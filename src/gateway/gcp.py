"""Read-only Google Cloud calls using short-lived impersonated credentials."""

import json
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

import google.auth
from google.auth import impersonated_credentials
from google.auth.transport.requests import AuthorizedSession

PROJECT = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")


def session(account):
    source, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    from google.oauth2 import service_account
    if isinstance(source, service_account.Credentials):
        raise PermissionError("Static service-account keys are disabled")
    credentials = impersonated_credentials.Credentials(
        source_credentials=source, target_principal=account,
        target_scopes=["https://www.googleapis.com/auth/cloud-platform"], lifetime=600,
    )
    return AuthorizedSession(credentials)


def call(client, method, url, **kwargs):
    if not any(method == verb and re.fullmatch(path, url) for verb, path in READ_OPERATIONS):
        raise PermissionError("Unregistered Google API operation")
    with client.request(method, url, timeout=12, allow_redirects=False, stream=True, **kwargs) as response:
        response.raise_for_status()
        if not 200 <= response.status_code < 300:
            raise ValueError("Unexpected Google response")
        data = bytearray()
        for chunk in response.iter_content(16384):
            if len(data) + len(chunk) > 1048576:
                raise ValueError("Google response exceeds the byte limit")
            data.extend(chunk)
        return json.loads(data)


READ_OPERATIONS = (
    ("POST", r"https://logging\.googleapis\.com/v2/entries:list"),
    ("GET", r"https://monitoring\.googleapis\.com/v3/projects/[a-z0-9-]+/(timeSeries|metricDescriptors)"),
    ("GET", r"https://run\.googleapis\.com/v2/projects/[a-z0-9-]+/locations/[a-z0-9-]+/services(/[a-z0-9-]+/revisions)?"),
    ("GET", r"https://bigquery\.googleapis\.com/bigquery/v2/projects/[a-z0-9-]+/(datasets(/[A-Za-z0-9_]+/tables)?|jobs)"),
    ("GET", r"https://storage\.googleapis\.com/storage/v1/b(/[a-z0-9_.-]+/o)?"),
)


def connection_session(connection):
    if connection["target_service_account"]:
        return session(connection["target_service_account"])
    from src.gateway.connector_control import google_token
    from google.oauth2.credentials import Credentials
    return AuthorizedSession(Credentials(google_token(connection["owner"])))


def verify_connection(connection):
    from requests.exceptions import HTTPError
    project, region = connection["project_id"], connection["region"]
    end = datetime.now(UTC)
    probes = {
        "Cloud Logging": ("POST", "https://logging.googleapis.com/v2/entries:list",
                          {"json":{"resourceNames":["projects/"+project],"orderBy":"timestamp desc","pageSize":1}}),
        "Cloud Monitoring": ("GET", f"https://monitoring.googleapis.com/v3/projects/{project}/timeSeries",
                            {"params":{"filter":'metric.type="run.googleapis.com/request_count"',
                            "interval.startTime":(end-timedelta(minutes=5)).isoformat(),"interval.endTime":end.isoformat(),
                            "view":"HEADERS","pageSize":1}}),
        "Cloud Run": ("GET", f"https://run.googleapis.com/v2/projects/{project}/locations/{region}/services",{"params":{"pageSize":1}}),
        "BigQuery": ("GET", f"https://bigquery.googleapis.com/bigquery/v2/projects/{project}/datasets",{"params":{"maxResults":1}}),
        "Cloud Storage": ("GET","https://storage.googleapis.com/storage/v1/b",{"params":{"project":project,"maxResults":1}}),
    }
    checks = {}
    with connection_session(connection) as client:
        for label, (method, url, options) in probes.items():
            try:
                call(client, method, url, **options)
                checks[label] = "VERIFIED"
            except HTTPError as exc:
                checks[label] = f"HTTP {exc.response.status_code}"
    core_ok = all(checks[k]=="VERIFIED" for k in ("Cloud Logging","Cloud Monitoring"))
    return {"status":"VERIFIED" if core_ok else "ERROR","checks":checks}


def verify(project, account):
    from requests.exceptions import HTTPError
    with session(account) as client:
        checks = [
            ("roles/logging.viewer", "POST", "https://logging.googleapis.com/v2/entries:list",
             {"json": {"resourceNames": [f"projects/{project}"], "pageSize": 1}}),
            ("roles/monitoring.viewer", "GET",
             f"https://monitoring.googleapis.com/v3/projects/{project}/metricDescriptors",
             {"params": {"pageSize": 1}}),
        ]
        for role, method, url, options in checks:
            try:
                call(client, method, url, **options)
            except HTTPError as exc:
                if exc.response.status_code == 403:
                    return {"status":"ERROR", "detail":f"Access denied for {role} operation; check IAM and API enablement"}
                raise
    return {"status":"VERIFIED"}


def read(connection, name, scope, start, end, level, substring, offset, entity=""):
    project = connection["project_id"]
    region = connection["region"]
    service = scope["service"]
    if not PROJECT.fullmatch(project) or offset:
        raise PermissionError("Unsupported GCP page request")
    anchor = datetime.fromisoformat(scope["timestamp"])
    start = start or anchor - timedelta(hours=1)
    end = end or anchor + timedelta(minutes=5)
    if end < start or end - start > timedelta(hours=24):
        raise PermissionError("Invalid GCP time window")
    quote_filter = lambda value: json.dumps(value)
    with connection_session(connection) as client:
        bq = f"https://bigquery.googleapis.com/bigquery/v2/projects/{project}"
        buckets = "https://storage.googleapis.com/storage/v1/b"
        operations = {
            "list_cloud_services": (f"https://run.googleapis.com/v2/projects/{project}/locations/{region}/services",
                                    "services", {"pageSize":30,"fields":"nextPageToken,services(name,latestReadyRevision,trafficStatuses)"}),
            "list_datasets": (bq+"/datasets", "datasets", {"maxResults":30,"fields":"nextPageToken,datasets(datasetReference)"}),
            "list_jobs": (bq+"/jobs", "jobs", {"maxResults":30,"fields":"nextPageToken,jobs(jobReference,state)"}),
            "list_buckets": (buckets, "items", {"project":project,"maxResults":30,"fields":"nextPageToken,items(name,location)"}),
        }
        if name == "list_tables":
            if not re.fullmatch(r"[A-Za-z0-9_]+", entity):
                raise PermissionError("Dataset identifier required")
            operations[name] = (bq+"/datasets/"+entity+"/tables","tables",
                                {"maxResults":30,"fields":"nextPageToken,tables(tableReference,type)"})
        if name == "list_storage_objects":
            if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{1,220}[a-z0-9]",entity):
                raise PermissionError("Bucket name required")
            # Require positive project membership before inspecting bucket metadata.
            allowed = call(client,"GET",buckets,params={"project":project,"prefix":entity,
                           "maxResults":1,"fields":"items(name)"})
            if not any(item["name"] == entity for item in allowed.get("items", [])):
                raise PermissionError("Bucket outside project")
            operations[name] = (buckets+"/"+entity+"/o","items",
                                {"maxResults":30,"fields":"nextPageToken,items(name,size,updated,generation)"})
        if name in operations:
            url, key, params = operations[name]
            body = call(client, "GET", url, params=params)
            observed = datetime.now(UTC).isoformat()
            return {"updates":[{"created":observed,"text":json.dumps(item)} for item in body.get(key,[])],
                    "has_more":bool(body.get("nextPageToken"))}
        if name in ("search_logs", "get_audit_events"):
            filters = [f'timestamp >= "{start.astimezone(UTC).isoformat()}"',
                       f'timestamp <= "{end.astimezone(UTC).isoformat()}"']
            if name == "search_logs":
                filters += ['resource.type="cloud_run_revision"',
                            "resource.labels.service_name=" + quote_filter(service),
                            "resource.labels.location=" + quote_filter(region)]
                if level:
                    if level.upper() not in ("DEFAULT","DEBUG","INFO","NOTICE","WARNING","ERROR","CRITICAL","ALERT","EMERGENCY"):
                        raise PermissionError("Invalid severity")
                    filters.append("severity>=" + level.upper())
                if substring:
                    filters.append(":" + quote_filter(substring))
            else:
                filters.append('logName:"cloudaudit.googleapis.com"')
            body = call(client, "POST", "https://logging.googleapis.com/v2/entries:list", json={
                "resourceNames": [f"projects/{project}"], "filter": " AND ".join(filters),
                "pageSize": 100, "orderBy": "timestamp desc",
            })
            entries = [entry for entry in body.get("entries", [])
                       if any(key in entry for key in ("textPayload", "jsonPayload", "protoPayload"))]
            return {"entries": entries, "has_more": bool(body.get("nextPageToken"))}
        if name == "query_metrics":
            metric = 'metric.type="run.googleapis.com/request_count" AND resource.type="cloud_run_revision"'
            metric += " AND resource.labels.service_name=" + quote_filter(service)
            metric += " AND resource.labels.location=" + quote_filter(region)
            metric += ' AND metric.labels.response_code_class="5xx"'
            body = call(client, "GET", f"https://monitoring.googleapis.com/v3/projects/{project}/timeSeries",
                        params={"filter": metric, "interval.startTime": (start - (end - start)).isoformat(),
                                "interval.endTime": end.isoformat(), "view": "FULL", "pageSize": 100})
            totals = {}
            for series in body.get("timeSeries", []):
                for point in series.get("points", []):
                    stamp = point["interval"]["endTime"]
                    value = next(iter(point["value"].values()))
                    totals[stamp] = totals.get(stamp, 0) + float(value)
            values = [[stamp, value] for stamp, value in sorted(totals.items())]
            return {"data": {"result": [{"metric": {"service": service, "name": "http_5xx"},
                                         "values": values}] if values else []},
                    "has_more": bool(body.get("nextPageToken"))}
        if name == "list_deployments":
            parent = f"projects/{project}/locations/{region}/services/{quote(service, safe='')}"
            body = call(client, "GET", f"https://run.googleapis.com/v2/{parent}/revisions",
                        params={"pageSize": 100})
            updates = [{"created": r["createTime"], "text": json.dumps({
                "revision": r["name"], "images": [c.get("image") for c in r.get("containers", [])],
            })} for r in body.get("revisions", [])]
            return {"updates": updates, "has_more": bool(body.get("nextPageToken"))}
    raise PermissionError("Unsupported GCP operation")
