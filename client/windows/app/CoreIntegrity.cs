using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;

namespace PersonalVpn;
public static class CoreIntegrity
{
    public static string Verify(string name)
    {
        bool x86 = !Environment.Is64BitProcess;
        string expected = name switch
        {
            "sing-box.exe" => typeof(CoreIntegrity).Assembly.GetCustomAttributes<AssemblyMetadataAttribute>().Single(x => x.Key == "SingBoxHash").Value ?? "",
            "wintun.dll" => x86 ? "D694FA46AB4CFEBCB2632D094C7AA97278EEF2F8052438621766D863AE98A931" : "E5DA8447DC2C320EDC0FC52FA01885C103DE8C118481F683643CACC3220DAFCE",
            _ => throw new InvalidOperationException("Unknown native component.")
        };
        string path = Path.Combine(AppContext.BaseDirectory, "cores", name);
        using var file = File.OpenRead(path);
        if (Convert.ToHexString(SHA256.HashData(file)) != expected) throw new InvalidOperationException("Native component checksum mismatch; reinstall the verified package.");
        return path;
    }
}
