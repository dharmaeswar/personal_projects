#!/bin/sh
# Build and run the C++ FEFO allocator tests.
set -e
cd "$(dirname "$0")"
g++ -std=c++17 -Wall -Wextra -O2 -o test_fefo_allocator test_fefo_allocator.cpp
./test_fefo_allocator
