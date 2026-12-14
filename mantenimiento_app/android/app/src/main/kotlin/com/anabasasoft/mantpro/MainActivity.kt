// SPDX-License-Identifier: AGPL-3.0-or-later
//
// MantPro - Sistema de Mantenimiento Preventivo
// Copyright (C) 2026 Daniel Serrano Armenta (AnabasaSoft) <anabasasoft@gmail.com>
// https://github.com/AnabasaSoft/MantPro
//
// Este programa es software libre: puedes redistribuirlo y/o modificarlo bajo
// los términos de la Licencia Pública General Affero de GNU publicada por la
// Free Software Foundation, ya sea la versión 3 de la Licencia o (a tu
// elección) cualquier versión posterior.
//
// Este programa se distribuye con la esperanza de que sea útil, pero SIN
// NINGUNA GARANTÍA; ni siquiera la garantía implícita de COMERCIABILIDAD o
// IDONEIDAD PARA UN PROPÓSITO PARTICULAR. Consulta la Licencia Pública
// General Affero de GNU para más detalles.
//
// Deberías haber recibido una copia de la Licencia Pública General Affero de
// GNU junto con este programa. Si no, consulta <https://www.gnu.org/licenses/>.

package com.anabasasoft.mantpro

import android.app.PendingIntent
import android.content.Intent
import android.content.IntentFilter
import android.net.Uri
import android.nfc.NdefMessage
import android.nfc.NdefRecord
import android.nfc.NfcAdapter
import android.nfc.Tag
import android.nfc.tech.Ndef
import android.nfc.tech.NdefFormatable
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.core.content.FileProvider
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.File

/**
 * Además de la actividad de Flutter, instala las actualizaciones descargadas
 * desde la app (canal "mantpro/actualizador"): abre el instalador de Android
 * con el APK. Si la app aún no tiene permiso para instalar aplicaciones,
 * abre antes esa pantalla de ajustes y, al volver con el permiso concedido,
 * lanza la instalación sola.
 */
class MainActivity : FlutterActivity() {
    private var apkPendiente: File? = null

    // NFC: etiqueta leída que Dart aún no ha recogido, canal y grabación en curso
    private var etiquetaPendiente: String? = null
    private var canalNfc: MethodChannel? = null
    @Volatile private var grabacionPendiente: MethodChannel.Result? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Al restaurar la actividad tras matar el proceso, Android vuelve a entregar
        // el intent original: la etiqueta ya se trató entonces.
        if (savedInstanceState == null) tratarIntent(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        tratarIntent(intent)
    }

