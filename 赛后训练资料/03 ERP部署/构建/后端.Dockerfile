FROM maven:3.9.13-eclipse-temurin-8-noble AS build
WORKDIR /src
COPY 构建/settings.xml ./
COPY 源码/jshERP-boot/pom.xml ./pom.xml
COPY 源码/jshERP-boot/src ./src
RUN --mount=type=cache,target=/root/.m2 mvn -s settings.xml -B -ntp -Dmaven.test.skip=true -Dassembly.skipAssembly=true package

FROM eclipse-temurin:8-jre-jammy
WORKDIR /opt/erp
COPY --from=build /src/target/jshERP.jar ./jshERP.jar
ENTRYPOINT ["java", "-Xms128m", "-Xmx768m", "-jar", "/opt/erp/jshERP.jar"]
