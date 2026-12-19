package ir.postureai.android.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import ir.postureai.android.ui.BulletText
import ir.postureai.android.ui.Divider
import ir.postureai.android.ui.MetricRow
import ir.postureai.android.ui.NoticeBox
import ir.postureai.android.ui.ScreenScaffold
import ir.postureai.android.ui.SectionCard
import ir.postureai.android.ui.StateChip
import ir.postureai.core.LAB_NOTICE_FA
import ir.postureai.core.LAB_VERSION
import ir.postureai.core.MultiViewReport
import ir.postureai.core.QUALITY_LABEL_FA
import ir.postureai.core.STATE_LABEL_FA
import ir.postureai.core.UNIT_LABEL_FA
import ir.postureai.core.ViewName
import ir.postureai.core.formatDateTimeFa
import ir.postureai.core.formatG
import ir.postureai.core.toPersianDigits
import ir.postureai.core.viewRowsFa

@Composable
fun ReportScreen(
    report: MultiViewReport,
    createdAt: String,
    saved: Boolean,
    onPrint: () -> Unit,
    onShare: () -> Unit,
    onShareText: () -> Unit,
    onSave: () -> Unit,
    onNewAssessment: () -> Unit,
    onBack: () -> Unit,
) {
    val evaluated = report.evaluatedMetrics
    val blocked = report.blockedMetrics
    ScreenScaffold(title = "گزارش ارزیابی", onBack = onBack) { modifier ->
        Column(
            modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            SectionCard(title = "کارت خلاصه") {
                Text(formatDateTimeFa(createdAt), style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.height(6.dp))
                Text(report.summaryFa, style = MaterialTheme.typography.bodyMedium)
                Spacer(Modifier.height(8.dp))
                Text(
                    "${toPersianDigits(report.coverage["evaluated"] ?: 0)} شاخص ارزیابی شد و " +
                        "${toPersianDigits(report.coverage["not_evaluated"] ?: 0)} شاخص ارزیابی نشد. " +
                        "نسخهٔ موتور: $LAB_VERSION",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            NoticeBox(LAB_NOTICE_FA)

            SectionCard(title = "وضعیت سه نما") {
                viewRowsFa(report).forEach { row ->
                    Row(
                        Modifier.fillMaxWidth().padding(vertical = 5.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Text(row.labelFa, style = MaterialTheme.typography.bodyMedium)
                        StateChip(
                            text = row.stateFa,
                            positive = when (row.stateFa) {
                                "مناسب" -> true
                                "بارگذاری نشده" -> null
                                else -> false
                            },
                        )
                    }
                    Text(
                        "کیفیت: ${row.qualityFa} — ${row.messageFa}",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Divider()
                }
            }

            SectionCard(title = "شاخص‌های ارزیابی‌شده (${toPersianDigits(evaluated.size)})") {
                if (evaluated.isEmpty()) {
                    Text("هیچ شاخصی ارزیابی نشد.", style = MaterialTheme.typography.bodyMedium)
                }
                evaluated.forEach { metric ->
                    MetricRow(
                        name = metric.nameFa,
                        valueText = metric.value?.let { formatG(it) + " " + (UNIT_LABEL_FA[metric.unit] ?: metric.unit) },
                        statusFa = metric.status.reportLabelFa,
                        positive = true,
                        detail = "نما: " + metric.sourceViews.joinToString("، ") { it.labelFa } +
                            (metric.limitations.firstOrNull()?.let { " — $it" } ?: ""),
                    )
                }
            }

            SectionCard(title = "شاخص‌های ارزیابی‌نشده (${toPersianDigits(blocked.size)})") {
                blocked.forEach { metric ->
                    MetricRow(
                        name = metric.nameFa,
                        valueText = null,
                        statusFa = metric.status.reportLabelFa,
                        positive = null,
                        detail = metric.reason,
                    )
                }
            }

            if (report.conflicts.isNotEmpty()) {
                SectionCard(title = "تعارض بین نماها", accent = MaterialTheme.colorScheme.error) {
                    report.conflicts.forEach { conflict -> BulletText(conflict.noteFa) }
                }
            }

            SectionCard(title = "محدودیت‌های علمی") {
                report.limitations.forEach { BulletText(it) }
            }

            SectionCard(title = "خروجی و نگه‌داری") {
                Button(onClick = onPrint, modifier = Modifier.fillMaxWidth()) {
                    Text("چاپ یا ذخیرهٔ PDF")
                }
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = onShare, modifier = Modifier.weight(1f)) {
                        Text("اشتراک HTML")
                    }
                    OutlinedButton(onClick = onShareText, modifier = Modifier.weight(1f)) {
                        Text("اشتراک متن")
                    }
                }
                Spacer(Modifier.height(8.dp))
                OutlinedButton(
                    onClick = onSave,
                    modifier = Modifier.fillMaxWidth(),
                    enabled = !saved,
                ) {
                    Text(if (saved) "روی این دستگاه ذخیره شد" else "ذخیره در دستگاه")
                }
                Spacer(Modifier.height(6.dp))
                Text(
                    "PDF از مسیر «چاپ» سیستم و با گزینهٔ «ذخیره به‌عنوان PDF» ساخته می‌شود؛ " +
                        "این مسیر شکل‌دهی حروف فارسی را درست انجام می‌دهد.",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            OutlinedButton(onClick = onNewAssessment, modifier = Modifier.fillMaxWidth()) {
                Text("ارزیابی تازه")
            }
            Spacer(Modifier.height(10.dp))
        }
    }
}

/** Compact detail used by the "previous reports" screen. */
@Composable
fun StoredReportScreen(
    summaryFa: String,
    createdAt: String,
    metrics: List<Triple<String, String?, String>>,
    limitations: List<String>,
    onPrint: () -> Unit,
    onBack: () -> Unit,
) {
    ScreenScaffold(title = "گزارش ذخیره‌شده", onBack = onBack) { modifier ->
        Column(
            modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            SectionCard(title = "خلاصه") {
                Text(formatDateTimeFa(createdAt), style = MaterialTheme.typography.labelMedium)
                Spacer(Modifier.height(6.dp))
                Text(summaryFa, style = MaterialTheme.typography.bodyMedium)
            }
            NoticeBox(LAB_NOTICE_FA)
            SectionCard(title = "شاخص‌ها") {
                metrics.forEach { (name, value, status) ->
                    MetricRow(
                        name = name,
                        valueText = value,
                        statusFa = status,
                        positive = value != null,
                    )
                }
            }
            SectionCard(title = "محدودیت‌های علمی") {
                limitations.forEach { BulletText(it) }
            }
            Button(onClick = onPrint, modifier = Modifier.fillMaxWidth()) { Text("چاپ / PDF") }
        }
    }
}

/** Small helper so the stored view state can be shown without re-running anything. */
fun stateLabelOf(state: String): String =
    ViewName.entries.firstOrNull { it.wire == state }?.labelFa ?: state

fun qualityLabelOf(status: String?): String? =
    status?.let { wire -> QUALITY_LABEL_FA.entries.firstOrNull { it.key.wire == wire }?.value }

fun captureStateLabelOf(state: String): String =
    STATE_LABEL_FA.entries.firstOrNull { it.key.wire == state }?.value ?: state
