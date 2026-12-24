package app.hilights;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.os.Build;
import android.os.PersistableBundle;

/** Aplica un mood con la app cerrada. Corre solo mientras hace falta: no deja nada prendido de fondo. */
public class AplicarMood extends JobService {
    private static final int TAREA = 1;

    static void pedir(Context c, String mood) {
        Datos.estado(c, Datos.APLICANDO, mood, "");
        Datos.guardarFalla(c, "");
        WidgetMoods.dibujarTodos(c);
        PersistableBundle datos = new PersistableBundle();
        datos.putString("mood", mood);
        JobScheduler agenda = c.getSystemService(JobScheduler.class);
        ComponentName yo = new ComponentName(c, AplicarMood.class);
        int r = JobScheduler.RESULT_FAILURE;
        // Un toque nuevo reemplaza al que todavía no terminó
        if (Build.VERSION.SDK_INT >= 31) {
            r = agenda.schedule(new JobInfo.Builder(TAREA, yo).setExtras(datos).setExpedited(true).build());
        }
        if (r != JobScheduler.RESULT_SUCCESS) {
            r = agenda.schedule(new JobInfo.Builder(TAREA, yo).setExtras(datos).setOverrideDeadline(0).build());
        }
        if (r != JobScheduler.RESULT_SUCCESS) {
            fallo(c, mood, "Android no dejó aplicarlo. Probá de nuevo.");
            WidgetMoods.dibujarTodos(c);
        }
    }

    /** La barra ya se cerró: el aviso va al widget, debajo del botón «Moods» y a la barra cuando se vuelva a abrir. */
    static void fallo(Context c, String mood, String texto) {
        Datos.estado(c, Datos.FALLO, mood, texto);
        Datos.guardarFalla(c, texto.startsWith("Falló: ") ? mood + " falló: " + texto.substring(7) : mood + ": " + texto);
        WidgetMoods.humo(c, new int[0], "");
    }

    @Override
    public boolean onStartJob(JobParameters p) {
        String mood = p.getExtras().getString("mood", "");
        new Thread(() -> {
            String falla;
            try {
                falla = Motor.aplicar(this, mood);
            } catch (Throwable e) {
                android.util.Log.e("Hi-lights", "No se aplicó", e);
                falla = "No se pudo aplicar";
            }
            if (vigente(mood)) {
                if (falla.isEmpty()) Datos.estado(this, Datos.LISTO, mood, "");
                else fallo(this, mood, falla);
                WidgetMoods.dibujarTodos(this);
                try {
                    Thread.sleep(falla.isEmpty() ? 2000 : 5000);  // que se llegue a leer
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                }
                String[] e = Datos.estado(this);
                if (e != null && e[1].equals(mood) && !e[0].equals(Datos.APLICANDO)) {
                    Datos.borrarEstado(this);
                    WidgetMoods.dibujarTodos(this);
                }
            }
            jobFinished(p, false);
        }).start();
        return true;
    }

    /** Si mientras tanto se tocó otro mood, el resultado de este ya no se muestra. */
    private boolean vigente(String mood) {
        String[] e = Datos.estado(this);
        return e == null || e[1].equals(mood);
    }

    @Override
    public boolean onStopJob(JobParameters p) {
        return false;
    }
}
