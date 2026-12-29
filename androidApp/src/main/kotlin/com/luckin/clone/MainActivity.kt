package com.luckin.clone

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val benchmark = intent.getBooleanExtra("benchmark", false)
        setContent {
            App(benchmark, ::reportFullyDrawn)
        }
    }
}
