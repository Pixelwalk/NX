"""BlueZ D-Bus discovery and thread-safe RFCOMM socket transport."""

from __future__ import annotations

import logging
import re
import shutil
import socket
import subprocess
import threading
from dataclasses import dataclass
from typing import Callable

from .commands import expected_response_cmd
from .framing import Frame, FrameBuilder, FrameParser

logger = logging.getLogger(__name__)

# Standard Nothing / CMF Bluetooth service UUIDs
NOTHING_RFCOMM_UUID = "aeac4a03-dff5-498f-843a-34487cf133eb"
FAST_PAIR_UUID = "df21fe2c-2515-4fdb-8886-f12c4d67927c"

# Nothing Ear control RFCOMM channel (SDP lookup is always preferred when available).
# Never blindly probe low HFP/AT channels such as channel 3.
DEFAULT_FALLBACK_CHANNELS: tuple[int, ...] = (15,)

_NOTHING_NAME_RE = re.compile(r"\b(nothing|cmf|ear\s*\(|headphone\s*\()", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class BluetoothDevice:
    """Metadata for a paired/connected BlueZ audio device."""

    address: str
    name: str
    alias: str
    dbus_path: str
    paired: bool
    connected: bool
    uuids: tuple[str, ...] = ()

    @property
    def display_name(self) -> str:
        return self.alias or self.name or self.address

    @property
    def has_nothing_service(self) -> bool:
        return any(u.lower() == NOTHING_RFCOMM_UUID for u in self.uuids)

    @property
    def has_fast_pair(self) -> bool:
        return any(u.lower() == FAST_PAIR_UUID for u in self.uuids)

    @property
    def is_nothing_candidate(self) -> bool:
        if self.has_nothing_service:
            return True
        return bool(_NOTHING_NAME_RE.search(self.display_name))


def list_bluez_devices(only_nothing: bool = True) -> list[BluetoothDevice]:
    """Query BlueZ D-Bus (``org.bluez``) for paired/connected Bluetooth devices.

    Uses ``gi.repository.Gio`` so no extra Python D-Bus dependency is required.
    """
    try:
        from gi.repository import Gio
    except ImportError as exc:
        raise RuntimeError("PyGObject (gi.repository.Gio) is required for BlueZ D-Bus discovery") from exc

    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    result = bus.call_sync(
        "org.bluez",
        "/",
        "org.freedesktop.DBus.ObjectManager",
        "GetManagedObjects",
        None,
        None,
        Gio.DBusCallFlags.NONE,
        5000,
        None,
    )
    objects: dict[str, dict[str, dict[str, object]]] = result.unpack()[0]

    devices: list[BluetoothDevice] = []
    for path, interfaces in objects.items():
        dev = interfaces.get("org.bluez.Device1")
        if not dev:
            continue
        address = str(dev.get("Address", "")).strip()
        if not address:
            continue
        name = str(dev.get("Name", "")).strip()
        alias = str(dev.get("Alias", "")).strip()
        paired = bool(dev.get("Paired", False))
        connected = bool(dev.get("Connected", False))
        raw_uuids = dev.get("UUIDs", ()) or ()
        uuids = tuple(str(u) for u in raw_uuids)

        info = BluetoothDevice(
            address=address,
            name=name,
            alias=alias,
            dbus_path=path,
            paired=paired,
            connected=connected,
            uuids=uuids,
        )
        if not only_nothing or info.is_nothing_candidate:
            devices.append(info)

    # Sort connected Nothing devices with the vendor UUID first.
    devices.sort(key=lambda d: (not d.connected, not d.has_nothing_service, d.display_name.lower()))
    return devices


def discover_rfcomm_channel(address: str, uuid: str = NOTHING_RFCOMM_UUID, timeout: float = 5.0) -> int | None:
    """Resolve the RFCOMM channel for ``uuid`` on ``address`` using ``sdptool``."""
    sdptool = shutil.which("sdptool")
    if not sdptool:
        logger.debug("sdptool not found; falling back to channel probing")
        return None
    try:
        proc = subprocess.run(
            [sdptool, "browse", address],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.debug("sdptool browse failed for %s: %s", address, exc)
        return None

    output = proc.stdout or ""
    # Find the service record containing our target UUID, then grab its RFCOMM Channel.
    blocks = output.split("Service Name:")
    target = uuid.lower()
    for block in blocks:
        if target in block.lower():
            match = re.search(r"Channel:\s*(\d+)", block)
            if match:
                return int(match.group(1))
    return None


class RfcommTransportError(RuntimeError):
    """Raised when the RFCOMM transport fails to connect or exchange frames."""


class RfcommTransport:
    """Thread-safe Bluetooth Classic RFCOMM transport with frame correlation.

    Spawns a daemon reader thread that reassembles incoming frames with
    :class:`FrameParser`, matches responses by masked command ID
    (``cmd & 0x7FFF``), and dispatches unsolicited frames to an optional
    callback.
    """

    def __init__(
        self,
        address: str,
        channel: int | None = None,
        timeout: float = 3.0,
        fallback_channels: tuple[int, ...] = DEFAULT_FALLBACK_CHANNELS,
        on_unsolicited: Callable[[Frame], None] | None = None,
        debug_hex: bool = False,
    ) -> None:
        self.address = address
        self.channel = channel
        self.timeout = timeout
        self.fallback_channels = fallback_channels
        self.on_unsolicited = on_unsolicited
        self.debug_hex = debug_hex

        self._sock: socket.socket | None = None
        self._builder = FrameBuilder()
        self._parser = FrameParser()

        self._send_lock = threading.Lock()
        self._pending_lock = threading.Lock()
        self._pending: dict[int, tuple[threading.Event, list[Frame]]] = {}

        self._reader_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._connected_channel: int | None = None

    @property
    def is_connected(self) -> bool:
        return self._sock is not None and not self._stop_event.is_set()

    @property
    def connected_channel(self) -> int | None:
        return self._connected_channel

    def connect(self) -> int:
        """Open an RFCOMM socket using explicit channel, SDP, or fallback probe."""
        if not hasattr(socket, "AF_BLUETOOTH") or not hasattr(socket, "BTPROTO_RFCOMM"):
            raise RfcommTransportError("This Python build lacks AF_BLUETOOTH / BTPROTO_RFCOMM support")

        self.disconnect()
        self._stop_event.clear()
        self._parser.reset()

        channels_to_try: list[int] = []
        if self.channel is not None:
            channels_to_try.append(self.channel)
        else:
            sdp_ch = discover_rfcomm_channel(self.address)
            if sdp_ch is not None:
                channels_to_try.append(sdp_ch)
            for ch in self.fallback_channels:
                if ch not in channels_to_try:
                    channels_to_try.append(ch)

        last_err: Exception | None = None
        for ch in channels_to_try:
            sock: socket.socket | None = None
            try:
                sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
                sock.settimeout(self.timeout)
                sock.connect((self.address, ch))
                # Use shorter read timeout so the reader thread checks _stop_event promptly.
                sock.settimeout(0.25)
                self._sock = sock
                self._connected_channel = ch
                self._reader_thread = threading.Thread(
                    target=self._reader_loop,
                    name=f"nx-rfcomm-{self.address}",
                    daemon=True,
                )
                self._reader_thread.start()
                logger.debug("Connected to %s on RFCOMM channel %d", self.address, ch)
                return ch
            except OSError as exc:
                last_err = exc
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass

        raise RfcommTransportError(
            f"Unable to connect to {self.address} on RFCOMM channels {channels_to_try}: {last_err}"
        )

    def _mark_disconnected(self) -> None:
        """Close the underlying socket immediately and mark transport disconnected."""
        self._stop_event.set()
        sock = self._sock
        self._sock = None
        self._connected_channel = None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        with self._pending_lock:
            for event, _ in self._pending.values():
                event.set()
            self._pending.clear()

    def disconnect(self) -> None:
        """Close the RFCOMM socket and join the reader thread cleanly."""
        self._mark_disconnected()
        thread = self._reader_thread
        self._reader_thread = None
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.0)

    def reconnect(self) -> int:
        """Disconnect and re-establish the RFCOMM connection."""
        self.disconnect()
        return self.connect()

    def send_raw(self, cmd: int, payload: bytes = b"") -> bytes:
        """Encode and send a single frame without waiting for a response."""
        sock = self._sock
        if sock is None:
            raise RfcommTransportError("Transport is not connected")
        raw = self._builder.build(cmd, payload)
        if self.debug_hex:
            print(f"TX [{cmd:#06x}]: {raw.hex(' ').upper()}")
        logger.debug("TX cmd=%#06x len=%d raw=%s", cmd, len(payload), raw.hex(" ").upper())
        with self._send_lock:
            try:
                sock.sendall(raw)
            except OSError as exc:
                self._mark_disconnected()
                raise RfcommTransportError(f"RFCOMM send failed: {exc}") from exc
        return raw

    def send_command(
        self,
        cmd: int,
        payload: bytes = b"",
        response_cmd: int | None = None,
        timeout: float | None = None,
    ) -> Frame:
        """Send ``cmd`` and wait for the correlated response frame."""
        wait_cmd = expected_response_cmd(cmd) if response_cmd is None else response_cmd
        wait_timeout = self.timeout if timeout is None else timeout

        event = threading.Event()
        bucket: list[Frame] = []
        with self._pending_lock:
            self._pending[wait_cmd] = (event, bucket)

        try:
            self.send_raw(cmd, payload)
            if not event.wait(timeout=wait_timeout):
                raise TimeoutError(
                    f"Timed out after {wait_timeout:.2f}s waiting for response {wait_cmd:#06x} "
                    f"to command {cmd:#06x}"
                )
            if not bucket:
                raise RfcommTransportError("Connection closed while waiting for response")
            return bucket[0]
        finally:
            with self._pending_lock:
                self._pending.pop(wait_cmd, None)

    def _reader_loop(self) -> None:
        while not self._stop_event.is_set():
            sock = self._sock
            if sock is None:
                break
            try:
                data = sock.recv(1024)
            except socket.timeout:
                continue
            except OSError as exc:
                if not self._stop_event.is_set():
                    logger.debug("RFCOMM recv error: %s", exc)
                break

            if not data:
                logger.debug("RFCOMM peer closed connection")
                break

            if self.debug_hex:
                print(f"RX RAW ({len(data)}B): {data.hex(' ').upper()}")
            logger.debug("RX RAW (%dB): %s", len(data), data.hex(" ").upper())

            if b"AT+" in data:
                logger.debug("Ignoring unexpected HFP/AT bytes on RFCOMM stream: %r", data)
                continue

            for frame in self._parser.feed(data):
                self._dispatch_frame(frame)

        # Immediately tear down socket state on EOF / ECONNRESET / ENOTCONN.
        self._mark_disconnected()

    def _dispatch_frame(self, frame: Frame) -> None:
        if self.debug_hex:
            print(f"RX [{frame.cmd:#06x}]: {frame.to_hex()}")
        logger.debug("RX cmd=%#06x fsn=%d len=%d raw=%s", frame.cmd, frame.fsn, len(frame.payload), frame.to_hex())

        matched = False
        with self._pending_lock:
            entry = self._pending.get(frame.cmd)
            if entry is None:
                entry = self._pending.get(frame.base_cmd)
            if entry is not None:
                event, bucket = entry
                bucket.append(frame)
                event.set()
                matched = True

        if not matched and self.on_unsolicited is not None:
            try:
                self.on_unsolicited(frame)
            except Exception:
                logger.exception("Unhandled error in on_unsolicited callback")

    def __enter__(self) -> RfcommTransport:
        if not self.is_connected:
            self.connect()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.disconnect()
