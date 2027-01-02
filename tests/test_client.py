"""Deterministic SMP transport tests. No real serial or native GPIO needed."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import cbor2
import pytest
from smp import header

from pypinbridge import (Capability, ConfigurationError, ConnectionError,
                        ConnectionState, ManagementError, MappingEntry, Mode,
                        PartialOperationError, PinBridge, ProtocolError, RPC, RequestTimeoutError,
                        ServiceError, SessionLostError, UnsupportedOperationError)
from pypinbridge.GPIO import BCM, BOARD, IN, OUT, PUD_UP, PUD_DOWN, GPIOFacade
from pypinbridge._codec import decode_map


def encode_map(values):
    # Firmware uses an indefinite top-level map and definite nested maps.
    return b"\xbf" + b"".join(cbor2.dumps(k) + cbor2.dumps(v)
                                for k, v in values.items()) + b"\xff"


class Controller:
    def __init__(self, groups=(0, 10, 64, 65, 66, 256)):
        self.groups = groups
        self.metadata_major = 2
        self.gpio_major = 2
        self.application = "TestSketch"
        self.application_version = "1.0"
        self.library_version = "1.1.0"
        self.token = None
        self.resources = [("button", 1), ("led", 2), ("channel", 255), ("led2", 2)]
        self.methods = [("get", 1), ("set", 2)]
        self.requests = []
        self.callbacks = []
        self.led = 0
        self.value = 0
        self.threshold = 0
        self.override = None
        self.opens = self.closes = 0
        self.in_flight = 0
        self.max_in_flight = 0
        self.delay = 0

    def factory(self, settings):
        return FakeTransport(self)

    def answer(self, h, data):
        g, c = h.group_id, h.command_id
        if g == 0:
            return {"r": data["d"]} if c == 0 else {"buf_size": 128, "buf_count": 1}
        if g == 10:
            if c == 0:
                return {"count": len(self.groups)}
            index = data["index"]
            return {"group": self.groups[index],
                    **({"end": True} if index == len(self.groups) - 1 else {})}
        if g == 65:
            if c == 0:
                return {"arch": "AVR", "lib": self.library_version}
            if c == 1:
                return {"app": self.application, "appver": self.application_version}
            if c == 2:
                target = data["group"]
                name, major = {
                    64: ("org.pinbridge.gpio", self.gpio_major),
                    65: ("org.pinbridge.metadata", self.metadata_major),
                    66: ("org.pinbridge.methods", 1),
                }.get(target, ("org.example.custom", 1))
                return {"name": name, "major": major, "minor": 0}
            self.token = data["sid"]
            return {"sid": self.token}
        if data.get("sid") != self.token:
            return {"err": {"group": 65, "rc": 1}}
        sid = {"sid": self.token}
        if g in (64, 66):
            entries = self.resources if g == 64 else self.methods
            if c == 0:
                return {**sid, "count": len(entries)}
            if c == 1:
                name, value = entries[data["index"]]
                return {**sid, "name": name, ("caps" if g == 64 else "ops"): value}
            self.callbacks.append((g, c, dict(data)))
            if g == 66:
                if data["method"] == "set":
                    self.threshold = data["value"]
                    return sid
                return {**sid, "value": self.threshold}
            if c == 2:
                self.value = data.get("value", 0)
            if c == 3:
                return {**sid, "value": 1 if data["name"] == "button" else self.value}
            if c == 4:
                self.led = self.value = data["value"]
            if c == 5:
                return {**sid, "value": 1023}
            return sid
        self.callbacks.append((g, c, dict(data)))
        return {**data, "value": data.get("value", 7)}

    def transact(self, packet):
        h = header.Header.loads(packet[:8])
        data = cbor2.loads(packet[8:])
        self.requests.append((h, data))
        result = self.answer(h, data)
        body = encode_map(result)
        response = header.Header(header.OP(h.op + 1), h.version, header.Flag(0),
                                 len(body), h.group_id, h.sequence, h.command_id)
        if self.override:
            return self.override(h, data, response, body)
        return bytes(response) + body


class FakeTransport:
    def __init__(self, controller):
        self.controller = controller
        self.max_unencoded_size = 124

    async def connect(self, address, timeout):
        self.controller.opens += 1

    async def disconnect(self):
        self.controller.closes += 1

    def initialize(self, size):
        self.max_unencoded_size = size - 4

    async def send_and_receive(self, data):
        import asyncio
        c = self.controller
        c.in_flight += 1
        c.max_in_flight = max(c.max_in_flight, c.in_flight)
        try:
            if c.delay:
                await asyncio.sleep(c.delay)
            return c.transact(data)
        finally:
            c.in_flight -= 1


def bridge_for(controller, **kwargs):
    return PinBridge("fake", boot_delay=0, request_timeout=0.08, startup_timeout=1,
                     transport_factory=controller.factory, **kwargs)


def response_body(response, values):
    body = encode_map(values)
    return bytes(replace(response, length=len(body))) + body


def mapping():
    return {
        17: MappingEntry("button", "fixed-input", "local-only", "up"),
        18: MappingEntry("led", "fixed-output", "local-only"),
        22: MappingEntry("channel", "configurable", "release"),
        23: MappingEntry("led2", "fixed-output", "local-only"),
    }


def test_import_construction_discovery_and_no_implicit_callbacks():
    device = Controller()
    bridge = bridge_for(device)
    assert bridge.state is ConnectionState.CLOSED
    assert not device.requests and not device.opens
    with bridge:
        assert bridge.device_info.arch == "AVR"
        assert bridge.application_info.app == "TestSketch"
        assert bridge.capacity.request_limit == 124
        assert bridge.capacity.response_limit == 128
        assert bridge.gpio.resources()["led"].caps == Capability.WRITE
        assert bridge.methods()["set"].ops == 2
        assert len(device.token) == 8
        query_positions = [(h.group_id, h.command_id, d) for h, d in device.requests]
        first_meta = next(i for i, (g, c, d) in enumerate(query_positions) if g == 65)
        assert query_positions[first_meta] == (65, 2, {"group": 65})
        assert not device.callbacks
    assert device.closes == 1 and not device.callbacks


@pytest.mark.parametrize("sketch, library_version, app, appver", [
    ("basic_gpio", "1.2.1", "BasicGPIO", "1.0.0"),
    ("basic_gpio", "1.2.2", "BasicGPIO", "1.0.0"),
    ("basic_gpio_legacy", "1.1.0", "PinBridge", "1.1.0"),
])
def test_basic_gpio_script_application_identity(sketch, library_version, app, appver, monkeypatch):
    from pathlib import Path
    from runpy import run_path
    import pypinbridge.GPIO as GPIO

    device = Controller((0, 10, 64, 65))
    device.library_version = library_version
    device.application = app
    device.application_version = appver
    device.resources = [("button", 1), ("led", 2)]
    configure = GPIO.configure

    def configure_fake(**kwargs):
        configure(transport_factory=device.factory, **kwargs)

    monkeypatch.setattr(GPIO, "configure", configure_fake)
    run = run_path(str(Path(__file__).with_name("rpi_gpio.py")))["run"]
    run("fake", sketch, count=1, interval=0.001, boot_delay=0, interactive=False)
    assert device.opens == device.closes == 1
    assert device.led == 0


def test_gpio_and_arduino_same_session():
    device = Controller()
    with bridge_for(device) as bridge:
        gpio = bridge.gpio
        arduino = bridge.arduino
        assert gpio.read("button") == 1
        arduino.digitalWrite("led", gpio.read("button"))
        assert device.led == 1
        arduino.pinMode("channel", Mode.OUTPUT, initial=True)
        assert arduino.digitalRead("channel") == 1
        assert arduino.analogRead("channel") == 1023
        arduino.analogWrite("channel", 255)
        gpio.cleanup(["channel"])
        assert all(r["sid"] == device.token for _, _, r in device.callbacks)
        start = len(device.requests)
        for action in (lambda: gpio.write("led", 2), lambda: gpio.write(13, 1),
                       lambda: gpio.setup("led", Mode.OUTPUT), lambda: gpio.read("led"),
                       lambda: gpio.read("Button"), lambda: gpio.pwm("channel", 256),
                       lambda: gpio.setup("channel", Mode.INPUT, initial=0),
                       lambda: gpio.cleanup(["channel", "led"])):
            with pytest.raises((ConfigurationError, UnsupportedOperationError)):
                action()
        assert len(device.requests) == start


def test_named_methods_and_custom_service_without_gpio():
    device = Controller((0, 10, 65, 66, 256))
    with bridge_for(device, discover_gpio=False) as bridge:
        assert bridge.methods()["get"].ops == 1
        with pytest.raises(ConfigurationError):
            bridge.call("set", {"value": 5})
        bridge.expect_application("TestSketch", "1.0")
        assert bridge.call("set", {"value": 5}) == {}
        assert bridge.call("get") == {"value": 5}
        method_requests = [h for h, _ in device.requests if h.group_id == 66 and h.command_id == 2]
        assert [h.op for h in method_requests] == [header.OP.WRITE, header.OP.READ]
        service = bridge.service("org.example.custom", major=1)
        result = service.write(1, {"method": "x", "header": 1, "sequence": 2, "version": True,
                                   "model_config": "a", "value": b"\x01"})
        assert result["method"] == "x" and result["header"] == 1 and result["version"] is True
        assert result["value"] == b"\x01"
        start = len(device.requests)
        for action in (lambda: bridge.call("set", {"method": "x"}),
                       lambda: bridge.call("set", {"value": []}),
                       lambda: bridge.call("set", {"value": 1 << 64}),
                       lambda: service.write(1, {"rc": 3}),
                       lambda: service.write(256, {}),
                       lambda: service.write(1, {"x": bytes(140)}),
                       lambda: bridge.service("org.example.custom", major=2)):
            with pytest.raises((ConfigurationError, UnsupportedOperationError)):
                action()
        assert len(device.requests) == start


def test_rpc_proxy_calls_and_arguments():
    d = Controller()
    d.methods += [("get-value", 1), ("class", 1)]
    with bridge_for(d, expected_app="TestSketch", expected_appver="1.0") as b:
        start = len(d.requests)
        rpc = b.rpc
        get = rpc.get
        assert not hasattr(rpc, "__wrapped__")
        assert len(d.requests) == start and not d.callbacks
        assert rpc.set(value=42) == {}
        assert get() == b.call("get") == {"value": 42}
        assert rpc["set"](**{"value": 12}) == {}
        assert rpc["get-value"]() == rpc["class"]() == {"value": 12}
        requests = [(h.op, data) for h, data in d.requests[start:]]
        assert [op for op, _ in requests] == [header.OP.WRITE, header.OP.READ,
                                               header.OP.READ, header.OP.WRITE,
                                               header.OP.READ, header.OP.READ]
        assert all(data["sid"] == d.token for _, data in requests)
        start = len(d.requests)
        for action, error in ((lambda: rpc.set(1), TypeError),
                              (lambda: rpc["bad name"](), ConfigurationError),
                              (lambda: rpc.set(method="set"), ConfigurationError),
                              (lambda: rpc.set(value=[]), ConfigurationError),
                              (lambda: rpc.set(value=1 << 64), ConfigurationError),
                              (lambda: rpc.unknown(), UnsupportedOperationError)):
            with pytest.raises(error):
                action()
        assert len(d.requests) == start


def test_rpc_proxy_identity_and_stale_handles():
    d = Controller()
    b = bridge_for(d)
    with pytest.raises(ConnectionError):
        _ = b.rpc
    with b:
        rpc = b.rpc
        saved = rpc.set
        with pytest.raises(ConfigurationError):
            saved(value=4)
        assert not d.callbacks
        b.expect_application("TestSketch", "1.0")
        assert saved(value=4) == {}
        b.reconnect()
        start = len(d.requests)
        for action in (lambda: rpc.get(), lambda: saved(value=0)):
            with pytest.raises(ConnectionError):
                action()
        assert len(d.requests) == start and b.state is ConnectionState.READY
        fresh = b.rpc
        assert fresh.get() == {"value": 4}
    with pytest.raises(ConnectionError):
        fresh.get()


def test_rpc_proxy_missing_method_service():
    d = Controller((0, 10, 65))
    with bridge_for(d, expected_app="TestSketch", expected_appver="1.0") as b:
        with pytest.raises(UnsupportedOperationError):
            b.rpc.get()
        assert not d.callbacks and b.state is ConnectionState.READY


def test_rpc_proxy_preserves_failures_and_does_not_replay():
    d = Controller()
    with bridge_for(d, expected_app="TestSketch", expected_appver="1.0") as b:
        rpc = b.rpc
        d.override = lambda h, data, r, body: response_body(r, {"err": {"group": 66, "rc": 256}})
        with pytest.raises(ServiceError) as failure:
            rpc.set(value=5)
        assert failure.value.code == 256 and failure.value.context.method == "set"
        assert b.state is ConnectionState.READY

        def drop(h, data, r, body):
            raise TimeoutError()

        d.override = drop
        before = len(d.callbacks)
        with pytest.raises(RequestTimeoutError) as failure:
            rpc.set(value=9)
        assert failure.value.outcome_unknown and failure.value.context.method == "set"
        assert len(d.callbacks) == before + 1 and d.threshold == 9
        assert b.state is ConnectionState.NEEDS_RESYNC
        d.override = None
        b.reconnect()
        with pytest.raises(ConnectionError):
            rpc.set(value=0)
        assert len(d.callbacks) == before + 1
        assert b.rpc.get() == {"value": 9}


def test_rpc_proxy_invalidates_gpio_bindings():
    d = Controller()
    with bridge_for(d, expected_app="TestSketch", expected_appver="1.0",
                    mapping=mapping()) as b:
        facade = GPIOFacade()
        facade.configure(b)
        facade.setmode(BCM)
        facade.setup(18, OUT)
        b.rpc.set(value=7)
        with pytest.raises(ConfigurationError):
            facade.output(18, 1)
        facade.setup(18, OUT)
        facade.output(18, 1)
        assert d.led == 1


def test_dedicated_rpc_lifecycle():
    d = Controller()
    client = RPC("fake", app="TestSketch", appver="1.0",
                 boot_delay=0, transport_factory=d.factory)
    assert not d.opens
    with client as rpc:
        assert not any(h.group_id == 64 for h, _ in d.requests)
        assert rpc.set(value=8) == {}
        assert client.connect().get() == {"value": 8}
        assert d.opens == 1
    assert d.closes == 1
    with pytest.raises(ConnectionError):
        rpc.get()
    with pytest.raises(RuntimeError):
        with client as fresh:
            assert fresh.get() == {"value": 8}
            raise RuntimeError("application exception")
    assert d.opens == d.closes == 2
    with pytest.raises(ConnectionError):
        rpc.get()
    client.close()
    assert d.closes == 2


def test_dedicated_rpc_configuration(tmp_path, monkeypatch):
    config = tmp_path / "rpc.toml"
    config.write_text("""
