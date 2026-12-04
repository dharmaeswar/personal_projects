using Microsoft.Data.Sqlite;
using ParcelTracking.Api.Domain;

namespace ParcelTracking.Api.Infrastructure;

/// <summary>
/// Repository contract. Implementations hide the store; the service only sees this interface
/// (clean architecture: Application depends on the abstraction, not on SQLite or SQL Server).
/// </summary>
public interface IShipmentRepository
{
    Task<Shipment?> GetAsync(string trackingNumber, CancellationToken ct = default);
    Task<IReadOnlyList<Shipment>> ListAsync(string? status, string? destination, int page, int pageSize, CancellationToken ct = default);
    Task<Shipment> InsertAsync(Shipment shipment, CancellationToken ct = default);
    Task UpdateStatusAsync(string trackingNumber, ShipmentStatus status, DateTimeOffset updatedAt, CancellationToken ct = default);
    Task<ScanEvent?> GetScanByIdempotencyKeyAsync(string trackingNumber, string key, CancellationToken ct = default);
    Task<ScanEvent> InsertScanAsync(ScanEvent scan, CancellationToken ct = default);
    Task<IReadOnlyList<ScanEvent>> ListScansAsync(string trackingNumber, CancellationToken ct = default);
}

/// <summary>
/// ADO.NET repository over SQLite. Every statement is parameterized (no string-built SQL),
/// mirroring the parameterized queries and stored-procedure calls used against SQL Server
/// in production; the SQL dialect here is SQLite so tests run anywhere without a server.
/// A SQL Server connection string is accepted in configuration for deployment.
/// </summary>
public sealed class SqliteShipmentRepository : IShipmentRepository, IDisposable
{
    private readonly SqliteConnection _connection;

    public SqliteShipmentRepository(SqliteConnection connection)
    {
        _connection = connection;
        EnsureSchema();
    }

    private void EnsureSchema()
    {
        using var cmd = _connection.CreateCommand();
        cmd.CommandText = """
            CREATE TABLE IF NOT EXISTS Shipments (
                TrackingNumber TEXT PRIMARY KEY,
                Origin TEXT NOT NULL,
                Destination TEXT NOT NULL,
                ServiceLevel TEXT NOT NULL,
                WeightKg NUMERIC NOT NULL,
                Status TEXT NOT NULL,
                CreatedAt TEXT NOT NULL,
                UpdatedAt TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS IX_Shipments_Status ON Shipments(Status);
            CREATE INDEX IF NOT EXISTS IX_Shipments_Destination ON Shipments(Destination);
            CREATE TABLE IF NOT EXISTS ScanEvents (
                Id INTEGER PRIMARY KEY AUTOINCREMENT,
                TrackingNumber TEXT NOT NULL,
                Status TEXT NOT NULL,
                Location TEXT NOT NULL,
                Note TEXT,
                IdempotencyKey TEXT,
                Timestamp TEXT NOT NULL,
                UNIQUE (TrackingNumber, IdempotencyKey),
                FOREIGN KEY (TrackingNumber) REFERENCES Shipments(TrackingNumber));
            CREATE INDEX IF NOT EXISTS IX_ScanEvents_Tracking ON ScanEvents(TrackingNumber);
            """;
        cmd.ExecuteNonQuery();
    }

    public async Task<Shipment?> GetAsync(string trackingNumber, CancellationToken ct = default)
    {
        await using var cmd = _connection.CreateCommand();
        cmd.CommandText = "SELECT TrackingNumber, Origin, Destination, ServiceLevel, WeightKg, Status, CreatedAt, UpdatedAt FROM Shipments WHERE TrackingNumber = $tn";
        cmd.Parameters.AddWithValue("$tn", trackingNumber);
        await using var reader = await cmd.ExecuteReaderAsync(ct);
        return await reader.ReadAsync(ct) ? ReadShipment(reader) : null;
    }

    public async Task<IReadOnlyList<Shipment>> ListAsync(string? status, string? destination, int page, int pageSize, CancellationToken ct = default)
    {
        await using var cmd = _connection.CreateCommand();
        cmd.CommandText = """
            SELECT TrackingNumber, Origin, Destination, ServiceLevel, WeightKg, Status, CreatedAt, UpdatedAt
            FROM Shipments WHERE ($status IS NULL OR Status = $status)
            AND ($dest IS NULL OR Destination = $dest)
            ORDER BY CreatedAt DESC LIMIT $limit OFFSET $offset
            """;
        cmd.Parameters.AddWithValue("$status", (object?)status ?? DBNull.Value);
        cmd.Parameters.AddWithValue("$dest", (object?)destination ?? DBNull.Value);
        cmd.Parameters.AddWithValue("$limit", pageSize);
        cmd.Parameters.AddWithValue("$offset", (page - 1) * pageSize);
        var list = new List<Shipment>();
        await using var reader = await cmd.ExecuteReaderAsync(ct);
        while (await reader.ReadAsync(ct)) list.Add(ReadShipment(reader));
        return list;
    }

