using System.Diagnostics;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace vmEngine.Providers;

/// <summary>
/// CLI-based implementation of IMultipassProvider.
/// Uses the multipass command-line interface to manage VMs.
/// </summary>
public class CliMultipassProvider : IMultipassProvider
{
    private readonly ILogger<CliMultipassProvider> _logger;
    private static readonly string MultipassExecutable = 
        Environment.GetEnvironmentVariable("WSL_DISTRO_NAME") != null || 
        OperatingSystem.IsWindows() 
            ? "multipass.exe" 
            : "multipass";

    public CliMultipassProvider(ILogger<CliMultipassProvider> logger)
    {
        _logger = logger;
    }

    public async Task<MultipassResult<string>> LaunchVmAsync(
        string? name = null,
        int? cpus = null,
        string? memory = null,
        string? disk = null,
        string? image = null)
    {
        try
        {
            _logger.LogInformation("Launching VM: {Name}", name ?? "auto-generated");

            // Build multipass launch command
            var args = new List<string> { "launch" };

            if (cpus.HasValue && cpus.Value > 0)
                args.AddRange(["--cpus", cpus.Value.ToString()]);

            if (!string.IsNullOrEmpty(memory))
                args.AddRange(["--memory", memory]);

            if (!string.IsNullOrEmpty(disk))
                args.AddRange(["--disk", disk]);

            if (!string.IsNullOrEmpty(name))
                args.AddRange(["--name", name]);

            if (!string.IsNullOrEmpty(image))
                args.Add(image);

            var result = await ExecuteCommandAsync(args.ToArray());

            if (result.ExitCode == 0)
            {
                // Extract VM name from output (format: "Launched: <vm-name>")
                var vmName = name;
                if (string.IsNullOrEmpty(vmName))
                {
                    var match = Regex.Match(result.Output, @"Launched:\s+(\S+)");
                    if (match.Success)
                        vmName = match.Groups[1].Value;
                }

                return MultipassResult<string>.Ok(
                    vmName ?? "unknown",
                    $"VM provisioned successfully: {vmName}");
            }

            return MultipassResult<string>.Fail(
                "Failed to launch VM",
                result.Error);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error launching VM");
            return MultipassResult<string>.Fail(
                $"Error: {ex.Message}",
                ex.ToString());
        }
    }

    public async Task<MultipassResult<bool>> DeleteVmAsync(string vmId, bool purge = true)
    {
        try
        {
            _logger.LogInformation("Deleting VM: {VmId}, Purge: {Purge}", vmId, purge);

            var args = new List<string> { "delete", vmId };

            if (purge)
                args.Add("--purge");

            var result = await ExecuteCommandAsync(args.ToArray());

            if (result.ExitCode == 0)
            {
                // If not purging immediately, run purge separately
                if (!purge)
                {
                    await ExecuteCommandAsync("purge");
                }

                return MultipassResult<bool>.Ok(
                    true,
                    $"VM {vmId} deleted successfully");
            }

            return MultipassResult<bool>.Fail(
                $"Failed to delete VM: {vmId}",
                result.Error);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error deleting VM: {VmId}", vmId);
            return MultipassResult<bool>.Fail(
                $"Error: {ex.Message}",
                ex.ToString());
        }
    }

    public async Task<MultipassResult<bool>> StartVmAsync(string vmId)
    {
        try
        {
            _logger.LogInformation("Starting VM: {VmId}", vmId);

            var result = await ExecuteCommandAsync("start", vmId);

            if (result.ExitCode == 0)
            {
                return MultipassResult<bool>.Ok(
                    true,
                    $"VM {vmId} started successfully");
            }

            return MultipassResult<bool>.Fail(
                $"Failed to start VM: {vmId}",
                result.Error);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error starting VM: {VmId}", vmId);
            return MultipassResult<bool>.Fail(
                $"Error: {ex.Message}",
                ex.ToString());
        }
    }

    public async Task<MultipassResult<bool>> StopVmAsync(string vmId, bool force = false)
    {
        try
        {
            _logger.LogInformation("Stopping VM: {VmId}, Force: {Force}", vmId, force);

            var args = new List<string> { "stop", vmId };

            if (force)
                args.Add("--force");

            var result = await ExecuteCommandAsync(args.ToArray());

            if (result.ExitCode == 0)
            {
                return MultipassResult<bool>.Ok(
                    true,
                    $"VM {vmId} stopped successfully");
            }

            return MultipassResult<bool>.Fail(
                $"Failed to stop VM: {vmId}",
                result.Error);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error stopping VM: {VmId}", vmId);
            return MultipassResult<bool>.Fail(
                $"Error: {ex.Message}",
                ex.ToString());
        }
    }

