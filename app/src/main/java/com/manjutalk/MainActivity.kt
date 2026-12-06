package com.manjutalk

import android.Manifest
import android.app.Activity
import android.content.pm.PackageManager
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.widget.AdapterView
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.SeekBar
import android.widget.Spinner
import android.widget.TextView
import android.widget.Toast
import com.manjutalk.tts.YukkuriTts
import java.io.File
import java.util.concurrent.Executors

/**
 * ゆっくり音声エンジン（自前フォルマント合成）の動作確認アプリ。
 * テキストを入力して再生・WAV 保存ができる。
 */
class MainActivity : Activity() {

    private val executor = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())

    private lateinit var textInput: EditText
    private lateinit var status: TextView
    private lateinit var playButton: Button
    private lateinit var saveButton: Button

    private var voice = "reimu"
    private var speed = 1.0f
    private var pitch = 0f
    private var emotion = "normal"
    private var strength = 0.7f

    private var lastWave: FloatArray? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val pad = (16 * resources.displayMetrics.density).toInt()
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(pad, pad, pad, pad)
            setBackgroundColor(Color.WHITE)
        }

        root.addView(TextView(this).apply {
            text = "ゆっくり音声エンジン（自前フォルマント合成）"
            textSize = 18f
            setTextColor(Color.BLACK)
            setPadding(0, 0, 0, pad / 2)
        })

        textInput = EditText(this).apply {
            setText("こんにちは、ゆっくりしていってね。")
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE
            minLines = 2
            setTextColor(Color.BLACK)
            setHint("例: [喜:0.9]やったー！[/喜]")
        }
        root.addView(textInput)

        // 声
        root.addView(label("声"))
        val voiceSpinner = Spinner(this).apply {
            adapter = ArrayAdapter(
                this@MainActivity,
                android.R.layout.simple_spinner_dropdown_item,
                listOf("れいむ（高め）", "まりさ（低め）"),
            )
            onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
                override fun onItemSelected(p: AdapterView<*>?, v: android.view.View?, pos: Int, id: Long) {
                    voice = if (pos == 0) "reimu" else "marisa"
                }
                override fun onNothingSelected(p: AdapterView<*>?) {}
            }
        }
        root.addView(voiceSpinner)

        // 感情
        root.addView(label("感情"))
        val emotionNames = listOf(
            "ふつう" to "normal", "喜" to "joy", "楽" to "fun", "怒" to "angry",
            "哀" to "sad", "照" to "shy", "困" to "troubled", "驚" to "surprised", "囁" to "whisper",
        )
        root.addView(Spinner(this).apply {
            adapter = ArrayAdapter(
                this@MainActivity,
                android.R.layout.simple_spinner_dropdown_item,
                emotionNames.map { it.first },
            )
            onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
                override fun onItemSelected(p: AdapterView<*>?, v: android.view.View?, pos: Int, id: Long) {
                    emotion = emotionNames[pos].second
                }
                override fun onNothingSelected(p: AdapterView<*>?) {}
            }
        })

        // 速度
        root.addView(label("速さ"))
        val speedValue = TextView(this).apply { setTextColor(Color.DKGRAY); text = "1.00x" }
        root.addView(speedValue)
        root.addView(SeekBar(this).apply {
            max = 20
            progress = 5
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(sb: SeekBar?, p: Int, fromUser: Boolean) {
                    speed = 0.5f + p * 0.05f
                    speedValue.text = String.format("%.2fx", speed)
                }
                override fun onStartTrackingTouch(sb: SeekBar?) {}
                override fun onStopTrackingTouch(sb: SeekBar?) {}
            })
        })

        // 音程
        root.addView(label("音程（半音）"))
        val pitchValue = TextView(this).apply { setTextColor(Color.DKGRAY); text = "+0" }
        root.addView(pitchValue)
        root.addView(SeekBar(this).apply {
            max = 24
            progress = 12
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(sb: SeekBar?, p: Int, fromUser: Boolean) {
                    pitch = (p - 12).toFloat()
                    pitchValue.text = String.format("%+.0f", pitch)
                }
                override fun onStartTrackingTouch(sb: SeekBar?) {}
                override fun onStopTrackingTouch(sb: SeekBar?) {}
            })
        })

        // 感情の強さ
        root.addView(label("感情の強さ"))
        val strengthValue = TextView(this).apply { setTextColor(Color.DKGRAY); text = "0.70" }
        root.addView(strengthValue)
        root.addView(SeekBar(this).apply {
            max = 100
            progress = 70
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(sb: SeekBar?, p: Int, fromUser: Boolean) {
                    strength = p / 100f
                    strengthValue.text = String.format("%.2f", strength)
                }
                override fun onStartTrackingTouch(sb: SeekBar?) {}
                override fun onStopTrackingTouch(sb: SeekBar?) {}
            })
        })

        // ボタン
        playButton = Button(this).apply {
            text = "再生"
            setOnClickListener { onPlay() }
        }
        root.addView(playButton)

        saveButton = Button(this).apply {
            text = "WAV 保存"
            setOnClickListener { onSave() }
        }
        root.addView(saveButton)

        status = TextView(this).apply {
            setTextColor(Color.DKGRAY)
            text = "テキストを入力して「再生」を押してください。\n" +
                "記法: あー / あ' / あ↑ / [速さ+30] / [音程+2] / [喜:0.9]…[/喜] / [声=まりさ]"
            setPadding(0, pad, 0, 0)
        }
        root.addView(status)

        setContentView(ScrollView(this).apply { addView(root) })
    }

    private fun label(text: String) = TextView(this).apply {
        this.text = text
        setTextColor(Color.BLACK)
        setPadding(0, (8 * resources.displayMetrics.density).toInt(), 0, 0)
    }

    private fun onPlay() {
        if (YukkuriTts.isPlaying) {
            YukkuriTts.stop()
            playButton.text = "再生"
            return
        }
        val text = textInput.text?.toString()?.takeIf { it.isNotBlank() } ?: return
        playButton.isEnabled = false
        status.text = "合成中..."

        executor.execute {
            try {
                val wave = YukkuriTts.synthesize(
                    text = text,
                    voice = voice,
                    speed = speed,
                    pitch = pitch,
                    emotion = emotion,
                    strength = strength,
                )
                lastWave = wave
                main.post {
                    playButton.isEnabled = true
                    playButton.text = "停止"
                    status.text = String.format(
                        "合成完了: %.2f 秒 (%d Hz, %d サンプル)",
                        wave.size / 22050f, 22050, wave.size,
                    )
                    YukkuriTts.play(wave) {
                        playButton.text = "再生"
                    }
                }
            } catch (e: Throwable) {
                main.post {
                    playButton.isEnabled = true
                    status.text = "合成に失敗しました: ${e.message}"
                }
            }
        }
    }

    private fun onSave() {
        val wave = lastWave
        if (wave == null) {
            Toast.makeText(this, "先に「再生」で合成してください", Toast.LENGTH_SHORT).show()
            return
        }
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q &&
            checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE) != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.WRITE_EXTERNAL_STORAGE), 1)
            return
        }
        executor.execute {
            try {
                val dir = File(getExternalFilesDir(null) ?: filesDir, "tts")
                dir.mkdirs()
                val file = File(dir, "yukkuri_${System.currentTimeMillis()}.wav")
                WavWriter.write(file, wave, 22050)
                main.post {
                    status.text = "保存しました:\n${file.absolutePath}"
                    Toast.makeText(this, "WAV を保存しました", Toast.LENGTH_LONG).show()
                }
            } catch (e: Throwable) {
                main.post { status.text = "保存に失敗しました: ${e.message}" }
            }
        }
    }
}
