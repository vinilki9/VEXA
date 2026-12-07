package ru.vexa.client

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import kotlin.math.hypot
import kotlin.math.pow

/** Decorative map overlay. No pointer handler, so the map remains interactive. */
@Composable
internal fun PassengerSearchPulse(modifier: Modifier = Modifier) {
    val owner = LocalLifecycleOwner.current
    var resumed by remember(owner) { mutableStateOf(owner.lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) }
    DisposableEffect(owner) {
        val observer = LifecycleEventObserver { _, _ ->
            resumed = owner.lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)
        }
        owner.lifecycle.addObserver(observer)
        onDispose { owner.lifecycle.removeObserver(observer) }
    }
    if (resumed) SearchPulseAnimation(modifier)
}

@Composable
private fun SearchPulseAnimation(modifier: Modifier) {
    val transition = rememberInfiniteTransition(label = "Поиск машины")
    val phase by transition.animateFloat(
        initialValue = 0f, targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(3000, easing = LinearEasing), RepeatMode.Restart),
        label = "Бирюзовый импульс")
    Canvas(modifier) {
        if (size.minDimension <= 0f) return@Canvas
        val radiusToCorner = hypot(size.width / 2f, size.height / 2f)
        val turquoise = Color(0xFF91F4E4)
        clipRect {
            // Two overlapping expanding clouds, each fading before its next cycle.
            repeat(2) { wave ->
                val progress = (phase + wave * 0.5f) % 1f
                val radius = radiusToCorner * 1.65f * progress.coerceAtLeast(0.001f)
                val opacity = (1f - progress).pow(1.4f) * 0.40f
                drawCircle(
                    brush = Brush.radialGradient(
                        0f to turquoise.copy(alpha = opacity * 0.22f),
                        0.55f to turquoise.copy(alpha = opacity * 0.58f),
                        0.78f to turquoise.copy(alpha = opacity),
                        1f to turquoise.copy(alpha = 0f),
                        center = center, radius = radius),
                    radius = radius, center = center)
            }
        }
    }
}
