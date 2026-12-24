using PersonalVpn;
using System.Text.Json.Nodes;

static IEnumerable<JsonObject> Cases(string suite) =>
    JsonNode.Parse(File.ReadAllText($"spec/golden/{suite}_cases.json"))!.AsArray().Select(o => o!.AsObject());
static RouteAction ActionOf(JsonNode? n) => Enum.Parse<RouteAction>((string)n!);
foreach (var row in Cases("routing"))
{
    var apps = row["apps"]!.AsArray().Select(ActionOf).ToArray();
    var sites = row["sites"]!.AsArray().Select(s => new SiteIR((string)s![0]!, (string)s[1]!, ActionOf(s[2]))).ToArray();
    RouteAction? Optional(string key) => row[key] == null ? null : ActionOf(row[key]);
    bool Flag(string key) => (bool?)row[key] ?? false;
    foreach (bool reverse in new[] { false, true })
    {
        if (reverse) { Array.Reverse(apps); Array.Reverse(sites); }
        var ir = new PolicyIR(apps, sites, Optional("appDefault"), Optional("siteDefault"), Flag("serverV6"), Flag("shield"));
        var d = ir.Decide((string)row["target"]!, Flag("verifiedControl"), Flag("android"), Flag("uniqueOwner"));
        var actual = new JsonArray(d.Action.ToString(), d.Reason, d.Winner, d.Dns, d.Mode?.ToString());
        if (!JsonNode.DeepEquals(row["expect"], actual)) throw new Exception($"{row["id"]} {actual}");
    }
    Console.WriteLine($"PASS {row["id"]}");
}
foreach (var row in Cases("import"))
{
    var doc = row["doc"]!.AsObject();
    bool reality = doc.ContainsKey("outbounds");
    JsonObject? result = null;
    try { result = ProfileReader.Read(doc, reality); }
    catch (InvalidDataException) when (!(bool)row["accept"]!) { }
    if ((result != null) != (bool)row["accept"]!) throw new Exception($"Import: {row["id"]}");
    if (result != null && !reality && !JsonNode.DeepEquals(doc["tls"], result["tls"])) throw new Exception("TLS changed");
    if (result != null && reality && (string?)result["outbounds"]![0]!["streamSettings"]!["realitySettings"]!["password"] != new string('A',43)) throw new Exception("Lost key");
    Console.WriteLine($"PASS {row["id"]}");
}
