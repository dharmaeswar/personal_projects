using ParcelTracking.Api.Domain;

namespace ParcelTracking.Api.Application;

/// <summary>DTOs are the API contract; domain records never leak persistence details.</summary>
public sealed record CreateShipmentRequest(
    string Origin,
    string Destination,
    string ServiceLevel,
    decimal WeightKg);

public sealed record AppendScanRequest(
    ShipmentStatus Status,
    string Location,
    string? Note,
    string? IdempotencyKey);

/// <summary>Domain event published when a shipment changes status (event-driven design).</summary>
public sealed record ShipmentStatusChanged(
    string TrackingNumber,
    ShipmentStatus From,
    ShipmentStatus To,
    string Location,
    DateTimeOffset At);

public interface IShipmentEventPublisher
{
    void Publish(ShipmentStatusChanged evt);
    IReadOnlyList<ShipmentStatusChanged> Published { get; }
}

/// <summary>In-process publisher. Swap for a broker (Azure Service Bus / Kafka) without touching services.</summary>
public sealed class InMemoryShipmentEventPublisher : IShipmentEventPublisher
{
    private readonly List<ShipmentStatusChanged> _published = new();
    private readonly ILogger<InMemoryShipmentEventPublisher> _log;

    public InMemoryShipmentEventPublisher(ILogger<InMemoryShipmentEventPublisher> log) => _log = log;

    public IReadOnlyList<ShipmentStatusChanged> Published
    {
        get { lock (_published) { return _published.ToList(); } }
    }

    public void Publish(ShipmentStatusChanged evt)
    {
        lock (_published) { _published.Add(evt); }
        _log.LogInformation("Shipment {Tracking} moved {From} -> {To} at {Location}",
            evt.TrackingNumber, evt.From, evt.To, evt.Location);
    }
}
