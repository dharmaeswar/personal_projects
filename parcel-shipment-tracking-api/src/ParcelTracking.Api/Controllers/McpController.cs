using System.Text.Json;
using Microsoft.AspNetCore.Mvc;
using ParcelTracking.Api.Infrastructure;

namespace ParcelTracking.Api.Controllers;

/// <summary>
/// MCP-style tool surface (JSON-RPC 2.0) over the same shipment store: an AI agent can call
/// the "get_shipment_status" tool without learning the REST routes. This is a plain
/// JSON-RPC endpoint shaped like the Model Context Protocol tools/call shape; it is not
/// a full MCP SDK server. Tools are registered in one place so new ones plug in cleanly.
/// </summary>
[ApiController]
[Route("mcp")]
public sealed class McpController : ControllerBase
{
    private readonly IShipmentRepository _repo;

    public McpController(IShipmentRepository repo) => _repo = repo;

    [HttpGet("tools/list")]
    public IActionResult ListTools() => Ok(new
    {
        tools = new[]
        {
            new
            {
                name = "get_shipment_status",
                description = "Return the current status and latest scan of a shipment by tracking number.",
                inputSchema = new
                {
                    type = "object",
                    properties = new { trackingNumber = new { type = "string" } },
                    required = new[] { "trackingNumber" }
                }
            }
        }
    });

    [HttpPost("tools/call")]
    public async Task<IActionResult> CallTool([FromBody] JsonElement body, CancellationToken ct)
    {
        if (!body.TryGetProperty("tool", out var tool) || tool.GetString() != "get_shipment_status")
            return BadRequest(new { jsonrpc = "2.0", error = new { code = -32601, message = "Unknown tool." } });
        if (!body.TryGetProperty("arguments", out var args) ||
            !args.TryGetProperty("trackingNumber", out var tn) || string.IsNullOrWhiteSpace(tn.GetString()))
            return BadRequest(new { jsonrpc = "2.0", error = new { code = -32602, message = "trackingNumber is required." } });

        var shipment = await _repo.GetAsync(tn.GetString()!, ct);
        if (shipment is null)
            return NotFound(new { jsonrpc = "2.0", error = new { code = -32004, message = "Shipment not found." } });
        var scans = await _repo.ListScansAsync(shipment.TrackingNumber, ct);
        return Ok(new
        {
            jsonrpc = "2.0",
            result = new
            {
                trackingNumber = shipment.TrackingNumber,
                status = shipment.Status.ToString(),
                origin = shipment.Origin,
                destination = shipment.Destination,
                serviceLevel = shipment.ServiceLevel,
                latestScan = scans.Count == 0 ? null : new { status = scans[^1].Status.ToString(), location = scans[^1].Location, at = scans[^1].Timestamp }
            }
        });
    }
}
