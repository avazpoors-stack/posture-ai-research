package ir.postureai.android.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import ir.postureai.android.data.SessionSummary
import ir.postureai.android.ui.ScreenScaffold
import ir.postureai.android.ui.SectionCard
import ir.postureai.core.toPersianDigits

@Composable
fun HistoryScreen(
    sessions: List<SessionSummary>,
    onOpen: (String) -> Unit,
    onBack: () -> Unit,
) {
    ScreenScaffold(title = "گزارش‌های قبلی", onBack = onBack) { modifier ->
        if (sessions.isEmpty()) {
            Column(modifier.fillMaxSize().padding(16.dp)) {
                SectionCard(title = "هنوز گزارشی ذخیره نشده") {
                    Text(
                        "پس از ساخت گزارش، دکمهٔ «ذخیره در دستگاه» آن را در همین فهرست نگه می‌دارد.",
                        style = MaterialTheme.typography.bodyMedium,
                    )
                }
            }
        } else {
            LazyColumn(
                modifier = modifier.fillMaxSize().padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                items(sessions, key = { it.id }) { session ->
                    SectionCard(
                        modifier = Modifier.clickable { onOpen(session.id) },
                    ) {
                        Row(
                            Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(session.createdAtFa, style = MaterialTheme.typography.titleSmall)
                            Text(
                                "${toPersianDigits(session.evaluated)} از ${toPersianDigits(session.total)} شاخص",
                                style = MaterialTheme.typography.labelMedium,
                                color = MaterialTheme.colorScheme.primary,
                            )
                        }
                        Spacer(Modifier.height(4.dp))
                        Text(
                            "نماهای قابل پردازش: ${toPersianDigits(session.acceptedViews)} از ۳",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }
        }
    }
}
