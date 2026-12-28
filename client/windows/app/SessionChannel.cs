using System;
using System.Buffers.Binary;
using System.IO;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Win32.SafeHandles;

namespace PersonalVpn;

internal sealed class ReconfigurationRequiredException : InvalidOperationException
{
    internal ReconfigurationRequiredException() : base("The active session must be disconnected before applying these changes.") { }
}

internal record SessionRequest(string Operation, Guid Session, Settings? Configuration = null)
{
    public void Validate()
    {
#if PEREGRINE_LAB
        if(Session!=Guid.Empty && Configuration==null && Operation is "lab-link" or "lab-wan" or "lab-portal" or "lab-up") return;
#endif
        if (Operation is not ("connect" or "cancel" or "retry" or "disconnect" or "status" or "diagnose") ||
            (Session == Guid.Empty && Operation != "status") ||
            (Configuration != null) != (Operation == "connect"))
            throw new InvalidDataException("Invalid service request");
        if (Configuration is not { } settings) return;
        if (settings.Profiles.Count != 1 || settings.ChainReality)
            throw new InvalidDataException("Expected one self-contained server profile");
        settings.Validate();
    }
}
internal record SessionReply(Guid Session, string State, string Reason, string ExitIp,
    long Sent, long Received, int Locks, long Generation, string? Bypass = null, int CorePid = 0, string Mode = "", int ExcludedPrefixes = 0,
    string? HealthTrace=null,int Retries=0,long? Due=null,long NetworkEventMs=0, string? Diagnosis=null, int LeasedRows=0,
    [property: JsonIgnore(Condition=JsonIgnoreCondition.WhenWritingDefault)] bool RequiresDisconnect=false,
    string? RecoveryTrigger=null, string? PhysicalSignal=null, string? Transport=null);
internal static class SessionChannel
{
    private const string Name = "PersonalVpnService.Peregrine.1";
    private static readonly SecurityIdentifier SystemSid = new(WellKnownSidType.LocalSystemSid, null);
    private const PipeAccessRights Access = PipeAccessRights.ReadWrite | PipeAccessRights.Synchronize;
    private static readonly JsonSerializerOptions Strict = new() {
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow, MaxDepth = 24,
        AllowDuplicateProperties = false, RespectNullableAnnotations = true
    };

    internal static PipeSecurity Acl(SecurityIdentifier owner)
    {
        var security = new PipeSecurity();
        security.SetAccessRuleProtection(true, false);
        security.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(WellKnownSidType.NetworkSid, null),
            PipeAccessRights.FullControl, AccessControlType.Deny));
        security.AddAccessRule(new PipeAccessRule(SystemSid, PipeAccessRights.FullControl, AccessControlType.Allow));
        security.AddAccessRule(new PipeAccessRule(owner, Access, AccessControlType.Allow));
        return security;
    }

    internal static NamedPipeServerStream Open(SecurityIdentifier owner) =>
        NamedPipeServerStreamAcl.Create(Name, PipeDirection.InOut, 8, PipeTransmissionMode.Byte,
            PipeOptions.Asynchronous, 4096, 4096, Acl(owner));

    internal static async Task<T> Read<T>(Stream pipe, CancellationToken token)
    {
        byte[] header = new byte[sizeof(int)];
        await pipe.ReadExactlyAsync(header, token);
        int length = BinaryPrimitives.ReadInt32LittleEndian(header);
        if (length is <= 0 or > PeregrineSpec.PIPE_MAX_BYTES) throw new InvalidDataException();
        var buffer = new byte[length];
        try
        {
            await pipe.ReadExactlyAsync(buffer, token);
            return JsonSerializer.Deserialize<T>(buffer, Strict) ?? throw new InvalidDataException();
        }
        finally { Array.Clear(buffer); }
    }
    internal static async Task Write<T>(Stream pipe, T data, CancellationToken token)
    {
        var buffer = JsonSerializer.SerializeToUtf8Bytes(data, Strict);
        try
        {
            if (buffer.Length > PeregrineSpec.PIPE_MAX_BYTES) throw new InvalidDataException();
            byte[] header = new byte[sizeof(int)];
            BinaryPrimitives.WriteInt32LittleEndian(header, buffer.Length);
            await pipe.WriteAsync(header, token);
            await pipe.WriteAsync(buffer, token);
            await pipe.FlushAsync(token);
        }
        finally { Array.Clear(buffer); }
    }
    internal static async Task<SessionReply> Call(SessionRequest request, CancellationToken token)
    {
        using var limit = CancellationTokenSource.CreateLinkedTokenSource(token);
        limit.CancelAfter(PeregrineSpec.PIPE_TIMEOUT_MS);
        using var pipe = new NamedPipeClientStream(".", Name, Access, PipeOptions.Asynchronous,
            TokenImpersonationLevel.Identification, HandleInheritability.None);
        await pipe.ConnectAsync(limit.Token);
        if (!GetNamedPipeServerProcessId(pipe.SafePipeHandle, out uint pid) || pid == 0 || pid != AdapterService.ProcessId)
            throw new UnauthorizedAccessException("Unexpected service identity");
        await Write(pipe, request, limit.Token);
        return await Read<SessionReply>(pipe, limit.Token);
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool GetNamedPipeServerProcessId(SafePipeHandle pipe, out uint pid);
}
