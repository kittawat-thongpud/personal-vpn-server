@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)
package dev.personalvpn.client

import android.graphics.Paint
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlin.math.max

@Composable internal fun BoxScope.PeregrineBackground() {
    val mark=remember {
        androidx.core.graphics.PathParser.createPathFromPathData(PeregrineSpec.UI_EMBLEM_WATERMARK)!!
            .asComposePath().apply { fillType=PathFillType.EvenOdd }
    }
    val tint=MaterialTheme.colorScheme.secondary.copy(alpha=.10f)
    Canvas(Modifier.matchParentSize()) {
        val edge=minOf(240.dp.toPx(),size.width*.25f,size.height*.32f)
        withTransform({
            translate(size.width*.018f,(size.height-edge)/2f)
            scale(edge/100f,edge/100f,Offset.Zero)
        }) { drawPath(mark,tint) }
    }
}

private fun ink(hex:String) = Color(hex.drop(1).toLong(16) or 0xff000000L)
internal fun signalHex(state:String,light:Boolean):String = with(PeregrineSpec) {
    when(state) {
        in UI_SIGNALS_PROTECTED.split(' ') -> if(light) UI_ALABASTER_BREAST_PROTECTED else UI_NIGHT_PLUMAGE_PROTECTED
        in UI_SIGNALS_ACTIVE.split(' ') -> if(light) UI_ALABASTER_BREAST_ACTIVE else UI_NIGHT_PLUMAGE_ACTIVE
        in UI_SIGNALS_ATTENTION.split(' ') -> if(light) UI_ALABASTER_BREAST_ATTENTION else UI_NIGHT_PLUMAGE_ATTENTION
        in UI_SIGNALS_DANGER.split(' ') -> if(light) UI_ALABASTER_BREAST_DANGER else UI_NIGHT_PLUMAGE_DANGER
        else -> if(light) UI_ALABASTER_BREAST_IDLE else UI_NIGHT_PLUMAGE_IDLE
    }
}
internal fun scheme(light:Boolean):ColorScheme=with(PeregrineSpec) {
    val canvas=ink(if(light) UI_ALABASTER_BREAST_CANVAS else UI_NIGHT_PLUMAGE_CANVAS)
    val card=ink(if(light) UI_ALABASTER_BREAST_CARD else UI_NIGHT_PLUMAGE_CARD)
    val text=ink(if(light) UI_ALABASTER_BREAST_PRIMARY else UI_NIGHT_PLUMAGE_PRIMARY)
    val stroke=ink(if(light) UI_ALABASTER_BREAST_HAIRLINE else UI_NIGHT_PLUMAGE_HAIRLINE)
    val muted=ink(if(light) UI_ALABASTER_BREAST_SECONDARY else UI_NIGHT_PLUMAGE_SECONDARY)
    val selected=ink(if(light) UI_ALABASTER_BREAST_SELECTED else UI_NIGHT_PLUMAGE_SELECTED)
    fun accent(state:String)=if(light) lerp(ink(signalHex(state,true)),text,.48f) else ink(signalHex(state,false))
    (if(light) lightColorScheme() else darkColorScheme()).copy(
        background=canvas, onBackground=text, surface=card, onSurface=text, primary=accent("Connected"), onPrimary=canvas,
        secondary=if(light) accent("Connecting") else ink(UI_NIGHT_PLUMAGE_IDLE),onSecondary=canvas,error=accent("Error"),onError=canvas,
        secondaryContainer=selected,onSecondaryContainer=text,primaryContainer=selected,onPrimaryContainer=text,
        surfaceContainer=card,surfaceContainerHigh=card,surfaceContainerHighest=card,surfaceContainerLow=card,
        surfaceContainerLowest=canvas,surfaceVariant=selected,onSurfaceVariant=muted,outline=muted,outlineVariant=stroke)
}
internal val VpnScheme=scheme(false)
internal val DayScheme=scheme(true)
private val DefaultTypography = Typography()
internal val VpnTypography = DefaultTypography.copy(
    titleLarge = DefaultTypography.bodyLarge.copy(fontSize = 23.sp, fontWeight = FontWeight.SemiBold),
    headlineSmall = DefaultTypography.bodyLarge.copy(fontSize = 23.sp),
    labelMedium = DefaultTypography.bodyLarge.copy(fontSize = 11.sp),
    // The original Connect caption used the Material button weight and leading.
    titleMedium = DefaultTypography.labelLarge.copy(fontSize = 19.sp, fontWeight = FontWeight.SemiBold),
)

