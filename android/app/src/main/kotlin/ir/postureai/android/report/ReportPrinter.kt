package ir.postureai.android.report

import android.content.Context
import android.content.Intent
import android.print.PrintAttributes
import android.print.PrintManager
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.core.content.FileProvider
import java.io.File

/**
 * Report output.
 *
 * The report is HTML, exactly the document the research code renders. Printing
 * goes through a `WebView`, because the platform's own text rendering shapes
 * Persian correctly; drawing Persian text directly into a PDF canvas would break
 * the letter joining and the RTL order.
 *
 * "Save as PDF" is therefore the system print dialog's own option, which is
 * honest, works offline and needs no extra dependency.
 */
object ReportPrinter {

    private const val FONT_CSS = """
        <style>
          @font-face { font-family: 'Vazirmatn'; font-weight: 400;
                       src: url('file:///android_asset/fonts/Vazirmatn-Regular.ttf'); }
          @font-face { font-family: 'Vazirmatn'; font-weight: 700;
                       src: url('file:///android_asset/fonts/Vazirmatn-Bold.ttf'); }
          body { font-family: 'Vazirmatn', Tahoma, sans-serif; }
        </style>
    """

    /**
     * The stored HTML is left untouched (it is a parity artefact); this adds only
     * the bundled font so the printed page does not fall back to a Latin face.
     */
    fun withBundledFont(html: String): String =
        if (html.contains("</head>")) html.replace("</head>", FONT_CSS + "</head>") else html

    fun writeHtml(context: Context, html: String, id: String): File {
        val directory = File(context.filesDir, "reports").apply { mkdirs() }
        val file = File(directory, "$id.html")
        file.writeText(withBundledFont(html), Charsets.UTF_8)
        return file
    }

    /** Open the system print dialog; the user can pick "Save as PDF". */
    fun print(context: Context, html: String, jobName: String) {
        val webView = WebView(context)
        webView.settings.javaScriptEnabled = false
        webView.webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView, url: String) {
                val printManager = context.getSystemService(Context.PRINT_SERVICE) as PrintManager
                val adapter = view.createPrintDocumentAdapter(jobName)
                val attributes = PrintAttributes.Builder()
                    .setMediaSize(PrintAttributes.MediaSize.ISO_A4)
                    .setMinMargins(PrintAttributes.Margins(0, 0, 0, 0))
                    .build()
                printManager.print(jobName, adapter, attributes)
            }
        }
        webView.loadDataWithBaseURL("file:///android_asset/", withBundledFont(html), "text/html", "UTF-8", null)
    }

    /** Share the report file (no photograph is ever attached). */
    fun share(context: Context, html: String, id: String, subject: String) {
        val file = writeHtml(context, html, id)
        val uri = FileProvider.getUriForFile(context, context.packageName + ".fileprovider", file)
        val intent = Intent(Intent.ACTION_SEND).apply {
            type = "text/html"
            putExtra(Intent.EXTRA_SUBJECT, subject)
            putExtra(Intent.EXTRA_STREAM, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        context.startActivity(Intent.createChooser(intent, "اشتراک‌گذاری گزارش"))
    }

    /** Plain-text summary for messengers that cannot open an HTML attachment. */
    fun sharePlainText(context: Context, text: String) {
        val intent = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_TEXT, text)
        }
        context.startActivity(Intent.createChooser(intent, "اشتراک‌گذاری متن گزارش"))
    }
}
