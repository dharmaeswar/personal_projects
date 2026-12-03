# syntax=docker/dockerfile:1
# Multi-stage build: compile with Maven + JDK 17, run on a slim JRE 17 image.
FROM maven:3.9-eclipse-temurin-17 AS build
WORKDIR /app
COPY pom.xml .
COPY src ./src
RUN mvn -B package -DskipTests

FROM eclipse-temurin:17-jre
WORKDIR /app
COPY --from=build /app/target/voice-intelligence-api-1.0.0.jar app.jar
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD wget -qO- http://localhost:8080/v1/health || exit 1
ENTRYPOINT ["java", "-jar", "app.jar"]