    public async Task<MultipassResult<List<MultipassVmInfo>>> ListVmsAsync()
    {
        try
        {
            _logger.LogInformation("Listing VMs");

            // Use JSON format for easier parsing
            var result = await ExecuteCommandAsync("list", "--format", "json");

            if (result.ExitCode == 0 && !string.IsNullOrEmpty(result.Output))
            {
                var vmList = new List<MultipassVmInfo>();

                try
                {
                    var json = JsonDocument.Parse(result.Output);
                    var listArray = json.RootElement.GetProperty("list");

                    var vmIndex = 0;
                    foreach (var vm in listArray.EnumerateArray())
                    {
                        try
                        {
                            var vmInfo = new MultipassVmInfo
                            {
                                Name = ExtractStringProperty(vm, "name", vmIndex),
                                State = ExtractStringProperty(vm, "state", vmIndex),
                                Ipv4 = ExtractStringProperty(vm, "ipv4", vmIndex),
                                Image = ExtractStringProperty(vm, "release", vmIndex)
                            };

                            vmList.Add(vmInfo);
                        }
                        catch (Exception vmEx)
                        {
                            _logger.LogError(vmEx, "Failed to parse VM #{Index}: {VmJson}", vmIndex, vm.GetRawText());
                            throw;
                        }
                        vmIndex++;
                    }

                    return MultipassResult<List<MultipassVmInfo>>.Ok(
                        vmList,
                        $"Found {vmList.Count} VM(s)");
                }
                catch (JsonException ex)
                {
                    _logger.LogWarning(ex, "Failed to parse JSON output");
                    return MultipassResult<List<MultipassVmInfo>>.Ok(
                        new List<MultipassVmInfo>(),
                        "No VMs found or parse error");
                }
            }

            return MultipassResult<List<MultipassVmInfo>>.Ok(
                new List<MultipassVmInfo>(),
                "No VMs found");
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error listing VMs");
            return MultipassResult<List<MultipassVmInfo>>.Fail(
                $"Error: {ex.Message}",
                ex.ToString());
        }
    }

