using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Microsoft.AspNetCore.Mvc.Testing;

namespace ParcelTracking.Api.Tests;

public sealed class ApiTests : IClassFixture<WebApplicationFactory<Program>>
{
    private readonly HttpClient _client;

    public ApiTests(WebApplicationFactory<Program> factory) => _client = factory.CreateClient();

    private async Task<string> CreateShipmentAsync(string origin = "Buffalo, NY", string dest = "Atlanta, GA",
        string level = "GROUND", decimal weight = 2.5m)
    {
        var resp = await _client.PostAsJsonAsync("/api/shipments",
            new { origin, destination = dest, serviceLevel = level, weightKg = weight });
        Assert.Equal(HttpStatusCode.Created, resp.StatusCode);
        var doc = JsonDocument.Parse(await resp.Content.ReadAsStringAsync());
        return doc.RootElement.GetProperty("trackingNumber").GetString()!;
    }

    private async Task<HttpResponseMessage> ScanAsync(string tn, string status, string location,
        string? key = null, string? note = null) =>
        await _client.PostAsJsonAsync($"/api/shipments/{tn}/events",
            new { status, location, note, idempotencyKey = key });

    [Fact]
    public async Task Health_ReturnsHealthy()
    {
        var resp = await _client.GetAsync("/health");
        Assert.Equal(HttpStatusCode.OK, resp.StatusCode);
        Assert.Contains("healthy", await resp.Content.ReadAsStringAsync());
    }

    [Theory]
    [InlineData("GROUND")]
    [InlineData("AIR_2DAY")]
    [InlineData("NEXT_DAY")]
    public async Task CreateShipment_AcceptsEachServiceLevel(string level)
    {
        var tn = await CreateShipmentAsync(level: level);
        Assert.StartsWith("1Z", tn);
    }

    [Fact]
    public async Task CreateShipment_RejectsBadServiceLevel()
    {
        var resp = await _client.PostAsJsonAsync("/api/shipments",
            new { origin = "Buffalo, NY", destination = "Atlanta, GA", serviceLevel = "ROCKET", weightKg = 1.0m });
        Assert.Equal(HttpStatusCode.BadRequest, resp.StatusCode);
    }

    [Fact]
    public async Task CreateShipment_RejectsSameOriginAndDestination()
    {
        var resp = await _client.PostAsJsonAsync("/api/shipments",
            new { origin = "Atlanta, GA", destination = "Atlanta, GA", serviceLevel = "GROUND", weightKg = 1.0m });
        Assert.Equal(HttpStatusCode.BadRequest, resp.StatusCode);
    }

    [Theory]
    [InlineData(0)]
    [InlineData(-1)]
    [InlineData(71)]
    public async Task CreateShipment_RejectsOutOfRangeWeight(decimal weight)
    {
        var resp = await _client.PostAsJsonAsync("/api/shipments",
            new { origin = "Buffalo, NY", destination = "Atlanta, GA", serviceLevel = "GROUND", weightKg = weight });
        Assert.Equal(HttpStatusCode.BadRequest, resp.StatusCode);
    }

    [Fact]
    public async Task CreateShipment_RejectsMissingOrigin()
    {
        var resp = await _client.PostAsJsonAsync("/api/shipments",
            new { origin = "", destination = "Atlanta, GA", serviceLevel = "GROUND", weightKg = 1.0m });
        Assert.Equal(HttpStatusCode.BadRequest, resp.StatusCode);
    }

    [Fact]
    public async Task GetShipment_ReturnsCreatedShipment()
    {
        var tn = await CreateShipmentAsync();
        var resp = await _client.GetAsync($"/api/shipments/{tn}");
        Assert.Equal(HttpStatusCode.OK, resp.StatusCode);
        var doc = JsonDocument.Parse(await resp.Content.ReadAsStringAsync());
        Assert.Equal("Created", doc.RootElement.GetProperty("status").GetString());
        Assert.Equal("Buffalo, NY", doc.RootElement.GetProperty("origin").GetString());
    }

    [Fact]
    public async Task GetShipment_UnknownTrackingNumber_Returns404()
    {
        var resp = await _client.GetAsync("/api/shipments/1ZDOESNOTEXIST");
        Assert.Equal(HttpStatusCode.NotFound, resp.StatusCode);
    }

