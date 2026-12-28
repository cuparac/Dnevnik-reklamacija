package rs.mj.dnevnik_reklamacija

import android.content.pm.ApplicationInfo
import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.ImageDecoder
import android.graphics.pdf.PdfRenderer
import android.os.Bundle
import android.os.ParcelFileDescriptor
import android.view.WindowManager
import io.flutter.embedding.android.FlutterFragmentActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.concurrent.Executors
import kotlin.math.max
import kotlin.math.roundToInt

class MainActivity : FlutterFragmentActivity() {
    private val rad = Executors.newSingleThreadExecutor()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // podaci kupaca se ne vide u spisku otvorenih aplikacija i ne mogu da se slikaju sa ekrana
        if (applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE == 0) {
            window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        }
    }

    override fun onDestroy() {
        rad.shutdown()
        super.onDestroy()
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "dnevnik/dokument").setMethodCallHandler { poziv, odgovor ->
            val posao: (() -> Any?)? = when (poziv.method) {
                "strane" -> ({ strane(poziv.arguments as ByteArray) })
                "slika" -> ({ slika(File(poziv.argument<String>("putanja")!!), poziv.argument<Int>("px")!!, poziv.argument<Boolean>("zadrzi")!!) })
                else -> null
            }
            if (posao == null) {
                odgovor.notImplemented()
                return@setMethodCallHandler
            }
            rad.execute {
                val r = runCatching(posao)
                runOnUiThread { r.fold({ odgovor.success(it) }, { odgovor.error("fajl", it.javaClass.simpleName, null) }) }
            }
        }
    }

    /** Smanjena i ispravno okrenuta slika kao JPEG; podatke o snimanju dodaje snimanje.dart. Privremeni fajl se briše. */
    private fun slika(fajl: File, px: Int, zadrzi: Boolean): ByteArray? {
        try {
            if (!zadrzi) return null
            val bitmapa = ImageDecoder.decodeBitmap(ImageDecoder.createSource(fajl)) { dekoder, info, _ ->
                dekoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
                val odnos = px.toDouble() / max(info.size.width, info.size.height)
                if (odnos < 1) {
                    dekoder.setTargetSize(
                        max(1, (info.size.width * odnos).roundToInt()), max(1, (info.size.height * odnos).roundToInt()))
                }
            }
            return ByteArrayOutputStream().also { bitmapa.compress(Bitmap.CompressFormat.JPEG, 85, it) }.toByteArray()
        } finally {
            if (fajl.canonicalPath.startsWith(cacheDir.canonicalPath)) fajl.delete()
        }
    }

    /** Strane PDF-a kao slike. PdfRenderer traži fajl, pa se on briše čim se otvori. */
    private fun strane(pdf: ByteArray): List<ByteArray> {
        val fajl = File.createTempFile("dokument", ".pdf", cacheDir)
        try {
            fajl.writeBytes(pdf)
            PdfRenderer(ParcelFileDescriptor.open(fajl, ParcelFileDescriptor.MODE_READ_ONLY)).use { dokument ->
                fajl.delete()
                return (0 until minOf(dokument.pageCount, 30)).map { n ->
                    dokument.openPage(n).use { strana ->
                        val sirina = 1240
                        val b = Bitmap.createBitmap(sirina, sirina * strana.height / strana.width, Bitmap.Config.ARGB_8888)
                        b.eraseColor(Color.WHITE)
                        strana.render(b, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                        ByteArrayOutputStream().also { b.compress(Bitmap.CompressFormat.PNG, 100, it) }.toByteArray()
                    }
                }
            }
        } finally {
            fajl.delete()
        }
    }
}
