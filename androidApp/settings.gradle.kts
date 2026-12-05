pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}

// Force every plugin (AGP, Chaquopy) to load in the settings class loader so
// that scripts can refer to them with the simple `plugins {}` id form.
plugins {
    id("com.android.application") version "8.7.3" apply false
    id("com.chaquo.python") version "17.2.0" apply false
}

rootProject.name = "ManjuTalk"
include(":app")
