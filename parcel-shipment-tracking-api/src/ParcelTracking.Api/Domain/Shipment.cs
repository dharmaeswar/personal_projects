namespace ParcelTracking.Api.Domain;

/// <summary>Shipment lifecycle states. Transitions are enforced by <see cref="ShipmentTransitions"/>.</summary>
public enum ShipmentStatus
{
    Created,
    PickedUp,
    InTransit,
    OutForDelivery,
    Delivered,
    Exception,
    Returned
}

/// <summary>Allowed status transitions (SOLID: single source of truth for the state machine).</summary>
public static class ShipmentTransitions
{
    private static readonly Dictionary<ShipmentStatus, ShipmentStatus[]> Allowed = new()
    {
        [ShipmentStatus.Created] = new[] { ShipmentStatus.PickedUp, ShipmentStatus.Exception },
        [ShipmentStatus.PickedUp] = new[] { ShipmentStatus.InTransit, ShipmentStatus.Exception },
        [ShipmentStatus.InTransit] = new[] { ShipmentStatus.OutForDelivery, ShipmentStatus.Exception, ShipmentStatus.Returned },
        [ShipmentStatus.OutForDelivery] = new[] { ShipmentStatus.Delivered, ShipmentStatus.Exception, ShipmentStatus.Returned },
        [ShipmentStatus.Exception] = new[] { ShipmentStatus.InTransit, ShipmentStatus.Returned },
        [ShipmentStatus.Delivered] = Array.Empty<ShipmentStatus>(),
        [ShipmentStatus.Returned] = Array.Empty<ShipmentStatus>()
    };

    public static bool IsAllowed(ShipmentStatus from, ShipmentStatus to) =>
        Allowed.TryGetValue(from, out var next) && next.Contains(to);
}

public sealed record Shipment(
    string TrackingNumber,
    string Origin,
    string Destination,
    string ServiceLevel,
    decimal WeightKg,
    ShipmentStatus Status,
    DateTimeOffset CreatedAt,
    DateTimeOffset UpdatedAt);

public sealed record ScanEvent(
    long Id,
    string TrackingNumber,
    ShipmentStatus Status,
    string Location,
    string? Note,
    string? IdempotencyKey,
    DateTimeOffset Timestamp);
