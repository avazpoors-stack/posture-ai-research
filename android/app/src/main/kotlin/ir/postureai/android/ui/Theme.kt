package ir.postureai.android.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.sp
import ir.postureai.android.R

/** Vazirmatn is bundled (SIL Open Font License) so Persian reads correctly everywhere. */
val Vazirmatn = FontFamily(
    Font(R.font.vazirmatn_regular, FontWeight.Normal),
    Font(R.font.vazirmatn_medium, FontWeight.Medium),
    Font(R.font.vazirmatn_bold, FontWeight.Bold),
)

private val LightColors = lightColorScheme(
    primary = Color(0xFF0F766E),
    onPrimary = Color.White,
    primaryContainer = Color(0xFFCCFBF1),
    onPrimaryContainer = Color(0xFF042F2E),
    secondary = Color(0xFF0E7490),
    onSecondary = Color.White,
    background = Color(0xFFF7F7F5),
    onBackground = Color(0xFF111827),
    surface = Color.White,
    onSurface = Color(0xFF111827),
    surfaceVariant = Color(0xFFEFF1F0),
    onSurfaceVariant = Color(0xFF4B5563),
    error = Color(0xFFB91C1C),
    onError = Color.White,
)

private val DarkColors = darkColorScheme(
    primary = Color(0xFF5EEAD4),
    onPrimary = Color(0xFF042F2E),
    primaryContainer = Color(0xFF115E59),
    onPrimaryContainer = Color(0xFFCCFBF1),
    secondary = Color(0xFF67E8F9),
    background = Color(0xFF0B1220),
    onBackground = Color(0xFFE5E7EB),
    surface = Color(0xFF111827),
    onSurface = Color(0xFFE5E7EB),
    surfaceVariant = Color(0xFF1F2937),
    onSurfaceVariant = Color(0xFFD1D5DB),
    error = Color(0xFFFCA5A5),
)

private fun typography(): Typography {
    val base = Typography()
    fun style(baseStyle: TextStyle, size: Int, weight: FontWeight = FontWeight.Normal) =
        baseStyle.copy(fontFamily = Vazirmatn, fontSize = size.sp, fontWeight = weight, lineHeight = (size * 1.75).sp)

    return Typography(
        displaySmall = style(base.displaySmall, 30, FontWeight.Bold),
        headlineMedium = style(base.headlineMedium, 24, FontWeight.Bold),
        headlineSmall = style(base.headlineSmall, 21, FontWeight.Bold),
        titleLarge = style(base.titleLarge, 19, FontWeight.Bold),
        titleMedium = style(base.titleMedium, 16, FontWeight.Medium),
        titleSmall = style(base.titleSmall, 15, FontWeight.Medium),
        bodyLarge = style(base.bodyLarge, 15),
        bodyMedium = style(base.bodyMedium, 14),
        bodySmall = style(base.bodySmall, 12),
        labelLarge = style(base.labelLarge, 14, FontWeight.Medium),
        labelMedium = style(base.labelMedium, 12, FontWeight.Medium),
        labelSmall = style(base.labelSmall, 11),
    )
}

@Composable
fun PostureTheme(darkTheme: Boolean = isSystemInDarkTheme(), content: @Composable () -> Unit) {
    val colors = if (darkTheme) DarkColors else LightColors
    CompositionLocalProvider(LocalLayoutDirection provides LayoutDirection.Rtl) {
        MaterialTheme(colorScheme = colors, typography = typography(), content = content)
    }
}
