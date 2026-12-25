@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)
package dev.personalvpn.client

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.Image
import androidx.compose.foundation.border
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.input.nestedscroll.NestedScrollConnection
import androidx.compose.ui.input.nestedscroll.NestedScrollSource
import androidx.compose.ui.input.nestedscroll.nestedScroll
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

@Composable fun AppTunnelPage(policy: Policy, sessionActive: Boolean, changed: (Policy) -> Boolean) {
    val context = LocalContext.current
    var refresh by remember { mutableIntStateOf(0) }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { refresh++ }
    val catalog by produceState(InstalledApps.peek(), refresh) {
        if (refresh>0) value = InstalledApps.load(context, refresh=true)
    }
    var search by rememberSaveable { mutableStateOf("") }
    var actionFilter by rememberSaveable(policy.rules.isEmpty()) { mutableStateOf<Action?>(null) }
    var category by rememberSaveable { mutableStateOf("All apps") }
    var issuesOnly by rememberSaveable { mutableStateOf(false) }
    var exceptionsOnly by rememberSaveable(policy.rules.isEmpty()) { mutableStateOf(false) }
    var selected by rememberSaveable { mutableStateOf(arrayListOf<String>()) }
    var action by rememberSaveable { mutableStateOf(Action.Bypass) }
    var expanded by remember { mutableStateOf(false) }
    var enableRules by remember { mutableStateOf(false) }
    var actionsOpen by remember { mutableStateOf(false) }
    var controlsVisible by remember { mutableStateOf(true) }
    var searchFocused by remember { mutableStateOf(false) }
    var details by remember { mutableStateOf<InstalledApp?>(null) }
    var saved by remember { mutableStateOf(false) }
    val listState = rememberLazyListState()
    val scroll = remember { object : NestedScrollConnection {
        override fun onPreScroll(available: Offset, source: NestedScrollSource): Offset {
            if (source == NestedScrollSource.UserInput && !searchFocused) {
                if (available.y < -4f) controlsVisible = false
                if (available.y > 4f) controlsVisible = true
            }
            return Offset.Zero
        }
    } }
    val rules = remember(policy.rules) { policy.rules.associateBy { it.target } }
    val apps = remember(catalog, policy.rules) { catalog.rowsWithRules(policy) }
    val issues = remember(catalog, apps, policy.rules) {
        if (catalog.loaded && !catalog.failed) reviewAppRules(apps,policy) else emptyMap()
    }
    val reviewing = issuesOnly && issues.isNotEmpty()
    LaunchedEffect(issues.isEmpty()) { if(issues.isEmpty()) issuesOnly=false }
    val shown = remember(apps, category, reviewing, issues, exceptionsOnly, search, rules, actionFilter) {
        apps.filter { app -> (!reviewing || app.packageName in issues) && (when(category) {
            "User apps" -> !app.system
            "System apps" -> app.system
            else -> true
        }) &&
            (!exceptionsOnly || app.packages.any(rules::containsKey)) && app.matches(search) &&
            (actionFilter==null || app.effective(rules)?.action==actionFilter) }
    }
    val duplicateNames = remember(apps) { apps.groupingBy { it.name }.eachCount().filterValues { it > 1 }.keys }
    val checked = selected.toSet()
    val chosen = apps.filter { it.packageName in checked }.flatMap { it.packages }.toSet()
    val removalOnly = checked.any { issues[it]==AppRuleIssue.Missing || issues[it]==AppRuleIssue.Invalid }
    val limited = apps.any { it.packageName in checked && it.incomplete }
    LaunchedEffect(catalog) { selected=arrayListOf();actionsOpen=false;enableRules=false;details=null }
    LaunchedEffect(reviewing) { if(shown.isNotEmpty()) listState.scrollToItem(0) }
    fun select(id: String) { saved = false; selected = ArrayList(if (id in checked) selected.filterNot { it == id } else selected + id) }
    fun apply(base: Policy = policy) { if(!removalOnly && chosen.isNotEmpty() && changed(AppRules.apply(base,chosen,action))) { selected=arrayListOf();actionsOpen=false;saved=true } }

    Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Box {
            OutlinedButton(onClick = { expanded = true }, modifier = Modifier.fillMaxWidth()) { Text(modeLabel(policy.mode)) }
        }
        AnimatedVisibility(controlsVisible || searchFocused) {
            Column {
                if(policy.rules.isNotEmpty()) RuleFilters(actionFilter) { actionFilter=it }
                Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
                    OutlinedTextField(search, { search = it }, singleLine = true, label = { Text("Search installed apps") },
                        modifier = Modifier.weight(1f).onFocusChanged { searchFocused = it.isFocused })
                    IconButton(onClick={refresh++},modifier=Modifier.size(48.dp).semantics { contentDescription="Refresh installed apps" }) {
                        Text("↻",fontSize=22.sp)
                    }
                }
                androidx.compose.foundation.lazy.LazyRow(horizontalArrangement=Arrangement.spacedBy(6.dp)) {
                    items(listOf("User apps","System apps")) { option ->
                        FilterChip(category==option, { category=if(category==option) "All apps" else option }, label={ Text(option) })
                    }
                    if(policy.rules.isNotEmpty()) item {
                        FilterChip(exceptionsOnly, { exceptionsOnly = !exceptionsOnly }, label = { Text("Exceptions") })
                    }
                }
            }
        }
        Row(Modifier.fillMaxWidth().heightIn(min=48.dp), verticalAlignment = Alignment.CenterVertically) {
            val allShown = shown.isNotEmpty() && shown.all { it.packageName in chosen }
            Checkbox(allShown, { selected = ArrayList(if (allShown) selected.filterNot { id -> shown.any { it.packageName == id } } else (selected + shown.map { it.packageName }).distinct()) }, enabled = shown.isNotEmpty())
            Text("Select shown · ${shown.size}",Modifier.weight(1f),fontSize=12.sp,maxLines=1,overflow=TextOverflow.Ellipsis)
            if (issues.isNotEmpty()) TextButton(
                onClick={
                    issuesOnly=!reviewing;selected=arrayListOf()
                    search="";category="All apps";exceptionsOnly=false;actionFilter=null
                    controlsVisible=true
                },
                modifier=Modifier.heightIn(min=48.dp).semantics { contentDescription="Review app issues" },
                contentPadding=PaddingValues(horizontal=6.dp)
            ) { Text(if(reviewing) "Show all" else "Review (${issues.size})",color=MaterialTheme.colorScheme.error, fontSize=12.sp) }
            if (!controlsVisible && !searchFocused) TextButton(onClick={ controlsVisible=true }) { Text("Search") }
        }
        Card(Modifier.weight(1f).fillMaxWidth(), shape = RoundedCornerShape(18.dp),
            border=androidx.compose.foundation.BorderStroke(1.dp,MaterialTheme.colorScheme.outlineVariant)) {
            when {
                !catalog.loaded && !catalog.failed -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator(Modifier.size(26.dp)) }
                catalog.failed -> Box(Modifier.fillMaxSize().padding(20.dp), contentAlignment = Alignment.Center) { Text("Could not read installed apps. Tap ↻ to retry.") }
                shown.isEmpty() -> Box(Modifier.fillMaxSize().padding(20.dp), contentAlignment = Alignment.Center) { Text(if (exceptionsOnly) "No matching app exceptions" else "No matching apps") }
                else -> Box(Modifier.fillMaxSize()) {
                    LazyColumn(Modifier.fillMaxSize().nestedScroll(scroll), state=listState) {
                    items(shown, key = { it.packageName }) { app ->
                        val issue=issues[app.packageName]
                        val row=if(issue==null) Modifier else Modifier.border(1.dp,MaterialTheme.colorScheme.error,RoundedCornerShape(12.dp))
                        Row(row.fillMaxWidth().toggleable(app.packageName in chosen, role = Role.Checkbox, onValueChange = { select(app.packageName) }).semantics { contentDescription = "Select app ${app.packageName}" }.heightIn(min=64.dp).padding(horizontal = 12.dp, vertical = 5.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            AppIcon(app, refresh)
                            Column(Modifier.weight(1f)) {
                                Text(app.name, fontWeight=FontWeight.Medium,maxLines=1,overflow=TextOverflow.Ellipsis,
                                    color=if(issue==null) LocalContentColor.current else MaterialTheme.colorScheme.error)
                                if (issue!=null) Text(issue.label,fontSize=11.sp,color=MaterialTheme.colorScheme.error,maxLines=1,overflow=TextOverflow.Ellipsis)
                                else if (app.incomplete) Text("Limited package visibility", fontSize=11.sp)
                                else if (app.packages.size>1) Text("Shared UID · "+app.packages.size+" apps",fontSize=11.sp)
                                else if (app.name in duplicateNames) Text(app.packageName,fontSize=10.sp,maxLines=1,overflow=TextOverflow.Ellipsis)
                            }
                            app.effective(rules)?.let { rule ->
                                val tint=if(policy.mode==Action.Disabled) MaterialTheme.colorScheme.onSurfaceVariant else when(rule.action) { Action.Block->MaterialTheme.colorScheme.error;Action.Bypass->MaterialTheme.colorScheme.secondary;else->MaterialTheme.colorScheme.primary }
                                Surface(color=MaterialTheme.colorScheme.background,shape=RoundedCornerShape(7.dp)) { Text(rule.action.uiLabel,Modifier.padding(6.dp),fontSize=11.sp,color=tint) }
                            }
                            TextButton(onClick={ details=app },modifier=Modifier.sizeIn(minWidth=48.dp,minHeight=48.dp).semantics { contentDescription="App details ${app.packageName}" },contentPadding=PaddingValues(0.dp)) { Text("ⓘ") }
                            Checkbox(app.packageName in chosen, null)
                        }
                        HorizontalDivider(Modifier.padding(start = 64.dp), color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
                    }
                    }
                    ThinScrollbar(listState)
                }
            }
        }
        if (selected.isNotEmpty()) Surface(shape=RoundedCornerShape(18.dp),color=MaterialTheme.colorScheme.surfaceContainerHigh,tonalElevation=4.dp) {
            Column(Modifier.fillMaxWidth().padding(horizontal=12.dp,vertical=4.dp)) {
                val large=LocalDensity.current.fontScale>1.3f
                Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
                    Text("${selected.size} selected",Modifier.weight(1f),fontWeight=FontWeight.Medium)
                    TextButton(onClick={selected=arrayListOf()}) { Text("Clear") }
                    if(!large) Button(onClick={actionsOpen=true}) { Text("Choose action") }
                }
                if(large) Button(onClick={actionsOpen=true},modifier=Modifier.fillMaxWidth()) { Text("Choose action") }
            }
        }
        if (saved) Text(if(sessionActive) "Saved · reconnect to apply" else "Saved",fontSize=11.sp,color=MaterialTheme.colorScheme.primary)
        if (policy.mode == Action.Disabled) Text("Rules off · app exceptions are paused", fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    if (expanded) VpnSheet("Default app action",{ expanded=false }) { Action.entries.filterNot { it == Action.TunnelOnly }.forEach { mode -> TextButton(onClick={ changed(policy.copy(mode=mode));expanded=false },modifier=Modifier.fillMaxWidth().heightIn(min=48.dp)) { Text(modeLabel(mode)) } } }
    if (actionsOpen && selected.isNotEmpty()) VpnSheet("${selected.size} selected apps",{ actionsOpen=false }) {
        if (chosen.size>selected.size) Text("Changes affect all "+chosen.size+" visible packages in the selected groups.")
        if (limited) Text("Android hid some package information. OS exclusion is unavailable.")
        Text("App exceptions take priority over site rules.",fontSize=12.sp,color=MaterialTheme.colorScheme.onSurfaceVariant)
        if(removalOnly) {
            Text("Select available apps separately. Use default removes all selected exceptions, including missing apps.",color=MaterialTheme.colorScheme.error)
        } else {
            if(action==Action.TunnelOnly) Text("Protected while Android holds the VPN. Disconnect, revocation or force stop ends this lock.",fontSize=12.sp)
            RuleActionPicker(action) { action=it }
            Button(onClick={ if(policy.mode==Action.Disabled) { actionsOpen=false;enableRules=true } else apply() },modifier=Modifier.fillMaxWidth().heightIn(min=48.dp)) { Text("Apply to ${selected.size} apps") }
        }
        OutlinedButton(onClick={ if(changed(AppRules.remove(policy,chosen))) { selected=arrayListOf();actionsOpen=false;saved=true } },enabled=chosen.any { it in rules },modifier=Modifier.fillMaxWidth().heightIn(min=48.dp)) { Text("Use default") }
    }
    details?.let { app -> VpnSheet(app.name,{details=null}) {
        issues[app.packageName]?.let { issue ->
            Text(issue.detail,color=MaterialTheme.colorScheme.error)
            Button(onClick={
                details=null
                selected=arrayListOf(app.packageName)
                action=app.effective(rules)?.action?.takeUnless { it==Action.Disabled } ?: Action.Tunnel
                actionsOpen=true
            },modifier=Modifier.fillMaxWidth().heightIn(min=48.dp)) { Text("Review rule") }
        }
        if (app.incomplete) Text("Android cannot confirm all packages. OS exclusion is unavailable.")
        if (app.packages.size>1) {
            Text("Shared UID "+app.uid)
            Text("Priority is Block, TunnelOnly, Tunnel, then Bypass. A change applies to the entire group.")
        }
        Text("Group action · "+(app.effective(rules)?.action?.name ?: "Use default"))
        app.packages.forEach { name -> Text(name+" · "+(rules[name]?.action?.name ?: "Default"),fontSize=12.sp) }
    } }
    if (enableRules) AlertDialog(onDismissRequest = { enableRules = false }, title = { Text("Enable App Tunnel rules?") }, text = { Text("Tunnel other apps by default and apply ${action.name} to the ${selected.size} selected apps. Site exceptions still apply to other apps.") }, confirmButton = { TextButton(onClick = { apply(policy.copy(mode = Action.Tunnel)); enableRules = false }) { Text("Enable & apply") } }, dismissButton = { TextButton(onClick = { enableRules = false }) { Text("Cancel") } })
}

@Composable private fun AppIcon(app: InstalledApp, generation: Int) {
    val context = LocalContext.current
    val icon by produceState<ImageBitmap?>(null, app.packageName, generation) { value = InstalledApps.icon(context, app.packageName) }
    Surface(Modifier.size(40.dp), shape = RoundedCornerShape(10.dp), color = MaterialTheme.colorScheme.surfaceContainerHigh) {
        val current = icon
        if (current != null) Image(current, contentDescription = null, modifier = Modifier.fillMaxSize())
        else Box(contentAlignment = Alignment.Center) { Text(app.name.take(1).uppercase(), fontWeight = FontWeight.Bold) }
    }
}
