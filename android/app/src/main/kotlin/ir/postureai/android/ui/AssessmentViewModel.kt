package ir.postureai.android.ui

import android.app.Application
import android.graphics.Bitmap
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import ir.postureai.android.PostureApplication
import ir.postureai.android.data.ConflictRecord
import ir.postureai.android.data.MetricRecord
import ir.postureai.android.data.SessionRecord
import ir.postureai.android.data.ViewRecord
import ir.postureai.android.pipeline.AssessmentPipeline
import ir.postureai.android.pose.MediaPipePoseExtractor
import ir.postureai.core.AggregatedMetric
import ir.postureai.core.LandmarkCodec
import ir.postureai.core.MultiViewReport
import ir.postureai.core.QUALITY_LABEL_FA
import ir.postureai.core.STATE_LABEL_FA
import ir.postureai.core.UNIT_LABEL_FA
import ir.postureai.core.ViewName
import ir.postureai.core.ViewReport
import ir.postureai.core.aggregate
import ir.postureai.core.formatG
import ir.postureai.core.nowIsoSeconds
import ir.postureai.core.renderMultiviewHtmlFa
import ir.postureai.core.toPersianDigits
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.UUID

/** One capture slot in the three-view flow. */
data class SlotState(
    val captured: Boolean = false,
    val busy: Boolean = false,
    val message: String? = null,
    val qualityLabel: String? = null,
    val stateLabel: String? = null,
    val evaluated: List<String> = emptyList(),
    val blocked: List<String> = emptyList(),
    val thumbnail: Bitmap? = null,
    val landmarksJson: String? = null,
    val poseBackend: String? = null,
    val elapsedMs: Long? = null,
)

data class AssessmentUiState(
    val sessionId: String = "",
    val createdAt: String = "",
    val slots: Map<ViewName, SlotState> = ViewName.entries.associateWith { SlotState() },
    val report: MultiViewReport? = null,
    val html: String = "",
    val working: Boolean = false,
    val workingLabel: String? = null,
    val notice: String? = null,
    val savedSessionId: String? = null,
) {
    val capturedCount: Int get() = slots.values.count { it.captured }
    val allCaptured: Boolean get() = capturedCount == ViewName.entries.size
    val nextView: ViewName? get() = ViewName.entries.firstOrNull { !slots.getValue(it).captured }
}

/**
 * Owns the three captures and the report for one assessment.
 *
 * Every heavy step (decode, quality, pose, geometry) runs off the main thread and
 * updates the UI with explicit progress. Photographs are kept in memory only and
 * released when a slot is retaken or the session ends; they reach disk only when
 * the user turns on "keep images" in Settings.
 */
class AssessmentViewModel(application: Application) : AndroidViewModel(application) {

    private val container = (application as PostureApplication).container
    private val poseExtractor = MediaPipePoseExtractor(application, container.poseModelStore)
    private val pipeline = AssessmentPipeline(poseExtractor)

    private val _state = MutableStateFlow(AssessmentUiState(sessionId = newSessionId(), createdAt = nowIsoSeconds()))
    val state: StateFlow<AssessmentUiState> = _state.asStateFlow()

    private val viewReports = LinkedHashMap<ViewName, ViewReport>()
    private val imageBytes = LinkedHashMap<ViewName, ByteArray>()

    fun startNewSession() {
        viewReports.clear()
        imageBytes.clear()
        _state.value = AssessmentUiState(sessionId = newSessionId(), createdAt = nowIsoSeconds())
    }

    fun acceptImage(view: ViewName, bytes: ByteArray) {
        if (bytes.isEmpty()) {
            updateSlot(view) { it.copy(message = "تصویر خالی است؛ دوباره تلاش کنید.") }
            return
        }
        imageBytes[view] = bytes
        updateSlot(view) { it.copy(busy = true, message = null) }
        viewModelScope.launch {
            val outcome = try {
                pipeline.analyze(view, bytes)
            } catch (error: Exception) {
                updateSlot(view) {
                    it.copy(busy = false, message = "پردازش تصویر ناموفق بود: " + error.javaClass.simpleName)
                }
                return@launch
            }
            viewReports[view] = outcome.report
            _state.value = _state.value.copy(report = null, html = "", notice = null)
            updateSlot(view) {
                it.copy(
                    captured = true,
                    busy = false,
                    message = outcome.report.messagesFa.firstOrNull(),
                    qualityLabel = outcome.quality?.let { quality -> QUALITY_LABEL_FA[quality.status] },
                    stateLabel = STATE_LABEL_FA[outcome.report.state],
                    evaluated = outcome.report.evaluatedIds,
                    blocked = outcome.report.blockedIds,
                    thumbnail = outcome.thumbnail,
                    landmarksJson = outcome.landmarks?.let { landmarks -> LandmarkCodec.export(landmarks) },
                    poseBackend = outcome.poseBackend,
                    elapsedMs = outcome.elapsedMs,
                )
            }
            if (!container.settings.keepImages) imageBytes.remove(view)
        }
    }

