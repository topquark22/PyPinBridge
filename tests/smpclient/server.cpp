// Host-only serial endpoint for the real PinBridge controller.
#include <PinBridge.h>
#include <chrono>
#include <cstdlib>
#include <fcntl.h>
#include <thread>
#include <unistd.h>

HardwareSerial Serial;

unsigned long millis() {
  using namespace std::chrono;
  static const auto start = steady_clock::now();
  return duration_cast<milliseconds>(steady_clock::now() - start).count();
}

class PtyTransport : public PinBridgeTransport {
public:
  bool begin(unsigned long baud) override {
    return baud == 115200
        && fcntl(STDIN_FILENO, F_SETFL, O_NONBLOCK) == 0
        && fcntl(STDOUT_FILENO, F_SETFL, O_NONBLOCK) == 0;
  }

  void end() override {}

  int readByte() override {
    uint8_t b;
    return ::read(STDIN_FILENO, &b, 1) == 1 ? b : -1;
  }

  bool writeByte(uint8_t b) override {
    return ::write(STDOUT_FILENO, &b, 1) == 1;
  }
};

struct State {
  bool led = false;
  bool configured = false;
  bool digital = false;
  uint8_t duty = 0;
  uint16_t threshold = 0;
  uint32_t calls = 0;
};

ResourceStatus readButton(void*, bool& value) {
  value = true;
  return ResourceStatus::Ok;
}

ResourceStatus writeLed(void* ctx, bool value) {
  static_cast<State*>(ctx)->led = value;
  return ResourceStatus::Ok;
}

ResourceStatus configure(void* ctx, ResourceMode mode, bool initial) {
  auto& state = *static_cast<State*>(ctx);
  if (mode != ResourceMode::Output) return ResourceStatus::WrongMode;
  state.configured = true;
  state.digital = initial;
  return ResourceStatus::Ok;
}

ResourceStatus readChannel(void* ctx, bool& value) {
  auto& state = *static_cast<State*>(ctx);
  if (!state.configured) return ResourceStatus::NotConfigured;
  value = state.digital;
  return ResourceStatus::Ok;
}

ResourceStatus writeChannel(void* ctx, bool value) {
  auto& state = *static_cast<State*>(ctx);
  if (!state.configured) return ResourceStatus::NotConfigured;
  state.digital = value;
  return ResourceStatus::Ok;
}

ResourceStatus analogChannel(void*, uint16_t& value) {
  value = 1023;
  return ResourceStatus::Ok;
}

ResourceStatus pwmChannel(void* ctx, uint8_t value) {
  auto& state = *static_cast<State*>(ctx);
  if (!state.configured) return ResourceStatus::NotConfigured;
  state.duty = value;
  return ResourceStatus::Ok;
}

ResourceStatus releaseChannel(void* ctx) {
  static_cast<State*>(ctx)->configured = false;
  return ResourceStatus::Ok;
}

ServiceStatus setThreshold(const ServiceRequest& request, ServiceReply&, void* ctx) {
  uint64_t value;
  if (request.fieldCount() != 1 || !request.getUInt("value", value) || value > 1023)
    return ServiceStatus::serviceError(256);
  static_cast<State*>(ctx)->threshold = static_cast<uint16_t>(value);
  return ServiceStatus::ok();
}

ServiceStatus getThreshold(const ServiceRequest& request, ServiceReply& reply, void* ctx) {
  if (request.fieldCount()) return ServiceStatus::managementError(3);
  reply.putUInt("value", static_cast<State*>(ctx)->threshold);
  return ServiceStatus::ok();
}

// Administrative test-only custom service: count accepted byte arguments
// and return short acknowledgements even at the full 128-byte packet limit.
ServiceStatus service(const ServiceRequest& request, ServiceReply& reply, void* ctx) {
  auto& state = *static_cast<State*>(ctx);
  switch (request.command()) {
    case 0:
      if (request.fieldCount()) return ServiceStatus::managementError(3);
      reply.putUInt("calls", state.calls);
      reply.putBool("led", state.led);
      reply.putUInt("duty", state.duty);
      return ServiceStatus::ok();
    case 1: {
      const uint8_t* bytes;
      size_t size;
      if (request.fieldCount() != 1 || !request.getBytes("b", bytes, size))
        return ServiceStatus::managementError(3);
      ++state.calls;
      reply.putUInt("size", size);
      return ServiceStatus::ok();
    }
    case 2: {
      uint64_t n;
      uint8_t data[120] = {};
      if (request.fieldCount() != 1 || !request.getUInt("n", n) || n > sizeof(data))
        return ServiceStatus::managementError(3);
      reply.putBytes("b", data, static_cast<size_t>(n));
      return ServiceStatus::ok();
    }
    default:
      return ServiceStatus::managementError(8);
  }
}

int main() {
  PtyTransport transport;
  PinBridge bridge(transport);
  State state;
  static const ResourceDescriptor button = {
    "button", 0, nullptr, readButton, nullptr, nullptr, nullptr, nullptr
  };
  static const ResourceDescriptor led = {
    "led", 0, nullptr, nullptr, writeLed, nullptr, nullptr, nullptr
  };
  static const ResourceDescriptor channel = {
    "channel", ResourceModeOutput, configure, readChannel, writeChannel,
    analogChannel, pwmChannel, releaseChannel
  };
  static const MethodDescriptor set = {"setThreshold", ServiceWrite};
  static const MethodDescriptor get = {"getThreshold", ServiceRead};
  static const ServiceCommand commands[] = {{0, ServiceRead}, {1, ServiceWrite}, {2, ServiceRead}};
  static const ServiceDescriptor descriptor = {
    256, "org.pinbridge.test", 1, 0, commands, 3
  };
  if (!(bridge.setApplicationInfo("InteropTest", "1.0.0")
      && bridge.registerResource(button, &state)
      && bridge.registerResource(led, &state)
      && bridge.registerResource(channel, &state)
      && bridge.registerMethod(set, setThreshold, &state)
      && bridge.registerMethod(get, getThreshold, &state)
      && bridge.registerService(descriptor, service, &state)
      && bridge.begin())) return EXIT_FAILURE;
  for (;;) {
    bridge.update();
    std::this_thread::sleep_for(std::chrono::milliseconds(1));
  }
}
