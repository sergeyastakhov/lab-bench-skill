"""Common device behaviour: identity, status, state save/recall."""

from __future__ import annotations

from typing import Self

import pyvisa
from transport import InstrumentError, PyVisaTransport, ScpiError, normalize_resource

__all__ = ["Instrument", "ScpiDevice"]


class Instrument:
    """Lifecycle shared by every bench driver.

    A driver owns one link and frees it in ``close``; the context manager is how the
    CLI and the recipes guarantee that a session never outlives the script. Drivers
    do not have to speak SCPI: the multimeter answers binary frames, so it derives
    from this class directly and keeps its own link.
    """

    def close(self) -> None:
        raise NotImplementedError

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


class ScpiDevice(Instrument):
    """Identity, status registers and state save/recall shared by both devices."""

    #: Substring that must appear in ``*IDN?`` for the driver to accept the link.
    model_marker: str = ""
    #: Whether the instrument answers ``*OPT?``; a silent meter costs a timeout.
    supports_options_query: bool = True
    #: Whether the link can report a firmware version at all. A meter without an
    #: identity query cannot, and the inventory then has no version to record.
    reports_firmware: bool = True

    def __init__(
        self,
        resource: str,
        port: int = 5555,
        timeout: float = 3.0,
        *,
        options: tuple[str, ...] = (),
        verify_model: bool = True,
        manager: pyvisa.ResourceManager | None = None,
    ) -> None:
        self.transport = PyVisaTransport(
            normalize_resource(resource, port), timeout, manager=manager
        )
        self.model = ""
        self.serial = ""
        self.firmware = ""
        self.configured_options = tuple(options)
        self.reported_options: tuple[str, ...] = ()
        self.options: tuple[str, ...] = self.configured_options
        if verify_model:
            self.identify()

    # -- lifecycle ---------------------------------------------------------
    def close(self) -> None:
        self.transport.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- identity ----------------------------------------------------------
    def identify(self) -> str:
        raw = self.transport.query("*IDN?")
        parts = [part.strip() for part in raw.split(",")]
        if len(parts) < 3:
            raise InstrumentError(f"unexpected *IDN? reply: {raw!r}")
        self.model = parts[1]
        self.serial = parts[2]
        self.firmware = parts[3] if len(parts) > 3 else ""
        if self.model_marker and self.model_marker.lower() not in self.model.lower():
            raise InstrumentError(
                f"{self.transport.resource} reports {self.model!r}; "
                f"this driver expects a {self.model_marker} instrument"
            )
        if self.supports_options_query:
            try:
                self.reported_options = tuple(
                    opt.strip()
                    for opt in self.transport.query("*OPT?").split(",")
                    if opt.strip()
                )
            except ScpiError:
                self.reported_options = ()
        self.options = tuple(
            dict.fromkeys((*self.configured_options, *self.reported_options))
        )
        return self.idn

    @property
    def idn(self) -> str:
        return f"{self.model} sn {self.serial} fw {self.firmware}"

    # -- housekeeping ------------------------------------------------------
    def write(self, command: str) -> None:
        self.transport.write(command)

    def query(self, command: str, timeout: float | None = None) -> str:
        return self.transport.query(command, timeout=timeout)

    def opc(self, timeout: float = 15.0) -> None:
        """Block until the instrument finished all pending operations."""
        self.transport.query("*OPC?", timeout=timeout)

    def clear_status(self) -> None:
        self.write("*CLS")

    def errors(self) -> list[tuple[int, str]]:
        """Drain the SCPI error queue, oldest first (empty list means clean)."""
        found: list[tuple[int, str]] = []
        for _ in range(32):
            raw = self.query(":SYSTem:ERRor?")
            try:
                code_text, message = raw.split(",", 1)
                code = int(code_text)
            except ValueError as exc:
                raise InstrumentError(f"unexpected error-queue reply: {raw!r}") from exc
            if code == 0:
                break
            found.append((code, message.strip().strip('"')))
        return found

    def raise_on_error(self, context: str = "") -> None:
        found = self.errors()
        if found:
            detail = "; ".join(f"{code} {message}" for code, message in found)
            raise InstrumentError(f"{context or 'command'} failed: {detail}")

    def reset(self) -> None:
        self.write("*RST")
        self.opc()

    def save_state(self, slot: int) -> None:
        self.write(f"*SAV {slot}")

    def recall_state(self, slot: int) -> None:
        self.write(f"*RCL {slot}")
        self.opc()
