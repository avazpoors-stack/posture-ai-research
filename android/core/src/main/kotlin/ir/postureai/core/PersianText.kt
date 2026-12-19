/* Ported from src/posture_ai/lab/report_generator.py (digit mapping, Jalali
 * conversion, `format_datetime_fa`) so the Android report reads exactly like the
 * Python one: Persian digits, an isolated number cell, a Jalali timestamp.
 */
package ir.postureai.core

import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter

private const val PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"

/** Replace ASCII digits with Persian ones, leaving everything else untouched. */
fun toPersianDigits(value: String): String =
    value.map { if (it in '0'..'9') PERSIAN_DIGITS[it - '0'] else it }.joinToString("")

fun toPersianDigits(number: Int): String = toPersianDigits(number.toString())

/** Durations and byte counts are `Long`; the same digits, no truncation. */
fun toPersianDigits(number: Long): String = toPersianDigits(number.toString())

private val GREGORIAN_DAYS_IN_MONTH = intArrayOf(0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)

/** Convert a Gregorian date to the Jalali calendar (arithmetic, no tables). */
fun gregorianToJalali(year: Int, month: Int, day: Int): Triple<Int, Int, Int> {
    require(month in 1..12 && day in 1..31) { "invalid gregorian date" }
    val gy2 = if (month > 2) year + 1 else year
    var days = 355_666L +
        365L * year +
        (gy2 + 3) / 4 -
        (gy2 + 99) / 100 +
        (gy2 + 399) / 400 +
        day +
        GREGORIAN_DAYS_IN_MONTH[month - 1]
    var jy = -1595 + 33 * (days / 12_053)
    days %= 12_053
    jy += 4 * (days / 1_461)
    days %= 1_461
    if (days > 365) {
        jy += (days - 1) / 365
        days = (days - 1) % 365
    }
    val jm: Long
    val jd: Long
    if (days < 186) {
        jm = 1 + days / 31
        jd = 1 + days % 31
    } else {
        jm = 7 + (days - 186) / 30
        jd = 1 + (days - 186) % 30
    }
    return Triple(jy.toInt(), jm.toInt(), jd.toInt())
}

/**
 * ISO timestamp -> readable Jalali date and local time with Persian digits.
 * Mirrors `format_datetime_fa`: the timestamp is converted to the device clock
 * (the operator's local time), exactly as the Python CLI does.
 */
fun formatDateTimeFa(value: String, zone: ZoneId = ZoneId.systemDefault()): String {
    if (value.isEmpty()) return "—"
    val parsed: ZonedDateTime = parseIsoDateTime(value, zone) ?: return value
    val (jy, jm, jd) = gregorianToJalali(parsed.year, parsed.monthValue, parsed.dayOfMonth)
    val text = buildString {
        append(jy.toString().padStart(4, '0'))
        append('/')
        append(jm.toString().padStart(2, '0'))
        append('/')
        append(jd.toString().padStart(2, '0'))
        append(" · ")
        append(parsed.hour.toString().padStart(2, '0'))
        append(':')
        append(parsed.minute.toString().padStart(2, '0'))
    }
    return toPersianDigits(text)
}

private val ISO_DATE_TIME_FORMATTERS: List<DateTimeFormatter> = listOf(
    DateTimeFormatter.ISO_OFFSET_DATE_TIME,
    DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss"),
    DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm"),
    DateTimeFormatter.ofPattern("yyyy-MM-dd"),
)

/** Accepts the ISO shapes `datetime.fromisoformat` does, in local or UTC offset form. */
fun parseIsoDateTime(value: String, zone: ZoneId = ZoneId.systemDefault()): ZonedDateTime? {
    val text = value.trim().replace(' ', 'T').replace("Z", "+00:00")
    for (formatter in ISO_DATE_TIME_FORMATTERS) {
        try {
            return OffsetDateTime.parse(text, formatter).atZoneSameInstant(zone)
        } catch (_: Exception) {
            // try the next shape
        }
        try {
            return java.time.LocalDateTime.parse(text, formatter).atZone(zone)
        } catch (_: Exception) {
            // try the next shape
        }
    }
    return try {
        java.time.Instant.parse(text).atZone(zone)
    } catch (_: Exception) {
        null
    }
}

/** ISO-8601 UTC timestamp with second precision, like `datetime.now(timezone.utc).isoformat(timespec="seconds")`. */
fun nowIsoSeconds(): String =
    OffsetDateTime.now(ZoneId.of("UTC")).format(DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss'+00:00'"))

/**
 * Python `_fmt` from report_generator.py: three decimals, trailing zeros
 * stripped, never an empty string.
 */
fun formatMetricValue(value: Double): String {
    var text = formatFixed(value, 3)
    while (text.endsWith("0")) text = text.dropLast(1)
    if (text.endsWith(".")) text = text.dropLast(1)
    return text.ifEmpty { "0" }
}

/** `html.escape(value, quote=True)` — the escaping the Python report applies. */
fun escapeHtml(value: String): String = buildString(value.length + 16) {
    for (ch in value) {
        when (ch) {
            '&' -> append("&amp;")
            '<' -> append("&lt;")
            '>' -> append("&gt;")
            '"' -> append("&quot;")
            '\'' -> append("&#x27;")
            else -> append(ch)
        }
    }
}

/** Persian list joining: "الف، ب و ج" (mirrors aggregator._join_fa). */
fun joinFa(parts: List<String>): String = when {
    parts.isEmpty() -> ""
    parts.size == 1 -> parts[0]
    else -> parts.dropLast(1).joinToString("، ") + " و " + parts.last()
}