    /** Guarda el texto de una etiqueta NFC de MantPro recibida por NDEF_DISCOVERED. */
    private fun tratarIntent(intent: Intent?) {
        if (intent == null || intent.action != NfcAdapter.ACTION_NDEF_DISCOVERED) return
        if (intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return
        var texto: String? = intent.data?.toString()
        if (texto == null) {
            @Suppress("DEPRECATION")
            val mensajes = intent.getParcelableArrayExtra(NfcAdapter.EXTRA_NDEF_MESSAGES)
            val registro = (mensajes?.firstOrNull() as? NdefMessage)?.records?.firstOrNull()
            texto = registro?.toUri()?.toString()
        }
        // Solo se vacía el intent si era de una etiqueta (los demás los pueden leer los plugins)
        setIntent(Intent())
        if (texto != null) {
            etiquetaPendiente = texto
            canalNfc?.invokeMethod("hayEtiqueta", null)
        }
    }

    /** Responde a la grabación pendiente (una sola vez, siempre en el hilo principal). */
    private fun responderGrabacion(resultado: String) {
        runOnUiThread {
            val r = grabacionPendiente ?: return@runOnUiThread
            grabacionPendiente = null
            try {
                NfcAdapter.getDefaultAdapter(this)?.disableReaderMode(this)
            } catch (e: Exception) {
            }
            r.success(resultado)
        }
    }

    /** Escribe [texto] como registro URI en la etiqueta [tag] y devuelve el resultado. */
    private fun escribirEtiqueta(tag: Tag, texto: String, bloquear: Boolean): String {
        val mensaje = NdefMessage(NdefRecord.createUri(texto))
        var ndef: Ndef? = null
        var formateable: NdefFormatable? = null
        try {
            ndef = Ndef.get(tag)
            if (ndef != null) {
                ndef.connect()
                if (!ndef.isWritable) return "solo_lectura"
                if (ndef.maxSize < mensaje.byteArrayLength) return "sin_espacio"
                ndef.writeNdefMessage(mensaje)
                if (!bloquear) return "ok"
                return if (ndef.canMakeReadOnly() && ndef.makeReadOnly()) "bloqueada" else "bloqueo_fallido"
            }
            formateable = NdefFormatable.get(tag)
            if (formateable != null) {
                formateable.connect()
                if (bloquear) {
                    formateable.formatReadOnly(mensaje)
                    return "bloqueada"
                }
                formateable.format(mensaje)
                return "ok"
            }
            return "no_compatible"
        } catch (e: Exception) {
            return "error"
        } finally {
            try { ndef?.close() } catch (e: Exception) {}
            try { formateable?.close() } catch (e: Exception) {}
        }
    }

    /** Anula la grabación en curso, si la hay. */
    private fun cancelarGrabacion() {
        try {
            NfcAdapter.getDefaultAdapter(this)?.disableReaderMode(this)
        } catch (e: Exception) {
        }
        val r = grabacionPendiente ?: return
        grabacionPendiente = null
        r.success("cancelado")
    }

    private fun iniciarGrabacion(texto: String, bloquear: Boolean, resultado: MethodChannel.Result) {
        val adaptador = NfcAdapter.getDefaultAdapter(this)
        if (adaptador == null) {
            resultado.success("error")
            return
        }
        // Si ya había una grabación en curso, se cancela
        grabacionPendiente?.success("cancelado")
        grabacionPendiente = resultado
        try {
            adaptador.enableReaderMode(
                this,
                { tag ->
                    // Si se canceló (o empezó otra grabación) antes de acercar la pegatina, no se escribe
                    if (grabacionPendiente === resultado) responderGrabacion(escribirEtiqueta(tag, texto, bloquear))
                },
                NfcAdapter.FLAG_READER_NFC_A or NfcAdapter.FLAG_READER_NFC_B or
                    NfcAdapter.FLAG_READER_NFC_F or NfcAdapter.FLAG_READER_NFC_V,
                null
            )
        } catch (e: Exception) {
            responderGrabacion("error")
        }
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "mantpro/movil")
            .setMethodCallHandler { llamada, resultado ->
                if (llamada.method == "idMovil") {
                    // El mismo ANDROID_ID para MantPro y MantPro Stock (misma firma)
                    resultado.success(Settings.Secure.getString(contentResolver, Settings.Secure.ANDROID_ID))
                } else {
                    resultado.notImplemented()
                }
            }
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "mantpro/actualizador")
            .setMethodCallHandler { llamada, resultado ->
                if (llamada.method == "instalar") {
                    val ruta = llamada.argument<String>("ruta")
                    if (ruta == null) {
                        resultado.error("sin_ruta", "Falta la ruta del APK", null)
                    } else {
                        resultado.success(instalar(File(ruta)))
                    }
                } else {
                    resultado.notImplemented()
                }
            }
        val canal = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "mantpro/nfc")
        canalNfc = canal
        canal.setMethodCallHandler { llamada, resultado ->
            when (llamada.method) {
                "estado" -> {
                    val adaptador = NfcAdapter.getDefaultAdapter(this)
                    resultado.success(
                        when {
                            adaptador == null -> "sin"
                            !adaptador.isEnabled -> "apagado"
                            else -> "si"
                        }
                    )
                }
                "abrirAjustes" -> {
                    try {
                        startActivity(Intent(Settings.ACTION_NFC_SETTINGS))
                    } catch (e: Exception) {
                        try {
                            startActivity(Intent(Settings.ACTION_WIRELESS_SETTINGS))
                        } catch (e2: Exception) {
                        }
                    }
                    resultado.success(null)
                }
                "grabar" -> {
                    val texto = llamada.argument<String>("texto")
                    val bloquear = llamada.argument<Boolean>("bloquear") ?: false
                    if (texto == null) resultado.error("sin_texto", "Falta el texto", null)
                    else iniciarGrabacion(texto, bloquear, resultado)
                }
                "cancelar" -> {
                    cancelarGrabacion()
                    resultado.success(null)
                }
                "recoger" -> {
                    val texto = etiquetaPendiente
                    etiquetaPendiente = null
                    resultado.success(texto)
                }
                else -> resultado.notImplemented()
            }
        }
    }

    /** "instalando", o "permiso" si se ha abierto la pantalla de ajustes. */
    private fun instalar(apk: File): String {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !packageManager.canRequestPackageInstalls()) {
            apkPendiente = apk
            startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:$packageName")))
            return "permiso"
        }
        val uri = FileProvider.getUriForFile(this, "$packageName.instalador", apk)
        startActivity(Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        })
        return "instalando"
    }

    override fun onPause() {
        super.onPause()
        cancelarGrabacion()
        try {
            NfcAdapter.getDefaultAdapter(this)?.disableForegroundDispatch(this)
        } catch (e: Exception) {
        }
    }

    override fun onResume() {
        super.onResume()
        // NFC: las etiquetas de MantPro llegan a esta actividad aunque esté en primer plano.
        try {
            val adaptador = NfcAdapter.getDefaultAdapter(this)
            if (adaptador != null) {
                val intencion = Intent(this, javaClass).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP)
                val banderas = PendingIntent.FLAG_UPDATE_CURRENT or
                    (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) PendingIntent.FLAG_MUTABLE else 0)
                val pendiente = PendingIntent.getActivity(this, 0, intencion, banderas)
                val filtro = IntentFilter(NfcAdapter.ACTION_NDEF_DISCOVERED).apply { addDataScheme("mantpro") }
                adaptador.enableForegroundDispatch(this, pendiente, arrayOf(filtro), null)
            }
        } catch (e: Exception) {
        }
        // Vuelta de la pantalla de "Instalar aplicaciones desconocidas".
        val apk = apkPendiente ?: return
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O || packageManager.canRequestPackageInstalls()) {
            apkPendiente = null
            if (apk.exists()) instalar(apk)
        }
    }
}
