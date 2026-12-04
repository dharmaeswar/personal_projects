using Microsoft.AspNetCore.Mvc;
using ParcelTracking.Api.Application;
using ParcelTracking.Api.Domain;
using ParcelTracking.Api.Infrastructure;

namespace ParcelTracking.Api.Controllers;

[ApiController]
[Route("api/shipments")]
public sealed class ShipmentsController : ControllerBase
{
    private readonly IShipmentRepository _repo;
    private readonly ShipmentService _service;

    public ShipmentsController(IShipmentRepository repo, ShipmentService service)
    {
        _repo = repo;
        _service = service;
    }

    /// <summary>Create a shipment. Returns 201 with the generated tracking number.</summary>
    [HttpPost]
    public async Task<IActionResult> Create([FromBody] CreateShipmentRequest req, CancellationToken ct)
    {
        var (shipment, error) = await _service.CreateAsync(req, ct);
        if (error is not null) return BadRequest(new { error });
        return CreatedAtAction(nameof(Get), new { trackingNumber = shipment!.TrackingNumber }, shipment);
    }

    /// <summary>Fetch one shipment by tracking number.</summary>
    [HttpGet("{trackingNumber}")]
    public async Task<IActionResult> Get(string trackingNumber, CancellationToken ct)
    {
        var shipment = await _repo.GetAsync(trackingNumber, ct);
        return shipment is null ? NotFound(new { error = "Shipment not found." }) : Ok(shipment);
    }

    /// <summary>List shipments, optionally filtered, paginated (page starts at 1, max 100 per page).</summary>
    [HttpGet]
    public async Task<IActionResult> List([FromQuery] string? status, [FromQuery] string? destination,
        [FromQuery] int page = 1, [FromQuery] int pageSize = 20, CancellationToken ct = default)
    {
        page = Math.Max(1, page);
        pageSize = Math.Clamp(pageSize, 1, 100);
        return Ok(await _repo.ListAsync(status, destination, page, pageSize, ct));
    }

    /// <summary>Append a scan event; moves the shipment status. Same idempotency key replays the original scan.</summary>
    [HttpPost("{trackingNumber}/events")]
    public async Task<IActionResult> AppendScan(string trackingNumber, [FromBody] AppendScanRequest req, CancellationToken ct)
    {
        var (scan, error, replayed) = await _service.AppendScanAsync(trackingNumber, req, ct);
        if (error is not null)
            return error == "Shipment not found."
                ? NotFound(new { error })
                : error.StartsWith("Cannot move", StringComparison.Ordinal)
                    ? Conflict(new { error })
                    : BadRequest(new { error });
        return replayed ? Ok(scan) : CreatedAtAction(nameof(ListScans), new { trackingNumber }, scan);
    }

    /// <summary>Full scan history for a shipment, in time order.</summary>
    [HttpGet("{trackingNumber}/events")]
    public async Task<IActionResult> ListScans(string trackingNumber, CancellationToken ct)
    {
        if (await _repo.GetAsync(trackingNumber, ct) is null)
            return NotFound(new { error = "Shipment not found." });
        return Ok(await _repo.ListScansAsync(trackingNumber, ct));
    }
}
