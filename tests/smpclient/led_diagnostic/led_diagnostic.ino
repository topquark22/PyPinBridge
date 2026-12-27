#include <PinBridge.h>

PinBridge bridge;
bool ready = false;

uint32_t writes = 0;
uint32_t lastWriteMs = 0;
bool requested = false;
bool immediateLevel = false;

ResourceStatus writeLed(void*, bool value) {
  ++writes;  // Count at entry, before touching the pin.
  requested = value;
  lastWriteMs = millis();
  digitalWrite(LED_BUILTIN, value ? HIGH : LOW);
  immediateLevel = digitalRead(LED_BUILTIN) == HIGH;
  return ResourceStatus::Ok;
}

ServiceStatus ledStatus(const ServiceRequest& request,
                        ServiceReply& reply, void*) {
  if (request.fieldCount()) return ServiceStatus::managementError(3);
  reply.putUInt("writes", writes);
  reply.putUInt("requested", requested ? 1 : 0);
  reply.putUInt("after", immediateLevel ? 1 : 0);
  reply.putUInt("level", digitalRead(LED_BUILTIN) == HIGH ? 1 : 0);
  reply.putUInt("pin", LED_BUILTIN);
  reply.putUInt("last_ms", lastWriteMs);
  reply.putUInt("now_ms", millis());
  return ServiceStatus::ok();
}

static const ResourceDescriptor ledResource = {
  "led", 0, nullptr, nullptr, writeLed, nullptr, nullptr, nullptr
};
static const MethodDescriptor statusMethod = {"ledStatus", ServiceRead};

void setup() {
  pinMode(LED_BUILTIN, OUTPUT);
  digitalWrite(LED_BUILTIN, LOW);
  immediateLevel = digitalRead(LED_BUILTIN) == HIGH;

  ready = bridge.setApplicationInfo("LedDiagnostic", "1.0.0")
       && bridge.registerResource(ledResource)
       && bridge.registerMethod(statusMethod, ledStatus, nullptr)
       && bridge.begin();
}

void loop() {
  if (ready) {
    bridge.update();
  }
}
