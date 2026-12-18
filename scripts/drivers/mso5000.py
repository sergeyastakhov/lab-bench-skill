"""Rigol MSO5000 family oscilloscopes: MSO5072/5074, MSO5102/5104, MSO5204, MSO5354."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

from base import ScpiDevice
from transport import InstrumentError

__all__ = [
    "AwgState",
    "ChannelState",
    "DigitalChannel",
    "Mso5000",
    "Mso5000Model",
    "Timebase",
    "Waveform",
]


@dataclass(frozen=True, slots=True)
class Mso5000Model:
    """One model in the MSO5000 family."""

    name: str
    bandwidth_mhz: int
    channels: int


MODELS: dict[str, Mso5000Model] = {
    "MSO5072": Mso5000Model("MSO5072", 70, 2),
    "MSO5074": Mso5000Model("MSO5074", 70, 4),
    "MSO5102": Mso5000Model("MSO5102", 100, 2),
    "MSO5104": Mso5000Model("MSO5104", 100, 4),
    "MSO5204": Mso5000Model("MSO5204", 200, 4),
    "MSO5354": Mso5000Model("MSO5354", 350, 4),
}

NO_SIGNAL = 1e30


@dataclass(frozen=True, slots=True)
class ChannelState:
    channel: int
    display: bool
    scale: float
    offset: float
    coupling: str
    probe: float


@dataclass(frozen=True, slots=True)
class Timebase:
    scale: float
    offset: float


@dataclass(frozen=True, slots=True)
class AwgState:
    channel: int
    function: str
    frequency: float
    amplitude: float
    offset: float
    output: bool


@dataclass(frozen=True, slots=True)
class DigitalChannel:
    index: int
    display: bool
    label: str
    position: int


@dataclass(frozen=True, slots=True)
class Waveform:
    channel: int
    x_increment: float
    x_origin: float
    x_reference: float
    y_increment: float
    y_origin: float
    y_reference: float
    raw: bytes
    time: tuple[float, ...]
    voltage: tuple[float, ...]


class Mso5000(ScpiDevice):
    """Common driver for the MSO5000 family.

    The scope has no output to switch off, so the base context manager only
    closes the VISA session. Trigger, acquisition and display subsystems are
    available through ``write``/``query``; the helpers below cover the common
    "configure, capture, measure, screenshot" path.
    """

    model_marker = "MSO5"
    MODEL_NAMES = tuple(MODELS)
    MEASURE_ITEMS = (
        "VMAX",
        "VMIN",
        "VPP",
        "VTOP",
        "VBASe",
        "VAMP",
        "VAVG",
        "VRMS",
        "OVERshoot",
        "PREShoot",
        "PERIod",
        "FREQuency",
        "RTIMe",
        "FTIMe",
        "PWIDth",
        "NWIDth",
        "PDUTy",
        "NDUTy",
        "TVMAX",
        "TVMIN",
    )

    def __init__(
        self,
        resource: str,
        model: str,
        port: int = 5555,
        timeout: float = 10.0,
        *,
        options: tuple[str, ...] = (),
        verify_model: bool = True,
        manager: object | None = None,
    ) -> None:
        if model not in MODELS:
            raise ValueError(
                f"unsupported MSO5000 model {model!r}; supported: {', '.join(MODELS)}"
            )
        self.model_name = model
        self._model = MODELS[model]
        super().__init__(
            resource,
            port,
            timeout,
            options=options,
            verify_model=verify_model,
            manager=manager,
        )
        if verify_model and self.model.upper() != model.upper():
            raise InstrumentError(
                f"configured model {model!r}, instrument reports {self.model!r}"
            )

    @property
    def channel_count(self) -> int:
        return self._model.channels

    def has_option(self, name: str) -> bool:
        """Whether the inventory says the option/accessory is present."""
        wanted = name.strip().upper()
        return wanted in {item.upper() for item in self.options}

    def option_status(self, name: str) -> int:
        """Raw ``:SYSTem:OPTion:STATus?``; some firmware reports 0 even when usable."""
        return self.transport.query_int(f":SYSTem:OPTion:STATus? {name.upper()}")

    def _channel(self, channel: int) -> int:
        if not 1 <= channel <= self.channel_count:
            raise ValueError(
                f"{self.model_name} has channels 1..{self.channel_count}, got {channel}"
            )
        return channel

    # -- acquisition -------------------------------------------------------
    def run(self) -> None:
        self.write(":RUN")

    def stop(self) -> None:
        self.write(":STOP")

    def single(self) -> None:
        self.write(":SINGle")

    def autoscale(self) -> None:
        self.write(":AUToscale")
        self.opc()

    def trigger_status(self) -> str:
        return self.query(":TRIGger:STATus?").strip().upper()

    def acquire_type(self) -> str:
        return self.query(":ACQuire:TYPE?").strip().upper()

    def set_acquire_type(self, kind: str) -> None:
        key = kind.upper()
        allowed = {"NORM", "NORMAL", "AVER", "AVERAGES", "PEAK", "ULTRA"}
        if key not in allowed:
            raise ValueError(
                f"acquire type must be one of {sorted(allowed)}, got {kind}"
            )
        self.write(f":ACQuire:TYPE {key}")

    def sample_rate(self) -> float:
        return self.transport.query_float(":ACQuire:SRATe?")

    def memory_depth(self) -> float:
        return self.transport.query_float(":ACQuire:MDEPth?")

    # -- channels ----------------------------------------------------------
    def channel(self, channel: int) -> ChannelState:
        ch = self._channel(channel)
        return ChannelState(
            channel=ch,
            display=self.transport.query_bool(f":CHANnel{ch}:DISPlay?"),
            scale=self.transport.query_float(f":CHANnel{ch}:SCALe?"),
            offset=self.transport.query_float(f":CHANnel{ch}:OFFSet?"),
            coupling=self.query(f":CHANnel{ch}:COUPling?").strip().upper(),
            probe=self.transport.query_float(f":CHANnel{ch}:PROBe?"),
        )

    def set_channel(
        self,
        channel: int,
        *,
        display: bool | None = None,
        scale: float | None = None,
        offset: float | None = None,
        coupling: str | None = None,
        probe: float | None = None,
    ) -> ChannelState:
        ch = self._channel(channel)
        if display is not None:
            self.write(f":CHANnel{ch}:DISPlay {'ON' if display else 'OFF'}")
        if offset is not None:
            if abs(offset) > 100.0:
                raise ValueError(f"CH{ch} offset {offset} outside ±100 V")
            self.write(f":CHANnel{ch}:OFFSet {offset:.6g}")
        if coupling is not None:
            key = coupling.upper()
            if key not in {"AC", "DC", "GND"}:
                raise ValueError(f"coupling must be AC, DC or GND, got {coupling!r}")
            self.write(f":CHANnel{ch}:COUPling {key}")
        if probe is not None:
            if not 0.001 <= probe <= 1000.0:
                raise ValueError(f"CH{ch} probe {probe} outside 0.001..1000")
            self.write(f":CHANnel{ch}:PROBe {probe:.6g}")
        if scale is not None:
            # On MSO5000, SCALe is the displayed voltage per division after
            # the probe attenuation has been applied. A 100X probe therefore
            # allows up to 10 V/div * 100 = 1000 V/div, not 10 V/div.
            effective_probe = (
                probe if probe is not None else self.channel(channel).probe
            )
            max_scale = 10.0 * effective_probe
            if not 0.0005 <= scale <= max_scale:
                raise ValueError(
                    f"CH{ch} scale {scale} outside 0.5 mV/div..{max_scale:g} V/div"
                )
            self.write(f":CHANnel{ch}:SCALe {scale:.6g}")
        return self.channel(ch)

    # -- timebase ----------------------------------------------------------
    def timebase(self) -> Timebase:
        return Timebase(
            scale=self.transport.query_float(":TIMebase:MAIN:SCALe?"),
            offset=self.transport.query_float(":TIMebase:MAIN:OFFSet?"),
        )

    def set_timebase(self, scale: float, offset: float | None = None) -> Timebase:
        if not 1e-9 <= scale <= 1000.0:
            raise ValueError(f"timebase {scale} outside 1 ns/div..1000 s/div")
        self.write(f":TIMebase:MAIN:SCALe {scale:.6g}")
        if offset is not None:
            self.write(f":TIMebase:MAIN:OFFSet {offset:.6g}")
        return self.timebase()

    # -- built-in AWG ------------------------------------------------------
    def _awg(self, channel: int) -> int:
        if channel not in (1, 2):
            raise ValueError(f"AWG has channels 1..2, got {channel}")
        return channel

    def awg_state(self, channel: int = 1) -> AwgState:
        ch = self._awg(channel)
        return AwgState(
            channel=ch,
            function=self.query(f":SOURce{ch}:FUNCtion?").strip().upper(),
            frequency=self.transport.query_float(f":SOURce{ch}:FREQuency?"),
            amplitude=self.transport.query_float(f":SOURce{ch}:VOLTage?"),
            offset=self.transport.query_float(f":SOURce{ch}:VOLTage:OFFSet?"),
            output=self.transport.query_bool(f":SOURce{ch}:OUTPut?"),
        )

    def set_awg(
        self,
        channel: int = 1,
        *,
        function: str | None = None,
        frequency: float | None = None,
        amplitude: float | None = None,
        offset: float | None = None,
        output: bool | None = None,
    ) -> AwgState:
        ch = self._awg(channel)
        if function is not None:
            key = function.upper()
            if key not in {
                "SIN",
                "SINUSOID",
                "SQU",
                "SQUARE",
                "RAMP",
                "PULS",
                "PULSE",
                "NOIS",
                "NOISE",
                "DC",
                "USER",
                "ARB",
            }:
                raise ValueError(f"unsupported AWG function {function!r}")
            self.write(f":SOURce{ch}:FUNCtion {key}")
        if frequency is not None:
            if not 0.0 < frequency <= 25e6:
                raise ValueError(f"AWG frequency {frequency} outside 0..25 MHz")
            self.write(f":SOURce{ch}:FREQuency {frequency:.9g}")
        if amplitude is not None:
            if not 0.0 < amplitude <= 5.0:
                raise ValueError(f"AWG amplitude {amplitude} outside 0..5 Vpp")
            self.write(f":SOURce{ch}:VOLTage {amplitude:.9g}")
        if offset is not None:
            if abs(offset) > 2.5:
                raise ValueError(f"AWG offset {offset} outside ±2.5 V")
            self.write(f":SOURce{ch}:VOLTage:OFFSet {offset:.9g}")
        if output is not None:
            self.write(f":SOURce{ch}:OUTPut {'ON' if output else 'OFF'}")
        return self.awg_state(ch)

    def set_awg_output(self, channel: int = 1, on: bool = True) -> bool:
        ch = self._awg(channel)
        self.write(f":SOURce{ch}:OUTPut {'ON' if on else 'OFF'}")
        return self.transport.query_bool(f":SOURce{ch}:OUTPut?")

    # -- logic analyzer / PLA2216 -----------------------------------------
    def logic_analyzer_state(self) -> bool:
        return self.transport.query_bool(":LA:STATe?")

    def set_logic_analyzer(self, on: bool) -> bool:
        self.write(f":LA:STATe {'ON' if on else 'OFF'}")
        return self.logic_analyzer_state()

    def digital_channel(self, index: int) -> DigitalChannel:
        if not 0 <= index <= 15:
            raise ValueError(f"digital channel must be D0..D15, got {index}")
        return DigitalChannel(
            index=index,
            display=self.transport.query_bool(f":LA:DIGital:DISPlay? D{index}"),
            label=self.query(f":LA:DIGital:LABel? D{index}").strip(),
            position=self.transport.query_int(f":LA:DIGital:POSition? D{index}"),
        )

    def set_digital_channel(
        self,
        index: int,
        *,
        display: bool | None = None,
        label: str | None = None,
        position: int | None = None,
    ) -> DigitalChannel:
        if not 0 <= index <= 15:
            raise ValueError(f"digital channel must be D0..D15, got {index}")
        if display is not None:
            self.write(f":LA:DIGital:DISPlay D{index},{'ON' if display else 'OFF'}")
        if label is not None:
            self.write(f':LA:DIGital:LABel D{index},"{label}"')
        if position is not None:
            self.write(f":LA:DIGital:POSition D{index},{position}")
        return self.digital_channel(index)

    def logic_threshold(self, pod: int = 1) -> float:
        if pod not in (1, 2):
            raise ValueError(f"logic pod must be 1 or 2, got {pod}")
        return self.transport.query_float(f":LA:POD{pod}:THReshold?")

    def set_logic_threshold(self, volts: float, pod: int = 1) -> float:
        if pod not in (1, 2):
            raise ValueError(f"logic pod must be 1 or 2, got {pod}")
        if not -10.0 <= volts <= 10.0:
            raise ValueError(f"logic threshold {volts} outside ±10 V")
        self.write(f":LA:POD{pod}:THReshold {volts:.6g}")
        return self.logic_threshold(pod)

    def logic_size(self) -> str:
        return self.query(":LA:SIZE?").strip().upper()

    # -- serial decode -----------------------------------------------------
    def bus_mode(self, bus: int = 1) -> str:
        if not 1 <= bus <= 4:
            raise ValueError(f"bus must be 1..4, got {bus}")
        return self.query(f":BUS{bus}:MODE?").strip().upper()

    def set_bus_mode(self, mode: str, bus: int = 1) -> str:
        if not 1 <= bus <= 4:
            raise ValueError(f"bus must be 1..4, got {bus}")
        self.write(f":BUS{bus}:MODE {mode.upper()}")
        return self.bus_mode(bus)

    def bus_display(self, bus: int = 1) -> bool:
        if not 1 <= bus <= 4:
            raise ValueError(f"bus must be 1..4, got {bus}")
        return self.transport.query_bool(f":BUS{bus}:DISPlay?")

    def set_bus_display(self, on: bool, bus: int = 1) -> bool:
        if not 1 <= bus <= 4:
            raise ValueError(f"bus must be 1..4, got {bus}")
        self.write(f":BUS{bus}:DISPlay {'ON' if on else 'OFF'}")
        return self.bus_display(bus)

    # -- trigger -----------------------------------------------------------
    def edge_trigger(
        self,
        source: int | None = None,
        *,
        slope: str = "POSitive",
        level: float | None = None,
    ) -> None:
        if source is not None:
            ch = self._channel(source)
            self.write(f":TRIGger:EDGE:SOURce CHANnel{ch}")
        key = slope.upper()
        if key not in {"POS", "POSITIVE", "NEG", "NEGATIVE", "RFALL", "RFAL"}:
            raise ValueError(
                f"edge slope must be POSitive, NEGative or RFALl, got {slope!r}"
            )
        self.write(f":TRIGger:EDGE:SLOPe {key}")
        if level is not None:
            self.write(f":TRIGger:EDGE:LEVel {level:.6g}")

    def trigger_source(self) -> str:
        return self.query(":TRIGger:EDGE:SOURce?").strip().upper()

    # -- measurements ------------------------------------------------------
    def measure(self, item: str, channel: int = 1) -> float | None:
        """One measurement; ``None`` when the scope reports its no-signal value."""
        ch = self._channel(channel)
        key = item.upper()
        value = self.transport.query_float(f":MEASure:ITEM? {key},CHANnel{ch}")
        if abs(value) >= NO_SIGNAL:
            return None
        return value

    def measure_many(
        self, channel: int = 1, items: tuple[str, ...] | None = None
    ) -> dict[str, float | None]:
        return {
            item: self.measure(item, channel) for item in (items or self.MEASURE_ITEMS)
        }

    # -- waveform ----------------------------------------------------------
    def waveform(
        self,
        channel: int = 1,
        *,
        mode: str = "NORMal",
        fmt: str = "BYTE",
    ) -> Waveform:
        """Read one displayed waveform and convert it to time/voltage arrays."""
        ch = self._channel(channel)
        mode_key = mode.upper()
        if mode_key not in {"NORM", "NORMAL", "MAX", "MAXIMUM", "RAW"}:
            raise ValueError(
                f"waveform mode must be NORMal, MAXimum or RAW, got {mode!r}"
            )
        fmt_key = fmt.upper()
        if fmt_key not in {"BYTE", "WORD", "ASCII"}:
            raise ValueError(
                f"waveform format must be BYTE, WORD or ASCii, got {fmt!r}"
            )
        self.write(f":WAVeform:SOURce CHANnel{ch}")
        self.write(f":WAVeform:MODE {mode_key}")
        self.write(f":WAVeform:FORMat {fmt_key}")
        x_increment = self.transport.query_float(":WAVeform:XINCrement?")
        x_origin = self.transport.query_float(":WAVeform:XORigin?")
        x_reference = self.transport.query_float(":WAVeform:XREFerence?")
        y_increment = self.transport.query_float(":WAVeform:YINCrement?")
        y_origin = self.transport.query_float(":WAVeform:YORigin?")
        y_reference = self.transport.query_float(":WAVeform:YREFerence?")
        if fmt_key == "ASCII":
            raw = self.query(":WAVeform:DATA?").encode("ascii")
            values = [float(part) for part in raw.replace(",", " ").split()]
            time = tuple(
                (index - x_reference) * x_increment + x_origin
                for index in range(len(values))
            )
            return Waveform(
                channel=ch,
                x_increment=x_increment,
                x_origin=x_origin,
                x_reference=x_reference,
                y_increment=y_increment,
                y_origin=y_origin,
                y_reference=y_reference,
                raw=raw,
                time=time,
                voltage=tuple(values),
            )
        raw = self.transport.query_binary(
            ":WAVeform:DATA?",
            datatype="B" if fmt_key == "BYTE" else "H",
            timeout=15.0,
        )
        if fmt_key == "WORD":
            if len(raw) % 2:
                raise InstrumentError("odd-length WORD waveform block")
            samples = [value for (value,) in struct.iter_unpack("<H", raw)]
        else:
            samples = list(raw)
        voltages = tuple(
            (sample - y_origin - y_reference) * y_increment for sample in samples
        )
        time = tuple(
            (index - x_reference) * x_increment + x_origin
            for index in range(len(voltages))
        )
        return Waveform(
            channel=ch,
            x_increment=x_increment,
            x_origin=x_origin,
            x_reference=x_reference,
            y_increment=y_increment,
            y_origin=y_origin,
            y_reference=y_reference,
            raw=raw,
            time=time,
            voltage=voltages,
        )

    # -- screenshot --------------------------------------------------------
    def screenshot(self, path: str | Path) -> Path:
        """Save the current display as a BMP file (the scope's native format)."""
        target = Path(path)
        data = self.transport.query_binary(":DISPlay:DATA?", timeout=30.0)
        if not data:
            raise InstrumentError("scope returned an empty screenshot")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target


DRIVER = Mso5000
