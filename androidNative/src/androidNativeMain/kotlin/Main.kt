@file:OptIn(
    kotlin.experimental.ExperimentalNativeApi::class,
    kotlinx.cinterop.ExperimentalForeignApi::class,
    kotlinx.cinterop.UnsafeNumber::class,
    androidx.compose.ui.ExperimentalComposeUiApi::class,
    androidx.compose.ui.InternalComposeUiApi::class,
)

package com.luckin.clone

import androidx.compose.runtime.remember
import androidx.compose.ui.internal.AndroidJni
import androidx.compose.ui.window.ComposeNativeActivity
import kotlin.native.CName
import kotlinx.cinterop.COpaquePointer
import kotlinx.cinterop.CPointer
import kotlinx.cinterop.pointed
import platform.android.ANativeActivity
import platform.posix.size_t

@CName("ANativeActivity_onCreate")
fun onCreate(activity: CPointer<ANativeActivity>, saved: COpaquePointer?, size: size_t) {
    ComposeNativeActivity(activity, saved, size.toLong()) {
        val benchmark = remember(activity) {
            AndroidJni.withEnv {
                val intent = call(activity.pointed.clazz, "getIntent", "()Landroid/content/Intent;")
                boolean(intent, "getBooleanExtra", "(Ljava/lang/String;Z)Z", "benchmark", false)
            } == true
        }
        App(benchmark) {
            AndroidJni.withEnv { void(activity.pointed.clazz, "reportFullyDrawn", "()V") }
        }
    }
}
