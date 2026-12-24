package dev.personalvpn.client

// Session-local names only. No destinations, usage access permission or disk history.
internal object RecentTunnelApps {
    private val seen=LinkedHashMap<String,Long>(64,0.75f,true)
    @Synchronized fun observe(names: List<String>, now:Long=android.os.SystemClock.elapsedRealtime()) {
        for(name in names) {
            seen[name]=now
            if(seen.size>256) seen.remove(seen.keys.first())
        }
    }
    @Synchronized fun snapshot(now:Long=android.os.SystemClock.elapsedRealtime()): Set<String> =
        seen.filterValues { now-it in 0L..900_000L }.keys.toSet()
    @Synchronized fun clear() = seen.clear()
}