    public async Task<MultipassResult<MultipassVmInfo>> GetVmInfoAsync(string vmId)
    {
        try
        {
            _logger.LogInformation("Getting VM info: {VmId}", vmId);

            // Use JSON format for easier parsing
            var result = await ExecuteCommandAsync("info", vmId, "--format", "json");

            if (result.ExitCode == 0 && !string.IsNullOrEmpty(result.Output))
            {
                try
                {
                    var json = JsonDocument.Parse(result.Output);
                    var info = json.RootElement.GetProperty("info");
                    var vmData = info.GetProperty(vmId);

                    // Parse CPU count (returned as string by multipass)
                    int cpuCount = 0;
                    if (vmData.TryGetProperty("cpu_count", out var cpus))
                    {
                        if (cpus.ValueKind == JsonValueKind.String)
                            int.TryParse(cpus.GetString(), out cpuCount);
                        else if (cpus.ValueKind == JsonValueKind.Number)
                            cpuCount = cpus.GetInt32();
                    }

                    // Parse memory (returned as number)
                    string memoryStr = string.Empty;
                    if (vmData.TryGetProperty("memory", out var memory) &&
                        memory.TryGetProperty("total", out var memTotal))
                    {
                        memoryStr = FormatBytes(memTotal.GetInt64());
                    }

                    // Parse disk (returned as string in disks.sda1.total)
                    string diskStr = string.Empty;
                    if (vmData.TryGetProperty("disks", out var disks))
                    {
                        // Get first disk (usually sda1)
                        foreach (var diskProp in disks.EnumerateObject())
                        {
                            if (diskProp.Value.TryGetProperty("total", out var diskTotal))
                            {
                                if (diskTotal.ValueKind == JsonValueKind.String)
                                {
                                    if (long.TryParse(diskTotal.GetString(), out var diskBytes))
                                        diskStr = FormatBytes(diskBytes);
                                }
                                else if (diskTotal.ValueKind == JsonValueKind.Number)
                                {
                                    diskStr = FormatBytes(diskTotal.GetInt64());
                                }
                                break; // Use first disk only
                            }
                        }
                    }

                    var vmInfo = new MultipassVmInfo
                    {
                        Name = vmId,
                        State = vmData.GetProperty("state").GetString() ?? string.Empty,
                        Ipv4 = vmData.TryGetProperty("ipv4", out var ipv4)
                            ? (ipv4.ValueKind == JsonValueKind.Array && ipv4.GetArrayLength() > 0
                                ? ipv4[0].GetString()
                                : ipv4.GetString()) ?? string.Empty
                            : string.Empty,
                        Image = vmData.TryGetProperty("release", out var release)
                            ? release.GetString() ?? string.Empty
                            : string.Empty,
                        Cpus = cpuCount,
                        Memory = memoryStr,
                        Disk = diskStr
                    };

                    return MultipassResult<MultipassVmInfo>.Ok(
                        vmInfo,
                        "VM information retrieved successfully");
                }
                catch (JsonException ex)
                {
                    _logger.LogWarning(ex, "Failed to parse JSON output");
                    return MultipassResult<MultipassVmInfo>.Fail(
                        "Failed to parse VM information",
                        ex.ToString());
                }
            }

            return MultipassResult<MultipassVmInfo>.Fail(
                "Failed to get VM info",
                result.Error);
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "Error getting VM info: {VmId}", vmId);
            return MultipassResult<MultipassVmInfo>.Fail(
                $"Error: {ex.Message}",
                ex.ToString());
        }
    }

    /// <summary>
    /// Execute a multipass CLI command
    /// </summary>
    private async Task<(int ExitCode, string Output, string Error)> ExecuteCommandAsync(params string[] args)
    {
        var startInfo = new ProcessStartInfo
        {
            FileName = MultipassExecutable,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true
        };

        foreach (var arg in args)
        {
            startInfo.ArgumentList.Add(arg);
        }

        using var process = new Process { StartInfo = startInfo };

        var outputBuilder = new System.Text.StringBuilder();
        var errorBuilder = new System.Text.StringBuilder();

        process.OutputDataReceived += (sender, e) =>
        {
            if (e.Data != null)
                outputBuilder.AppendLine(e.Data);
        };

        process.ErrorDataReceived += (sender, e) =>
        {
            if (e.Data != null)
                errorBuilder.AppendLine(e.Data);
        };

        process.Start();
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();

        await process.WaitForExitAsync();

        var output = outputBuilder.ToString().Trim();
        var error = errorBuilder.ToString().Trim();

        _logger.LogDebug("Multipass command: {Command}, Exit Code: {ExitCode}",
            string.Join(" ", args), process.ExitCode);

        if (!string.IsNullOrEmpty(output))
            _logger.LogDebug("Output: {Output}", output);

        if (!string.IsNullOrEmpty(error))
            _logger.LogDebug("Error: {Error}", error);

        return (process.ExitCode, output, error);
    }

    /// <summary>
    /// Extract a string property from a JSON element, handling both string and array values.
    /// </summary>
    private string ExtractStringProperty(JsonElement element, string propertyName, int vmIndex)
    {
        try
        {
            if (!element.TryGetProperty(propertyName, out var property))
            {
                return string.Empty;
            }

            // Handle string value
            if (property.ValueKind == JsonValueKind.String)
            {
                return property.GetString() ?? string.Empty;
            }

            // Handle array value - take first element if available
            if (property.ValueKind == JsonValueKind.Array)
            {
                var arrayLength = property.GetArrayLength();

                if (arrayLength == 0)
                {
                    return string.Empty;
                }

                var firstElement = property[0];

                if (firstElement.ValueKind == JsonValueKind.String)
                {
                    return firstElement.GetString() ?? string.Empty;
                }

                _logger.LogWarning("VM #{Index}: Property '{Property}' array element is not a string (type: {Type})",
                    vmIndex, propertyName, firstElement.ValueKind);
                return string.Empty;
            }

            _logger.LogWarning("VM #{Index}: Property '{Property}' has unexpected type {Type}",
                vmIndex, propertyName, property.ValueKind);
            return string.Empty;
        }
        catch (Exception ex)
        {
            _logger.LogError(ex, "VM #{Index}: Error extracting property '{Property}'",
                vmIndex, propertyName);
            throw;
        }
    }

    /// <summary>
    /// Format bytes into human-readable format (B, K, M, G, T)
    /// </summary>
    private static string FormatBytes(long bytes)
    {
        string[] suffixes = ["B", "K", "M", "G", "T"];
        int suffixIndex = 0;
        double size = bytes;

        while (size >= 1024 && suffixIndex < suffixes.Length - 1)
        {
            size /= 1024;
            suffixIndex++;
        }

        return $"{size:0.#}{suffixes[suffixIndex]}";
    }
}
