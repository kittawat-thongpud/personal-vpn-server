using System;
using System.IO;
using System.Security.Principal;
using System.Text.Json;
using Microsoft.Win32;

namespace PersonalVpn;

// The service owns a per-boot recovery record. It is encrypted with the
// LocalSystem user's DPAPI key, never with machine-wide DPAPI protection.
// Volatile is essential: no policy from an earlier boot may arm the network.
internal sealed record RuntimeSession(string Owner, Guid Id, Settings Configuration, long Generation, bool Paused)
{
    internal const string Path = @"SYSTEM\CurrentControlSet\Services\PersonalVpnService\Parameters\PeregrineRuntime";
    private const string Value = "Active";
    internal static bool Present
    {
        get
        {
            using var key = Registry.LocalMachine.OpenSubKey(Path);
            return key?.GetValue(Value) != null;
        }
    }

    internal static RuntimeSession? Read(SecurityIdentifier owner)
    {
        using var key = Registry.LocalMachine.OpenSubKey(Path);
        var value=key?.GetValue(Value);
        if (value==null) return null;
        if (value is not byte[] cipher) throw new InvalidDataException("Invalid recovery value");
        byte[] data = Store.Protect(cipher,false);
        try
        {
            var record=JsonSerializer.Deserialize<RuntimeSession>(data);
            if (record==null || record.Owner!=owner.Value || record.Id==Guid.Empty ||
                record.Configuration?.CaptureMode!="TUN" || record.Generation<0)
                throw new InvalidDataException("Invalid recovery identity");
            new SessionRequest("connect",record.Id,record.Configuration).Validate();
            return record;
        }
        finally { Array.Clear(data); }
    }

    internal void Save()
    {
        using var identity = WindowsIdentity.GetCurrent();
        if (!identity.IsSystem || Configuration.CaptureMode!="TUN") throw new UnauthorizedAccessException();
        using var key=Registry.LocalMachine.CreateSubKey(Path,true,RegistryOptions.Volatile);
        byte[] cipher = Store.Protect(JsonSerializer.SerializeToUtf8Bytes(this),true);
        try { key.SetValue(Value,cipher,RegistryValueKind.Binary); }
        finally { Array.Clear(cipher); }
    }
    internal static void Forget()
    {
        using var key=Registry.LocalMachine.OpenSubKey(Path,true);
        key?.DeleteValue(Value,false);
    }
}
