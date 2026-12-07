package ru.vexa.offline

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp

/** Decorative recessed groove: shadow at the top, warm highlight at the bottom. */
@Composable
fun VexaInsetDivider(modifier: Modifier = Modifier) {
    Box(
        modifier = modifier
            .fillMaxWidth()
            .height(3.dp)
            .clip(RoundedCornerShape(1.dp))
            .background(
                Brush.verticalGradient(
                    *arrayOf(
                        0f to Color(0xFF492507),
                        0.28f to Color(0xFF8C410E),
                        0.66f to Color(0xFFE88B2D),
                        1f to Color(0xFFFFBB70)
                    )
                )
            )
    )
}