[connection]
port = "configured"
boot_delay = 0
[device]
app = "TestSketch"
appver = "1.0"
""")
    monkeypatch.setenv("PYPINBRIDGE_CONFIG", str(config))
    d = Controller()
    with RPC(transport_factory=d.factory) as rpc:
        assert rpc.set(value=3) == {}
        assert rpc.get() == {"value": 3}
    assert d.opens == d.closes == 1
    with RPC(expected_app="TestSketch", expected_appver="1.0",
             transport_factory=d.factory) as rpc:
        assert rpc.get() == {"value": 3}
    with pytest.raises(ConfigurationError):
        RPC(app="TestSketch", expected_app="TestSketch")
    with pytest.raises(ConfigurationError):
        RPC(appver="1.0", expected_appver="1.0")
    with pytest.raises(ConfigurationError):
        with RPC(app="WrongSketch", transport_factory=d.factory):
            pytest.fail("A mismatched application must not connect")
    assert d.opens == d.closes == 3


def test_ambiguous_and_optional_services():
    d = Controller((0, 10, 65, 256, 257))
    with bridge_for(d) as b:
        assert not b.methods()
        with pytest.raises(UnsupportedOperationError):
            b.service("org.example.custom", major=1)
        assert b.service("org.example.custom", major=1, group=257).info.group == 257
        with pytest.raises(UnsupportedOperationError):
            _ = b.gpio
        assert b.state is ConnectionState.READY


@pytest.mark.parametrize("defect", ["metadata", "gpio", "application", "duplicate-group",
                                   "duplicate-resource", "bad-caps", "bad-method"])
def test_discovery_fail_closed(defect):
    d = Controller()
    if defect == "metadata":
        d.metadata_major = 1
    if defect == "gpio":
        d.gpio_major = 1
    if defect == "application":
        d.application = "WrongSketch"
    if defect == "duplicate-group":
        d.groups = (0, 10, 65, 65)
    if defect == "duplicate-resource":
        d.resources.append(("led", 2))
    if defect == "bad-caps":
        d.resources[0] = ("button", True)
    if defect == "bad-method":
        d.methods[0] = ("get", 3)
    b = bridge_for(d, expected_app="TestSketch", expected_appver="1.0")
    with pytest.raises((ProtocolError, UnsupportedOperationError, ConfigurationError)):
        b.connect()
    assert b.state is ConnectionState.CLOSED and d.opens == d.closes == 1
    assert not d.callbacks
    if defect == "metadata":
        assert not any(h.group_id == 65 and h.command_id != 2 for h, _ in d.requests)


def test_lazy_discovery():
    d = Controller()
    with bridge_for(d, discover_gpio=False, discover_methods=False) as b:
        assert not any(h.group_id in (64, 66) for h, _ in d.requests)
        assert b.gpio.resources()["led"].name == "led"
        assert b.methods()["set"].name == "set"


@pytest.mark.parametrize("data", [
    b"\xa2aa\x01aa\x02",  # duplicate key
    b"\xa0\x00",          # trailing CBOR item
    b"\xa1aa\xc2A\x01",  # tagged bignum
    b"\xa1aa\x7faa\xff", # indefinite text
    b"\xa1aa\xf6",        # null
    b"\xa1aa\x9f\xff",   # indefinite array
    b"\xbfaa\x01",        # unterminated map
    b"\xa1\x01\x02",     # non-text map key
])
def test_cbor_profile_rejects(data):
    with pytest.raises(ProtocolError):
        decode_map(data)


def test_cbor_indefinite_map_and_nested_error():
    assert decode_map(b"\xbfaa\x01\xff") == {"a": 1}
    assert decode_map(cbor2.dumps({"err": {"group": 64, "rc": 9}})) == {
        "err": {"group": 64, "rc": 9}}


@pytest.mark.parametrize("defect", ["seq", "group", "command", "flags", "version", "length",
                                   "token", "boolean", "duplicate", "trailing", "oversize"])
def test_corrupt_response_requires_resync(defect):
    d = Controller()
    with bridge_for(d) as b:
        gpio = b.gpio

        def override(h, data, response, body):
            if defect == "seq":
                return bytes(replace(response, sequence=(h.sequence + 1) % 256)) + body
            if defect == "group":
                return bytes(replace(response, group_id=66)) + body
            if defect == "command":
                return bytes(replace(response, command_id=4)) + body
            if defect == "flags":
                return bytes(response)[:1] + b"\x01" + bytes(response)[2:] + body
            if defect == "version":
                return b"\x01" + bytes(response)[1:] + body
            if defect == "length":
                return bytes(replace(response, length=len(body) + 1)) + body
            if defect == "token":
                return response_body(response, {"sid": b"badtoken", "value": 1})
            if defect == "boolean":
                return response_body(response, {"sid": d.token, "value": True})
            if defect == "duplicate":
                payload = b"\xbfcsidH" + d.token + b"evalue\x01evalue\x00\xff"
            elif defect == "trailing":
                payload = body + b"\x00"
            else:
                payload = cbor2.dumps({"sid": d.token, "value": 1, "large": bytes(128)})
            return bytes(replace(response, length=len(payload))) + payload

        d.override = override
        with pytest.raises(ProtocolError) as failure:
            gpio.read("button")
        assert failure.value.context.group == 64
        assert b.state is ConnectionState.NEEDS_RESYNC
        start = len(d.requests)
        with pytest.raises(ConnectionError):
            gpio.write("led", 1)
        assert len(d.requests) == start
        d.override = None
        b.reconnect()
        assert b.gpio.read("button") == 1
        with pytest.raises(ConnectionError):
            gpio.read("button")


def test_remote_error_and_stale_session():
    d = Controller()
    with bridge_for(d) as b:
        gpio = b.gpio
        d.override = lambda h, data, r, body: response_body(r, {"err": {"group": 64, "rc": 999}})
        with pytest.raises(ServiceError) as failure:
            gpio.write("led", 1)
        assert failure.value.code == 999 and failure.value.context.resource == "led"
        assert failure.value.outcome_unknown
        assert b.state is ConnectionState.READY
        d.override = lambda h, data, r, body: response_body(r, {"rc": 7})
        with pytest.raises(ManagementError) as failure:
            gpio.write("led", 0)
        assert failure.value.code == 7
        assert b.state is ConnectionState.READY
        d.override = None
        d.token = b"external"
        with pytest.raises(SessionLostError):
            gpio.write("led", 1)
        assert b.state is ConnectionState.NEEDS_RESYNC


def test_no_mutation_retry_and_no_replay_after_reconnect():
    d = Controller()
    with bridge_for(d) as b:
        old_token = d.token
        gpio = b.gpio

        def drop(h, data, r, body):
            raise TimeoutError()
        d.override = drop
        with pytest.raises(RequestTimeoutError) as failure:
            gpio.write("led", 1)
        assert failure.value.outcome_unknown and d.led == 1
        assert len(d.callbacks) == 1
        assert b.state is ConnectionState.NEEDS_RESYNC
        d.override = None
        b.reconnect()
        assert d.token != old_token and d.led == 1 and len(d.callbacks) == 1
        with pytest.raises(ConnectionError):
            gpio.write("led", 0)
        assert len(d.callbacks) == 1


def test_sequences_wrap_and_callers_serialize():
    d = Controller()
    with bridge_for(d) as b:
        gpio = b.gpio
        b._engine.sequence = 254
        d.delay = 0.001
        with ThreadPoolExecutor(max_workers=4) as executor:
            assert list(executor.map(lambda _: gpio.read("button"), range(6))) == [1] * 6
        assert [h.sequence for h, _ in d.requests[-6:]] == [254, 255, 0, 1, 2, 3]
        assert d.max_in_flight == 1


def test_gpio_mapping_modes_batches_and_native_invalidation():
    d = Controller()
    with bridge_for(d, expected_app="TestSketch", expected_appver="1.0",
                    mapping=mapping()) as b:
        facade = GPIOFacade()
        facade.configure(b)
        facade.setmode(BCM)
        before = len(d.callbacks)
        facade.setup(17, IN, PUD_UP)
        facade.setup([18, 23], OUT)
        assert len(d.callbacks) == before
        assert facade.input(17) == 1
        facade.output([18, 23], [True, False])
        before = len(d.callbacks)
        with pytest.raises(ConfigurationError):
            facade.output([18, 17], 1)
        assert len(d.callbacks) == before
        with pytest.raises(UnsupportedOperationError):
            facade.setup(17, IN, PUD_DOWN)
        facade.setup(22, OUT, initial=1)
        facade.cleanup(22)
        assert d.callbacks[-1][1] == 7
        b.gpio.write("led", 1)
        with pytest.raises(ConfigurationError):
            facade.output(18, 0)
        facade.setup(18, OUT)
        before = len(d.callbacks)
        facade.cleanup()
        assert not facade.getmode()
        assert len(d.callbacks) == before
        facade.setmode(BOARD)
        facade.setup(11, IN, PUD_UP)
        facade.setup(12, OUT)
        facade.output(12, facade.input(11))
        with pytest.raises(ConfigurationError):
            facade.setup(1, OUT)
        facade.close()
        assert b.state is ConnectionState.CLOSED


def test_batch_reports_partial_completion():
    d = Controller()
    with bridge_for(d, expected_app="TestSketch", expected_appver="1.0",
                    mapping=mapping()) as b:
        facade = GPIOFacade()
        facade.configure(b)
        facade.setmode(BCM)
        facade.setup([18, 23], OUT)
        def override(h, data, r, body):
            if data.get("name") == "led2":
                return response_body(r, {"err": {"group": 64, "rc": 9}})
            return bytes(r) + body
        d.override = override
        with pytest.raises(PartialOperationError) as failure:
            facade.output([18, 23], 1)
        assert failure.value.completed == (18,) and failure.value.failed == 23
        assert isinstance(failure.value.cause, ServiceError)


def test_config_precedence_and_mapping(tmp_path, monkeypatch):
    config = tmp_path / "pinbridge.toml"
    config.write_text("""
