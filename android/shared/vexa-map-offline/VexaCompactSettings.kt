package ru.vexa.offline

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

// Scoped to settings; never override the app-wide navigator or order typography.
val LocalVexaCompactSettings = compositionLocalOf { false }

@Composable
fun VexaCompactSettings(content: @Composable () -> Unit) {
    val t = MaterialTheme.typography
    CompositionLocalProvider(LocalVexaCompactSettings provides true) {
        MaterialTheme(typography = t.copy(
            headlineLarge = t.headlineLarge.copy(fontSize = 20.sp, lineHeight = 25.sp),
            headlineMedium = t.headlineMedium.copy(fontSize = 20.sp, lineHeight = 25.sp),
            headlineSmall = t.headlineSmall.copy(fontSize = 18.sp, lineHeight = 23.sp),
            titleLarge = t.titleLarge.copy(fontSize = 20.sp, lineHeight = 25.sp),
            titleMedium = t.titleMedium.copy(fontSize = 15.sp, lineHeight = 19.sp),
            titleSmall = t.titleSmall.copy(fontSize = 13.sp, lineHeight = 17.sp),
            bodyLarge = t.bodyLarge.copy(fontSize = 14.sp, lineHeight = 18.sp),
            bodyMedium = t.bodyMedium.copy(fontSize = 13.sp, lineHeight = 17.sp),
            bodySmall = t.bodySmall.copy(fontSize = 12.sp, lineHeight = 15.sp),
            labelLarge = t.labelLarge.copy(fontSize = 13.sp, lineHeight = 17.sp),
            labelMedium = t.labelMedium.copy(fontSize = 12.sp, lineHeight = 15.sp),
            labelSmall = t.labelSmall.copy(fontSize = 11.sp, lineHeight = 14.sp)
        )) { ProvideTextStyle(MaterialTheme.typography.bodyMedium, content = content) }
    }
}

@Composable
fun VexaSettingsSlider(value: Float, onValueChange: (Float) -> Unit,
    modifier: Modifier = Modifier, valueRange: ClosedFloatingPointRange<Float> = 0f..1f,
    steps: Int = 0, onValueChangeFinished: (() -> Unit)? = null) {
    // Keep an accessible touch area, remove excess outer padding only.
    val compact = LocalVexaCompactSettings.current
    Slider(value = value, onValueChange = onValueChange,
        modifier = if (compact) modifier.fillMaxWidth().heightIn(min = 48.dp) else modifier,
        valueRange = valueRange, steps = steps, onValueChangeFinished = onValueChangeFinished)
}
