import httpx
from fastapi import HTTPException


def request(operation, **payload):
    transport = httpx.HTTPTransport(uds="/run/connector-control/control.sock")
    try:
        with httpx.Client(transport=transport, timeout=60) as client:
            response = client.post("http://gateway/" + operation, json=payload)
            if response.status_code != 200:
                try:
                    detail = response.json().get("detail")
                except (ValueError, AttributeError):
                    detail = None
                if not isinstance(detail, str) or len(detail) > 200:
                    detail = "Connector verification unavailable"
                raise HTTPException(response.status_code, detail)
            return response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, "Connector gateway unavailable") from None
