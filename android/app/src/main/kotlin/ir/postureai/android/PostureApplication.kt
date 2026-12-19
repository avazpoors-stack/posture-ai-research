package ir.postureai.android

import android.app.Application
import android.content.Context
import ir.postureai.android.data.AppSettings
import ir.postureai.android.data.SessionStore
import ir.postureai.android.pose.PoseModelStore
import ir.postureai.android.vision.VisionModelStore
import ir.postureai.core.NullVisionModelGateway
import ir.postureai.core.VisionModelGateway

/**
 * Manual dependency container. Small and explicit on purpose: the deterministic
 * engine lives in `:core`, and everything here is an adapter around it.
 */
class AppContainer(context: Context) {
    val settings = AppSettings(context)
    val sessionStore = SessionStore(context)
    val poseModelStore = PoseModelStore(context)
    val visionModelStore = VisionModelStore(context)

    /** Formatting/presentation only; never consulted for a geometric number. */
    fun visionGateway(): VisionModelGateway = NullVisionModelGateway(
        descriptor = visionModelStore.descriptor(),
    )
}

class PostureApplication : Application() {
    lateinit var container: AppContainer
        private set

    override fun onCreate() {
        super.onCreate()
        container = AppContainer(this)
    }
}
