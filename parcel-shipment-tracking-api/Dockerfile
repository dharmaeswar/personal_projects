# syntax=docker/dockerfile:1
FROM mcr.microsoft.com/dotnet/sdk:8.0 AS build
WORKDIR /src
COPY ParcelTracking.sln ./
COPY src/ParcelTracking.Api/ParcelTracking.Api.csproj src/ParcelTracking.Api/
COPY tests/ParcelTracking.Api.Tests/ParcelTracking.Api.Tests.csproj tests/ParcelTracking.Api.Tests/
RUN dotnet restore
COPY . .
RUN dotnet publish src/ParcelTracking.Api/ParcelTracking.Api.csproj -c Release -o /app/publish --no-restore

FROM mcr.microsoft.com/dotnet/aspnet:8.0 AS runtime
WORKDIR /app
COPY --from=build /app/publish .
ENV ASPNETCORE_URLS=http://+:8080
EXPOSE 8080
ENTRYPOINT ["dotnet", "ParcelTracking.Api.dll"]
