"""Reuse the exact Phase 1 build overlay and compile only CI companions."""
import runpy
import shutil
from pathlib import Path

here = Path(__file__).resolve().parent
scope = runpy.run_path(str(here.parent / "android_bypass/stage.py"))
client = scope["client"]
test = scope["spec"] / "CompatibilityTest.kt"
source = (here / "CompatibilityTest.kt").read_text()
if scope["version"] in ("1.0.4","1.0.5-rc.1","1.0.5","1.0.6","1.0.7","1.0.7-rc.1","1.0.7-rc.2"):
    source = source.replace("// TEST SIGNAL", """
        Repository.instrumentedUnderlay=value?.let { Underlay.valueOf(it) }
        Repository.instrumentedHealthFailure=if(failed) 2 else 0
    """)
if scope["version"] in ("phase3","1.0.4","1.0.5-rc.1","1.0.5","1.0.6","1.0.7","1.0.7-rc.1","1.0.7-rc.2"):
    source = source.replace("// INSPECTOR", """
        val routes=Repository.routes.value
        row.put("underlay",routes.link).put("privateLink",routes.privateLink)
            .put("bound",routes.lastBinding).put("routes",org.json.JSONArray(routes.rows.map { it.mode+" "+it.dns }))
""")
if scope["version"] in ("1.0.7","1.0.7-rc.1","1.0.7-rc.2"):
    source = source.replace("// RADIO PROOF", """
        row.put("wifiState",routes.wifi).put("mobileState",routes.mobile).put("linkDns",routes.linkDns)
        row.put("safeRadio",Repository.logs.value.lastOrNull { it.code=="network.radios" }?.safe()?.detail.orEmpty())
        row.put("wifiReady",Repository.logs.value.any {
            it.code=="network.selection" && "reason=wifi_ready" in it.safe().detail
        })
    """)
if scope["version"] == "1.0.7-rc.2":
    assert source.count("// REJECTED WIFI") == 1
    source = source.replace("// REJECTED WIFI",(here / "RejectedWifi.kt.inc").read_text())
test.write_text(source)
probe = client / "probe/src/main/java/dev/personalvpn/probe"
shutil.copy2(here / "CompatProbe.kt", probe / "CompatProbe.kt")
for name in ["probe", "probeSolo"]:
    path = client / name / "src/main/AndroidManifest.xml"
    content = path.read_text()
    assert content.count("</application>") == 1
    path.write_text(content.replace("</application>",
        '<activity android:name="dev.personalvpn.probe.CompatProbe" android:exported="true"/>'
        '<activity android:name="dev.personalvpn.probe.MiniActivity" android:process=":mini" android:exported="true"/></application>'))
script = client / "debug.sh"
unit = " :app:testDebugUnitTest" if scope["version"] in ("phase3","1.0.4","1.0.5-rc.1","1.0.5","1.0.6","1.0.7","1.0.7-rc.1","1.0.7-rc.2") else ""
script.write_text(script.read_text().rstrip() + " :probeAlias:assembleDebug" + unit + "\n")
