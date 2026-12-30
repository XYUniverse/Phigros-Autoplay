package app.phigrosautoplay

import android.content.Context
import android.view.View
import android.view.Gravity
import android.widget.FrameLayout
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.platform.ViewCompositionStrategy
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import top.yukonga.miuix.kmp.basic.Button
import top.yukonga.miuix.kmp.basic.ButtonDefaults
import top.yukonga.miuix.kmp.basic.Text
import top.yukonga.miuix.kmp.extra.SuperSwitch
import top.yukonga.miuix.kmp.theme.MiuixTheme
import top.yukonga.miuix.kmp.theme.darkColorScheme

/**
 * Miuix controls with a small View interop boundary.
 * Keeps the existing Activity/permission/plan callbacks and diagnostic Canvas intact.
 */
@Composable
private fun PhigrosTheme(content: @Composable () -> Unit) {
    MiuixTheme(
        colors = darkColorScheme(
            primary = Color(AppUi.ACCENT),
            onPrimary = Color.White,
            secondaryVariant = Color(AppUi.CONTROL),
            onSecondaryVariant = Color(AppUi.TEXT),
            disabledSecondaryVariant = Color(0xFF29292F),
            disabledOnSecondaryVariant = Color(AppUi.DISABLED),
            background = Color(AppUi.BACKGROUND),
            onBackground = Color(AppUi.TEXT),
            surface = Color(AppUi.SURFACE),
            onSurface = Color(AppUi.TEXT),
            surfaceVariant = Color(AppUi.SURFACE),
            onSurfaceVariantSummary = Color(AppUi.MUTED),
            dividerLine = Color(AppUi.LINE),
            outline = Color(AppUi.LINE)
        ),
        content = content
    )
}

private fun FrameLayout.installCompose(content: @Composable () -> Unit) {
    val host = ComposeView(context).apply {
        id = View.generateViewId()
        setViewCompositionStrategy(ViewCompositionStrategy.DisposeOnViewTreeLifecycleDestroyed)
        setContent { PhigrosTheme(content) }
    }
    addView(host, FrameLayout.LayoutParams(-1, -2, Gravity.CENTER_VERTICAL))
}

/** A real Miuix Button, with the Java callers' familiar enable/text API. */
class MiuixButton(context: Context, label: String, private val action: Runnable) : FrameLayout(context) {
    private var buttonLabel by mutableStateOf(label)
    private var active by mutableStateOf(true)
    private var bg by mutableStateOf(AppUi.CONTROL)
    private var fg by mutableStateOf(AppUi.TEXT)
    private var nav by mutableStateOf(false)

    init {
        clipChildren = false
        installCompose {
            val isRow = nav
            val ink = if (active) Color(fg) else Color(AppUi.DISABLED)
            Button(
                onClick = { if (active) action.run() },
                modifier = if (isRow) Modifier.fillMaxWidth() else Modifier,
                enabled = active,
                cornerRadius = if (isRow) 12.dp else 16.dp,
                minWidth = 0.dp,
                minHeight = 48.dp,
                colors = ButtonDefaults.buttonColors(
                    color = if (isRow) Color.Transparent else Color(bg),
                    disabledColor = if (isRow) Color.Transparent else Color(0xFF29292F)
                ),
                insideMargin = PaddingValues(horizontal = if (isRow) 3.dp else 7.dp, vertical = 8.dp)
            ) {
                if (isRow) {
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Text(buttonLabel, color = ink, fontSize = 16.sp, modifier = Modifier.weight(1f))
                        Spacer(Modifier.padding(horizontal = 4.dp))
                        Text("›", color = if (active) Color(AppUi.MUTED) else Color(AppUi.DISABLED),
                            fontSize = 24.sp)
                    }
                } else {
                    Text(buttonLabel, color = ink, fontSize = 14.sp, fontWeight = FontWeight.Medium,
                        textAlign = TextAlign.Center)
                }
            }
        }
    }

    fun setText(value: CharSequence?) { buttonLabel = value?.toString().orEmpty() }
    fun getText(): CharSequence = buttonLabel
    fun setColors(background: Int, foreground: Int) { bg = background; fg = foreground }
    fun navigationRow() { nav = true }
    override fun setEnabled(enabled: Boolean) { super.setEnabled(enabled); active = enabled }
}

/** Real animated Miuix SuperSwitch; preference storage stays in the existing Java callback. */
class MiuixSwitch(context: Context, private val label: String, initial: Boolean) : FrameLayout(context) {
    fun interface Listener { fun onCheckedChanged(view: MiuixSwitch, checked: Boolean) }
    private var value by mutableStateOf(initial)
    private var active by mutableStateOf(true)
    private var listener: Listener? = null

    init {
        installCompose {
            SuperSwitch(
                title = label,
                checked = value,
                onCheckedChange = { checked -> if (active) setChecked(checked) },
                enabled = active,
                modifier = Modifier.fillMaxWidth().heightIn(min = 54.dp),
                insideMargin = PaddingValues(horizontal = 3.dp, vertical = 12.dp)
            )
        }
    }

    fun isChecked(): Boolean = value
    fun setChecked(checked: Boolean) {
        if (value == checked) return
        value = checked
        listener?.onCheckedChanged(this, checked)
    }
    fun setOnCheckedChangeListener(callback: Listener?) { listener = callback }
    override fun setEnabled(enabled: Boolean) { super.setEnabled(enabled); active = enabled }
}
