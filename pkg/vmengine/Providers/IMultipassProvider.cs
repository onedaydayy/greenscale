namespace vmEngine.Providers;

/// <summary>
/// Abstraction for Multipass VM management operations.
/// This interface allows for multiple implementations (CLI, FFI, SDK, Mock, etc.)
/// </summary>
public interface IMultipassProvider
{
    /// <summary>
    /// Launch a new VM instance with specified configuration
    /// </summary>
    /// <param name="name">VM name (optional, auto-generated if null/empty)</param>
    /// <param name="cpus">Number of vCPUs</param>
    /// <param name="memory">Memory allocation (e.g., "1G", "512M")</param>
    /// <param name="disk">Disk space (e.g., "5G", "10G")</param>
    /// <param name="image">Ubuntu image (e.g., "22.04", "jammy")</param>
    /// <returns>Result containing success status, VM name, and message</returns>
    Task<MultipassResult<string>> LaunchVmAsync(
        string? name = null,
        int? cpus = null,
        string? memory = null,
        string? disk = null,
        string? image = null);

    /// <summary>
    /// Delete a VM instance
    /// </summary>
    /// <param name="vmId">VM name/ID to delete</param>
    /// <param name="purge">Whether to purge immediately</param>
    /// <returns>Result containing success status and message</returns>
    Task<MultipassResult<bool>> DeleteVmAsync(string vmId, bool purge = true);

    /// <summary>
    /// Start a stopped VM instance
    /// </summary>
    /// <param name="vmId">VM name/ID to start</param>
    /// <returns>Result containing success status and message</returns>
    Task<MultipassResult<bool>> StartVmAsync(string vmId);

    /// <summary>
    /// Stop a running VM instance
    /// </summary>
    /// <param name="vmId">VM name/ID to stop</param>
    /// <param name="force">Whether to force stop</param>
    /// <returns>Result containing success status and message</returns>
    Task<MultipassResult<bool>> StopVmAsync(string vmId, bool force = false);

    /// <summary>
    /// List all VM instances
    /// </summary>
    /// <returns>Result containing list of VMs</returns>
    Task<MultipassResult<List<MultipassVmInfo>>> ListVmsAsync();

    /// <summary>
    /// Get detailed information about a specific VM
    /// </summary>
    /// <param name="vmId">VM name/ID</param>
    /// <returns>Result containing VM information</returns>
    Task<MultipassResult<MultipassVmInfo>> GetVmInfoAsync(string vmId);
}

/// <summary>
/// Result wrapper for Multipass operations
/// </summary>
public class MultipassResult<T>
{
    public bool Success { get; set; }
    public T? Data { get; set; }
    public string Message { get; set; } = string.Empty;
    public string? ErrorDetails { get; set; }

    public static MultipassResult<T> Ok(T data, string message = "")
    {
        return new MultipassResult<T>
        {
            Success = true,
            Data = data,
            Message = message
        };
    }

    public static MultipassResult<T> Fail(string message, string? errorDetails = null)
    {
        return new MultipassResult<T>
        {
            Success = false,
            Message = message,
            ErrorDetails = errorDetails
        };
    }
}

/// <summary>
/// VM information structure
/// </summary>
public class MultipassVmInfo
{
    public string Name { get; set; } = string.Empty;
    public string State { get; set; } = string.Empty;
    public string Ipv4 { get; set; } = string.Empty;
    public string Image { get; set; } = string.Empty;
    public int Cpus { get; set; }
    public string Memory { get; set; } = string.Empty;
    public string Disk { get; set; } = string.Empty;
}
