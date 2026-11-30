package com.wj.smsforwarder

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * 联调用的"模拟短信"入口，走与真实短信完全相同的处理与转发链路
 * （同样受总开关/验证码过滤/去重约束）：
 *
 * adb shell am broadcast -a com.wj.smsforwarder.SIMULATE_SMS \
 *   --es from 10086 --es body "【测试】您的验证码是654321，10分钟内有效"
 *
 * Android enforces the manifest DUMP permission before dispatch.
 */
class TestSmsReceiver : BroadcastReceiver() {

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != ACTION) return
        val from = intent.getStringExtra("from") ?: "10086"
        val body = intent.getStringExtra("body")
            ?: "【测试】您的验证码是654321，10分钟内有效"
        SmsHandler.process(context, from, body, System.currentTimeMillis(), goAsync())
    }

    companion object {
        const val ACTION = "com.wj.smsforwarder.SIMULATE_SMS"
    }
}
