"""Opt-in high-level tests against the real C++ controller over a Unix PTY."""

import os
import subprocess

import pytest

from pypinbridge import (Capability, ConfigurationError, ConnectionError, MappingEntry,
                        Mode, PinBridge, RPC, ServiceError, UnsupportedOperationError)
from pypinbridge.GPIO import BOARD, BCM, IN, OUT, PUD_UP, GPIOFacade


@pytest.fixture
def port():
    executable = os.environ.get("PINBRIDGE_TEST_SERVER")
    if not executable:
        pytest.skip("Run tests/run-native.sh with the PinBridge and TinyCBOR checkouts")
    import pty
    master, slave = pty.openpty()
    process = subprocess.Popen([executable], stdin=master, stdout=master)
    os.close(master)
    try:
        yield os.ttyname(slave)
        assert process.poll() is None
    finally:
        os.close(slave)
        process.terminate()
        process.wait(timeout=5)


def test_real_controller(port):
    mapping = {
        17: MappingEntry("button", "fixed-input", "local-only", "up"),
        18: MappingEntry("led", "fixed-output", "local-only"),
        22: MappingEntry("channel", "configurable", "release"),
    }
    with PinBridge(port, boot_delay=0, expected_app="InteropTest",
                   expected_appver="1.0.0", mapping=mapping) as bridge:
        assert bridge.device_info.arch == "AVR"
        assert bridge.capacity.buf_size == 128
        assert bridge.capacity.request_limit == 124
        assert set(bridge.services()) == {0, 10, 64, 65, 66, 256}
        gpio = bridge.gpio
        assert gpio.resources()["led"].caps == Capability.WRITE
        assert gpio.read("button") == 1
        arduino = bridge.arduino
        arduino.digitalWrite("led", 1)
        service = bridge.service("org.pinbridge.test", major=1)
        assert service.read(0)["led"] is True
        arduino.digitalWrite("led", False)
        assert service.read(0)["led"] is False

        with pytest.raises(UnsupportedOperationError):
            gpio.setup("led", Mode.OUTPUT)
        with pytest.raises(ServiceError) as failure:
            gpio.read("channel")
        assert failure.value.code == 6
        gpio.setup("channel", Mode.OUTPUT, initial=1)
        assert gpio.read("channel") == 1
        assert arduino.analogRead("channel") == 1023
        arduino.analogWrite("channel", 123)
        assert service.read(0)["duty"] == 123
        gpio.release("channel")
        assert bridge.call("setThreshold", {"value": 42}) == {}
        assert bridge.call("getThreshold") == {"value": 42}
        with pytest.raises(ServiceError) as failure:
            bridge.call("setThreshold", {"value": 1024})
        assert failure.value.group == 66 and failure.value.code == 256
        assert service.write(1, {"b": b"abc"}) == {"size": 3}
        assert service.read(0)["calls"] == 1
        with pytest.raises(ConfigurationError):
            service.write(1, {"b": bytes(124)})
        assert service.read(0)["calls"] == 1

        facade = GPIOFacade()
        facade.configure(bridge)
        facade.setmode(BCM)
        facade.setup(17, IN, pull_up_down=PUD_UP)
        facade.setup([18, 22], OUT, initial=[0, 1])
        facade.output(18, facade.input(17))
        facade.cleanup()
        assert facade.getmode() is None
        assert service.read(0)["led"] is True  # local-only cleanup did not turn it off
        facade.setmode(BOARD)
        facade.setup(11, IN, pull_up_down=PUD_UP)
        facade.setup(12, OUT, initial=0)
        facade.output(12, 1)
        facade.cleanup()
        assert service.read(0)["led"] is True
        prior_generation = bridge.generation
        bridge.reconnect()
        assert bridge.generation == prior_generation + 1
        assert bridge.call("getThreshold") == {"value": 42}
        assert bridge.service("org.pinbridge.test", major=1).read(0)["led"] is True
        with pytest.raises(ConnectionError):
            gpio.read("button")
        with pytest.raises(ConnectionError):
            service.read(0)
        bridge.arduino.digitalWrite("led", 0)


def test_rpc_interfaces(port):
    with PinBridge(port, boot_delay=0, expected_app="InteropTest",
                   expected_appver="1.0.0") as bridge:
        assert bridge.rpc.setThreshold(value=17) == {}
        assert bridge.rpc.getThreshold() == bridge.call("getThreshold") == {"value": 17}
        with pytest.raises(ServiceError) as failure:
            bridge.rpc.setThreshold(value=1024)
        assert failure.value.group == 66 and failure.value.code == 256

    with RPC(port, boot_delay=0, app="InteropTest", appver="1.0.0") as rpc:
        assert rpc.setThreshold(value=25) == {}
        assert rpc["getThreshold"]() == {"value": 25}


def test_hardware_blink_script_via_native_fixture(port, capsys):
    from pathlib import Path
    from runpy import run_path
    blink = run_path(str(Path(__file__).with_name("blink.py")))["blink"]
    blink(port, count=5, interval=0.02, boot_delay=0)
    output = capsys.readouterr().out
    assert output.count(": ON") == 5 and output.count(": OFF") == 5
    assert "PASS:" in output
    with PinBridge(port, boot_delay=0) as bridge:
        assert bridge.service("org.pinbridge.test", major=1).read(0)["led"] is False


def test_rpi_gpio_script_via_native_fixture(port, capsys):
    from pathlib import Path
    from runpy import run_path
    import pypinbridge.GPIO as GPIO

    exercise = run_path(str(Path(__file__).with_name("rpi_gpio.py")))["exercise"]
    mapping = {
        17: MappingEntry("button", "fixed-input", "local-only", "up"),
        18: MappingEntry("led", "fixed-output", "local-only"),
    }
    with PinBridge(port, boot_delay=0, expected_app="InteropTest",
                   expected_appver="1.0.0", mapping=mapping) as bridge:
        GPIO.configure(bridge)
        try:
            exercise(count=3, interval=0.02, has_switch=True)
            assert GPIO.getmode() is None
            assert bridge.service("org.pinbridge.test", major=1).read(0)["led"] is False
            output = capsys.readouterr().out
            assert "BCM 17: input=1" in output
            assert "BOARD 11: input=1" in output
            assert output.count("BCM 18: 1/3 ON") == 1
            assert output.count("BOARD 12: 3/3 OFF") == 1
            assert "PASS: BCM and BOARD compatibility tests" in output
        finally:
            GPIO.close()
