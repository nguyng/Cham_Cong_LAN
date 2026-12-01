# Root Dockerfile for zero-config Railway/Render deployment of DemoJava
FROM maven:3.9.9-eclipse-temurin-21 AS builder
WORKDIR /app
COPY DemoJava/pom.xml .
RUN mvn dependency:go-offline -B
COPY DemoJava/src ./src
RUN mvn clean package -DskipTests -B

FROM eclipse-temurin:21-jre-jammy
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /app/target/*.jar app.jar

ENV PORT=8000
EXPOSE 8000

ENTRYPOINT ["sh", "-c", "sleep 3 && exec java -Xmx384m -jar app.jar"]
