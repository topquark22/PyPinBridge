#include <PinBridge.h>

class Controller {
public:
  void setThreshold(uint16_t value) {
    threshold_ = value;
  }

  uint16_t threshold() const {
    return threshold_;
  }

private:
  uint16_t threshold_ = 0;
};

PinBridge bridge;
Controller controller;
bool ready = false;

ServiceStatus setThreshold(const ServiceRequest& request,
                           ServiceReply&, void* context) {
  uint64_t value;
  if (request.fieldCount() != 1 || !request.getUInt("value", value)
      || value > 1023) {
    return ServiceStatus::serviceError(256);
  }
  static_cast<Controller*>(context)->setThreshold(static_cast<uint16_t>(value));
  return ServiceStatus::ok();
}

ServiceStatus getThreshold(const ServiceRequest& request,
                           ServiceReply& reply, void* context) {
  if (request.fieldCount()) return ServiceStatus::managementError(3);
  reply.putUInt("value", static_cast<Controller*>(context)->threshold());
  return ServiceStatus::ok();
}

static const MethodDescriptor setThresholdMethod = {"setThreshold", ServiceWrite};
static const MethodDescriptor getThresholdMethod = {"getThreshold", ServiceRead};

void setup() {
  ready = bridge.setApplicationInfo("ThresholdDemo", "1.0.0")
       && bridge.registerMethod(setThresholdMethod, setThreshold, &controller)
       && bridge.registerMethod(getThresholdMethod, getThreshold, &controller)
       && bridge.begin();
}

void loop() {
  if (ready) {
    bridge.update();
  }
}