[connection]
port = "configured"
baudrate = 9600
boot_delay = 0
[device]
app = "TestSketch"
appver = "1.0"
[gpio.bcm_to_resource."18"]
name = "led"
kind = "fixed-output"
cleanup = "local-only"
""")
    monkeypatch.setenv("PYPINBRIDGE_CONFIG", str(config))
    d = Controller()
    with PinBridge(port="override", baudrate=115200, transport_factory=d.factory) as b:
        assert b.settings.port == "override" and b.settings.baudrate == 115200
        assert b.mapping[18].name == "led"
    with pytest.raises(ConfigurationError):
        PinBridge(port="fake", config=config, mapping={17: mapping()[18], 18: mapping()[18]})


def test_startup_echo_retry_only_and_discovery_deadline():
    d = Controller()
    seen = []

    def override(h, data, r, body):
        if (h.group_id, h.command_id) == (0, 0):
            seen.append(data["d"])
            if len(seen) == 1:
                return response_body(r, {"r": "stale"})
        return bytes(r) + body

    d.override = override
    with bridge_for(d) as b:
        assert b.state is ConnectionState.READY
        assert len(seen) == 2 and seen[0] != seen[1]
        assert not d.callbacks
        assert sum(h.group_id == 65 and h.command_id == 3 for h, _ in d.requests) == 1


def test_lost_session_establishment_is_not_replayed():
    d = Controller()

    def override(h, data, r, body):
        if (h.group_id, h.command_id) == (65, 3):
            raise TimeoutError()
        return bytes(r) + body

    d.override = override
    b = bridge_for(d)
    with pytest.raises(RequestTimeoutError):
        b.connect()
    assert b.state is ConnectionState.CLOSED
    assert sum(h.group_id == 65 and h.command_id == 3 for h, _ in d.requests) == 1
    assert not any(h.group_id in (64, 66) for h, _ in d.requests)
    assert not d.callbacks


def test_invalid_mapping_rejected_before_callbacks():
    d = Controller()
    for entries in (
        {17: MappingEntry("missing", "fixed-output", "local-only")},
        {17: MappingEntry("button", "fixed-output", "local-only")},
        {17: MappingEntry("led", "fixed-output", "release")},
    ):
        with pytest.raises(ConfigurationError):
            bridge_for(d, expected_app="TestSketch", expected_appver="1.0",
                       mapping=entries).connect()
    assert not d.callbacks
