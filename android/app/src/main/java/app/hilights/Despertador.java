package app.hilights;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Recibe el aviso de Android a la hora de volver, y repone el aviso después de reiniciar o actualizar. */
public class Despertador extends BroadcastReceiver {
    @Override
    public void onReceive(Context c, Intent i) {
        if (i.getAction() == null) {
            // Si algo corta la vuelta a la mitad, se reintenta; si sale bien, Python pone el que sigue
            Volver.programar(c, 1800);
            Volver.correr(c);
        } else {
            Volver.reponer(c);
        }
    }
}
