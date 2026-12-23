package app.hilights;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.os.Build;

/** Hace volver los horarios apagados «solo esta vez» aunque la app esté cerrada: Android la despierta a esa hora. */
public class Volver extends JobService {
    static final int TAREA = 2;
    static final String HORA = "vuelta_hora";

    /** Lo llama Python (arranque.py) cada vez que cambia qué tiene que volver. Negativo: nada. */
    public static void programar(Context c, long segundos) {
        long hora = segundos < 0 ? 0 : System.currentTimeMillis() + segundos * 1000;
        Datos.archivo(c).edit().putLong(HORA, hora).commit();
        poner(c, hora);
    }

    /** Al reiniciar el celular o actualizar la app, Android se olvida de los avisos. */
    static void reponer(Context c) {
        poner(c, Datos.archivo(c).getLong(HORA, 0));
    }

    private static void poner(Context c, long hora) {
        AlarmManager reloj = c.getSystemService(AlarmManager.class);
        PendingIntent aviso = PendingIntent.getBroadcast(c, 0, new Intent(c, Despertador.class),
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        if (hora == 0) {
            reloj.cancel(aviso);
        } else if (Build.VERSION.SDK_INT < 31 || reloj.canScheduleExactAlarms()) {
            reloj.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, hora, aviso);
        } else {
            reloj.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, hora, aviso);
        }
    }

    /** Corre apenas haya conexión. */
    static void correr(Context c) {
        JobScheduler agenda = c.getSystemService(JobScheduler.class);
        ComponentName yo = new ComponentName(c, Volver.class);
        int r = JobScheduler.RESULT_FAILURE;
        if (Build.VERSION.SDK_INT >= 31) {
            r = agenda.schedule(new JobInfo.Builder(TAREA, yo).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                    .setExpedited(true).build());
        }
        if (r != JobScheduler.RESULT_SUCCESS) {
            agenda.schedule(new JobInfo.Builder(TAREA, yo).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).build());
        }
    }

    @Override
    public boolean onStartJob(JobParameters p) {
        new Thread(() -> {
            try {
                Motor.volver(this);
            } catch (Throwable e) {
                android.util.Log.e("Hi-lights", "No volvió", e);
                programar(this, 1800);
            }
            jobFinished(p, false);
        }).start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters p) {
        return true;  // se cortó la conexión o el tiempo: Android lo repite
    }
}
