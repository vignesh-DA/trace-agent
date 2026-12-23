import httpx
from fastapi import HTTPException


def request(operation, **payload):
    transport = httpx.HTTPTransport(uds="/run/connector-control/control.sock")
    try:
        with httpx.Client(transport=transport, timeout=60) as client:
            response = client.post("http://gateway/" + operation, json=payload)
            if response.status_code != 200:
                raise HTTPException(response.status_code, "Connector verification unavailable")
            return response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, "Connector gateway unavailable") from None
