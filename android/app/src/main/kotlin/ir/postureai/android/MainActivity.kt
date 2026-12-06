package ir.postureai.android

import android.content.Context
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import ir.postureai.android.data.SessionRecord
import ir.postureai.android.report.ReportPrinter
import ir.postureai.android.ui.AssessmentUiState
import ir.postureai.android.ui.AssessmentViewModel
import ir.postureai.android.ui.PostureTheme
import ir.postureai.android.ui.screens.AboutScreen
import ir.postureai.android.ui.screens.CaptureScreen
import ir.postureai.android.ui.screens.GuidelinesScreen
import ir.postureai.android.ui.screens.HistoryScreen
import ir.postureai.android.ui.screens.HomeScreen
import ir.postureai.android.ui.screens.ReportScreen
import ir.postureai.android.ui.screens.SettingsScreen
import ir.postureai.android.ui.screens.StoredReportScreen
import ir.postureai.core.UNIT_LABEL_FA
import ir.postureai.core.ViewName
import ir.postureai.core.formatG

class MainActivity : ComponentActivity() {
    private val viewModel: AssessmentViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            PostureTheme {
                PostureApp(viewModel)
            }
        }
    }
}

@Composable
private fun PostureApp(viewModel: AssessmentViewModel) {
    val context = LocalContext.current
    val app = context.applicationContext as PostureApplication
    val container = app.container
    val state by viewModel.state.collectAsStateWithLifecycle()
    val navController = rememberNavController()

    var selectedView by remember { mutableStateOf(ViewName.FRONT) }
    var refreshTick by remember { mutableIntStateOf(0) }
    var openSessionId by remember { mutableStateOf<String?>(null) }
    var openedSession by remember { mutableStateOf<SessionRecord?>(null) }
    var sessions by remember { mutableStateOf(container.sessionStore.list()) }
    var keepImages by remember { mutableStateOf(container.settings.keepImages) }

    // Refresh statuses/summaries whenever a screen asks for it.
    LaunchedEffect(refreshTick) {
        sessions = container.sessionStore.list()
        keepImages = container.settings.keepImages
    }

    val poseModelPicker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri: Uri? ->
        if (uri != null) {
            container.poseModelStore.install(uri)
            refreshTick++
        }
    }
    val visionModelPicker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri: Uri? ->
        if (uri != null) {
            container.visionModelStore.install(uri)
            refreshTick++
        }
    }

    NavHost(navController = navController, startDestination = "home") {
        composable("home") {
            HomeScreen(
                poseStatusFa = container.poseModelStore.statusFa(),
                visionStatusFa = container.visionModelStore.statusFa(),
                sessionCount = sessions.size,
                onStart = {
                    viewModel.startNewSession()
                    selectedView = ViewName.FRONT
                    navController.navigate("guide")
                },
                onHistory = { navController.navigate("history") },
                onGuide = { navController.navigate("guide") },
                onSettings = { navController.navigate("settings") },
                onAbout = { navController.navigate("about") },
            )
        }

        composable("guide") {
            GuidelinesScreen(
                onBack = { navController.popBackStack() },
                onContinue = { navController.navigate("capture") },
            )
        }

        composable("capture") {
            CaptureScreen(
                state = state,
                selectedView = selectedView,
                onSelectView = { selectedView = it },
                onImage = { view, bytes -> viewModel.acceptImage(view, bytes) },
                onRetake = { viewModel.retake(it) },
                onBuildReport = {
                    viewModel.buildReport()
                    navController.navigate("report")
                },
            )
        }

        composable("report") {
            val report = state.report
            if (report == null) {
                LaunchedEffect(Unit) { if (state.report == null) viewModel.buildReport() }
                BusyScreen("در حال ساخت گزارش…")
            } else {
                ReportScreen(
                    report = report,
                    createdAt = state.createdAt,
                    saved = state.savedSessionId != null,
                    onPrint = { ReportPrinter.print(context, state.html, "گزارش ارزیابی") },
                    onShare = {
                        ReportPrinter.share(context, state.html, state.sessionId, "گزارش ارزیابی وضعیت ایستاده")
                    },
                    onShareText = { ReportPrinter.sharePlainText(context, plainSummary(state, report.summaryFa)) },
                    onSave = {
                        viewModel.saveReport { refreshTick++ }
                    },
                    onNewAssessment = {
                        viewModel.startNewSession()
                        selectedView = ViewName.FRONT
                        navController.navigate("guide") {
                            popUpTo("home") { inclusive = false }
                        }
                    },
                    onBack = { navController.popBackStack() },
                )
            }
        }

        composable("history") {
            HistoryScreen(
                sessions = sessions,
                onOpen = { id ->
                    openSessionId = id
                    openedSession = container.sessionStore.load(id)
                },
                onBack = {
                    openSessionId = null
                    openedSession = null
                    refreshTick++
                    navController.popBackStack()
                },
            )
            val record = openedSession
            if (openSessionId != null && record != null) {
                StoredReportScreen(
                    summaryFa = record.summaryFa,
                    createdAt = record.createdAt,
                    metrics = record.metrics.map {
                        Triple(
                            it.nameFa,
                            it.value?.let { value -> formatG(value) + " " + (UNIT_LABEL_FA[it.unit] ?: it.unit) },
                            it.statusFa,
                        )
                    },
                    limitations = record.limitations,
                    onPrint = { ReportPrinter.print(context, record.html, "گزارش ارزیابی") },
                    onBack = { openSessionId = null; openedSession = null },
                )
            }
        }

        composable("settings") {
            SettingsScreen(
                poseStatusFa = container.poseModelStore.statusFa(),
                visionStatusFa = container.visionModelStore.statusFa(),
                keepImages = keepImages,
                sessionCount = sessions.size,
                onKeepImages = {
                    container.settings.keepImages = it
                    keepImages = it
                },
                onImportPoseModel = { poseModelPicker.launch("application/octet-stream") },
                onRemovePoseModel = {
                    container.poseModelStore.remove()
                    refreshTick++
                },
                onImportVisionModel = { visionModelPicker.launch("application/octet-stream") },
                onRemoveVisionModel = {
                    container.visionModelStore.remove()
                    refreshTick++
                },
                onDeleteAllSessions = {
                    container.sessionStore.deleteAll()
                    refreshTick++
                },
                onBack = { navController.popBackStack() },
            )
        }

        composable("about") {
            AboutScreen(onBack = { navController.popBackStack() })
        }
    }
}

@Composable
private fun BusyScreen(label: String) {
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        Column(horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            CircularProgressIndicator()
            Text(label, style = MaterialTheme.typography.bodyMedium)
        }
    }
}

/** Plain-text report used when an HTML attachment is not practical. */
private fun plainSummary(state: AssessmentUiState, summaryFa: String): String {
    val builder = StringBuilder()
    builder.appendLine("گزارش ارزیابی وضعیت ایستاده (پژوهشی)")
    builder.appendLine(summaryFa)
    builder.appendLine()
    state.report?.metrics?.forEach { metric ->
        val value = metric.value?.let { value -> formatG(value) + " " + (UNIT_LABEL_FA[metric.unit] ?: metric.unit) }
            ?: "—"
        builder.appendLine("${metric.metricId} | ${metric.nameFa} | $value | ${metric.status.reportLabelFa}")
    }
    builder.appendLine()
    builder.appendLine("این گزارش ابزار تشخیص پزشکی نیست.")
    return builder.toString()
}

/** Kept so a context without an Activity still resolves printing helpers. */
internal fun Context.postureApplication(): PostureApplication = applicationContext as PostureApplication
