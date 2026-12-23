package app.hilights;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ComponentName;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.util.Log;

/** Trae las luces de la compu (el QR de pasar_al_celular.py). Pregunta antes, y después reabre la app con ellas. */
public class TraerLuces extends Activity {
    AlertDialog cuadro;
    private boolean trabajando;

    @Override
    protected void onCreate(Bundle estado) {
        super.onCreate(estado);
        preguntar();
    }

    @Override
    protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        if (trabajando) return;
        setIntent(i);
        preguntar();
    }

    private void preguntar() {
        Uri u = getIntent().getData();
        String de = u == null ? null : u.getQueryParameter("de"), clave = u == null ? null : u.getQueryParameter("clave");
        if (de == null || clave == null) {
            finish();
            return;
        }
        mostrar(new AlertDialog.Builder(this)
                .setTitle("¿Traer las luces de tu compu?")
                .setMessage("Aceptá solo si acabás de escanear el QR de tu compu. Reemplaza las luces, los moods y los grupos de este celular.")
                .setPositiveButton("Traer", (d, b) -> traer(de, clave))
                .setNegativeButton("Cancelar", (d, b) -> finish())
                .setOnCancelListener(d -> finish()));
    }

    private void mostrar(AlertDialog.Builder b) {
        if (cuadro != null) cuadro.dismiss();
        cuadro = b.show();
    }

    private void traer(String de, String clave) {
        trabajando = true;
        mostrar(new AlertDialog.Builder(this).setMessage("Trayendo tus luces…").setCancelable(false));
        new Thread(() -> {
            String falla;
            try {
                falla = Motor.arranque(this).callAttr("traer", getFilesDir().getAbsolutePath(), de, clave).toString();
            } catch (Throwable e) {
                Log.e("Hi-lights", "No se trajeron las luces: " + e.getClass().getSimpleName());
                falla = "No se pudieron traer las luces.";
            }
            String texto = falla;
            runOnUiThread(() -> terminar(texto));
        }).start();
    }

    private void terminar(String falla) {
        trabajando = false;
        if (isDestroyed()) return;
        if (!falla.isEmpty()) {
            mostrar(new AlertDialog.Builder(this).setTitle("No se pudo").setMessage(falla)
                    .setPositiveButton("Cerrar", (d, b) -> finish()).setOnCancelListener(d -> finish()));
            return;
        }
        // Python ya puede estar prendido con las luces simuladas: la app arranca de cero
        startActivity(Intent.makeRestartActivityTask(new ComponentName(this, MainActivity.class)));
        Runtime.getRuntime().exit(0);
    }
}
