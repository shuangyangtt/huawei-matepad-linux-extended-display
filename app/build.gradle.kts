plugins {
    id("com.android.application")
}

android {
    namespace = "app.padscreen"
    compileSdk = 37

    defaultConfig {
        applicationId = "app.padscreen"
        minSdk = 26
        targetSdk = 36
        versionCode = 2
        versionName = "1.5"
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
            // 只装在自己的平板上，debug 签名即可
            signingConfig = signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}
