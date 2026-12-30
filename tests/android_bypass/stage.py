"""Prepare only a disposable CI build tree. Do not change either git checkout."""
from pathlib import Path
import os
import shutil
import subprocess
import sys

base = Path(__file__).resolve().parent
work = Path(os.environ["RUNNER_TEMP"]) / "paired"
revision, version = sys.argv[1:]
assert os.getenv("GITHUB_ACTIONS") == "true" and not work.exists()
work.mkdir()
with subprocess.Popen(["git", "archive", revision, "client/android", "client/VERSION"], stdout=subprocess.PIPE) as archive:
    subprocess.run(["tar", "-xf", "-", "-C", work], stdin=archive.stdout, check=True)
    assert archive.wait() == 0
assert (work / "client/VERSION").read_text().strip() == ("1.0.3" if version=="phase3" else version)
client = work / "client/android"
src = client / "app/src/main/java/dev/personalvpn/client"
spec = client / "app/src/androidTest/java/dev/personalvpn/client"
shutil.copy2(base / "BypassTest.kt", spec)
shutil.copy2(base / "ProbeActivity.kt", client / "probe/src/main/java/dev/personalvpn/probe")
if version == "0.9.8":
    shutil.copytree(base.parents[1] / "client/android/probeSolo", client / "probeSolo")
    with (client / "settings.gradle.kts").open("a") as settings:
        settings.write('\ninclude(":probeSolo")\n')
manifest = client / "probe/src/main/AndroidManifest.xml"
manifest.write_text(manifest.read_text().replace("<application ", '<uses-permission android:name="android.permission.ACCESS_NETWORK_STATE"/><application '))

# The repository's normal fixtureDns=true strips all link resolvers. Call
# the stock production compiler instead, then substitute ONLY the HTTPS
# resolver endpoint and its ephemeral certificate. No rule/detour changes.
service = src / "TunnelService.kt"
original = service.read_text()
legacy = version == "0.9.8"
assert original.count("EngineConfig.compile(") == (1 if legacy or version in ("phase3","1.0.4","1.0.5-rc.1","1.0.5","1.0.6","1.0.7","1.0.7-rc.1","1.0.7-rc.2") else 3)
service.write_text(original.replace("EngineConfig.compile(", "LabDns.compile("))
extra = "" if legacy else ", linkDns, localPrefixes"
(src / "LabDns.kt").write_text('''package dev.personalvpn.client
import org.json.JSONObject
import org.json.JSONArray

internal object LabDns {
    fun compile(c:Config, ip:String, fixture:Boolean, linkDns:List<String> = emptyList(),
                localPrefixes:List<String> = emptyList()):String {
        check(BuildConfig.DEBUG && fixture && ip=="10.0.2.2")
        val original = EngineConfig.compile(c, ip, false''' + extra + ''')
        val doc = JSONObject(original)
        val upstream = doc.getJSONObject("dns").getJSONArray("servers").getJSONObject(0)
        check(upstream.getString("type")=="https" && upstream.getString("tag")=="remote")
        check(upstream.getString("server")=="1.1.1.1" && upstream.getString("detour")=="tunnel")
        upstream.put("server","198.18.0.1").put("server_port",18445)
        upstream.getJSONObject("tls").put("server_name","fixture.local")
            .put("certificate",JSONArray().put(checkNotNull(Repository.instrumentedCertificate)))
        return doc.toString()
    }
}
''')
shutil.copytree("client/android/app/libs", client / "app/libs", dirs_exist_ok=True)
for name in ["Model.kt", "AppOwnership.kt"] + ([] if legacy else ["SplitDns.kt", "AutomaticBypass.kt"]):
    origin = subprocess.check_output(["git", "show", f"{revision}:client/android/app/src/main/java/dev/personalvpn/client/{name}"])
    assert origin == (src / name).read_bytes()
assert service.read_text().replace("LabDns.compile(", "EngineConfig.compile(") == original
# Use the reference script's pinned Gradle and SDK. No release task, no keys.
script = (client / "build-app.sh").read_text()
start = script.index("cp app/libs/LICENSE-sing-box.txt")
prefix = script[:script.index("\n", start)]
(client / "debug.sh").write_text(prefix + '''
"$RUNNER_TEMP/gradle-8.11.1/bin/gradle" --no-daemon :app:assembleDebug :app:assembleDebugAndroidTest :probe:assembleDebug :probeSolo:assembleDebug
''')
print("Build identity verified", revision, version)
