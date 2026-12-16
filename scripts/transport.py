"""SCPI transport over PyVISA (pyvisa-py).

One transport owns one VISA session. Writes never answer; a query timeout closes
the session before the retry, so a late answer cannot be read as the next reply.
"""

from __future__ import annotations

import contextlib
import logging
import threading
import time
from dataclasses import dataclass
from typing import Self

import pyvisa
from pyvisa.constants import StatusCode
from pyvisa.errors import VisaIOError

_LOGGER = logging.getLogger(__name__)

__all__ = [
    "InstrumentError",
    "LinkError",
    "Measurement",
    "PyVisaTransport",
    "ScpiError",
    "ScpiTimeout",
    "normalize_resource",
]


class LinkError(RuntimeError):
    """Base class for everything that can go wrong on a link to the bench."""


class ScpiError(LinkError):
    """Base class for everything that can go wrong on the SCPI link."""


class ScpiTimeout(ScpiError):
    """No answer arrived in time.

    Either the query is not implemented by this firmware, or the instrument was
    busy. The transport drops the socket, because a late answer would otherwise
    be read as the reply to the next query.
    """


class InstrumentError(ScpiError):
    """The instrument answered, but reported a problem (range, protection, ...)."""


@dataclass(frozen=True)
class Measurement:
    """One simultaneous reading of voltage, current and power."""

    voltage: float
    current: float
    power: float


# --------------------------------------------------------------------------- #
# transport
# --------------------------------------------------------------------------- #
def normalize_resource(resource: str, port: int = 5555) -> str:
    """Turn a bare host into a PyVISA raw-socket resource.

    A full VISA string (``TCPIP0::…::SOCKET``, ``USB0::…::INSTR``) is returned
    unchanged, so the inventory can use any transport pyvisa-py supports.
    """
    value = resource.strip()
    if "::" in value or value.upper().startswith(
        ("TCPIP", "USB", "ASRL", "GPIB", "PXI", "VXI")
    ):
        return value
    return f"TCPIP0::{value}::{port}::SOCKET"