@Composable internal fun BoxScope.ThinScrollbar(state: LazyListState) {
    val thumbColor=MaterialTheme.colorScheme.onSurfaceVariant
    Canvas(Modifier.align(Alignment.CenterEnd).fillMaxHeight().width(3.dp)) {
        val info=state.layoutInfo
        if(!state.isScrollInProgress || info.totalItemsCount<=info.visibleItemsInfo.size)return@Canvas
        val fraction=info.visibleItemsInfo.size.toFloat()/info.totalItemsCount
        val thumb=max(24.dp.toPx(),size.height*fraction)
        val first=info.visibleItemsInfo.firstOrNull()?:return@Canvas
        val progress=(first.index+(-first.offset.toFloat()/first.size.coerceAtLeast(1)))/(info.totalItemsCount-info.visibleItemsInfo.size).coerceAtLeast(1)
        drawRoundRect(thumbColor,Offset(0f,(size.height-thumb)*progress.coerceIn(0f,1f)),androidx.compose.ui.geometry.Size(size.width,thumb),androidx.compose.ui.geometry.CornerRadius(size.width))
    }
}

@Composable internal fun VpnSheet(title: String, dismiss: () -> Unit, content: @Composable ColumnScope.() -> Unit) {
    ModalBottomSheet(onDismissRequest=dismiss, sheetState=rememberModalBottomSheetState(skipPartiallyExpanded=true),containerColor=MaterialTheme.colorScheme.surface) {
        Column(Modifier.fillMaxWidth().heightIn(max=620.dp).imePadding().padding(horizontal=22.dp).verticalScroll(rememberScrollState()),verticalArrangement=Arrangement.spacedBy(12.dp)) {
            Text(title, style = MaterialTheme.typography.titleLarge); content(); Spacer(Modifier.height(20.dp))
        }
    }
}

@Composable internal fun MenuIcon(kind: String) {
    val accent=MaterialTheme.colorScheme.secondary
    Surface(Modifier.size(42.dp),shape=RoundedCornerShape(13.dp),color=MaterialTheme.colorScheme.surfaceVariant) {
        Canvas(Modifier.padding(10.dp)) {
            val c=accent; val w=1.8.dp.toPx()
            fun line(x: Float,y: Float,a: Float,b: Float)=drawLine(c,Offset(size.width*x,size.height*y),Offset(size.width*a,size.height*b),w,StrokeCap.Round)
            when(kind) {
                "App Tunnel" -> for(x in listOf(.12f,.60f)) for(y in listOf(.12f,.60f)) drawRoundRect(c,Offset(size.width*x,size.height*y),androidx.compose.ui.geometry.Size(size.width*.28f,size.height*.28f),androidx.compose.ui.geometry.CornerRadius(2.dp.toPx()),style=Stroke(w))
                "Site Tunnel" -> { drawCircle(c,size.minDimension*.42f,style=Stroke(w));line(.08f,.5f,.92f,.5f);drawOval(c,Offset(size.width*.32f,size.height*.08f),androidx.compose.ui.geometry.Size(size.width*.36f,size.height*.84f),style=Stroke(w)) }
                "Inspector" -> for(y in listOf(.2f,.5f,.8f)) { line(.08f,y,.12f,y);line(.3f,y,.92f,y) }
                else -> { line(.1f,.25f,.9f,.25f);line(.1f,.75f,.9f,.75f);drawCircle(c,size.minDimension*.1f,Offset(size.width*.35f,size.height*.25f));drawCircle(c,size.minDimension*.1f,Offset(size.width*.7f,size.height*.75f)) }
            }
        }
    }
}

internal data class PowerAppearance(val tint: Color,val content: Color)
internal val TunnelState.hasWarning get()=key in PeregrineSpec.UI_SIGNALS_ATTENTION.split(' ')
internal val TunnelState.hasError get()=key in PeregrineSpec.UI_SIGNALS_DANGER.split(' ')

