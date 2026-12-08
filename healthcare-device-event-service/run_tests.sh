#!/usr/bin/env bash
# Runs the full test suite for the Healthcare Device Event Service.
# Requires Java 17+ and Maven 3.9+ on PATH.
# NOTE: Maven runs as root here, so its default local repo is /root/.m2;
# the cached artifacts live in /home/hatch/.m2 — pass it explicitly.
set -euo pipefail
cd "$(dirname "$0")"
export JAVA_HOME="${JAVA_HOME:-$HOME/.local/jdk-17}"
export PATH="$JAVA_HOME/bin:$HOME/.local/maven-3.9.9/bin:$PATH"
mvn -o -Dmaven.repo.local=/home/hatch/.m2/repository -B test
