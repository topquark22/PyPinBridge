#include <PinBridge.h>

PinBridge bridge;
bool ready = false;

// An ordinary C++ function that runs on the Arduino.
int32_t add(int16_t a, int16_t b) {
  return static_cast<int32_t>(a) + static_cast<int32_t>(b);
}

// Adapt the RPC request and reply to the C++ function.
ServiceStatus callAdd(const ServiceRequest& request,
                      ServiceReply& reply, void*) {
  int64_t a, b;
  if (request.fieldCount() != 2
      || !request.getInt("a", a) || !request.getInt("b", b)
      || a < INT16_MIN || a > INT16_MAX
      || b < INT16_MIN || b > INT16_MAX) {
    return ServiceStatus::managementError(3);
  }

  int32_t result = add(static_cast<int16_t>(a), static_cast<int16_t>(b));
  if (!reply.putInt("result", result)) {
    return ServiceStatus::managementError(7);
  }
  return ServiceStatus::ok();
}

// add has no side effects, so it is registered as a READ method.
static const MethodDescriptor addMethod = {"add", ServiceRead};

void setup() {
  ready = bridge.setApplicationInfo("RpcDemo", "1.0.0")
       && bridge.registerMethod(addMethod, callAdd)
       && bridge.begin();
}

void loop() {
  if (ready) {
    bridge.update();
  }
}