    public async Task<Shipment> InsertAsync(Shipment shipment, CancellationToken ct = default)
    {
        await using var cmd = _connection.CreateCommand();
        cmd.CommandText = "INSERT INTO Shipments (TrackingNumber, Origin, Destination, ServiceLevel, WeightKg, Status, CreatedAt, UpdatedAt) VALUES ($tn, $o, $d, $s, $w, $st, $c, $u)";
        AddShipmentParams(cmd, shipment);
        await cmd.ExecuteNonQueryAsync(ct);
        return shipment;
    }

    public async Task UpdateStatusAsync(string trackingNumber, ShipmentStatus status, DateTimeOffset updatedAt, CancellationToken ct = default)
    {
        await using var cmd = _connection.CreateCommand();
        cmd.CommandText = "UPDATE Shipments SET Status = $st, UpdatedAt = $u WHERE TrackingNumber = $tn";
        cmd.Parameters.AddWithValue("$st", status.ToString());
        cmd.Parameters.AddWithValue("$u", updatedAt.ToString("O"));
        cmd.Parameters.AddWithValue("$tn", trackingNumber);
        await cmd.ExecuteNonQueryAsync(ct);
    }

    public async Task<ScanEvent?> GetScanByIdempotencyKeyAsync(string trackingNumber, string key, CancellationToken ct = default)
    {
        await using var cmd = _connection.CreateCommand();
        cmd.CommandText = "SELECT Id, TrackingNumber, Status, Location, Note, IdempotencyKey, Timestamp FROM ScanEvents WHERE TrackingNumber = $tn AND IdempotencyKey = $k";
        cmd.Parameters.AddWithValue("$tn", trackingNumber);
        cmd.Parameters.AddWithValue("$k", key);
        await using var reader = await cmd.ExecuteReaderAsync(ct);
        return await reader.ReadAsync(ct) ? ReadScan(reader) : null;
    }

    public async Task<ScanEvent> InsertScanAsync(ScanEvent scan, CancellationToken ct = default)
    {
        await using var cmd = _connection.CreateCommand();
        cmd.CommandText = "INSERT INTO ScanEvents (TrackingNumber, Status, Location, Note, IdempotencyKey, Timestamp) VALUES ($tn, $st, $loc, $note, $k, $ts); SELECT last_insert_rowid();";
        cmd.Parameters.AddWithValue("$tn", scan.TrackingNumber);
        cmd.Parameters.AddWithValue("$st", scan.Status.ToString());
        cmd.Parameters.AddWithValue("$loc", scan.Location);
        cmd.Parameters.AddWithValue("$note", (object?)scan.Note ?? DBNull.Value);
        cmd.Parameters.AddWithValue("$k", (object?)scan.IdempotencyKey ?? DBNull.Value);
        cmd.Parameters.AddWithValue("$ts", scan.Timestamp.ToString("O"));
        var id = Convert.ToInt64(await cmd.ExecuteScalarAsync(ct));
        return scan with { Id = id };
    }

    public async Task<IReadOnlyList<ScanEvent>> ListScansAsync(string trackingNumber, CancellationToken ct = default)
    {
        await using var cmd = _connection.CreateCommand();
        cmd.CommandText = "SELECT Id, TrackingNumber, Status, Location, Note, IdempotencyKey, Timestamp FROM ScanEvents WHERE TrackingNumber = $tn ORDER BY Timestamp ASC, Id ASC";
        cmd.Parameters.AddWithValue("$tn", trackingNumber);
        var list = new List<ScanEvent>();
        await using var reader = await cmd.ExecuteReaderAsync(ct);
        while (await reader.ReadAsync(ct)) list.Add(ReadScan(reader));
        return list;
    }

    private static void AddShipmentParams(SqliteCommand cmd, Shipment s)
    {
        cmd.Parameters.AddWithValue("$tn", s.TrackingNumber);
        cmd.Parameters.AddWithValue("$o", s.Origin);
        cmd.Parameters.AddWithValue("$d", s.Destination);
        cmd.Parameters.AddWithValue("$s", s.ServiceLevel);
        cmd.Parameters.AddWithValue("$w", s.WeightKg);
        cmd.Parameters.AddWithValue("$st", s.Status.ToString());
        cmd.Parameters.AddWithValue("$c", s.CreatedAt.ToString("O"));
        cmd.Parameters.AddWithValue("$u", s.UpdatedAt.ToString("O"));
    }

    private static Shipment ReadShipment(SqliteDataReader r) => new(
        r.GetString(0), r.GetString(1), r.GetString(2), r.GetString(3),
        r.GetDecimal(4), Enum.Parse<ShipmentStatus>(r.GetString(5)),
        DateTimeOffset.Parse(r.GetString(6)), DateTimeOffset.Parse(r.GetString(7)));

    private static ScanEvent ReadScan(SqliteDataReader r) => new(
        r.GetInt64(0), r.GetString(1), Enum.Parse<ShipmentStatus>(r.GetString(2)),
        r.GetString(3), r.IsDBNull(4) ? null : r.GetString(4),
        r.IsDBNull(5) ? null : r.GetString(5), DateTimeOffset.Parse(r.GetString(6)));

    public void Dispose() => _connection.Dispose();
}
