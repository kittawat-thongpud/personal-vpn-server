package dev.personalvpn.client

import android.app.*
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.net.VpnService
import android.os.Build
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService
import android.widget.RemoteViews
import androidx.core.app.NotificationManagerCompat
import java.util.Locale

fun bytes(value: Long): String = when { value < 1024 -> "$value B"; value < 1024 * 1024 -> String.format(Locale.US, "%.1f KiB", value / 1024.0); value < 1024L * 1024 * 1024 -> String.format(Locale.US, "%.1f MiB", value / (1024.0 * 1024)); else -> String.format(Locale.US, "%.2f GiB", value / (1024.0 * 1024 * 1024)) }
object Surfaces {
    const val CONTROL_TOKEN = "dev.personalvpn.PRIVATE_CONTROL"
    private const val CHANNEL = "vpn-connection"
    fun channels(context: Context) { context.getSystemService(NotificationManager::class.java).createNotificationChannel(NotificationChannel(CHANNEL, "VPN connection", NotificationManager.IMPORTANCE_LOW).apply { description = "Connection status and current tunnel speed"; setSound(null, null); enableVibration(false); setShowBadge(false) }) }
    fun activity(context: Context, action: String = "", request: Int = 0): PendingIntent = PendingIntent.getActivity(context, request, Intent(context, MainActivity::class.java).setAction(action).putExtra(CONTROL_TOKEN, Repository.controlToken).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    private fun command(context: Context, action: String, request: Int) = PendingIntent.getService(context, request, Intent(context, TunnelService::class.java).setAction(action), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    fun notification(context: Context): Notification {
        val state = Repository.state.value
        val config = Repository.config.value
        val profile=state.profile(config)
        val protocol=state.appliedProtocol(config)
        val info=state.rateCaption(android.os.SystemClock.elapsedRealtime())
        val detail="$profile · $protocol\n"+(if(state.live) state.cause+"\n" else "")+info
        val result=Notification.Builder(context,CHANNEL).setSmallIcon(R.drawable.ic_notification)
            .setColor(Color.parseColor(signalHex(state.key,false)))
            .setContentTitle("Peregrine · "+state.status).setContentText(info)
            .setStyle(Notification.BigTextStyle().bigText(detail)).setContentIntent(activity(context))
            .setOnlyAlertOnce(true).setOngoing(true).setCategory(Notification.CATEGORY_SERVICE)
            .setVisibility(Notification.VISIBILITY_PRIVATE).setShowWhen(false)
        if(state.canRetry || state.live) result.addAction(Notification.Action.Builder(null,
            if(state.live) "Reconnect" else "Retry now",command(context,TunnelService.RECONNECT,1)).build())
        if(state.status!="Disconnecting") {
            val cancel=connectionAction(state)==ConnectionAction.Cancel
            result.addAction(Notification.Action.Builder(null, if(cancel) "Cancel" else "Disconnect",
                command(context,if(cancel) TunnelService.CANCEL else TunnelService.DISCONNECT,2)).build())
        }
        return result.build()
    }
    private val cadence=NotificationCadence()
    @Synchronized fun rate(context: Context) {
        if(!cadence.accept(Repository.state.value,android.os.SystemClock.elapsedRealtime())) return
        try { context.getSystemService(NotificationManager::class.java).notify(1,notification(context)) }
        catch (_: SecurityException) { /* Permission guidance is in the app. */ }
    }
    fun refresh(context: Context) {
        rate(context)
        val manager = AppWidgetManager.getInstance(context)
        VpnWidget.update(context, manager, manager.getAppWidgetIds(ComponentName(context, VpnWidget::class.java)))
        TileService.requestListeningState(context, ComponentName(context, VpnTile::class.java))
    }
}
class VpnWidget : AppWidgetProvider() {
    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) = update(context, manager, ids)
    companion object {
        fun update(context: Context, manager: AppWidgetManager, ids: IntArray) {
            val state = Repository.state.value
            val profile = state.profile(Repository.config.value)
            val views = RemoteViews(context.packageName, R.layout.vpn_widget)
            views.setTextViewText(R.id.widget_status, "${state.status} · $profile")
            views.setTextViewText(R.id.widget_connect, connectionAction(state).label)
            // Activity PendingIntent preserves Android's VPN-consent flow and
            // the background activity rules on Android 14.
            views.setBoolean(R.id.widget_connect,"setEnabled",state.status!="Disconnecting")
            views.setOnClickPendingIntent(R.id.widget_connect, Surfaces.activity(context, surfaceCommand(state), 3))
            views.setOnClickPendingIntent(R.id.widget_title, Surfaces.activity(context))
            manager.updateAppWidget(ids, views)
        }
    }
}
class VpnTile : TileService() {
    override fun onStartListening() {
        val state = Repository.state.value
        qsTile?.apply { this.state = if (state.tileActive) Tile.STATE_ACTIVE else Tile.STATE_INACTIVE; subtitle = state.status+" · "+state.cause; label = "Personal VPN"; updateTile() }
    }
    override fun onClick() {
        super.onClick()
        if(Repository.state.value.status=="Disconnecting") return
        val action = surfaceCommand(Repository.state.value)
        if (VpnService.prepare(this) == null) { TunnelService.command(this, action); onStartListening() }
        else if (Build.VERSION.SDK_INT >= 34) startActivityAndCollapse(Surfaces.activity(this, action, 4))
        else launchBeforeAndroid14(action)
    }
    // PendingIntent overload was added in API 34. This compatibility path is
    // reachable only on API 29–33, where the Intent overload is still supported.
    @android.annotation.SuppressLint("StartActivityAndCollapseDeprecated")
    @Suppress("DEPRECATION")
    private fun launchBeforeAndroid14(action: String) { startActivityAndCollapse(Intent(this, MainActivity::class.java).setAction(action).putExtra(Surfaces.CONTROL_TOKEN, Repository.controlToken).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
}
