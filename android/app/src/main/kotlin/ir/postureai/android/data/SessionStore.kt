package ir.postureai.android.data

import android.content.Context
import ir.postureai.core.formatDateTimeFa
import kotlinx.serialization.json.Json
import java.io.File

/**
 * Local, file-based session store. No database, no network, no account.
 *
 * Files live in the app's private storage, are excluded from backup and can be
 * deleted from Settings. Files are written atomically (temp file + rename) so a
 * killed process cannot leave a half-written report behind.
 */
class SessionStore(context: Context) {
    private val directory = File(context.filesDir, "sessions").apply { mkdirs() }
    private val json = Json { prettyPrint = true; ignoreUnknownKeys = true }

    fun save(record: SessionRecord): File {
        val target = File(directory, "${record.id}.json")
        val temporary = File(directory, "${record.id}.json.tmp")
        temporary.writeText(json.encodeToString(SessionRecord.serializer(), record), Charsets.UTF_8)
        if (target.exists()) target.delete()
        check(temporary.renameTo(target)) { "could not store the session" }
        return target
    }

    fun load(id: String): SessionRecord? {
        val file = File(directory, "$id.json")
        if (!file.isFile) return null
        return try {
            json.decodeFromString(SessionRecord.serializer(), file.readText(Charsets.UTF_8))
        } catch (error: Exception) {
            null
        }
    }

    fun list(): List<SessionSummary> =
        directory.listFiles { file -> file.extension == "json" }
            ?.mapNotNull { file ->
                load(file.nameWithoutExtension)?.let { record ->
                    SessionSummary(
                        id = record.id,
                        createdAtFa = formatDateTimeFa(record.createdAt),
                        evaluated = record.coverage["evaluated"] ?: 0,
                        total = record.coverage["total"] ?: record.metrics.size,
                        acceptedViews = record.views.count { it.state == "ACCEPTED" },
                    )
                }
            }
            ?.sortedByDescending { it.id }
            ?: emptyList()

    fun delete(id: String) {
        File(directory, "$id.json").delete()
    }

    fun deleteAll() {
        directory.listFiles()?.forEach { it.delete() }
    }

    fun count(): Int = directory.listFiles { file -> file.extension == "json" }?.size ?: 0
}