    [Fact]
    public async Task Scan_FullLifecycle_ReachesDelivered()
    {
        var tn = await CreateShipmentAsync();
        Assert.Equal(HttpStatusCode.Created, (await ScanAsync(tn, "PickedUp", "Buffalo, NY")).StatusCode);
        Assert.Equal(HttpStatusCode.Created, (await ScanAsync(tn, "InTransit", "Cleveland, OH")).StatusCode);
        Assert.Equal(HttpStatusCode.Created, (await ScanAsync(tn, "OutForDelivery", "Atlanta, GA")).StatusCode);
        Assert.Equal(HttpStatusCode.Created, (await ScanAsync(tn, "Delivered", "Atlanta, GA")).StatusCode);
        var doc = JsonDocument.Parse(await (await _client.GetAsync($"/api/shipments/{tn}")).Content.ReadAsStringAsync());
        Assert.Equal("Delivered", doc.RootElement.GetProperty("status").GetString());
    }

    [Fact]
    public async Task Scan_InvalidTransition_Returns409()
    {
        var tn = await CreateShipmentAsync();
        var resp = await ScanAsync(tn, "Delivered", "Atlanta, GA");
        Assert.Equal(HttpStatusCode.Conflict, resp.StatusCode);
    }

    [Fact]
    public async Task Scan_TerminalShipment_CannotMoveAgain()
    {
        var tn = await CreateShipmentAsync();
        await ScanAsync(tn, "PickedUp", "Buffalo, NY");
        await ScanAsync(tn, "InTransit", "Cleveland, OH");
        await ScanAsync(tn, "OutForDelivery", "Atlanta, GA");
        await ScanAsync(tn, "Delivered", "Atlanta, GA");
        Assert.Equal(HttpStatusCode.Conflict, (await ScanAsync(tn, "InTransit", "Atlanta, GA")).StatusCode);
    }

    [Fact]
    public async Task Scan_ExceptionCanReturnToTransit()
    {
        var tn = await CreateShipmentAsync();
        await ScanAsync(tn, "PickedUp", "Buffalo, NY");
        await ScanAsync(tn, "InTransit", "Cleveland, OH");
        await ScanAsync(tn, "Exception", "Cleveland, OH", note: "Weather delay");
        Assert.Equal(HttpStatusCode.Created, (await ScanAsync(tn, "InTransit", "Cleveland, OH")).StatusCode);
    }

    [Fact]
    public async Task Scan_UnknownShipment_Returns404()
    {
        var resp = await ScanAsync("1ZDOESNOTEXIST", "PickedUp", "Buffalo, NY");
        Assert.Equal(HttpStatusCode.NotFound, resp.StatusCode);
    }

    [Fact]
    public async Task Scan_MissingLocation_Returns400()
    {
        var tn = await CreateShipmentAsync();
        var resp = await ScanAsync(tn, "PickedUp", "");
        Assert.Equal(HttpStatusCode.BadRequest, resp.StatusCode);
    }

    [Fact]
    public async Task Scan_IdempotentReplay_ReturnsOriginalWithoutDoubleMove()
    {
        var tn = await CreateShipmentAsync();
        var first = await ScanAsync(tn, "PickedUp", "Buffalo, NY", key: "scan-1");
        Assert.Equal(HttpStatusCode.Created, first.StatusCode);
        var firstBody = await first.Content.ReadAsStringAsync();
        var replay = await ScanAsync(tn, "PickedUp", "Buffalo, NY", key: "scan-1");
        Assert.Equal(HttpStatusCode.OK, replay.StatusCode);
        Assert.Equal(firstBody, await replay.Content.ReadAsStringAsync());
        var scans = JsonDocument.Parse(await (await _client.GetAsync($"/api/shipments/{tn}/events")).Content.ReadAsStringAsync());
        Assert.Equal(1, scans.RootElement.GetArrayLength());
    }

    [Fact]
    public async Task Scan_DifferentKeys_CreateSeparateEvents()
    {
        var tn = await CreateShipmentAsync();
        await ScanAsync(tn, "PickedUp", "Buffalo, NY", key: "scan-a");
        await ScanAsync(tn, "InTransit", "Cleveland, OH", key: "scan-b");
        var scans = JsonDocument.Parse(await (await _client.GetAsync($"/api/shipments/{tn}/events")).Content.ReadAsStringAsync());
        Assert.Equal(2, scans.RootElement.GetArrayLength());
    }