    fun retake(view: ViewName) {
        viewReports.remove(view)
        imageBytes.remove(view)
        _state.value.slots[view]?.thumbnail?.recycle()
        updateSlot(view) { SlotState() }
        _state.value = _state.value.copy(report = null, html = "", notice = null)
    }

    /** Aggregate the three (or fewer) views. Never invents a missing view. */
    fun buildReport() {
        _state.value = _state.value.copy(working = true, workingLabel = "در حال ساخت گزارش…")
        viewModelScope.launch {
            val report = withContext(Dispatchers.Default) { aggregate(viewReports.toMap()) }
            val html = withContext(Dispatchers.Default) {
                renderMultiviewHtmlFa(report, generatedAt = _state.value.createdAt)
            }
            _state.value = _state.value.copy(
                report = report,
                html = html,
                working = false,
                workingLabel = null,
                notice = if (report.evaluatedMetrics.isEmpty()) {
                    "هیچ شاخصی ارزیابی نشد؛ گزارش فقط محدودیت‌ها را نشان می‌دهد."
                } else {
                    null
                },
            )
        }
    }

    /** Persist the report (results only; photographs stay only if requested). */
    fun saveReport(onSaved: (String) -> Unit) {
        val current = _state.value
        val report = current.report ?: return
        val record = SessionRecord(
            id = current.sessionId,
            createdAt = current.createdAt,
            labVersion = ir.postureai.core.LAB_VERSION,
            summaryFa = report.summaryFa,
            coverage = report.coverage,
            metrics = report.metrics.map { it.toRecord() },
            conflicts = report.conflicts.map { ConflictRecord(it.noteFa) },
            limitations = report.limitations,
            views = report.views.map { (view, viewReport) ->
                viewReport.toRecord(view, current.slots[view])
            },
            html = current.html,
        )
        viewModelScope.launch {
            withContext(Dispatchers.IO) { container.sessionStore.save(record) }
            container.settings.lastSessionId = record.id
            _state.value = _state.value.copy(savedSessionId = record.id, notice = "گزارش روی همین دستگاه ذخیره شد.")
            onSaved(record.id)
        }
    }

    /** Drop photographs and native buffers; called when leaving the flow. */
    fun releaseImages() {
        _state.value.slots.values.forEach { it.thumbnail?.recycle() }
        imageBytes.clear()
        poseExtractor.close()
        _state.value = _state.value.copy(
            slots = _state.value.slots.mapValues { (_, slot) -> slot.copy(thumbnail = null) },
        )
    }

    override fun onCleared() {
        super.onCleared()
        poseExtractor.close()
    }

    private fun updateSlot(view: ViewName, transform: (SlotState) -> SlotState) {
        val slots = HashMap(_state.value.slots)
        slots[view] = transform(slots.getValue(view))
        _state.value = _state.value.copy(slots = slots)
    }

    private fun newSessionId(): String = "mv_" + UUID.randomUUID().toString().replace("-", "").take(20)

    private fun AggregatedMetric.toRecord(): MetricRecord = MetricRecord(
        metricId = metricId,
        nameFa = nameFa,
        unit = unit,
        unitFa = UNIT_LABEL_FA[unit] ?: unit,
        status = status.wire,
        statusFa = status.reportLabelFa,
        value = value,
        valueText = value?.let { formatG(it) },
        reason = reason,
        sourceViewsFa = sourceViews.joinToString("، ") { it.labelFa }.ifEmpty { "—" },
        limitations = limitations,
    )

    private fun ViewReport.toRecord(view: ViewName, slot: SlotState?): ViewRecord = ViewRecord(
        view = view.wire,
        labelFa = view.labelFa,
        state = state.wire,
        stateLabelFa = STATE_LABEL_FA[state] ?: state.wire,
        qualityStatus = quality?.status?.wire,
        qualityLabelFa = quality?.let { QUALITY_LABEL_FA[it.status] },
        width = quality?.width ?: 0,
        height = quality?.height ?: 0,
        sharpness = quality?.sharpness,
        brightness = quality?.brightness,
        contrast = quality?.contrast,
        messagesFa = messagesFa,
        evaluated = evaluatedIds,
        blocked = blockedIds,
        landmarksJson = slot?.landmarksJson,
        occlusionEstimated = (occlusion["estimated"] as? List<*>)?.map { it.toString() } ?: emptyList(),
    )
}
