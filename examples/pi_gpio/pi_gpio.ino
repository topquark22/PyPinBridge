#include <PinBridge.h>

PinBridge bridge;
bool ready = false;

ResourceStatus readSwitch(void*, bool& value) {
  value = digitalRead(2) == HIGH;
  return ResourceStatus::Ok;
}

ResourceStatus writeLed(void*, bool value) {
  digitalWrite(LED_BUILTIN, value ? HIGH : LOW);
  return ResourceStatus::Ok;
}

static const ResourceDescriptor switchResource =
  ResourceBuilder("switch").read(readSwitch).build();

static const ResourceDescriptor ledResource =
  ResourceBuilder("led").write(writeLed).build();

void setup() {
  pinMode(2, INPUT_PULLUP);
  pinMode(LED_BUILTIN, OUTPUT);
  digitalWrite(LED_BUILTIN, LOW);

  ready = bridge.setApplicationInfo("Minimal", "1.0.0")
       && bridge.registerResource(switchResource)
       && bridge.registerResource(ledResource)
       && bridge.begin();
}

void loop() {
  if (ready) {
    bridge.update();
  }
}
