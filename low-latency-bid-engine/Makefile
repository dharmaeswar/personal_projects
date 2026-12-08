CXX = g++
CXXFLAGS = -O2 -std=c++17 -Wall -Wextra -pthread
SRC = src/auction.cpp src/metrics.cpp src/engine.cpp
OBJ = $(SRC:.cpp=.o)

all: bid-engine test-bid-engine

bid-engine: $(OBJ) src/main.o
	$(CXX) $(CXXFLAGS) -o $@ $(OBJ) src/main.o

test-bid-engine: $(OBJ) tests/test_bid_engine.o
	$(CXX) $(CXXFLAGS) -o $@ $(OBJ) tests/test_bid_engine.o

%.o: %.cpp
	$(CXX) $(CXXFLAGS) -c $< -o $@

test: test-bid-engine
	./test-bid-engine

demo: bid-engine
	./bid-engine

clean:
	rm -f $(OBJ) src/main.o tests/test_bid_engine.o bid-engine test-bid-engine metrics.json

.PHONY: all test demo clean
