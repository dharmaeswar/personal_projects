#!/bin/sh
# Build, test, then run the demo. Core Java only (JDK 21), no Maven/Gradle,
# no third-party jars. jdk.httpserver is needed for the REST API.
set -e
cd "$(dirname "$0")"
rm -rf out/classes
mkdir -p out/classes out
javac --add-modules jdk.httpserver -encoding UTF-8 -d out/classes src/*.java
java --add-modules jdk.httpserver -ea -cp out/classes cces.ControlServiceTest
java --add-modules jdk.httpserver -cp out/classes cces.Main data
