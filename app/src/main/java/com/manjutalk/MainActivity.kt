package com.manjutalk

import android.app.Activity
import android.os.Bundle

/**
 * 最小構成の真っ白画面アプリ。
 * 何も表示しない（白画面）だけの Activity。
 */
class MainActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // 真っ白な画面（何も表示しない）
    }
}
