package app.hilights;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.PendingIntent;
import android.app.StatusBarManager;
import android.content.ComponentName;
import android.content.Intent;
import android.graphics.drawable.Icon;
import android.os.Build;
import android.service.quicksettings.Tile;
import android.service.quicksettings.TileService;

/** Botón «Moods» de los ajustes rápidos: abre la franja con los círculos de colores. */
public class BotonFranja extends TileService {
    private static final String OFRECIDO = "boton_ofrecido";

    /** Android no deja agregarlo solo: en 13 o más pregunta, y con un toque queda. Se ofrece una sola vez. */
    static void ofrecer(Activity a) {
        if (Build.VERSION.SDK_INT < 33 || Datos.archivo(a).getBoolean(OFRECIDO, false)) return;
        a.getSystemService(StatusBarManager.class).requestAddTileService(new ComponentName(a, BotonFranja.class),
                a.getString(R.string.moods), Icon.createWithResource(a, R.drawable.ic_boton), a.getMainExecutor(),
                r -> respuesta(a, r));
    }

    /** Sí, no o ya estaba: no se vuelve a preguntar. Un error (1000 o más) se reintenta la próxima vez. */
    static void respuesta(Activity a, int r) {
        if (r < 1000) Datos.archivo(a).edit().putBoolean(OFRECIDO, true).apply();
    }

    @Override
    public void onStartListening() {
        Tile t = getQsTile();
        if (t == null) return;
        t.setState(Tile.STATE_INACTIVE);  // no es prendido o apagado: solo abre
        String abajo = Datos.falla(this).isEmpty() ? null : "Falló el último";
        if (Build.VERSION.SDK_INT >= 29) t.setSubtitle(abajo);
        else t.setLabel(abajo == null ? getString(R.string.moods) : abajo);
        t.updateTile();
    }

    @Override
    @SuppressWarnings("deprecation")
    @SuppressLint("StartActivityAndCollapseDeprecated")
    public void onClick() {
        Intent i = new Intent(this, Franja.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        if (Build.VERSION.SDK_INT >= 34) {
            startActivityAndCollapse(PendingIntent.getActivity(this, 0, i, PendingIntent.FLAG_IMMUTABLE));
        } else {
            startActivityAndCollapse(i);
        }
    }
}
