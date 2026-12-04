using System.Text.Json.Serialization;
using Microsoft.Data.Sqlite;
using ParcelTracking.Api.Application;
using ParcelTracking.Api.Infrastructure;

var builder = WebApplication.CreateBuilder(args);

builder.Services.AddControllers().AddJsonOptions(o =>
    o.JsonSerializerOptions.Converters.Add(new JsonStringEnumConverter()));
builder.Services.AddEndpointsApiExplorer();
builder.Services.AddSwaggerGen();

// Single shared in-memory SQLite connection for the app lifetime (kept open so the
// in-memory database survives across requests). Swap the connection string for a
// SQL Server instance in production via configuration; the repository stays the same shape.
var connection = new SqliteConnection("Data Source=:memory:;Cache=Shared");
connection.Open();
builder.Services.AddSingleton(connection);
builder.Services.AddSingleton<IShipmentRepository, SqliteShipmentRepository>();
builder.Services.AddSingleton<IShipmentEventPublisher, InMemoryShipmentEventPublisher>();
builder.Services.AddScoped<ShipmentService>();

var app = builder.Build();

if (app.Environment.IsDevelopment())
{
    app.UseSwagger();
    app.UseSwaggerUI();
}

app.MapGet("/health", () => Results.Ok(new { status = "healthy", service = "parcel-shipment-tracking-api" }));
app.MapControllers();

app.Run();

// Visible to WebApplicationFactory in the test project.
public partial class Program { }