internal fun powerAppearance(state:TunnelState,light:Boolean=false): PowerAppearance = with(PeregrineSpec) {
    // Shared signal fills use a fixed foreground in either theme, including during Cancel.
    val active=state.key in UI_SIGNALS_ACTIVE.split(' ') || state.key=="Preparing"
    val fill=if(active) UI_NIGHT_PLUMAGE_ACTIVE else signalHex(state.key,false)
    val darkInk=if(light) UI_ALABASTER_BREAST_PRIMARY else UI_NIGHT_PLUMAGE_CANVAS
    PowerAppearance(ink(fill),ink(if(active) UI_NIGHT_PLUMAGE_PRIMARY else darkInk))
}

@Composable internal fun issueColor(state:TunnelState): Color = when {
    state.hasError -> MaterialTheme.colorScheme.error
    MaterialTheme.colorScheme.background == DayScheme.background ->
        lerp(ink(PeregrineSpec.UI_ALABASTER_BREAST_ATTENTION), DayScheme.onSurface, .48f)
    else -> ink(PeregrineSpec.UI_NIGHT_PLUMAGE_ATTENTION)
}
// Fit a single label inside its immediate parent. Use the actual glyph width
// at the OS font scale, including nonlinear scaling. Never scale the hit target.
@Composable internal fun HomeLine(
    text: String,
    modifier: Modifier = Modifier,
    style: TextStyle = LocalTextStyle.current,
    color: Color = Color.Unspecified,
    shorter: String? = null,
    align: TextAlign = TextAlign.Center,
    onLayout: ((TextLayoutResult) -> Unit)? = null
) {
    val density = LocalDensity.current
    val measurer = rememberTextMeasurer()
    BoxWithConstraints(modifier) {
        val width = constraints.maxWidth
        val height = constraints.maxHeight
        val (label, fitted) = remember(text, shorter, style, measurer, density, width, height) {
            // Bound the line box vertically too. A larger system font must
            // not consume a sibling's row or change the parent's constraints.
            val localSize = with(density) {
                val cap = (height - 2).coerceAtLeast(1) / 1.3f
                if (style.fontSize.toPx() > cap) cap.toSp() else style.fontSize
            }
            val normal = style.copy(fontSize = localSize, lineHeight = 1.3.em, letterSpacing = 0.01.em)
            fun pixels(value: String, type: TextStyle = normal) =
                measurer.measure(value, style = type, softWrap = false, maxLines = 1).size.width
            val full = pixels(text)
            val value = if (shorter != null && full > width) shorter else text
            val needed = if (value == text) full else pixels(value)
            // Re-measure after conversion to sp. Font hinting can make the
            // first proportional estimate a pixel wider than the slot.
            var type = normal
            var measured = needed
            repeat(3) {
                if (measured > width) {
                    val size = with(density) { (type.fontSize.toPx() * (width - 2).coerceAtLeast(1) / measured).toSp() }
                    type = type.copy(fontSize = size)
                    measured = pixels(value, type)
                }
            }
            value to type
        }
        val semantics = if (label == text) Modifier else Modifier.semantics { contentDescription = text }
        Text(label, semantics.fillMaxWidth(), style = fitted, color = color, textAlign = align,
            maxLines = 1, softWrap = false, overflow = TextOverflow.Ellipsis, onTextLayout = onLayout)
    }
}

internal data class ProfileTextLayout(val text: String, val scale: Float, val lines: Int, val overflow: Boolean)
@Volatile internal var instrumentedProfileText: ProfileTextLayout? = null