class PyVisaTransport:
    """Thread-safe SCPI transport over a PyVISA resource.

    One transport owns one VISA session. The instruments tolerate several
    sessions, but answers then interleave unpredictably, so the bench rule is one
    session per instrument per process. A timeout closes the session before the
    retry: a late answer would otherwise be read as the next query's reply.
    """

    def __init__(
        self,
        resource: str,
        timeout: float = 3.0,
        *,
        manager: pyvisa.ResourceManager | None = None,
    ) -> None:
        self.resource = normalize_resource(resource)
        self.timeout = timeout
        self._manager = manager
        self._session: pyvisa.resources.Resource | None = None
        self._lock = threading.RLock()

    # -- lifecycle ---------------------------------------------------------
    def _resource_manager(self) -> pyvisa.ResourceManager:
        if self._manager is None:
            try:
                self._manager = pyvisa.ResourceManager("@py")
            except Exception as exc:  # pyvisa raises several backend errors
                raise ScpiError(
                    "cannot create the pyvisa-py ResourceManager; "
                    "install pyvisa and pyvisa-py"
                ) from exc
        return self._manager

    # The Rigol LAN stack occasionally accepts the TCP connection and then never
    # answers the VISA handshake; a second attempt a moment later succeeds.
    #
    # The old DP832 firmware 00.01.14 could drop off the network entirely: the port
    # stopped answering until someone pressed Apply in the LAN settings. Rigol replaced
    # the LAN library in 00.01.16, and the bench unit runs 00.01.22, so a failure now
    # points to a recurrence or a network problem. Retrying longer only wastes time,
    # so the caller gets the error quickly; see references/bench-facts.md.
    OPEN_ATTEMPTS = 3
    OPEN_PAUSE_S = 0.8

    def open(self) -> None:
        with self._lock:
            if self._session is not None:
                return
            session = None
            last_error: Exception | None = None
            for attempt in range(self.OPEN_ATTEMPTS):
                try:
                    session = self._resource_manager().open_resource(self.resource)
                    break
                except VisaIOError as exc:
                    last_error = exc
                except Exception as exc:  # noqa: BLE001 - pyvisa-py raises bare Exception
                    last_error = exc
                if attempt + 1 < self.OPEN_ATTEMPTS:
                    _LOGGER.debug(
                        "reopening %s after a failed attempt %d: %s",
                        self.resource,
                        attempt + 1,
                        last_error,
                    )
                    time.sleep(self.OPEN_PAUSE_S)
            if session is None:
                raise ScpiError(
                    f"cannot open {self.resource!r}: {last_error}"
                ) from last_error
            try:
                session.timeout = int(self.timeout * 1000)
                session.read_termination = "\n"
                session.write_termination = "\n"
            except (AttributeError, ValueError) as exc:
                with contextlib.suppress(Exception):
                    session.close()
                raise ScpiError(
                    f"cannot configure {self.resource!r} as a text SCPI link: {exc}"
                ) from exc
            self._session = session

    def close(self) -> None:
        with self._lock:
            if self._session is not None:
                with contextlib.suppress(Exception):
                    self._session.close()
                self._session = None

    def __enter__(self) -> Self:
        self.open()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- raw I/O -----------------------------------------------------------
    def write(self, command: str) -> None:
        with self._lock:
            self.open()
            assert self._session is not None
            try:
                self._session.write(command)
            except VisaIOError as exc:
                self.close()
                raise ScpiError(f"write failed: {command!r}: {exc}") from exc

    @staticmethod
    def _is_timeout(exc: VisaIOError) -> bool:
        code = getattr(exc, "error_code", None)
        return code == int(StatusCode.error_timeout) or "timeout" in str(exc).lower()

    def read_line(self, timeout: float | None = None) -> str:
        with self._lock:
            self.open()
            assert self._session is not None
            previous = self._session.timeout
            if timeout is not None:
                self._session.timeout = int(timeout * 1000)
            try:
                return self._session.read().strip()
            except VisaIOError as exc:
                self.close()
                if self._is_timeout(exc):
                    raise ScpiTimeout(
                        f"no reply within {timeout if timeout is not None else self.timeout}s"
                    ) from exc
                raise ScpiError(f"read failed: {exc}") from exc
            finally:
                if self._session is not None:
                    self._session.timeout = previous

    def query(
        self, command: str, timeout: float | None = None, retries: int = 1
    ) -> str:
        """Send a query and read one line.

        One retry is the default because the instruments occasionally stall for
        tens of milliseconds; reopening the resource is cheap and keeps long
        runs alive. An empty answer means "not supported".
        """
        attempt = 0
        while True:
            try:
                with self._lock:
                    self.write(command)
                    answer = self.read_line(timeout)
                if not answer:
                    raise ScpiTimeout(f"empty answer to {command!r}")
                return answer
            except ScpiTimeout:
                if attempt >= retries:
                    raise
                attempt += 1
                _LOGGER.debug("retrying query after timeout: %s", command)

    # -- typed helpers -----------------------------------------------------
    def query_binary(
        self,
        command: str,
        *,
        datatype: str = "B",
        container: type = bytes,
        timeout: float | None = None,
    ) -> bytes:
        """Query a binary block (waveform, screenshot) and return raw bytes."""
        with self._lock:
            self.open()
            assert self._session is not None
            previous = self._session.timeout
            if timeout is not None:
                self._session.timeout = round(timeout * 1000)
            try:
                result = self._session.query_binary_values(
                    command,
                    datatype=datatype,
                    is_big_endian=False,
                    container=container,
                )
                return bytes(result)
            except VisaIOError as exc:
                self.close()
                code = getattr(exc, "error_code", None)
                if code == StatusCode.error_timeout:
                    raise ScpiTimeout(f"timeout waiting for {command!r}") from exc
                raise ScpiError(f"{command!r} failed: {exc}") from exc
            finally:
                if self._session is not None:
                    self._session.timeout = previous

    def query_float(self, command: str) -> float:
        raw = self.query(command)
        try:
            return float(raw)
        except ValueError as exc:
            raise InstrumentError(
                f"expected a number from {command!r}, got {raw!r}"
            ) from exc

    def query_int(self, command: str) -> int:
        return round(self.query_float(command))

    def query_bool(self, command: str) -> bool:
        answer = self.query(command).upper()
        if answer in {"ON", "1", "YES"}:
            return True
        if answer in {"OFF", "0", "NO"}:
            return False
        raise InstrumentError(f"expected ON/OFF from {command!r}, got {answer!r}")
