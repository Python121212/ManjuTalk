plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.manjutalk"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.manjutalk"
        minSdk = 24
        targetSdk = 34
        // CI では VERSION_CODE 環境変数（GitHub run number）で自動採番
        versionCode = (System.getenv("VERSION_CODE") ?: "1").toIntOrNull() ?: 1
        versionName = "1.0.0"
    }

    // リリース署名（GitHub Secrets が設定されている場合のみ実キーストアを使用）
    // ワークフローは KEYSTORE_BASE64 を app/release.keystore にデコードする
    val hasReleaseKey = !(System.getenv("KEYSTORE_BASE64") ?: "").isBlank()
    signingConfigs {
        if (hasReleaseKey) {
            create("release") {
                storeFile = file("release.keystore")
                storeType = System.getenv("KEYSTORE_TYPE") ?: "PKCS12"
                storePassword = System.getenv("KEYSTORE_PASSWORD")
                keyAlias = System.getenv("KEY_ALIAS")
                keyPassword = System.getenv("KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            // Secrets 未設定時はデバッグ署名を直接使用（initWith だとキーストア未生成で検証失敗するため）
            signingConfig = if (hasReleaseKey) {
                signingConfigs.getByName("release")
            } else {
                signingConfigs.getByName("debug")
            }
            isMinifyEnabled = false
            isShrinkResources = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
}