@Composable internal fun PowerButton(state: TunnelState,dirty: Boolean,click: () -> Unit) {
    val appearance=powerAppearance(state,MaterialTheme.colorScheme.background==DayScheme.background);val tint=appearance.tint
    val action=connectionAction(state,dirty)
    val density = LocalDensity.current
    val labelStyle = MaterialTheme.typography.titleMedium
    BoxWithConstraints(Modifier.fillMaxSize(),contentAlignment=Alignment.Center) {
        val diameter = minOf(maxHeight, maxWidth * .58f, 202.dp)
        Box(Modifier.sizeIn(maxWidth=diameter,maxHeight=diameter).aspectRatio(1f).background(Brush.radialGradient(listOf(tint.copy(alpha=.24f),Color.Transparent)),CircleShape).padding(12.dp)) {
            Button(onClick=click,enabled=action!=ConnectionAction.Stopping,contentPadding=PaddingValues(horizontal=diameter * .055f, vertical=10.dp),shape=CircleShape,
                modifier=Modifier.fillMaxSize().shadow(12.dp,CircleShape).background(Brush.verticalGradient(listOf(lerp(tint,Color.White,.12f),tint,lerp(tint,Color.Black,.12f))),CircleShape).border(1.dp,Color.White.copy(alpha=.28f),CircleShape),
                colors=ButtonDefaults.buttonColors(containerColor=Color.Transparent,contentColor=appearance.content,disabledContainerColor=Color.Transparent,disabledContentColor=appearance.content)) {
                BoxWithConstraints {
                    val mark = (maxWidth * .22f).coerceIn(22.dp, 44.dp)
                    Column(horizontalAlignment=Alignment.CenterHorizontally, verticalArrangement=Arrangement.spacedBy(mark / 4f)) {
                        Icon(painterResource(R.drawable.ic_notification), null, Modifier.size(mark))
                        HomeLine(action.label, Modifier.heightIn(max = diameter * .185f), style = labelStyle, onLayout = {
                            if (Repository.instrumentedDiagnostics) {
                                Repository.instrumentedPowerText = PowerTextLayout(action.label, density.fontScale,
                                    with(density) { it.layoutInput.style.fontSize.toPx() }, it.hasVisualOverflow || it.isLineEllipsized(0), it.lineCount)
                            }
                        })
                    }
                }
            }
        }
    }
}

internal data class PowerTextLayout(val label: String, val scale: Float, val fontPixels: Float, val overflow: Boolean, val lines: Int)

@Composable internal fun TrafficGraph(history: List<Pair<Long,Long>>,modifier: Modifier=Modifier) {
    val scale=remember(history.isEmpty()) { ChartScale() }
    val peak=remember(history) { scale.update(history.maxOfOrNull { max(it.first,it.second).toDouble() }?:0.0) }
    val density=LocalDensity.current
    val palette=MaterialTheme.colorScheme
    val paint=remember(density,palette) { Paint(Paint.ANTI_ALIAS_FLAG).apply { color=palette.onSurfaceVariant.toArgb();textSize=with(density){minOf(9.sp.toPx(), 11.dp.toPx())} } }
    Canvas(modifier.fillMaxWidth().height(82.dp).semantics { contentDescription="Traffic over 60 seconds; shared upload and download scale" }) {
        val left=max(52.dp.toPx(),paint.measureText(bytes(peak.toLong())+"/s")+6.dp.toPx());val bottom=size.height-17.dp.toPx();val top=8.dp.toPx();val right=size.width-6.dp.toPx()
        val h=max(1f,bottom-top);val width=max(1f,right-left)
        for(n in 0..2) { val y=bottom-h*n/2f;drawLine(palette.outlineVariant,Offset(left,y),Offset(right,y),.6.dp.toPx());drawContext.canvas.nativeCanvas.drawText(if(n==0) "0" else bytes((peak*n/2).toLong())+"/s",0f,y+3.dp.toPx(),paint) }
        for(n in 0..4) {
            val x=left+width*n/4f;drawLine(palette.outlineVariant,Offset(x,top),Offset(x,bottom),.6.dp.toPx())
            paint.textAlign=when(n){0->Paint.Align.LEFT;4->Paint.Align.RIGHT;else->Paint.Align.CENTER}
            drawContext.canvas.nativeCanvas.drawText(if(n==4) "now" else "−${60-15*n}s",x,size.height-2.dp.toPx(),paint)
        };paint.textAlign=Paint.Align.LEFT
        val values=history.takeLast(60);if(values.size<2)return@Canvas
        for(up in listOf(true,false)) {
            val color=if (up) palette.primary else palette.secondary
            val points=values.mapIndexed { i,v->Offset(left+width*(60-values.size+i)/59f,bottom-h*((if(up)v.first else v.second)/peak).toFloat().coerceIn(0f,1f)) }
            val line=Path().apply { moveTo(points[0].x,points[0].y);points.zipWithNext().forEach { (a,b)->val mid=(a.x+b.x)/2;cubicTo(mid,a.y,mid,b.y,b.x,b.y) } }
            val area=Path().apply { addPath(line);lineTo(points.last().x,bottom);lineTo(points.first().x,bottom);close() }
            drawPath(area,Brush.verticalGradient(listOf(color.copy(alpha=.16f),color.copy(alpha=.015f)),top,bottom));drawPath(line,color.copy(alpha=.85f),style=Stroke(1.6.dp.toPx(),cap=StrokeCap.Round))
        }
    }
}
