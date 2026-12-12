"""Byte link to a serial instrument, on top of pyserial.

The SCPI instruments on this bench speak line-oriented text over PyVISA. The
multimeter does not: it answers a fixed five-byte request with a fixed nineteen-byte
frame, and there is nothing to parse as a line. That is why the meter gets its own
byte link instead of a ``PyVisaTransport``: ``read_exactly`` waits for a known number
of bytes, and the frame layout, not a terminator, decides where a message ends.

One link owns one port. The adapters on the bench are CH340 clones whose driver
rejects a ``SetCommState`` that repeats the baud rate the chip already runs at
(``ERROR_GEN_FAILURE``, "the attached device is not working"); pyserial's plain open
then fails even though the port exists. Reopening the port at another rate and
switching the baud rate afterwards goes through, so that fallback is tried only when
the direct open fails — a healthy adapter keeps the short path.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any, Self

from transport import LinkError

__all__ = ["SerialLink", "port_from_resource"]

_LOGGER = logging.getLogger(__name__)

_ASRL = re.compile(r"^ASRL(\d+)::INSTR$", re.IGNORECASE)


def port_from_resource(resource: str) -> str:
    """Turn an inventory resource into the port name pyserial opens.

    The inventory is written in PyVISA terms for the SCPI instruments
    (``ASRL7::INSTR``); a serial meter can use either that form or the plain port
    name. On Windows PyVISA's ``ASRL<n>`` is COM<n>, so both spellings end up in
    the same place. Elsewhere there is no portable mapping — ``ASRL8`` says
    nothing about ``/dev/ttyUSB0`` — so the error asks for the real port name
    instead of handing pyserial a string it cannot open.
    """
    value = resource.strip()
    match = _ASRL.match(value)
    if match is None:
        return value
    if _is_windows():
        return f"COM{match.group(1)}"
    raise LinkError(
        f"{value!r} is a PyVISA spelling and has no portable serial port name; "
        "put the OS port name in the inventory instead (for example /dev/ttyUSB0)"
    )


def _is_windows() -> bool:  # pragma: no cover - depends on the platform, not on logic
    import sys

    return sys.platform.startswith("win")


class SerialLink:
    """One serial session, opened on first use.

    ``factory`` is injectable so the tests can run without a port; it takes
    ``(port, baudrate, timeout)`` and returns an object with pyserial's
    ``read``/``write``/``reset_input_buffer``/``close``/``baudrate``.
    """

    #: Rate used to wake a CH340 adapter that refuses to reapply its own rate.
    WAKE_BAUD = 19200

    def __init__(
        self,
        port: str,
        baudrate: int = 9600,
        timeout: float = 1.0,
        *,
        wake_baud: int | None = None,
        factory: Any = None,
    ) -> None:
        self.port = port_from_resource(port)
        self.baudrate = baudrate
        self.timeout = timeout
        self.wake_baud = self.WAKE_BAUD if wake_baud is None else wake_baud
        self._factory = factory
        self._handle: Any = None
        self._lock = threading.RLock()

    # -- lifecycle ---------------------------------------------------------
    def _open_plain(self) -> Any:
        factory = self._factory or _pyserial_factory
        return factory(self.port, self.baudrate, self.timeout)

    def _open_woken(self) -> Any:
        """Open at another rate, then switch: the CH340 workaround."""
        factory = self._factory or _pyserial_factory
        handle = factory(self.port, self.wake_baud, self.timeout)
        try:
            handle.baudrate = self.baudrate
        except Exception as exc:
            handle.close()
            raise LinkError(
                f"cannot switch {self.port} from {self.wake_baud} to {self.baudrate} baud: {exc}"
            ) from exc
        _LOGGER.debug(
            "opened %s at %d baud and switched to %d: the adapter refused the direct open",
            self.port,
            self.wake_baud,
            self.baudrate,
        )
        return handle

    def open(self) -> None:
        with self._lock:
            if self._handle is not None:
                return
            try:
                self._handle = self._open_plain()
                return
            except Exception as exc:  # noqa: BLE001 - pyserial raises SerialException
                _LOGGER.debug("plain open of %s failed: %s", self.port, exc)
                first_error = exc
            try:
                self._handle = self._open_woken()
            except Exception as exc:
                raise LinkError(
                    f"cannot open {self.port!r} at {self.baudrate} baud: {first_error}; "
                    f"the wake fallback failed too: {exc}"
                ) from exc

    def close(self) -> None:
        with self._lock:
            if self._handle is not None:
                try:
                    self._handle.close()
                except Exception as exc:  # noqa: BLE001 - a broken port must still be dropped
                    _LOGGER.debug("closing %s failed: %s", self.port, exc)
                self._handle = None

    def __enter__(self) -> Self:
        self.open()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- raw I/O -----------------------------------------------------------
    def write(self, data: bytes) -> None:
        with self._lock:
            self.open()
            assert self._handle is not None
            try:
                self._handle.write(data)
                self._handle.flush()
            except Exception as exc:
                self.close()
                raise LinkError(f"write to {self.port} failed: {exc}") from exc

    def reset_input(self) -> None:
        """Drop whatever arrived earlier, so a late answer is not read as this one."""
        with self._lock:
            self.open()
            assert self._handle is not None
            try:
                self._handle.reset_input_buffer()
            except Exception as exc:
                self.close()
                raise LinkError(f"cannot flush {self.port}: {exc}") from exc

    def read_exactly(self, count: int, timeout: float | None = None) -> bytes:
        """Read ``count`` bytes, or return what arrived before the deadline.

        A short answer is not an error here: the caller decides whether a partial
        frame is worth reporting, and the timeout of the port makes the wait
        bounded.
        """
        with self._lock:
            self.open()
            assert self._handle is not None
            deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
            answer = bytearray()
            while len(answer) < count:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._set_timeout(remaining)
                try:
                    chunk = self._handle.read(count - len(answer))
                except Exception as exc:
                    self.close()
                    raise LinkError(f"read from {self.port} failed: {exc}") from exc
                if not chunk:
                    break
                answer.extend(chunk)
            return bytes(answer)

    def _set_timeout(self, timeout: float) -> None:
        handle = self._handle
        if handle is None:
            return
        try:
            handle.timeout = timeout
        except Exception as exc:  # noqa: BLE001 - a mock may not model the timeout
            _LOGGER.debug("%s does not accept a read timeout: %s", self.port, exc)


def _pyserial_factory(port: str, baudrate: int, timeout: float) -> Any:
    """Open a port with pyserial, 8N1, no flow control (what the meter expects)."""
    try:
        import serial
    except ImportError as exc:  # pragma: no cover - depends on the installation
        raise LinkError(
            "pyserial is not installed; a serial instrument needs 'pip install pyserial'"
        ) from exc
    try:
        return serial.Serial(
            port=port,
            baudrate=baudrate,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=timeout,
        )
    except serial.SerialException as exc:
        raise LinkError(f"cannot open {port!r} at {baudrate} baud: {exc}") from exc
