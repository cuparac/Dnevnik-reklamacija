allprojects {
    repositories {
        google()
        mavenCentral()
    }
}

val newBuildDir: Directory =
    rootProject.layout.buildDirectory
        .dir("../../build")
        .get()
rootProject.layout.buildDirectory.value(newBuildDir)

subprojects {
    val newSubprojectBuildDir: Directory = newBuildDir.dir(project.name)
    project.layout.buildDirectory.value(newSubprojectBuildDir)
}
subprojects {
    project.evaluationDependsOn(":app")
}

tasks.register<Delete>("clean") {
    delete(rootProject.layout.buildDirectory)
}

// Android lint se ruši na fajlu ExifDataCopier.java iz biblioteke image_picker (greška u lint-u, AGP 9.3.1).
// Preskače se samo za tu biblioteku; naša aplikacija se i dalje proverava. Ukloniti posle nove verzije.
gradle.projectsEvaluated {
    findProject(":image_picker_android")?.tasks?.matching { it.name.startsWith("lintVital") }?.configureEach { enabled = false }
}