    [Fact]
    public async Task ListScans_ReturnsEventsInTimeOrder()
    {
        var tn = await CreateShipmentAsync();
        await ScanAsync(tn, "PickedUp", "Buffalo, NY");
        await ScanAsync(tn, "InTransit", "Cleveland, OH");
        var resp = await _client.GetAsync($"/api/shipments/{tn}/events");
        Assert.Equal(HttpStatusCode.OK, resp.StatusCode);
        var scans = JsonDocument.Parse(await resp.Content.ReadAsStringAsync());
        Assert.Equal(2, scans.RootElement.GetArrayLength());
        Assert.Equal("PickedUp", scans.RootElement[0].GetProperty("status").GetString());
        Assert.Equal("InTransit", scans.RootElement[1].GetProperty("status").GetString());
    }

    [Fact]
    public async Task ListScans_UnknownShipment_Returns404()
    {
        var resp = await _client.GetAsync("/api/shipments/1ZDOESNOTEXIST/events");
        Assert.Equal(HttpStatusCode.NotFound, resp.StatusCode);
    }

    [Fact]
    public async Task List_FiltersByDestination()
    {
        var tn = await CreateShipmentAsync(dest: "Bellevue, WA");
        await CreateShipmentAsync(dest: "Atlanta, GA");
        var resp = await _client.GetAsync("/api/shipments?destination=Bellevue%2C%20WA");
        var list = JsonDocument.Parse(await resp.Content.ReadAsStringAsync());
        Assert.All(list.RootElement.EnumerateArray(),
            el => Assert.Equal("Bellevue, WA", el.GetProperty("destination").GetString()));
        Assert.Contains(list.RootElement.EnumerateArray(),
            el => el.GetProperty("trackingNumber").GetString() == tn);
    }

    [Fact]
    public async Task List_PaginationRespectsPageSize()
    {
        for (var i = 0; i < 3; i++) await CreateShipmentAsync();
        var resp = await _client.GetAsync("/api/shipments?page=1&pageSize=2");
        var list = JsonDocument.Parse(await resp.Content.ReadAsStringAsync());
        Assert.Equal(2, list.RootElement.GetArrayLength());
    }

    [Fact]
    public async Task List_FiltersByStatus()
    {
        var tn = await CreateShipmentAsync();
        await ScanAsync(tn, "PickedUp", "Buffalo, NY");
        var resp = await _client.GetAsync("/api/shipments?status=PickedUp");
        var list = JsonDocument.Parse(await resp.Content.ReadAsStringAsync());
        Assert.All(list.RootElement.EnumerateArray(),
            el => Assert.Equal("PickedUp", el.GetProperty("status").GetString()));
    }

    [Fact]
    public async Task Mcp_ListTools_ExposesGetShipmentStatus()
    {
        var resp = await _client.GetAsync("/mcp/tools/list");
        Assert.Equal(HttpStatusCode.OK, resp.StatusCode);
        Assert.Contains("get_shipment_status", await resp.Content.ReadAsStringAsync());
    }

    [Fact]
    public async Task Mcp_CallTool_ReturnsShipmentStatus()
    {
        var tn = await CreateShipmentAsync();
        await ScanAsync(tn, "PickedUp", "Buffalo, NY");
        var resp = await _client.PostAsJsonAsync("/mcp/tools/call",
            new { tool = "get_shipment_status", arguments = new { trackingNumber = tn } });
        Assert.Equal(HttpStatusCode.OK, resp.StatusCode);
        var doc = JsonDocument.Parse(await resp.Content.ReadAsStringAsync());
        Assert.Equal("PickedUp", doc.RootElement.GetProperty("result").GetProperty("status").GetString());
        Assert.Equal("Buffalo, NY", doc.RootElement.GetProperty("result").GetProperty("latestScan").GetProperty("location").GetString());
    }

    [Fact]
    public async Task Mcp_CallTool_UnknownTool_Returns400()
    {
        var resp = await _client.PostAsJsonAsync("/mcp/tools/call",
            new { tool = "no_such_tool", arguments = new { trackingNumber = "1ZX" } });
        Assert.Equal(HttpStatusCode.BadRequest, resp.StatusCode);
    }

    [Fact]
    public async Task Mcp_CallTool_UnknownShipment_Returns404()
    {
        var resp = await _client.PostAsJsonAsync("/mcp/tools/call",
            new { tool = "get_shipment_status", arguments = new { trackingNumber = "1ZDOESNOTEXIST" } });
        Assert.Equal(HttpStatusCode.NotFound, resp.StatusCode);
    }

    [Fact]
    public async Task Mcp_CallTool_MissingTrackingNumber_Returns400()
    {
        var resp = await _client.PostAsJsonAsync("/mcp/tools/call",
            new { tool = "get_shipment_status", arguments = new { } });
        Assert.Equal(HttpStatusCode.BadRequest, resp.StatusCode);
    }
}
