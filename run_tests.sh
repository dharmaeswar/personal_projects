#!/usr/bin/env bash
# Runs the full test suite for the PBM Claims Adjudication Service.
# Offline build against the local Maven cache (see AGENTS.md: the shell runs as
# root but HOME is /home/hatch, so point Maven at /home/hatch/.m2; the Java 21
# install is a JRE with no javac, so run on the full JDK 17).
set -euo pipefail
cd "$(dirname "$0")"
export JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64
export JAVA_TOOL_OPTIONS="-Djava.io.tmpdir=$PWD/.tmp"
mkdir -p .tmp
mvn -o -Dmaven.repo.local=/home/hatch/.m2/repository -B test
