import java.util.Properties

plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

// ---------------------------------------------------------------------------
// Signing.  The keystore is NEVER committed: CI provides the values through
// environment variables (backed by repository secrets).  For a local build put
// storeFile/storePassword/keyAlias/keyPassword into androidApp/keystore.properties.
// ---------------------------------------------------------------------------
val props = Properties()
val propsFile = rootProject.file("keystore.properties")
if (propsFile.exists()) propsFile.inputStream().use { props.load(it) }

fun secret(envName: String, propName: String): String? =
    System.getenv(envName) ?: props.getProperty(propName)

val storeFileName = secret("MANJUTALK_KEYSTORE_FILE", "storeFile")
val storePasswordValue = secret("MANJUTALK_STORE_PASSWORD", "storePassword")
val keyAliasValue = secret("MANJUTALK_KEY_ALIAS", "keyAlias")
val keyPasswordValue = secret("MANJUTALK_KEY_PASSWORD", "keyPassword")
val hasSigning = storeFileName != null && storePasswordValue != null &&
    keyAliasValue != null && keyPasswordValue != null &&
    file(storeFileName).exists()

val appVersionName = System.getenv("MANJUTALK_VERSION") ?: "0.1.0"
val appVersionCode = System.getenv("MANJUTALK_VERSION_CODE")?.toIntOrNull() ?: 1

android {
    namespace = "com.manjutalk.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.manjutalk.app"
        minSdk = 24              // Chaquopy requirement
        targetSdk = 35
        versionCode = appVersionCode
        versionName = appVersionName

        ndk {
            // 32-bit ABIs need Python 3.11 (see chaquopy.defaultConfig.version).
            abiFilters += listOf("arm64-v8a", "armeabi-v7a")
        }
    }

    signingConfigs {
        if (hasSigning) {
            create("release") {
                storeFile = file(storeFileName!!)
                storePassword = storePasswordValue
                keyAlias = keyAliasValue
                keyPassword = keyPasswordValue
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            isShrinkResources = false
            if (hasSigning) signingConfig = signingConfigs.getByName("release")
        }
        debug {
            applicationIdSuffix = ".debug"
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    packaging {
        jniLibs { useLegacyPackaging = true }
    }

    androidResources {
        noCompress += listOf("wav")
    }
}

chaquopy {
    defaultConfig {
        version = "3.11"
        // Python used by the build machine (Chaquopy's buildPython).
        // Override with -PbuildPython=/path/to/python3 if needed.
        val localPython = (findProperty("buildPython") as String?)
            ?: System.getenv("CHAQUOPY_BUILD_PYTHON")
            ?: "/usr/bin/python3"
        buildPython(localPython)
        pip {
            // numpy only: scipy has no Android wheels, so the engine ships a
            // pure-NumPy IIR implementation (manjutalk/dsp.py).
            install("numpy")
        }
    }
    sourceSets {
        getByName("main") {
            srcDirs(listOf("src/main/python"))
        }
    }
}
