"""HTTP client for the Homevolt local API."""

from __future__ import annotations

import asyncio
import base64
import logging
from typing import Final

import aiohttp

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT: Final = 15
ENDPOINT_LOGS: Final = "/logs.json"
ENDPOINT_ERRORS: Final = "/error_report.json"
ENDPOINT_SCHEDULE: Final = "/schedule.json"
ENDPOINT_STATUS: Final = "/status.json"
ENDPOINT_CONSOLE: Final = "/console.json"
ENDPOINT_NODES: Final = "/nodes.json"
ENDPOINT_NODE_METRICS: Final = "/node_metrics.json"
ENDPOINT_ECU_SENSE: Final = "/ecu_sense.json"


class HomevoltExtraError(Exception):
    """Base error for the Homevolt local API."""


class HomevoltExtraConnectionError(HomevoltExtraError):
    """The device could not be reached or answered with an error."""


class HomevoltExtraAuthError(HomevoltExtraError):
    """The device rejected the credentials."""


def _basic_auth_header(username: str, password: str | None) -> dict[str, str]:
    """Return a Basic auth header. aiohttp.BasicAuth is deprecated."""
    if not password:
        return {}
    token = base64.b64encode(f"{username}:{password}".encode()).decode("ascii")
    return {"Authorization": f"Basic {token}"}


class HomevoltExtraClient:
    """Small async client for the Homevolt local web server."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        username: str,
        password: str | None,
    ) -> None:
        """Initialise the client."""
        self._session = session
        self._base_url = f"http://{host}"
        self._headers = _basic_auth_header(username, password)

    async def async_get_json(
        self, path: str, params: dict[str, str] | None = None
    ) -> object:
        """GET a JSON endpoint."""
        _LOGGER.debug("Fetching %s", path)
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                async with self._session.get(
                    f"{self._base_url}{path}", headers=self._headers, params=params
                ) as resp:
                    self._check_status(resp)
                    return await resp.json(content_type=None)
        except HomevoltExtraError:
            raise
        except (TimeoutError, aiohttp.ClientError) as err:
            raise HomevoltExtraConnectionError(str(err)) from err
        except ValueError as err:
            raise HomevoltExtraError(f"invalid JSON from {path}") from err

    async def async_console(self, command: str) -> str:
        """Run a console command and return the plain text response."""
        _LOGGER.debug("Running console command %s", command.split(" ", 1)[0])
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                async with self._session.post(
                    f"{self._base_url}{ENDPOINT_CONSOLE}",
                    headers=self._headers,
                    data={"cmd": command},
                ) as resp:
                    self._check_status(resp)
                    return await resp.text()
        except HomevoltExtraError:
            raise
        except (TimeoutError, aiohttp.ClientError) as err:
            raise HomevoltExtraConnectionError(str(err)) from err

    @staticmethod
    def _check_status(resp: aiohttp.ClientResponse) -> None:
        """Map HTTP status codes to client errors."""
        if resp.status in (401, 403):
            raise HomevoltExtraAuthError(f"HTTP {resp.status}")
        if resp.status >= 400:
            raise HomevoltExtraConnectionError(f"HTTP {resp.status}")
