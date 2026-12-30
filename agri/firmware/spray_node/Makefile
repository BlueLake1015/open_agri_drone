# Native build of the portable spray code and its tests.
#   make test      compile and run the unit tests on this machine
#   make tools     helpers the Python tests use
# The ESP32 image is built with PlatformIO, see platformio.ini.
CXX ?= g++
CXXFLAGS ?= -std=c++11 -Wall -Wextra -Wpedantic -O2 -g
BUILD := build
HDR := src/spray_core.h src/spray_guard.h src/dronecan_lite.h

.PHONY: test tools clean
test: $(BUILD)/test_spray_core $(BUILD)/test_spray_guard
	@$(BUILD)/test_spray_core
	@$(BUILD)/test_spray_guard

tools: $(BUILD)/spray_step $(BUILD)/can_dump

$(BUILD)/test_spray_core: test/test_spray_core.cpp src/spray_core.cpp $(HDR) | $(BUILD)
	$(CXX) $(CXXFLAGS) -o $@ $(filter %.cpp,$^) -lm

$(BUILD)/test_spray_guard: test/test_spray_guard.cpp src/spray_guard.cpp src/spray_core.cpp $(HDR) | $(BUILD)
	$(CXX) $(CXXFLAGS) -o $@ $(filter %.cpp,$^) -lm

$(BUILD)/spray_step: tools/spray_step.cpp src/spray_core.cpp $(HDR) | $(BUILD)
	$(CXX) $(CXXFLAGS) -o $@ $(filter %.cpp,$^) -lm

$(BUILD)/can_dump: tools/can_dump.cpp src/dronecan_lite.cpp $(HDR) | $(BUILD)
	$(CXX) $(CXXFLAGS) -o $@ $(filter %.cpp,$^)

$(BUILD):
	mkdir -p $(BUILD)

clean:
	rm -rf $(BUILD)
