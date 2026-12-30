# Native build of the portable spray controller + its tests.
#   make test      compile and run the unit tests on this machine
#   make lib       build spray_core.o only
CXX ?= g++
CXXFLAGS ?= -std=c++11 -Wall -Wextra -Wpedantic -O2 -g
BUILD := build

.PHONY: test lib clean
test: $(BUILD)/test_spray_core
	@$(BUILD)/test_spray_core

lib: $(BUILD)/spray_core.o

$(BUILD)/test_spray_core: test/test_spray_core.cpp src/spray_core.cpp src/spray_core.h | $(BUILD)
	$(CXX) $(CXXFLAGS) -o $@ test/test_spray_core.cpp src/spray_core.cpp -lm

$(BUILD)/spray_core.o: src/spray_core.cpp src/spray_core.h | $(BUILD)
	$(CXX) $(CXXFLAGS) -c -o $@ src/spray_core.cpp

$(BUILD):
	mkdir -p $(BUILD)

clean:
	rm -rf $(BUILD)

$(BUILD)/spray_step: tools/spray_step.cpp src/spray_core.cpp src/spray_core.h | $(BUILD)
	$(CXX) $(CXXFLAGS) -o $@ tools/spray_step.cpp src/spray_core.cpp -lm

.PHONY: tools
tools: $(BUILD)/spray_step
