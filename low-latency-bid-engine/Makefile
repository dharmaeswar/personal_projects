CXX = g++
CXXFLAGS = -O2 -std=c++17 -Wall -Wextra -pthread
SRC = src/auction.cpp src/metrics.cpp src/engine.cpp src/matching.cpp
OBJ = $(SRC:.cpp=.o)

all: bid-engine test-bid-engine test-matching

bid-engine: $(OBJ) src/main.o
	$(CXX) $(CXXFLAGS) -o $@ $(OBJ) src/main.o

test-bid-engine: $(OBJ) tests/test_bid_engine.o
	$(CXX) $(CXXFLAGS) -o $@ $(OBJ) tests/test_bid_engine.o

test-matching: $(OBJ) tests/test_matching.o
	$(CXX) $(CXXFLAGS) -o $@ $(OBJ) tests/test_matching.o

%.o: %.cpp
	$(CXX) $(CXXFLAGS) -c $< -o $@

test: test-bid-engine test-matching
	./test-bid-engine
	./test-matching

demo: bid-engine
	./bid-engine

clean:
	rm -f $(OBJ) src/main.o tests/test_bid_engine.o tests/test_matching.o bid-engine test-bid-engine test-matching metrics.json

.PHONY: all test demo clean
