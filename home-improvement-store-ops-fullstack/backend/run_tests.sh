#!/usr/bin/env bash
# Runs the backend test suite.
# Environment notes (Dec 8, 2026): the shell runs as root but HOME is
# /home/hatch, so Maven's default local repo (/root/.m2) is empty — point it
# at the populated /home/hatch/.m2/repository and run offline. The Java 21
# install is a JRE with no javac, so run Maven on the full JDK 17.
set -euo pipefail
cd "$(dirname "$0")"
export JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64
export PATH="$JAVA_HOME/bin:$PATH"
mkdir -p .tmp
mvn -o -Dmaven.repo.local=/home/hatch/.m2/repository -B test \
  -DargLine="-Djava.io.tmpdir=$PWD/.tmp"
