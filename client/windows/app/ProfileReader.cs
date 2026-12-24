using System;
using System.IO;
using System.Linq;
using System.Net;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace PersonalVpn;

internal static class ProfileReader
{
    public static IPAddress Literal(string host)
    {
        if (!Regex.IsMatch(host, @"\A[0-9a-fA-F:.]+\z") || !IPAddress.TryParse(host, out var ip) ||
            (!host.Contains(':') && ip.ToString() != host) || ip.IsIPv4MappedToIPv6 || ip.IsIPv6Multicast ||
            (ip.GetAddressBytes()[0] >> 4 == 14 && !host.Contains(':')) ||
            ip.Equals(IPAddress.Any) || ip.Equals(IPAddress.IPv6Any))
            throw new InvalidDataException("ActionRequired · ServerIpRequired. Enter a server IP and keep the TLS name.");
        return ip;
    }

    public static JsonObject Read(JsonObject doc, bool reality)
    {
        if ((doc.ContainsKey("schema_version") || doc.ContainsKey("server_codename")) &&
            (doc["schema_version"]?.ToJsonString() != PeregrineSpec.SCHEMA_VERSION.ToString() ||
             (string?)doc["server_codename"] != PeregrineSpec.CODENAME)) throw new InvalidDataException("Unsupported profile schema.");
        if (reality)
        {
            var outbound = doc["outbounds"]!.AsArray().First(o => (string?)o?["protocol"] == "vless")!.DeepClone();
            var stream = outbound["streamSettings"]!;
            var tls = stream["realitySettings"]!;
            var peers = outbound["settings"]!["vnext"]!.AsArray();
            var peer = peers.Single()!;
            Literal(peer["address"]!.GetValue<string>());
            var key = (string?)tls["publicKey"] ?? (string?)tls["password"] ?? "";
            if ((string?)stream["security"] != "reality" || (string?)stream["network"] is not ("tcp" or "raw") ||
                peer["port"]!.GetValue<int>() is < 1 or > 65535 ||
                string.IsNullOrWhiteSpace((string?)tls["serverName"]) ||
                !Regex.IsMatch(key, @"\A[A-Za-z0-9_-]{43}=?\z") ||
                !Regex.IsMatch((string?)tls["shortId"] ?? "", @"\A(?:[A-Fa-f0-9]{2}){0,8}\z"))
                throw new InvalidDataException("Invalid REALITY profile.");
            var id = Guid.ParseExact((string)peer["users"]!.AsArray().Single()!["id"]!, "D");
            var server = new { address=(string)peer["address"]!, port=(int)peer["port"]!,
                users=new[] { new { id, encryption="none", flow="xtls-rprx-vision" } } };
            var options = new { serverName=(string)tls["serverName"]!, password=key,
                shortId=(string?)tls["shortId"] ?? "", fingerprint="chrome" };
            return System.Text.Json.JsonSerializer.SerializeToNode(new { outbounds = new[] {
                new { protocol="vless", settings=new { vnext=new[] { server } },
                streamSettings=new { network="raw", security="reality", realitySettings=options } }
            } })!.AsObject();
        }
        string authority = (string)doc["server"]!;
        var m = Regex.Match(authority, @"\A(?:\[([0-9a-fA-F:]+)\]|([0-9.]+))(?::([0-9]+))?\z");
        var ip = Literal(m.Groups[1].Value + m.Groups[2].Value);
        int port = m.Groups[3].Success ? int.Parse(m.Groups[3].Value) : PeregrineSpec.SERVER_PORT;
        var source = doc["tls"]!.AsObject();
        string pin = (string?)source["pinSHA256"] ?? "";
        bool insecure = (bool?)source["insecure"] ?? false;
        string sni = (string?)source["sni"] ?? ip.ToString();
        if (port is < 1 or > 65535 || string.IsNullOrWhiteSpace(sni) || string.IsNullOrWhiteSpace((string?)doc["auth"]) ||
            (pin.Length > 0 && !Regex.IsMatch(pin, @"\A(?:[a-fA-F0-9]{64}|(?:[a-fA-F0-9]{2}:){31}[a-fA-F0-9]{2})\z")) ||
            (insecure && pin.Length == 0)) throw new InvalidDataException("Check TLS name, certificate pin and credentials.");
        var safe = new JsonObject { ["server"] = new IPEndPoint(ip, port).ToString(), ["auth"] = (string)doc["auth"]!,
            ["tls"] = new JsonObject { ["insecure"] = insecure, ["sni"] = sni } };
        if (pin.Length > 0) safe["tls"]!["pinSHA256"] = pin;
        if (doc["obfs"] != null) safe["obfs"] = doc["obfs"]!.DeepClone();
        return safe;
    }
}
