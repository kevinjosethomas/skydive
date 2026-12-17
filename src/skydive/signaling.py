"""JSON session negotiation. The authorized exchange is supplied by the caller."""
from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping

from .actions import ProtocolError, _decode_json
from .client import Answer, Offer

Exchange = Callable[[bytes], Awaitable[tuple[int, bytes]]]
MAX_MESSAGE = 1_048_576


class SignalingError(ConnectionError):
    """Only the HTTP status is exposed. Response bodies may contain private data."""

    def __init__(self, status: int):
        self.status = status
        super().__init__(f"session negotiation returned HTTP {status}")


class SessionSignaler:
    """Bind one JSON session answer to a matching channel announcement.

    The exchange owns the trusted destination, authentication and HTTP transport.
    The session configuration is provider-specific and must contain no credentials.
    """

    def __init__(self, exchange: Exchange, session: Mapping[str, object], *,
                 instant_connect: bool | None = None):
        if instant_connect is not None and type(instant_connect) is not bool:
            raise ValueError("instant_connect must be a boolean or absent")
        self._exchange = exchange
        self._instant = instant_connect
        # Snapshot nested values so callers cannot change a pending negotiation.
        self._session = _decode_json(json.dumps(dict(session), allow_nan=False))

    async def __call__(self, offer: Offer) -> Answer:
        if offer.requested_actions:
            raise ProtocolError("this session format cannot confirm native actions")
        transport: dict[str, object] = {"type": "webrtc", "sdp": offer.sdp}
        if offer.channel_id is not None:
            if type(offer.channel_id) is not int or not 0 <= offer.channel_id < 65535:
                raise ProtocolError("invalid negotiated channel id")
            transport["dcid"] = offer.channel_id
        if self._instant is not None:
            transport["instant_connect"] = self._instant
        request = json.dumps({"session": self._session, "transport": transport},
                             separators=(",", ":"), allow_nan=False).encode("utf-8")
        if len(request) > MAX_MESSAGE:
            raise ProtocolError("session offer exceeds local limit")
        status, raw = await self._exchange(request)
        if type(status) is not int or not 100 <= status <= 599:
            raise ProtocolError("invalid HTTP status")
        if status != 201:
            raise SignalingError(status)
        if not isinstance(raw, bytes) or len(raw) > MAX_MESSAGE:
            raise ProtocolError("invalid session response body")
        obj = _decode_json(raw)
        if not isinstance(obj, dict):
            raise ProtocolError("invalid session response")
        session, remote = obj.get("session"), obj.get("transport")
        if not isinstance(session, dict) or not isinstance(remote, dict):
            raise ProtocolError("incomplete session response")
        session_id, sdp = session.get("id"), remote.get("sdp")
        if not isinstance(session_id, str) or not session_id.strip():
            raise ProtocolError("missing session ID")
        if remote.get("type") != "webrtc" or not isinstance(sdp, str) or not sdp.strip():
            raise ProtocolError("invalid WebRTC answer")
        return Answer(sdp, session_id=session_id)
