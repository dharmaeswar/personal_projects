using ParcelTracking.Api.Domain;
using ParcelTracking.Api.Infrastructure;

namespace ParcelTracking.Api.Application;

/// <summary>Business rules for shipments: validation, tracking-number generation, transitions, idempotency.</summary>
public sealed class ShipmentService
{
    private static readonly string[] ServiceLevels = { "GROUND", "AIR_2DAY", "NEXT_DAY" };
    private const decimal MaxWeightKg = 70m;

    private readonly IShipmentRepository _repo;
    private readonly IShipmentEventPublisher _publisher;

    public ShipmentService(IShipmentRepository repo, IShipmentEventPublisher publisher)
    {
        _repo = repo;
        _publisher = publisher;
    }

    public async Task<(Shipment? Shipment, string? Error)> CreateAsync(CreateShipmentRequest req, CancellationToken ct = default)
    {
        if (string.IsNullOrWhiteSpace(req.Origin) || string.IsNullOrWhiteSpace(req.Destination))
            return (null, "Origin and Destination are required.");
        if (req.Origin.Equals(req.Destination, StringComparison.OrdinalIgnoreCase))
            return (null, "Origin and Destination must differ.");
        if (!ServiceLevels.Contains(req.ServiceLevel))
            return (null, $"ServiceLevel must be one of: {string.Join(", ", ServiceLevels)}.");
        if (req.WeightKg <= 0 || req.WeightKg > MaxWeightKg)
            return (null, $"WeightKg must be between 0 and {MaxWeightKg}.");

        var now = DateTimeOffset.UtcNow;
        var shipment = new Shipment(
            TrackingNumber: "1Z" + Guid.NewGuid().ToString("N")[..16].ToUpperInvariant(),
            Origin: req.Origin.Trim(),
            Destination: req.Destination.Trim(),
            ServiceLevel: req.ServiceLevel,
            WeightKg: req.WeightKg,
            Status: ShipmentStatus.Created,
            CreatedAt: now,
            UpdatedAt: now);
        return (await _repo.InsertAsync(shipment, ct), null);
    }

    public async Task<(ScanEvent? Scan, string? Error, bool Replayed)> AppendScanAsync(
        string trackingNumber, AppendScanRequest req, CancellationToken ct = default)
    {
        var shipment = await _repo.GetAsync(trackingNumber, ct);
        if (shipment is null) return (null, "Shipment not found.", false);
        if (string.IsNullOrWhiteSpace(req.Location)) return (null, "Location is required.", false);

        // Idempotency: a retried scan with the same key returns the original scan, no double move.
        if (!string.IsNullOrWhiteSpace(req.IdempotencyKey))
        {
            var existing = await _repo.GetScanByIdempotencyKeyAsync(trackingNumber, req.IdempotencyKey, ct);
            if (existing is not null) return (existing, null, true);
        }

        if (!ShipmentTransitions.IsAllowed(shipment.Status, req.Status))
            return (null, $"Cannot move shipment from {shipment.Status} to {req.Status}.", false);

        var scan = await _repo.InsertScanAsync(new ScanEvent(
            Id: 0, TrackingNumber: trackingNumber, Status: req.Status,
            Location: req.Location.Trim(), Note: req.Note,
            IdempotencyKey: req.IdempotencyKey, Timestamp: DateTimeOffset.UtcNow), ct);
        await _repo.UpdateStatusAsync(trackingNumber, req.Status, scan.Timestamp, ct);
        _publisher.Publish(new ShipmentStatusChanged(trackingNumber, shipment.Status, req.Status, scan.Location, scan.Timestamp));
        return (scan, null, false);
    }
}
