using Grpc.Core;
using vmEngine;
using vmEngine.Providers;

namespace vmEngine.Services;

/// <summary>
/// gRPC service for VM management.
/// Delegates all operations to an IMultipassProvider implementation.
/// </summary>
public class VmManagerService : VmManager.VmManagerBase
{
    private readonly ILogger<VmManagerService> _logger;
    private readonly IMultipassProvider _multipassProvider;

    public VmManagerService(
        ILogger<VmManagerService> logger,
        IMultipassProvider multipassProvider)
    {
        _logger = logger;
        _multipassProvider = multipassProvider;
    }

    public override async Task<ProvisionVmResponse> ProvisionVm(
        ProvisionVmRequest request,
        ServerCallContext context)
    {
        _logger.LogInformation("Provisioning VM: {Name}", request.Name);

        var result = await _multipassProvider.LaunchVmAsync(
            name: string.IsNullOrEmpty(request.Name) ? null : request.Name,
            cpus: request.Cpus > 0 ? request.Cpus : null,
            memory: string.IsNullOrEmpty(request.Memory) ? null : request.Memory,
            disk: string.IsNullOrEmpty(request.Disk) ? null : request.Disk,
            image: string.IsNullOrEmpty(request.Image) ? null : request.Image);

        return new ProvisionVmResponse
        {
            Success = result.Success,
            VmId = result.Data ?? string.Empty,
            Message = result.Message
        };
    }

    public override async Task<DeleteVmResponse> DeleteVm(
        DeleteVmRequest request,
        ServerCallContext context)
    {
        _logger.LogInformation("Deleting VM: {VmId}", request.VmId);

        var result = await _multipassProvider.DeleteVmAsync(
            request.VmId,
            request.Purge);

        return new DeleteVmResponse
        {
            Success = result.Success,
            Message = result.Message
        };
    }

    public override async Task<StartVmResponse> StartVm(
        StartVmRequest request,
        ServerCallContext context)
    {
        _logger.LogInformation("Starting VM: {VmId}", request.VmId);

        var result = await _multipassProvider.StartVmAsync(request.VmId);

        return new StartVmResponse
        {
            Success = result.Success,
            Message = result.Message
        };
    }

    public override async Task<StopVmResponse> StopVm(
        StopVmRequest request,
        ServerCallContext context)
    {
        _logger.LogInformation("Stopping VM: {VmId}", request.VmId);

        var result = await _multipassProvider.StopVmAsync(
            request.VmId,
            request.Force);

        return new StopVmResponse
        {
            Success = result.Success,
            Message = result.Message
        };
    }

    public override async Task<ListVmsResponse> ListVms(
        ListVmsRequest request,
        ServerCallContext context)
    {
        _logger.LogInformation("Listing VMs");

        var result = await _multipassProvider.ListVmsAsync();

        var response = new ListVmsResponse();

        if (result.Success && result.Data != null)
        {
            foreach (var vm in result.Data)
            {
                response.Vms.Add(new VmInfo
                {
                    Name = vm.Name,
                    State = vm.State,
                    Ipv4 = vm.Ipv4,
                    Image = vm.Image,
                    Cpus = vm.Cpus,
                    Memory = vm.Memory,
                    Disk = vm.Disk
                });
            }
        }

        return response;
    }

    public override async Task<GetVmInfoResponse> GetVmInfo(
        GetVmInfoRequest request,
        ServerCallContext context)
    {
        _logger.LogInformation("Getting VM info: {VmId}", request.VmId);

        var result = await _multipassProvider.GetVmInfoAsync(request.VmId);

        if (result.Success && result.Data != null)
        {
            return new GetVmInfoResponse
            {
                Success = true,
                VmInfo = new VmInfo
                {
                    Name = result.Data.Name,
                    State = result.Data.State,
                    Ipv4 = result.Data.Ipv4,
                    Image = result.Data.Image,
                    Cpus = result.Data.Cpus,
                    Memory = result.Data.Memory,
                    Disk = result.Data.Disk
                },
                Message = result.Message
            };
        }

        return new GetVmInfoResponse
        {
            Success = false,
            Message = result.Message
        };
    }
}
